// Exact solver for disjoint connected regions in a graph (isolation routing).
//
// Every net must own a connected set of nodes containing its terminals.  Each
// node occupies resources and a resource belongs to at most one net.  Without
// clearance the only resource of a face is the face itself, with clearance its
// corner points, so that regions do not even touch in a point.
//
// Search: clause learning over a(i,r) = "resource r is reserved for net i".
// Net i may use every node without a resource reserved for others.  If its
// terminals are separated, a minimal set of missing resources gives the clause
// "one of them is reserved for net i".  A node that separates the terminals
// (articulation point) is reserved at once, with such a clause as its reason.
// Disjoint witness trees are a solution, a conflict without decisions is a
// proof that there is none.  Any number of terminals per net.
//
// Proofs that too many nets must pass a narrow place are long for clauses.  If
// the first search does not finish quickly and each net has two terminals and
// no clearance is asked, a second exact method takes turns with it: sweep over
// the board and keep every distinct way in which paths can cross the front.
//
// stdin: N R T; per node: number and list of resources, number and list of
// neighbours; per net: number and list of own nodes, number and list of
// terminals (nodes), place of each terminal on the rim of the board (-1: inside).
// stdout: one JSON line, "nets": witness nodes per net.
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <numeric>
#include <queue>
#include <random>
#include <vector>
using std::vector;
static double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }

struct Problem {
    int N, R, T; vector<vector<int>> res, nb, own, term, rim, at;        // at: nodes using a resource
    bool read() {
        if (scanf("%d %d %d", &N, &R, &T) != 3) return false;
        auto list = [](vector<int>& v) { int n; if (scanf("%d", &n) != 1) exit(2); v.resize(n); for (int& x : v) if (scanf("%d", &x) != 1) exit(2); };
        res.resize(N); nb.resize(N); own.resize(T); term.resize(T); rim.resize(T); at.resize(R);
        for (int f = 0; f < N; f++) { list(res[f]); list(nb[f]); for (int r : res[f]) at[r].push_back(f); }
        for (int i = 0; i < T; i++) { list(own[i]); list(term[i]); rim[i].resize(term[i].size()); for (int& x : rim[i]) if (scanf("%d", &x) != 1) exit(2); }
        return true;
    }
};

// Components with undo (union by size, no path compression).
struct Union {
    vector<int> up, size, log;
    void reset(int n) { up.resize(n); std::iota(up.begin(), up.end(), 0); size.assign(n, 1); log.clear(); }
    int find(int a) const { while (up[a] != a) a = up[a]; return a; }
    void join(int a, int b) { a = find(a); b = find(b); if (a == b) return; if (size[a] < size[b]) std::swap(a, b); up[b] = a; size[a] += size[b]; log.push_back(b); }
    void undo(size_t n) { while (log.size() > n) { int b = log.back(); log.pop_back(); size[up[b]] -= size[b]; up[b] = b; } }
};

struct Solver {
    const Problem& P; const int N, R, T; std::mt19937 rng;
    struct Clause { vector<int> l; int lbd; }; struct Watch { int c, block; };
    vector<int8_t> val; vector<int> lev, why, tpos, trail, lim; size_t head = 0;       // why: clause, -1 none, -2-v owner v
    vector<Clause> cls; vector<int> freed; vector<vector<Watch>> watch; vector<double> act; double inc = 1; vector<char> seen, phase;
    vector<vector<int>> block, wit; vector<char> dirty, stale;       // block[i][f]: forbidden resources of node f for net i
    vector<int> use, hist; Union uf;
    long conflicts = 0, decisions = 0, implied = 0, paths = 0, restarts = 0; bool dead = false;

    Solver(const Problem& P, unsigned seed) : P(P), N(P.N), R(P.R), T(P.T), rng(seed), val(T * R), lev(T * R), why(T * R), tpos(T * R), watch(2 * T * R), act(T * R), seen(T * R), phase(T * R),
        block(T, vector<int>(N)), wit(T), dirty(T, 1), stale(T, 1), use(R), hist(R) {
        for (int i = 0; i < T; i++) for (int f : P.own[i]) for (int r : P.res[f]) {
            if (val[var(i, r)] < 0) { dead = true; return; }
            if (!val[var(i, r)]) put(2 * var(i, r), -1);
            for (int j = 0; j < T; j++) if (j != i) { if (val[var(j, r)] > 0) { dead = true; return; } if (!val[var(j, r)]) put(2 * var(j, r) + 1, -1); }
        }
    }
    int var(int i, int r) const { return i * R + r; }
    int value(int l) const { int v = val[l >> 1]; return l & 1 ? -v : v; }
    void put(int l, int reason) {                            // literal 2v: reserved, 2v+1: forbidden
        const int v = l >> 1, i = v / R;
        val[v] = l & 1 ? -1 : 1; lev[v] = lim.size(); why[v] = reason; tpos[v] = trail.size(); trail.push_back(l);
        if (l & 1) { for (int f : P.at[v % R]) block[i][f]++; dirty[i] = 1; }
    }
    int add(vector<int> l, int lbd) {
        int k;
        if (freed.empty()) { k = cls.size(); cls.push_back({std::move(l), lbd}); } else { k = freed.back(); freed.pop_back(); cls[k] = {std::move(l), lbd}; }
        auto& c = cls[k].l;
        if (c.size() > 1) { watch[c[0]].push_back({k, c[1]}); watch[c[1]].push_back({k, c[0]}); }
        return k;
    }
    bool propagate(vector<int>& confl) {
        while (head < trail.size()) {
            const int l = trail[head++], v = l >> 1;
            if (!(l & 1)) for (int o = v % R; o < T * R; o += R) if (o != v) {
                if (val[o] > 0) { confl = {2 * v + 1, 2 * o + 1}; return false; }
                if (!val[o]) put(2 * o + 1, -2 - v);
            }
            const int f = l ^ 1; auto& wl = watch[f]; size_t n = 0;
            for (size_t i = 0; i < wl.size(); i++) {
                const Watch w = wl[i];
                if (value(w.block) > 0) { wl[n++] = w; continue; }
                auto& c = cls[w.c].l;
                if (c[0] == f) std::swap(c[0], c[1]);
                if (value(c[0]) > 0) { wl[n++] = {w.c, c[0]}; continue; }
                size_t k = 2; while (k < c.size() && value(c[k]) < 0) k++;
                if (k < c.size()) { std::swap(c[1], c[k]); watch[c[1]].push_back({w.c, c[0]}); continue; }
                wl[n++] = {w.c, c[0]};
                if (value(c[0]) < 0) { confl = c; for (i++; i < wl.size(); i++) wl[n++] = wl[i]; wl.resize(n); return false; }
                put(c[0], w.c);
            }
            wl.resize(n);
        }
        return true;
    }
    void back(int L) {
        if ((int)lim.size() <= L) return;
        for (size_t k = trail.size(); k-- > (size_t)lim[L];) {
            const int l = trail[k], v = l >> 1; val[v] = 0; phase[v] = !(l & 1);
            if (l & 1) for (int f : P.at[v % R]) block[v / R][f]--;
        }
        trail.resize(lim[L]); lim.resize(L); head = trail.size();
        for (int i = 0; i < T; i++) dirty[i] = 1;
    }
    // Minimal clause "one of these resources is reserved for net i" that
    // explains why terminal t is cut off (if resource `extra` is not available).
    vector<int> cut(int i, int t, int extra) {
        vector<int> cand, miss(N);
        for (int r = 0; r < R; r++) {
            const int v = var(i, r);
            if (val[v] < 0 && lev[v] > 0) cand.push_back(r);
            if (val[v] < 0 || r == extra) for (int f : P.at[r]) miss[f]++;
        }
        std::sort(cand.begin(), cand.end(), [&](int a, int b) { return tpos[var(i, a)] > tpos[var(i, b)]; });
        uf.reset(N);
        for (int f = 0; f < N; f++) if (!miss[f]) for (int g : P.nb[f]) if (g < f && !miss[g]) uf.join(f, g);
        const int a = P.term[i][0], b = P.term[i][t];
        vector<int> out; if (extra >= 0) out.push_back(2 * var(i, extra));
        for (int r : cand) {
            const size_t mark = uf.log.size();
            for (int f : P.at[r]) miss[f]--;
            for (int f : P.at[r]) if (!miss[f]) for (int g : P.nb[f]) if (!miss[g]) uf.join(f, g);
            if (uf.find(a) == uf.find(b)) { uf.undo(mark); for (int f : P.at[r]) miss[f]++; out.push_back(2 * var(i, r)); }
        }
        return out;
    }
    // One depth-first pass: terminals all reachable?  Nodes that separate them?
    vector<int> disc, low, par, it, order, cnt;
    bool connected(int i, vector<int>& confl) {
        const auto& bl = block[i]; const auto& ts = P.term[i];
        disc.assign(N, 0); low.assign(N, 0); par.assign(N, -1); it.assign(N, 0); cnt.assign(N, 0); order.clear();
        for (int t : ts) cnt[t]++;
        const int root = ts[0]; int time = 0, f = root; disc[f] = low[f] = ++time; order.push_back(f);
        vector<int> need;
        while (f >= 0) {
            if (it[f] < (int)P.nb[f].size()) {
                const int g = P.nb[f][it[f]++];
                if (bl[g]) continue;
                if (!disc[g]) { par[g] = f; disc[g] = low[g] = ++time; f = g; }
                else if (g != par[f]) low[f] = std::min(low[f], disc[g]);
            } else {
                const int p = par[f];
                if (p >= 0) { low[p] = std::min(low[p], low[f]); cnt[p] += cnt[f]; if (p != root && low[f] >= disc[p] && cnt[f]) need.push_back(p); }
                f = p;
            }
        }
        for (size_t t = 1; t < ts.size(); t++) if (!disc[ts[t]]) { confl = cut(i, t, -1); return false; }
        for (int p : need) for (int r : P.res[p]) if (!val[var(i, r)]) {
            // which terminal is lost without r?
            const int v = var(i, r); int lost = lost_without(i, r);
            vector<int> c = cut(i, lost, r); implied++;
            if (c.size() == 1) { back(0); put(c[0], -1); return true; }       // holds without any decision
            size_t m = 1; for (size_t k = 2; k < c.size(); k++) if (lev[c[k] >> 1] > lev[c[m] >> 1]) m = k;
            std::swap(c[1], c[m]);
            put(2 * v, add(std::move(c), 1000));
        }
        return true;
    }
    int lost_without(int i, int r) {
        const auto& ts = P.term[i]; vector<char> s(N); vector<int> st{ts[0]}; s[ts[0]] = 1;
        for (int f : P.at[r]) s[f] = 1;
        while (!st.empty()) { int f = st.back(); st.pop_back(); for (int g : P.nb[f]) if (!s[g] && !block[i][g]) { s[g] = 1; st.push_back(g); } }
        for (int f : P.at[r]) s[f] = 0;
        for (size_t t = 1; t < ts.size(); t++) if (!s[ts[t]]) return t;
        return 1;
    }
    // Cheap tree through the terminals; entering a node costs its new resources.
    vector<int> dist, from;
    void witness(int i, int press) {
        for (int r : wit_res(i)) use[r]--;
        paths++;
        vector<int> tree{P.term[i][0]}; vector<char> in(N), left(N); int open = 0;
        in[tree[0]] = 1; for (int t : P.term[i]) if (!in[t] && !left[t]) { left[t] = 1; open++; }
        while (open) {
            dist.assign(N, 1 << 30); from.assign(N, -1);
            std::priority_queue<std::pair<int, int>, vector<std::pair<int, int>>, std::greater<>> q;
            for (int f : tree) { dist[f] = 0; q.push({0, f}); }
            int hit = -1;
            while (!q.empty()) {
                auto [d, f] = q.top(); q.pop();
                if (d > dist[f]) continue;
                if (left[f]) { hit = f; break; }
                for (int g : P.nb[f]) if (!block[i][g]) {
                    int c = 0;
                    for (int r : P.res[g]) if (std::find(P.res[f].begin(), P.res[f].end(), r) == P.res[f].end()) c += val[var(i, r)] > 0 ? 1 : 8 + hist[r] + press * use[r];
                    if (d + c < dist[g]) { dist[g] = d + c; from[g] = f; q.push({d + c, g}); }
                }
            }
            if (hit < 0) abort();                            // connected() was checked before
            for (int f = hit; !in[f]; f = from[f]) { in[f] = 1; tree.push_back(f); if (left[f]) { left[f] = 0; open--; } }
        }
        wit[i] = tree;
        for (int r : wit_res(i)) use[r]++;
    }
    vector<int> tmp;
    const vector<int>& wit_res(int i) {
        tmp.clear(); for (int f : wit[i]) for (int r : P.res[f]) tmp.push_back(r);
        std::sort(tmp.begin(), tmp.end()); tmp.erase(std::unique(tmp.begin(), tmp.end()), tmp.end()); return tmp;
    }
    bool blocked(int i) const { if (wit[i].empty()) return true; for (int f : wit[i]) if (block[i][f]) return true; return false; }
    bool negotiate(int rounds) {
        for (int i = 0; i < T; i++) if (blocked(i)) witness(i, 16);
        vector<int> ord(T); std::iota(ord.begin(), ord.end(), 0); std::shuffle(ord.begin(), ord.end(), rng);
        for (int k = 0, press = 16;; k++, press = std::min(press * 8 / 5, 2000)) {
            bool shared = false;
            for (int r = 0; r < R; r++) if (use[r] > 1) { shared = true; hist[r] = std::min(hist[r] + 12, 3000); }
            if (!shared || k >= rounds) return !shared;
            for (int i : ord) { bool bad = false; for (int r : wit_res(i)) bad |= use[r] > 1; if (bad) witness(i, press); }
        }
    }
    void bump(int v) { if ((act[v] += inc) > 1e100) { for (double& a : act) a *= 1e-100; inc *= 1e-100; } }
    bool learn(vector<int> confl) {                          // false: contradiction without decisions
        int top = 0; for (int l : confl) top = std::max(top, lev[l >> 1]);
        if (!top) return false;
        back(top); conflicts++;
        vector<int> out{0}, clean; int open = 0; size_t k = trail.size();
        auto take = [&](int l) { const int v = l >> 1; if (seen[v] || !lev[v]) return; seen[v] = 1; clean.push_back(v); bump(v); if (lev[v] == top) open++; else out.push_back(l); };
        for (int l : confl) take(l);
        while (true) {
            while (!seen[trail[--k] >> 1]) {}
            const int l = trail[k], v = l >> 1;
            if (--open == 0) { out[0] = l ^ 1; break; }
            if (why[v] <= -2) take(2 * (-2 - why[v]) + 1); else for (int q : cls[why[v]].l) if (q != l) take(q);
        }
        size_t n = 1;                                        // drop literals implied by the others
        for (size_t j = 1; j < out.size(); j++) {
            const int v = out[j] >> 1; bool red = why[v] != -1;
            if (why[v] <= -2) red = seen[-2 - why[v]] || !lev[-2 - why[v]];
            else if (red) for (int q : cls[why[v]].l) if (q >> 1 != v && !seen[q >> 1] && lev[q >> 1]) { red = false; break; }
            if (!red) out[n++] = out[j];
        }
        out.resize(n);
        for (int v : clean) seen[v] = 0;
        vector<int> ls; int L = 0;
        for (size_t j = 1; j < out.size(); j++) { ls.push_back(lev[out[j] >> 1]); if (lev[out[j] >> 1] > L) { L = lev[out[j] >> 1]; std::swap(out[1], out[j]); } }
        std::sort(ls.begin(), ls.end()); const int lbd = 1 + (std::unique(ls.begin(), ls.end()) - ls.begin());
        back(L); inc /= 0.95;
        const int l = out[0]; if (out.size() == 1) put(l, -1); else put(l, add(std::move(out), lbd));
        return true;
    }
    void reduce() {                                          // at level 0: forget the less useful half
        for (int l : trail) why[l >> 1] = -1;
        vector<int> ids; vector<char> gone(cls.size());
        for (size_t c = 0; c < cls.size(); c++) if (!cls[c].l.empty() && cls[c].l.size() > 2 && cls[c].lbd > 3) ids.push_back(c);
        std::sort(ids.begin(), ids.end(), [&](int a, int b) { return std::pair(cls[a].lbd, cls[a].l.size()) < std::pair(cls[b].lbd, cls[b].l.size()); });
        for (size_t k = ids.size() / 2; k < ids.size(); k++) gone[ids[k]] = 1;
        for (size_t c = 0; c < cls.size(); c++) if (!cls[c].l.empty() && !gone[c]) for (int l : cls[c].l) if (value(l) > 0) { gone[c] = 1; break; }
        for (auto& w : watch) w.erase(std::remove_if(w.begin(), w.end(), [&](const Watch& x) { return gone[x.c]; }), w.end());
        for (size_t c = 0; c < cls.size(); c++) if (gone[c]) { cls[c].l.clear(); freed.push_back(c); }
    }
    static long luby(long i) { long k = 1; while ((1L << k) - 1 < i) k++; while ((1L << k) - 1 != i) { i -= (1L << (k - 1)) - 1; k = 1; while ((1L << k) - 1 < i) k++; } return 1L << (k - 1); }
    // Terminals of two nets in alternating order on the rim: they must cross.
    bool forced_crossing() const {
        for (int i = 0; i < T; i++) for (int j = 0; j < i; j++) for (int a : P.rim[i]) for (int b : P.rim[i]) if (0 <= a && a < b) {
            bool in = false, out = false;
            for (int c : P.rim[j]) if (c >= 0) (a < c && c < b ? in : out) = true;
            if (in && out) return true;
        }
        return false;
    }
    int run(double end) {                                    // 1 sat, -1 unsat, 0 time used up
        if (dead) return -1;
        long next = 16, limit = 4000; vector<int> confl;
        while (true) {
            bool ok = propagate(confl);
            for (int i = 0; ok && i < T; i++) if (dirty[i]) {
                dirty[i] = 0;
                ok = connected(i, confl);
                if (ok && head < trail.size()) { ok = propagate(confl); i = -1; }
            }
            if (!ok) {
                if (!learn(confl)) return -1;
                if (!(conflicts & 15) && now() > end) return 0;
                continue;
            }
            if (conflicts >= next && !lim.empty()) { back(0); for (int& h : hist) h = rng() % 30; next = conflicts + 16 * luby(++restarts); if ((long)(cls.size() - freed.size()) > limit) { reduce(); limit += 500; } continue; }
            if (now() > end) return 0;
            if (negotiate(lim.empty() ? 40 : 2)) return 1;
            int best = -1; double most = -1;                 // shared resource with the most conflicts so far
            for (int i = 0; i < T; i++) for (int f : wit[i]) for (int r : P.res[f]) if (use[r] > 1 && !val[var(i, r)]) {
                const double a = act[var(i, r)] + 1e-9 * (rng() % 1000) * inc;
                if (a > most) { most = a; best = var(i, r); }
            }
            if (best < 0) abort();
            decisions++; lim.push_back(trail.size()); put(2 * best, -1);
        }
    }
};

// Sweep over blocks of GROUP consecutive nodes (the four triangles of a unit
// square), every node having at most one neighbour outside its block.  Only the
// way in which a block joins its outer edges matters: a pattern is a set of
// disjoint inner paths.  State: per edge between swept and unswept blocks 0
// (unused), 1..T (joined to a pad of that net) or a number shared by the two
// ends of a path that has met no pad yet.
struct Sweep {
    static constexpr int GROUP = 4;
    using Key = unsigned __int128;
    struct Hash { size_t operator()(Key k) const { uint64_t a = uint64_t(k) * 0x9E3779B97F4A7C15ull ^ (uint64_t(k >> 64) + 0x7F4A7C15) * 0xC2B2AE3D27D4EB4Full; return a ^ (a >> 29); } };
    struct Pattern { int n; int e[2][2]; vector<int> nodes[2]; };      // up to two paths between outer edges (numbers of the inner nodes)
    struct From { uint32_t prev; uint8_t move; };
    const Problem& P; const int M; vector<int> net; vector<vector<int>> to; vector<Pattern> pat; bool usable = true; size_t peak = 0, total = 0;
    vector<vector<From>> hist; vector<vector<int>> moves; vector<vector<int>> nodes;
    vector<Key> cur{0}; vector<std::pair<int, int>> front; int at = 0;      // sweep so far; front: (node outside, block it lies in)
    vector<uint32_t> table;                                  // open addressing, 1 + index in states
    explicit Sweep(const Problem& P) : P(P), M(P.N / GROUP), net(M), to(M) {
        usable = P.T <= 18 && P.N % GROUP == 0;
        for (int f = 0; f < P.N; f++) usable &= P.res[f].size() == 1;
        for (int i = 0; i < P.T && usable; i++) {
            usable &= P.term[i].size() == 2 && P.own[i].size() == 2 * GROUP;
            for (int t : P.term[i]) { if (net[t / GROUP]) usable = false; net[t / GROUP] = i + 1; }
            for (int f : P.own[i]) usable &= net[f / GROUP] == i + 1;
        }
        if (!usable) return;
        for (int m = 0; m < M; m++) {
            to[m].assign(GROUP, -1);
            for (int k = 0; k < GROUP; k++) for (int g : P.nb[m * GROUP + k]) {
                if (g / GROUP != m) { if (to[m][k] >= 0) usable = false; to[m][k] = g; }
                else if (!m) continue; else { bool same = false; for (int h : P.nb[k]) same |= h == g % GROUP; usable &= same; }       // all blocks alike
            }
        }
        // inner paths, shortest first; one per pair of ends and set of nodes
        vector<std::pair<int, vector<int>>> paths;
        for (int a = 0; a < GROUP; a++) {
            vector<int> cur{a};
            auto rec = [&](auto&& self) -> void {
                if (cur.back() > a) { int mask = 0; for (int x : cur) mask |= 1 << x; paths.push_back({mask, cur}); }
                for (int g : P.nb[cur.back()]) if (g < GROUP && std::find(cur.begin(), cur.end(), g) == cur.end()) { cur.push_back(g); self(self); cur.pop_back(); }
            };
            rec(rec);
        }
        std::sort(paths.begin(), paths.end(), [](auto& a, auto& b) { return a.second.size() < b.second.size(); });
        vector<vector<std::pair<int, int>>> known; pat.push_back({0, {}, {}});
        auto put = [&](vector<const vector<int>*> v) {
            vector<std::pair<int, int>> key; for (auto* p : v) key.push_back({p->front(), p->back()});
            std::sort(key.begin(), key.end()); if (std::find(known.begin(), known.end(), key) != known.end()) return; known.push_back(key);
            Pattern q; q.n = v.size(); for (size_t k = 0; k < v.size(); k++) { q.e[k][0] = v[k]->front(); q.e[k][1] = v[k]->back(); q.nodes[k] = *v[k]; } pat.push_back(q);
        };
        for (auto& p : paths) put({&p.second});
        for (auto& p : paths) for (auto& q : paths) if (!(p.first & q.first)) put({&p.second, &q.second});
    }
    // 1 sat, -1 unsat, 0 more than `most` states or time over (the next call continues)
    int run(size_t most, double end) {
        if (!usable) return 0;
        const int T = P.T; const Hash hash;
        for (int m = at; m < M; m++) {
            vector<int> keep; vector<std::pair<int, int>> next; int in[GROUP], out[GROUP];
            for (int k = 0; k < GROUP; k++) in[k] = out[k] = -1;
            for (size_t k = 0; k < front.size(); k++) if (front[k].second == m) in[front[k].first % GROUP] = k; else { keep.push_back(k); next.push_back(front[k]); }
            for (int k = 0; k < GROUP; k++) if (to[m][k] / GROUP > m) { out[k] = next.size(); next.push_back({to[m][k], to[m][k] / GROUP}); }
            const int n = next.size(), a0 = keep.size(), old = front.size();
            if (n > 25) return 0;
            size_t mask = 1023; while (mask < cur.size() * 3) mask = 2 * mask + 1;
            table.assign(mask + 1, 0); vector<Key> states; vector<From> from; states.reserve(cur.size() * 2); from.reserve(cur.size() * 2);
            int inner = 0; for (int k = 0; k < GROUP; k++) if (in[k] >= 0) inner |= 1 << k;
            struct Use { int needs, id; }; vector<Use> fit;  // patterns possible here and the incoming edges they need
            for (size_t q = 1; q < pat.size(); q++) { int needs = 0; bool ok = true; for (int k = 0; k < pat[q].n; k++) for (int e : pat[q].e[k]) if (in[e] >= 0) needs |= 1 << e; else ok &= out[e] >= 0; if (ok) fit.push_back({needs, int(q)}); }
            for (uint32_t c = 0; c < cur.size(); c++) {
                if (!(c & 16383) && (now() > end || total + states.size() > most)) return 0;
                uint8_t v[32], w[32]; int used = 0;
                for (int k = 0; k < old; k++) v[k] = uint8_t(cur[c] >> (5 * k)) & 31;
                for (int k = 0; k < GROUP; k++) if (in[k] >= 0 && v[in[k]]) used |= 1 << k;
                auto base = [&] { for (int k = 0; k < a0; k++) w[k] = v[keep[k]]; for (int k = a0; k < n; k++) w[k] = 0; };
                auto emit = [&](int move) {                  // number the open pairs in order of appearance
                    Key key = 0; uint8_t name[40] = {}; int free = T;
                    for (int k = 0; k < n; k++) { int x = w[k]; if (x > T) { if (!name[x]) name[x] = ++free; x = name[x]; } key |= Key(x) << (5 * k); }
                    size_t h = hash(key) & mask;
                    while (table[h] && states[table[h] - 1] != key) h = (h + 1) & mask;
                    if (table[h]) return;
                    states.push_back(key); from.push_back({c, uint8_t(move)}); table[h] = states.size();
                    if (states.size() * 2 > mask) {          // larger table
                        mask = 2 * mask + 1; table.assign(mask + 1, 0);
                        for (size_t q = 0; q < states.size(); q++) { size_t g = hash(states[q]) & mask; while (table[g]) g = (g + 1) & mask; table[g] = q + 1; }
                    }
                };
                if (const int t = net[m]) {                  // a pad: one end of the path of this net
                    if (used & (used - 1)) continue;
                    if (!used) { for (int k = 0; k < GROUP; k++) if (out[k] >= 0) { base(); w[out[k]] = t; emit(k); } continue; }
                    const int k = __builtin_ctz(used), a = v[in[k]];
                    base();
                    if (a > T) for (int q = 0; q < a0; q++) if (w[q] == a) w[q] = t;
                    if (a > T || a == t) emit(k);
                    continue;
                }
                if (!used) { base(); emit(0); }
                for (const Use& u : fit) {
                    if (u.needs != used) continue;
                    base(); const Pattern& p = pat[u.id]; bool ok = true; uint8_t in2[GROUP]; for (int k = 0; k < GROUP; k++) in2[k] = in[k] >= 0 ? v[in[k]] : 0;
                    for (int k = 0; k < p.n && ok; k++) {
                        const int e = p.e[k][0], f = p.e[k][1], a = in[e] >= 0 ? in2[e] : 0, b = in[f] >= 0 ? in2[f] : 0;
                        if (!a && !b) w[out[e]] = w[out[f]] = 32 + k;
                        else if (!b) w[out[f]] = a;
                        else if (!a) w[out[e]] = b;
                        else if (a <= T && b <= T) ok = a == b;
                        else if (a == b) ok = false;         // closed loop
                        else { const int x = a > T ? a : b, y = a > T ? b : a; for (int q = 0; q < n; q++) if (w[q] == x) w[q] = y; for (auto& q : in2) if (q == x) q = y; }
                    }
                    if (ok) emit(u.id);
                }
            }
            if (states.empty()) return -1;
            total += states.size(); peak = std::max(peak, states.size());
            cur.swap(states); hist.push_back(std::move(from)); front.swap(next); at = m + 1;
        }
        nodes.assign(P.T, {});                               // walk back, then follow the edges
        vector<vector<int>> link(P.N); auto join = [&](int a, int b) { link[a].push_back(b); link[b].push_back(a); };
        uint32_t c = 0;
        for (int m = M; m-- > 0;) {
            const From h = hist[m][c]; c = h.prev;
            if (net[m]) join(m * GROUP + h.move, to[m][h.move]);
            else for (int k = 0; k < pat[h.move].n; k++) { const auto& v = pat[h.move].nodes[k]; for (size_t q = 1; q < v.size(); q++) join(m * GROUP + v[q - 1], m * GROUP + v[q]); for (int e : {v.front(), v.back()}) join(m * GROUP + e, to[m][e]); }
        }
        for (int i = 0; i < P.T; i++) {
            const int a = P.term[i][0] / GROUP; vector<char> s(P.N); auto& o = nodes[i];
            for (int k = 0; k < GROUP; k++) { o.push_back(a * GROUP + k); s[o.back()] = 1; }
            for (size_t q = 0; q < o.size(); q++) for (int g : link[o[q]]) if (!s[g]) { s[g] = 1; o.push_back(g); }
        }
        return 1;
    }
};

int main(int argc, char** argv) {
    const double t0 = now(), limit = argc > 1 ? atof(argv[1]) : 60; const unsigned seed = argc > 2 ? atoi(argv[2]) : 0; const int only = argc > 3 ? atoi(argv[3]) : 0;       // only: 1 clauses, 2 sweep
    Problem P; if (!P.read()) return 2;
    const double t1 = now(), end = t1 + limit; Solver S(P, seed); Sweep W(P); int r = S.dead || S.forced_crossing() ? -1 : 0; bool swept = false;
    for (double turn = 0.01; !r && now() < end; turn *= 4) {
        if (only != 2) r = S.run(only == 1 || !W.usable ? end : std::min(end, now() + turn));
        if (!r && only != 1 && W.usable) { r = W.run(60'000'000, only == 2 ? end : std::min(end, now() + turn)); swept = r; if (only == 2) break; }
    }
    printf("{\"result\": \"%s\", \"method\": \"%s\", \"t_ms\": %.3f, \"read_ms\": %.3f, \"conflicts\": %ld, \"decisions\": %ld, \"implied\": %ld, \"paths\": %ld, \"restarts\": %ld, \"states\": %zu, \"peak\": %zu, \"nets\": [", r > 0 ? "sat" : r < 0 ? "unsat" : "unknown", swept ? "sweep" : "clauses", 1e3 * (now() - t1), 1e3 * (t1 - t0), S.conflicts, S.decisions, S.implied, S.paths, S.restarts, W.total, W.peak);
    for (int i = 0; r > 0 && i < P.T; i++) { const vector<int> w = swept ? W.nodes[i] : S.wit[i]; printf("%s[", i ? ", " : ""); for (size_t k = 0; k < w.size(); k++) printf("%s%d", k ? ", " : "", w[k]); printf("]"); }
    puts("]}");
}
