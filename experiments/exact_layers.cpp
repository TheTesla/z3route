// Exact solver for the 45-degree centerline model with several layers, vias and
// branching nets.  With one layer and two-pin nets it is the model of
// exact_route.cpp (n points, every bend exactly 45 degrees, null segments).
//
// Trace: at most n-1 segments of length >= 1.  Between two segments either a
// bend of +-45 degrees on the same layer or a via: it changes the layer, the
// next direction is free, and it occupies its point on all layers.  At most M
// vias per trace.  Traces of the same net may share anything, so a net with k
// pins is k-1 traces from its first pin.  Different nets share no point.
//
// Search: conflict-driven clause learning over a(i,c) = "cell c belongs to net
// i", at most one net per cell.  Cells are the lattice points and the centres
// of the unit squares of every layer.  A trace may use the cells not denied to
// its net; without a path, a minimal set of denied cells is the learned reason.
//
// Width: tracks and pads cover the octagon |x|, |y| <= a, |x|+|y| <= b around
// their centre line, vias their own octagon on every layer.  These closed areas
// must lie on the board and those of different nets must not touch.  All corners
// of overlapping areas are cells, so sharing no cell means not touching.
//
// arguments: time limit, seed, then optionally a, b of tracks and a, b of vias.
// stdin: T n xmax ymax L M, then T lines "net sx sy sl ex ey el"; layer -1 = pad
// through all layers, -2 = the same, but reserving nothing (its copper is given by obstacles).  Then any number of
//   "w net a b va vb"             own widths of a net
//   "o net l x0 y0 x1 y1 cut"     obstacle: closed rectangle with cut corners on
//                                 layer l (-1: all), only this net may touch it (-1: none)
//   "d net l x0 y0 x1 y1 cut"     the same, but closed only to this net
//   "v net -1 x0 y0 x1 y1 cut"    this net must not place the middle of a via here
// A layout is shortened afterwards, one connection at a time (LAYERS_RAW set: not).
// With LAYERS_QUICK set it gives up ("unknown") when negotiation no longer gets better.
// With LAYERS_PROOF=file set, "unsat" comes with a proof for check_proof.py, one step per line; literal 2v: cell c belongs
// to net i, 2v+1: it does not, v = c * nets + i.  Steps p and c are numbered from 1.
//   p t literals      without one of these cells trace t has no path
//   c literals : ids  learned clause and the steps it follows from, in the order in which they force something
//   u literal id      forced for good by step id
//   e id              step id is violated for good (0: two owners of a cell), the end
//   x t u             the pieces with these traces take turns on the edge of a one-layer board, the end
// stdout: one JSON line.
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <vector>
#ifdef __linux__
#include <signal.h>
#include <sys/prctl.h>
#endif
using std::vector;
static const int DX[8] = {0, 1, 1, 1, 0, -1, -1, -1}, DY[8] = {1, 1, 0, -1, -1, -1, 0, 1};
static double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
template <int N> struct Wide {                                  // N * 64 bits, as much of an integer as the rows need
    uint64_t w[N];
    Wide(uint64_t v = 0) : w{v} {}
    explicit operator bool() const { uint64_t r = 0; for (uint64_t x : w) r |= x; return r; }
    Wide operator~() const { Wide r; for (int i = 0; i < N; i++) r.w[i] = ~w[i]; return r; }
    Wide& operator|=(const Wide& o) { for (int i = 0; i < N; i++) w[i] |= o.w[i]; return *this; }
    Wide& operator&=(const Wide& o) { for (int i = 0; i < N; i++) w[i] &= o.w[i]; return *this; }
    Wide& operator^=(const Wide& o) { for (int i = 0; i < N; i++) w[i] ^= o.w[i]; return *this; }
    friend Wide operator|(Wide a, const Wide& b) { return a |= b; }
    friend Wide operator&(Wide a, const Wide& b) { return a &= b; }
    Wide operator<<(int n) const {
        Wide r; const int q = n >> 6, k = n & 63;
        for (int i = N; i-- > q;) r.w[i] = w[i - q] << k | (k && i > q ? w[i - q - 1] >> (64 - k) : 0);
        return r;
    }
    Wide operator>>(int n) const {
        Wide r; const int q = n >> 6, k = n & 63;
        for (int i = 0; i + q < N; i++) r.w[i] = w[i + q] >> k | (k && i + q + 1 < N ? w[i + q + 1] << (64 - k) : 0);
        return r;
    }
};
template <class B> static inline B sh(B b, int dx) { return dx > 0 ? b << 1 : dx < 0 ? b >> 1 : b; }

struct Trace { int net, sx, sy, sl, ex, ey, el; };
struct Node { int x, y, l; };
struct Block { int net, l, x0, y0, x1, y1, cut; char kind; };              // closed rectangle with cut corners; net -1: nobody may touch it
struct Way { vector<int> cells; vector<Node> pts; };           // corner points; a via repeats the point on the new layer

struct Shape {                                                 // offsets to the covered cells, from a point [0] or a centre [1], to points [0] or centres [1]
    int a, b; vector<std::pair<int, int>> to[2][2];
    Shape(int a, int b) : a(a), b(b) {
        for (int f = 0; f < 2; f++) for (int g = 0; g < 2; g++) for (int x = -a - 1; x <= a + 1; x++) for (int y = -a - 1; y <= a + 1; y++) {
            const int u = abs(2 * x + g - f), v = abs(2 * y + g - f);          // a centre is named by the lower left corner of its square
            if (u <= 2 * a && v <= 2 * a && u + v <= 2 * b) to[f][g].push_back({x, y});
        }
    }
};
template <class B> struct Solver {                           // B: one row of the board as bits
    vector<Shape> lines, drills; int cur = 0;                  // per net; cur: net of the trace being searched
    const Shape& line() const { return lines[cur]; }
    const Shape& drill() const { return drills[cur]; }
    int T, K, W, H, L, M, N = 0, A, C;                         // A points per layer, C cells in total
    vector<Trace> tr; std::mt19937 rng; double end;
    long conflicts = 0, decisions = 0, searches = 0;
    int cell(int l, int x, int y) const { return l * 2 * A + y * W + x; }
    int centre(int l, int x, int y) const { return l * 2 * A + A + y * W + x; }
    // --- clause learning -------------------------------------------------
    vector<int8_t> val; vector<int> lev, why, trail, lim; size_t head = 0;
    vector<vector<int>> cls; vector<int> spot; vector<vector<int>> lists{1};   // literal 2v = a true, 2v+1 = a false; lists[spot[literal]]: clauses watching it
    void look(int lit, int id) { int& k = spot[lit]; if (!k) { k = lists.size(); lists.emplace_back(); } lists[k].push_back(id); }
    vector<double> act; double inc = 1; vector<char> seen;
    FILE* log = nullptr; vector<int> step; int steps = 0, cause = 0;      // proof: number of the step per clause, steps so far, step behind the conflict
    int var(int net, int c) const { return c * N + net; }
    bool isfalse(int lit) const { return val[lit >> 1] && (val[lit >> 1] > 0) == (lit & 1); }
    bool istrue(int lit) const { return val[lit >> 1] && (val[lit >> 1] > 0) != (lit & 1); }
    int level() const { return lim.size(); }
    vector<vector<B>> freeb;                                   // per net: rows of cells not denied
    vector<vector<int>> sure;                                  // per net: cells known to belong to it
    void bit(int v, bool on) { int c = v / N; B m = B(1) << (c % W); B& r = freeb[v % N][c / W]; r = on ? r | m : r & ~m; }
    void put(int lit, int reason) { if (log && reason >= 0 && !level()) fprintf(log, "u %d %d\n", lit, step[reason]); int v = lit >> 1; val[v] = lit & 1 ? -1 : 1; lev[v] = level(); why[v] = reason; trail.push_back(lit); if (lit & 1) bit(v, false); else sure[v % N].push_back(v / N); }
    void undo(int l) {
        if (level() <= l) return;
        for (size_t k = trail.size(); k-- > size_t(lim[l]);) { if (trail[k] & 1) bit(trail[k] >> 1, true); else sure[(trail[k] >> 1) % N].pop_back(); val[trail[k] >> 1] = 0; }
        trail.resize(lim[l]); lim.resize(l); head = trail.size();
    }
    // reason: >= 0 clause, -1 none, <= -2 "cell belongs to net -2-reason"
    bool propagate(vector<int>& bad) {
        while (head < trail.size()) {
            const int lit = trail[head++], v = lit >> 1;
            if (!(lit & 1)) {
                const int c = v / N, i = v % N;
                for (int j = 0; j < N; j++) if (j != i) {
                    const int w = var(j, c);
                    if (val[w] > 0) { bad = {2 * v + 1, 2 * w + 1}; cause = 0; return false; }
                    if (!val[w]) put(2 * w + 1, -2 - i);
                }
            }
            const int at = spot[lit ^ 1]; if (!at) continue;
            vector<int> ws; ws.swap(lists[at]); size_t keep = 0;      // taken out, as look() may move the lists
            for (size_t k = 0; k < ws.size(); k++) {
                auto& c = cls[ws[k]]; const int id = ws[k];
                if (c[0] == (lit ^ 1)) std::swap(c[0], c[1]);
                if (istrue(c[0])) { ws[keep++] = id; continue; }
                size_t q = 2; while (q < c.size() && isfalse(c[q])) q++;
                if (q < c.size()) { std::swap(c[1], c[q]); look(c[1], id); continue; }
                ws[keep++] = id;
                if (isfalse(c[0])) { bad = c; if (log) cause = step[id]; for (k++; k < ws.size(); k++) ws[keep++] = ws[k]; ws.resize(keep); ws.swap(lists[at]); return false; }
                put(c[0], id);
            }
            ws.resize(keep); ws.swap(lists[at]);
        }
        return true;
    }
    bool learn(vector<int> bad) {                              // false: no solution
        conflicts++;
        int top = 0; for (int l : bad) top = std::max(top, lev[l >> 1]);
        if (!top) { if (log) fprintf(log, "e %d\n", cause); return false; }
        vector<int> chain; if (log && cause) chain.push_back(cause);
        undo(top);
        vector<int> out{0}, clear; int open = 0; size_t k = trail.size(); int p = -1;
        for (;;) {
            for (int q : bad) if (q != p) {
                const int v = q >> 1;
                if (seen[v] || !lev[v]) continue;
                seen[v] = 1; clear.push_back(v);
                if ((act[v / N] += inc) > 1e100) { for (double& a : act) a *= 1e-100; inc *= 1e-100; }
                if (lev[v] == level()) open++; else out.push_back(q);
            }
            while (!seen[trail[--k] >> 1]) {}
            p = trail[k]; const int v = p >> 1;
            if (--open == 0) { out[0] = p ^ 1; break; }
            if (why[v] >= 0) { bad = cls[why[v]]; if (log) chain.push_back(step[why[v]]); } else bad = {2 * var(-2 - why[v], v / N) + 1};
        }
        for (int v : clear) seen[v] = 0;
        inc *= 1.05;
        int back = 0; for (size_t q = 1; q < out.size(); q++) if (lev[out[q] >> 1] > back) { back = lev[out[q] >> 1]; std::swap(out[1], out[q]); }
        undo(back);
        if (log) {
            fputc('c', log); for (int q : out) fprintf(log, " %d", q);
            fputs(" :", log); for (size_t q = chain.size(); q-- > 0;) fprintf(log, " %d", chain[q]);
            fputc('\n', log); steps++;
        }
        if (out.size() == 1) put(out[0], -1);
        else { cls.push_back(out); if (log) step.push_back(steps); const int id = cls.size() - 1; look(out[0], id); look(out[1], id); put(out[0], id); }
        return true;
    }
    // --- reachability on bit rows: R[k][v][l][d] = points reached by the k-th segment ---
    vector<B> R, V; B full;                                    // V[k][v][l]: points where a via to layer l may stand
    B* row(int k, int v, int l, int d) { return &R[size_t((((k * (M + 1) + v) * L + l) * 8 + d)) * H]; }
    B* vrow(int k, int v, int l) { return &V[size_t((k * (M + 1) + v) * L + l) * H]; }
    bool enter(int k, int v, int l, int d, int x, int y, const Trace& t) {      // may a segment k in direction d begin here?
        if (k == 1) return !v && x == t.sx && y == t.sy && (t.sl < 0 || t.sl == l) && bool(OP[2 * l * H + y] >> x & 1);
        return bool((row(k - 1, v, l, (d + 1) & 7)[y] | row(k - 1, v, l, (d + 7) & 7)[y] | (v ? vrow(k - 1, v - 1, l)[y] : B(0))) >> x & 1);
    }
    vector<vector<B>> novia;                                   // per net: points where it must not have a via
    vector<B> OP, OV;                                          // where the centre line (as fr) and a via may be
    B erode(const Shape& s, int f, const B* fr, int y) {        // positions in row y whose octagon is free
        B r = full;
        for (int g = 0; g < 2; g++) for (auto [dx, dy] : s.to[f][g]) {
            if (y + dy < 0 || y + dy >= H) return 0;
            const B q = fr[g * H + y + dy]; r &= dx >= 0 ? q >> dx : q << -dx;
        }
        return r;
    }
    void open(const B* fr, int c = -1) {                       // c: only this cell has changed since the last call
        int y0 = 0, y1 = H, l0 = 0, l1 = L;
        if (c >= 0) { const int y = c / W % H, far = std::max(line().a, drill().a) + 1; l0 = c / (2 * A); l1 = l0 + 1; y0 = std::max(0, y - far); y1 = std::min(H, y + far + 1); }
        const B in = full >> 2 * line().a << line().a, iv = full >> 2 * drill().a << drill().a;
        for (int y = y0; y < y1; y++) OV[y] = y >= drill().a && y < H - drill().a ? iv & ~novia[cur][y] : 0;
        if (M && c >= 0) for (int l = 0; l < L; l++) if (l != l0) for (int y = y0; y < y1; y++) if (OV[y]) OV[y] &= erode(drill(), 0, fr + 2 * l * H, y);
        for (int l = l0; l < l1; l++) for (int y = y0; y < y1; y++) {
            const B* q = fr + 2 * l * H;
            OP[2 * l * H + y] = y >= line().a && y < H - line().a ? in & erode(line(), 0, q, y) : 0;
            OP[(2 * l + 1) * H + y] = y >= line().a && y < H - line().a - 1 ? erode(line(), 1, q, y) : line().a ? 0 : q[H + y];
            if (M && OV[y]) OV[y] &= erode(drill(), 0, q, y);
        }
    }
    void cover(Way& w, const Shape& s, int f, int l, int x, int y) const {
        for (int g = 0; g < 2; g++) for (auto [dx, dy] : s.to[f][g]) w.cells.push_back(g ? centre(l, x + dx, y + dy) : cell(l, x + dx, y + dy));
    }
    int reach(const Trace& t, const B* cells, int changed = -1) {      // number of segments, 0 = no path
        searches++; cur = t.net; open(cells, changed); const B* fr = OP.data();
        for (int k = 1; k <= K; k++) for (int v = 0; v <= std::min(M, k - 1); v++) {
            for (int l = 0; l < L; l++) {
                const B *P = fr + 2 * l * H, *Q = P + H;
                for (int d = 0; d < 8; d++) {
                    B* F = row(k, v, l, d); const int dx = DX[d], dy = DY[d];
                    const B *b0 = k > 1 ? row(k - 1, v, l, (d + 1) & 7) : nullptr, *b1 = k > 1 ? row(k - 1, v, l, (d + 7) & 7) : nullptr, *b2 = k > 1 && v ? vrow(k - 1, v - 1, l) : nullptr;
                    auto begin = [&](int y) -> B {
                        if (k == 1) return !v && y == t.sy && (t.sl < 0 || t.sl == l) ? (B(1) << t.sx) & P[y] : B(0);
                        return b0[y] | b1[y] | (b2 ? b2[y] : B(0));
                    };
                    if (!dy) for (int y = 0; y < H; y++) {
                        B g = begin(y); if (!g) { F[y] = 0; continue; }
                        B f = 0, p = P[y];
                        f = sh(g, dx) & p;                    // fill along the row, doubling the reach
                        for (int n = 1; n < W; n *= 2) { f |= p & (dx > 0 ? f << n : f >> n); p &= dx > 0 ? p << n : p >> n; }
                        F[y] = f;
                    } else for (int j = 0; j < H; j++) {
                        const int y = dy > 0 ? j : H - 1 - j, o = y - dy;
                        if (o < 0 || o >= H) { F[y] = 0; continue; }
                        B s = begin(o) | F[o];
                        if (dx) { const B c = Q[std::min(y, o)]; s &= dx > 0 ? c : c << 1; }     // centre: lower left corner of the square
                        F[y] = sh(s, dx) & P[y] & full;
                    }
                }
            }
            for (int l = 0; l < L; l++) if ((t.el < 0 || t.el == l))
                for (int d = 0; d < 8; d++) if (row(k, v, l, d)[t.ey] >> t.ex & 1) { hit = {k, v, l, d}; return k; }
            if (v < M && k < K) for (int y = 0; y < H; y++) {
                const B all = OV[y];
                B any[8]; for (int l = 0; l < L; l++) { any[l] = 0; for (int d = 0; d < 8; d++) any[l] |= row(k, v, l, d)[y]; }
                for (int l = 0; l < L; l++) { B s = 0; for (int m = 0; m < L; m++) if (m != l) s |= any[m]; vrow(k, v, l)[y] = s & all; }
            }
        }
        return 0;
    }
    struct Hit { int k, v, l, d; } hit;
    Way back(const Trace& t) {                                 // one path of the last successful reach()
        Way w; auto [k, v, l, d] = hit; int x = t.ex, y = t.ey;
        w.pts.push_back({x, y, l}); cover(w, line(), 0, l, x, y);
        for (;;) {
            const int px = x - DX[d], py = y - DY[d];
            if (d & 1) cover(w, line(), 1, l, std::min(x, px), std::min(y, py));
            x = px; y = py; cover(w, line(), 0, l, x, y);
            if (!enter(k, v, l, d, x, y, t)) continue;
            w.pts.push_back({x, y, l});
            if (k == 1) break;
            int e = -1; for (int q : {(d + 1) & 7, (d + 7) & 7}) if (row(k - 1, v, l, q)[y] >> x & 1) e = q;
            k--;
            if (e >= 0) { d = e; continue; }
            v--;
            int m = -1; for (int q = 0; q < L && m < 0; q++) if (q != l) for (int f = 0; f < 8; f++) if (row(k, v, q, f)[y] >> x & 1) { m = q; e = f; break; }
            for (int q = 0; q < L; q++) cover(w, drill(), 0, q, x, y);
            l = m; d = e; w.pts.push_back({x, y, l});
        }
        std::reverse(w.pts.begin(), w.pts.end());
        return w;
    }
    // --- cheapest path for given cell prices, over (segments, vias, layer, direction, point) ---
    vector<int> D, Z, price, SP, VP;
    static constexpr int INF = 1 << 28, FREE = 2, STEP = 400;     // FREE: least price of a cell, STEP: by which the price between two nets that keep crossing rises
    int bill = 0; bool final = false; const bool quick = getenv("LAYERS_QUICK");      // bill: price of the path found
    // SP: price of the octagon around a cell, VP: of a via
    int ox = 0, oy = 0, w = 0, h = 0, a = 0;                   // window of the search: corner, size, points; coordinates below count from the corner
    int in(int l, int f, int x, int y) const { return (2 * l + f) * a + y * w + x; }
    int* cost(int k, int v, int l, int d) { return &D[size_t(((k * (M + 1) + v) * L + l) * 8 + d) * a]; }
    int* land(int k, int v, int l) { return &Z[size_t((k * (M + 1) + v) * L + l) * a]; }      // cheapest arrival by via on layer l
    int first(int k, int v, int l, int d, int x, int y, const Trace& t) {
        if (k == 1) return !v && x == t.sx && y == t.sy && (t.sl < 0 || t.sl == l) && SP[in(l, 0, x, y)] < INF ? 0 : INF;
        const int p = y * w + x;
        return std::min({cost(k - 1, v, l, (d + 1) & 7)[p], cost(k - 1, v, l, (d + 7) & 7)[p], v ? land(k - 1, v - 1, l)[p] : INF});
    }
    void add(int* out, const Shape& s, int f, int l) {         // out += price of the octagon at every position, INF if off the board
        for (int g = 0; g < 2; g++) for (auto [dx, dy] : s.to[f][g]) for (int y = 0; y < h; y++) {
            int* o = out + y * w; const int lo = std::clamp(-dx - ox, 0, w), hi = std::clamp(W - dx - ox, 0, w), gy = y + oy + dy;
            if (gy < 0 || gy >= H) { std::fill(o, o + w, INF); continue; }
            const int* p = &price[size_t((2 * l + g) * A + gy * W)] + ox + dx;
            for (int x = 0; x < lo; x++) o[x] = INF;
            for (int x = hi; x < w; x++) o[x] = INF;
            for (int x = lo; x < hi; x++) o[x] = std::min(INF, o[x] + p[x]);
        }
    }
    // First backwards from the target the cheapest rest of the way without the rules for bends and vias (rest), then forwards
    // only the states whose price plus rest stays within a limit.  Nothing found: the limit was too low, raise it.
    struct Mark { int state, g, parent; };                     // state: ((v * L + l) * 8 + d) * a + point; parent: end of the segment before
    struct Queue {                                             // smallest key first; no key may be smaller than the last one taken
        vector<std::pair<int, int>> b[33]; int last = 0; size_t n = 0;
        static int of(unsigned x) { return x ? 32 - __builtin_clz(x) : 0; }
        void clear() { for (auto& v : b) v.clear(); last = 0; n = 0; }
        void push(int key, int q) { b[of(unsigned(key ^ last))].push_back({key, q}); n++; }
        int least() {                                          // next key, INF if empty
            if (!n) return INF;
            if (b[0].empty()) {
                int i = 1; while (b[i].empty()) i++;
                last = std::min_element(b[i].begin(), b[i].end())->first;
                for (auto& e : b[i]) b[of(unsigned(e.first ^ last))].push_back(e);
                b[i].clear();
            }
            return last;
        }
        std::pair<int, int> pop() { auto e = b[0].back(); b[0].pop_back(); n--; return e; }     // after least()
    } queue;
    static constexpr int SLACK = 16, SHARE = 64;
    vector<Mark> marks; vector<int> slot, rest;
    // Where very many states cost nearly the same the full table is quicker.  The work is counted, not timed (nanoseconds
    // measured on eight boards), so the same seed gives the same layout.  Too much: table, and for this connection the
    // next 1, 3, 7 times at once.
    static constexpr double PER_CELL = 1.4, PER_POINT = 270, PER_MARK = 80;
    vector<int> wait, last; int who = 0;                       // per connection: tables to go, tables ordered last time
    bool cheapest(Trace t, Way& path) {                        // cheapest path inside the window
        cur = t.net; a = w * h; t.sx -= ox; t.ex -= ox; t.sy -= oy; t.ey -= oy;
        std::fill_n(SP.begin(), size_t(2) * L * a, 0); std::fill_n(VP.begin(), a, 0);
        for (int l = 0; l < L; l++) { for (int f = 0; f < 2; f++) add(&SP[in(l, f, 0, 0)], line(), f, l); if (M) add(VP.data(), drill(), 0, l); }
        for (int y = 0; y < h; y++) if (novia[cur][y + oy]) for (int x = 0; x < w; x++) if (novia[cur][y + oy] >> (x + ox) & 1) VP[y * w + x] = INF;
        if (wait[who]) { wait[who]--; return table(t, path); }
        if (const int r = bounded(t, path); r >= 0) { last[who] = 0; return r; }
        wait[who] = last[who] = std::min(7, 2 * last[who] + 1); return table(t, path);
    }
    int bounded(const Trace& t, Way& path) {                   // 1 found, 0 no path, -1 more work than the table
        const double budget = PER_CELL * K * (M + 1) * L * 8 * a; double spent = 0;
        const Shape& o = line(); const int straight = FREE * int(o.to[0][0].size() + o.to[0][1].size()), slant = std::min(straight, FREE * int(o.to[1][0].size() + o.to[1][1].size()));
        auto least = [&](int x, int y) { x = abs(x - t.sx); y = abs(y - t.sy); return std::max(x, y) * straight + std::min(x, y) * slant; };
        auto step = [&](int l, int x, int y, int d) { return d & 1 ? SP[in(l, 1, std::min(x, x - DX[d]), std::min(y, y - DY[d]))] : 0; };   // centre passed when arriving at x, y
        rest.assign(size_t(L) * a, INF); queue.clear();
        auto reached = [&](int l, int x, int y, int c) { int& o = rest[l * a + y * w + x]; if (c < o) { o = c; queue.push(c + least(x, y), l * a + y * w + x); } };
        for (int l = 0; l < L; l++) if (t.el < 0 || t.el == l) reached(l, t.ex, t.ey, 0);
        auto settle = [&] {
            const auto [key, q] = queue.pop();
            const int l = q / a, p = q % a, x = p % w, y = p / w, c = rest[q];
            if (key != c + least(x, y)) return;
            spent += PER_POINT;
            const int here = c + SP[in(l, 0, x, y)];
            if (here < INF) for (int d = 0; d < 8; d++) { const int u = x - DX[d], v = y - DY[d]; if (u >= 0 && v >= 0 && u < w && v < h) reached(l, u, v, here + step(l, x, y, d)); }
            if (M && c + VP[p] < INF) for (int m = 0; m < L; m++) if (m != l) reached(m, x, y, c + VP[p]);
        };
        const int start = t.sy * w + t.sx, goal = t.ey * w + t.ex;
        auto lowest = [&] { int r = INF; for (int l = 0; l < L; l++) if (t.sl < 0 || t.sl == l) r = std::min(r, rest[l * a + start]); return r; };
        while (queue.least() < lowest() && spent < budget) settle();
        if (spent >= budget) return -1;
        if (lowest() >= INF) return 0;
        int slack = SLACK + lowest() / SHARE, limit = lowest() + slack, best = INF, found = -1;
        for (;;) {
            while (queue.least() <= limit && spent < budget) settle();
            if (spent >= budget) return -1;
            bool beyond = false; marks.clear(); best = INF; found = -1;
            auto run = [&](int g, int v, int l, int d, int p, int parent, int begin) {       // a segment from p in direction d
                int x = p % w, y = p / w; const int base = ((v * L + l) * 8 + d) * a, dx = DX[d], dy = DY[d];
                for (;;) {
                    x += dx; y += dy; if (x < 0 || y < 0 || x >= w || y >= h) return;
                    p = y * w + x; g += SP[in(l, 0, x, y)] + step(l, x, y, d); if (g >= INF) return;
                    const int sum = g + rest[l * a + p]; if (sum > limit) { beyond = true; return; }
                    int& i = slot[base + p];
                    if (i < int(marks.size()) && marks[i].state == base + p) {              // reached before, with as many segments or fewer
                        if (marks[i].g <= g) return;
                        if (i >= begin) { marks[i].g = g; marks[i].parent = parent; } else { i = marks.size(); marks.push_back({base + p, g, parent}); }
                    } else { i = marks.size(); marks.push_back({base + p, g, parent}); }
                    if (p == goal && (t.el < 0 || t.el == l) && g < best) { best = g; found = i; limit = std::min(limit, best - 1); return; }
                }
            };
            const int most = limit;
            for (int l = 0; l < L; l++) if ((t.sl < 0 || t.sl == l) && SP[in(l, 0, t.sx, t.sy)] < INF) for (int d = 0; d < 8; d++) run(0, 0, l, d, start, -1, 0);
            for (int k = 2, from = 0; k <= K; k++) {
                const int to = marks.size(); if (from == to) break;
                for (int i = from; i < to; i++) {
                    const auto [state, g, parent] = marks[i]; const int p = state % a, d = state / a % 8, l = state / a / 8 % L, v = state / a / 8 / L;
                    if (spent + PER_MARK * marks.size() > budget) return -1;
                    if (g + rest[l * a + p] > limit) continue;
                    run(g, v, l, (d + 1) & 7, p, i, to); run(g, v, l, (d + 7) & 7, p, i, to);
                    const int c = g + VP[p]; if (v == M || c >= INF) continue;
                    for (int m = 0; m < L; m++) if (m != l) {
                        if (c + rest[m * a + p] > limit) beyond = true;
                        else for (int e = 0; e < 8; e++) run(c, v + 1, m, e, p, i, to);
                    }
                }
                from = to;
            }
            if (found >= 0) break;
            spent += PER_MARK * marks.size();
            if (!beyond || most == INF - 1) return 0;                   // nothing was left out: no path
            slack *= 4; limit = std::min(INF - 1, most + slack);
        }
        bill = best; path = {}; int x = t.ex, y = t.ey;
        for (int i = found; i >= 0; i = marks[i].parent) {
            const int l = marks[i].state / a / 8 % L, d = marks[i].state / a % 8, up = marks[i].parent, to = up < 0 ? start : marks[up].state % a, m = up < 0 ? l : marks[up].state / a / 8 % L;
            path.pts.push_back({x + ox, y + oy, l}); cover(path, line(), 0, l, x + ox, y + oy);
            while (y * w + x != to || (i == found && path.pts.size() == 1 && path.cells.empty())) {
                if (d & 1) cover(path, line(), 1, l, std::min(x, x - DX[d]) + ox, std::min(y, y - DY[d]) + oy);
                x -= DX[d]; y -= DY[d]; cover(path, line(), 0, l, x + ox, y + oy);
            }
            if (m != l || up < 0) path.pts.push_back({x + ox, y + oy, l});
            if (m != l) for (int q = 0; q < L; q++) cover(path, drill(), 0, q, x + ox, y + oy);
        }
        std::reverse(path.pts.begin(), path.pts.end());
        return 1;
    }
    // The full table over (segments, vias, layer, direction, point).
    bool table(const Trace& t, Way& path) {
        if (D.empty()) { const size_t st = size_t(K + 1) * (M + 1) * L; D.resize(st * 8 * A); Z.resize(st * A); }
        int best = INF; Hit found{};
        for (int k = 1; k <= K; k++) for (int v = 0; v <= M; v++) {
            for (int l = 0; l < L; l++) for (int d = 0; d < 8; d++) {
                int* F = cost(k, v, l, d); const int dx = DX[d], dy = DY[d];
                // the last segment must head for the target on its layer, the one before must still be able to turn there
                if (v >= k || (k == K && t.el >= 0 && t.el != l)) { std::fill(F, F + a, INF); continue; }
                // a segment starts after a bend from u or b, or after a via, z; row by row together with the steps themselves
                const int n = w, rows = h, *u = k > 1 ? cost(k - 1, v, l, (d + 1) & 7) : nullptr, *b = k > 1 ? cost(k - 1, v, l, (d + 7) & 7) : nullptr, *z = k > 1 && v ? land(k - 1, v - 1, l) : nullptr;
                const bool here = k == 1 && (t.sl < 0 || t.sl == l) && SP[in(l, 0, t.sx, t.sy)] < INF;
                const int *pp = &SP[in(l, 0, 0, 0)], *pc = pp + a;
                const int lo = std::max(0, dx), hi = n + std::min(0, dx);         // columns with a predecessor
                int from[512 + 2];
                for (int j = 0; j < rows; j++) {
                    const int y = dy >= 0 ? j : rows - 1 - j, o = y - dy;
                    int* __restrict f = F + y * n;
                    if (o < 0 || o >= rows) { std::fill(f, f + n, INF); continue; }
                    int* __restrict s = from + 1;                                 // cheapest start at the points of row o
                    if (k == 1) { std::fill(s, s + n, INF); if (here && o == t.sy) s[t.sx] = 0; }
                    else {
                        const int *uo = u + o * n, *bo = b + o * n;
                        if (z) { const int* zo = z + o * n; for (int x = 0; x < n; x++) s[x] = std::min(std::min(uo[x], bo[x]), zo[x]); }
                        else for (int x = 0; x < n; x++) s[x] = std::min(uo[x], bo[x]);
                    }
                    if (dx) f[dx > 0 ? 0 : n - 1] = INF;
                    s -= dx;
                    const int *p = pp + y * n, *c = pc + std::min(y, o) * n - (dx > 0);
                    if (!dy) { if (dx > 0) for (int x = lo; x < hi; x++) f[x] = std::min(INF, p[x] + std::min(f[x - 1], s[x])); else for (int x = hi; x-- > lo;) f[x] = std::min(INF, p[x] + std::min(f[x + 1], s[x])); continue; }
                    const int* __restrict g = F + o * n - dx;
                    if (!dx) for (int x = lo; x < hi; x++) f[x] = std::min(INF, p[x] + std::min(g[x], s[x]));
                    else for (int x = lo; x < hi; x++) f[x] = std::min(INF, p[x] + c[x] + std::min(g[x], s[x]));
                }
            }
            for (int l = 0; l < L; l++) if (t.el < 0 || t.el == l) for (int d = 0; d < 8; d++) { const int c = cost(k, v, l, d)[t.ey * w + t.ex]; if (c < best) { best = c; found = {k, v, l, d}; } }
            if (v < M && k < K) {                              // cheapest arrival per layer, then change to every other layer
                const int n = w; int got[512];
                for (int l = 0; l < L; l++) std::fill(land(k, v, l), land(k, v, l) + a, INF);
                if (v < k) for (int m = 0; m < L; m++) for (int y = 0; y < h; y++) {
                    const int* c[8]; for (int d = 0; d < 8; d++) c[d] = cost(k, v, m, d) + y * n;
                    const int* vp = &VP[y * n];
                    for (int x = 0; x < n; x++) {
                        const int q = std::min(std::min(std::min(c[0][x], c[1][x]), std::min(c[2][x], c[3][x])), std::min(std::min(c[4][x], c[5][x]), std::min(c[6][x], c[7][x])));
                        got[x] = std::min(INF, q + vp[x]);
                    }
                    for (int l = 0; l < L; l++) if (l != m) { int* __restrict e = land(k, v, l) + y * n; for (int x = 0; x < n; x++) e[x] = std::min(e[x], got[x]); }
                }
            }
        }
        if (best >= INF) return false;
        bill = best;
        path = {}; auto [k, v, l, d] = found; int x = t.ex, y = t.ey;
        path.pts.push_back({x + ox, y + oy, l}); cover(path, line(), 0, l, x + ox, y + oy);
        for (;;) {
            int c = cost(k, v, l, d)[y * w + x] - SP[in(l, 0, x, y)]; const int px = x - DX[d], py = y - DY[d];
            if (d & 1) { const int q = in(l, 1, std::min(x, px), std::min(y, py)); c -= SP[q]; cover(path, line(), 1, l, std::min(x, px) + ox, std::min(y, py) + oy); }
            x = px; y = py; cover(path, line(), 0, l, x + ox, y + oy);
            if (first(k, v, l, d, x, y, t) != c) continue;
            path.pts.push_back({x + ox, y + oy, l});
            if (k == 1) break;
            const int p = y * w + x; int e = -1;
            for (int q : {(d + 1) & 7, (d + 7) & 7}) if (cost(k - 1, v, l, q)[p] == c) e = q;
            k--;
            if (e >= 0) { d = e; continue; }
            v--;
            int m = -1; for (int q = 0; q < L && m < 0; q++) if (q != l) for (int f = 0; f < 8; f++) if (cost(k, v, q, f)[p] + VP[p] == c) { m = q; e = f; break; }
            for (int q = 0; q < L; q++) cover(path, drill(), 0, q, x + ox, y + oy);
            l = m; d = e; path.pts.push_back({x + ox, y + oy, l});
        }
        std::reverse(path.pts.begin(), path.pts.end());
        return true;
    }
    // --- together --------------------------------------------------------
    vector<Way> way; vector<int> used, hist, nets, feud;             // feud[a*N+b]: extra price between two nets; used[c*N+i]: traces of net i through c
    void count(int t, int s) { std::sort(way[t].cells.begin(), way[t].cells.end()); way[t].cells.erase(std::unique(way[t].cells.begin(), way[t].cells.end()), way[t].cells.end());
                               for (int c : way[t].cells) { int& u = used[c * N + tr[t].net]; nets[c] -= u > 0; u += s; nets[c] += u > 0; } }
    int others(int c, int net) const { return nets[c] - (used[c * N + net] > 0); }
    // Round: the window around the pads may grow with it, but only as far as a cheaper path could reach: one that
    // leaves the pads' rectangle by p steps costs at least the free price of its longer way.
    bool reroute(int t, int press, int round) {
        const int net = tr[t].net; const Trace& q = tr[t]; count(t, -1);
        Way best; bool ok = false;
        const int far = std::max(lines[net].a, drills[net].a) + 1, dx = abs(q.sx - q.ex), dy = abs(q.sy - q.ey), pad = 6 + 3 * far + std::max(dx, dy) / 4;
        const Shape& s = lines[net]; const int straight = FREE * int(s.to[0][0].size() + s.to[0][1].size()), slant = std::min(straight, FREE * int(s.to[1][0].size() + s.to[1][1].size()));
        const unsigned salt = rng(); auto reach_of = [&](int d, int e, int most) {              // steps beyond the pads that can pay off
            int p = 0; while (p < most && std::max(d + 2 * p, e) * straight + std::min(d + 2 * p, e) * slant < bill) p++; return p; };
        int px = pad, py = pad; const int limit = int((1 + 0.25 * round) * pad);
        for (;;) {
            const int x0 = std::max(0, std::min(q.sx, q.ex) - px), x1 = std::min(W - 1, std::max(q.sx, q.ex) + px), y0 = std::max(0, std::min(q.sy, q.ey) - py), y1 = std::min(H - 1, std::max(q.sy, q.ey) + py);
            // row by row as if every net there were another one, then the cells of this net and those denied to it
            const int xa = std::max(0, x0 - far), xb = std::min(W - 1, x1 + far), ya = std::max(0, y0 - far), yb = std::min(H - 1, y1 + far);
            auto inside = [&](int c) { const int p = c % A, x = p % W, y = p / W; return x >= xa && x <= xb && y >= ya && y <= yb; };
            auto noise = [&](int c) { return int(((unsigned(c) ^ salt) * 2654435769u) >> 31); };                     // random bits, the same in every window
            for (int f = 0; f < 2 * L; f++) for (int y = ya; y <= yb; y++) {
                const int o = f * A + y * W; int* __restrict to = &price[o]; const int *old = &hist[o], *busy = &nets[o];
                if (final) for (int x = xa; x <= xb; x++) to[x] = busy[x] ? INF : FREE + 1;
                else for (int x = xa; x <= xb; x++) to[x] = FREE + noise(o + x) + old[x] + press * busy[x];
            }
            for (int m = 0; m < T; m++) if (m != t && tr[m].net == net) for (int c : way[m].cells) if (inside(c)) price[c] = final ? (others(c, net) ? INF : FREE) : FREE + noise(c) + hist[c] + press * others(c, net);
            if (!final) for (int c : sure[net]) if (inside(c)) price[c] = FREE;
            for (int f = 0; f < 2 * L; f++) for (int y = ya; y <= yb; y++) {
                uint64_t open[(sizeof(B) + 7) / 8] = {}; const B& row = freeb[net][size_t(f) * H + y]; std::memcpy(open, &row, sizeof(B));
                int* to = &price[f * A + y * W];
                for (int q = xa >> 6; q <= xb >> 6; q++) for (uint64_t z = ~open[q]; z; z &= z - 1) { const int x = q * 64 + __builtin_ctzll(z); if (x >= xa && x <= xb) to[x] = INF; }
            }
            // nets this one keeps crossing cost extra wherever they are, or the crossing only moves along them
            if (!feud.empty()) for (int o = 0; o < T; o++) if (const int extra = feud[size_t(net) * N + tr[o].net]) for (int c : way[o].cells) if (price[c] < INF) price[c] = std::min(INF, price[c] + extra);
            ox = x0; oy = y0; w = x1 - x0 + 1; h = y1 - y0 + 1;
            who = t; ok = cheapest(q, best);
            if (w == W && h == H) break;
            if (!ok) { px *= 4; py *= 4; continue; }
            const int nx = reach_of(dx, dy, limit), ny = reach_of(dy, dx, limit);
            if (nx <= px && ny <= py) break;
            px = std::max(px, nx); py = std::max(py, ny);
        }
        if (ok) way[t] = best;
        count(t, 1); return ok;
    }
    void polish(double until) {                                // solved: every connection anew on its cheapest way beside all others, copper of its own net is cheaper
        final = true; feud.clear(); vector<int> order(T); for (int t = 0; t < T; t++) order[t] = t;
        for (int pass = 0, idle = 0; pass < 20 && !idle; pass++) {
            idle = 1; std::shuffle(order.begin(), order.end(), rng);
            for (int t : order) { if (now() > until) return; const vector<int> old = way[t].cells; reroute(t, 0, 1000); idle &= way[t].cells == old; }
        }
    }
    bool dodge(int t) {                                        // any path beside the present paths of the other nets; cheap
        const int net = tr[t].net; count(t, -1);
        vector<B> fr = freeb[net];
        for (int o = 0; o < T; o++) if (tr[o].net != net) for (int c : way[o].cells) fr[c / W] &= ~(B(1) << (c % W));
        const bool ok = reach(tr[t], fr.data());
        if (ok) way[t] = back(tr[t]);
        count(t, 1); return ok;
    }
    void nopath(int t, const vector<int>& lits) {
        if (!log) return;
        fprintf(log, "p %d", t); for (int q : lits) fprintf(log, " %d", q);
        fputc('\n', log); cause = ++steps;
    }
    vector<int> explain(int t) {                               // minimal set of denied cells that leaves no path
        const int net = tr[t].net;
        vector<B> fr(size_t(2) * L * H, full); vector<int> S;
        auto flip = [&](int c) { fr[c / W] ^= B(1) << (c % W); };
        for (size_t k = 0; k < (lim.empty() ? trail.size() : size_t(lim[0])); k++) if ((trail[k] & 1) && (trail[k] >> 1) % N == net) flip((trail[k] >> 1) / N);
        for (int last = -1; reach(tr[t], fr.data(), last);) {
            Way w = back(tr[t]); int b = -1;
            for (int c : w.cells) if (val[var(net, c)] < 0 && (b < 0 || lev[var(net, c)] < lev[var(net, b)])) b = c;
            if (b < 0) { fprintf(stderr, "internal error: path without denied cells\n"); exit(3); }
            flip(b); S.push_back(b); last = b;
        }
        vector<int> out;
        for (size_t k = S.size(); k-- > 0;) {
            flip(S[k]);
            if (reach(tr[t], fr.data(), S[k])) { flip(S[k]); open(fr.data(), S[k]); out.push_back(2 * var(net, S[k])); }
        }
        nopath(t, out);
        return out;                                            // "one of them belongs to the net"
    }
    // One layer: copper that touches the edge of the board cannot be passed on the outside.  Two nets whose pieces take
    // turns there (a b a b) must cross, whatever the number of segments.
    bool interleaved() {
        vector<int> group(T); for (int t = 0; t < T; t++) group[t] = t;
        auto root = [&](int t) { while (group[t] != t) t = group[t]; return t; };
        auto meet = [&](int x, int y, const Trace& u) { return (x == u.sx && y == u.sy) || (x == u.ex && y == u.ey); };
        for (int t = 0; t < T; t++) for (int u = 0; u < t; u++) if (tr[t].net == tr[u].net && (meet(tr[t].sx, tr[t].sy, tr[u]) || meet(tr[t].ex, tr[t].ey, tr[u]))) group[root(t)] = root(u);
        vector<std::pair<int, int>> rim;                       // place along the edge, connected piece
        for (int t = 0; t < T; t++) for (int s = 0; s < 2; s++) {
            cur = tr[t].net; const int a = line().a, x = s ? tr[t].ex : tr[t].sx, y = s ? tr[t].ey : tr[t].sy;
            const int k = y == a ? x : x == W - 1 - a ? W + y : y == H - 1 - a ? 2 * W + H - x : x == a ? 2 * W + 2 * H - y : -1;
            if (k >= 0) rim.push_back({k, root(t)});
        }
        std::sort(rim.begin(), rim.end()); rim.erase(std::unique(rim.begin(), rim.end()), rim.end());
        vector<int> who; for (auto& q : rim) who.push_back(q.second);
        std::sort(who.begin(), who.end()); who.erase(std::unique(who.begin(), who.end()), who.end());
        for (int a : who) for (int b : who) if (tr[a].net < tr[b].net) {
            int turns = 0, last = -1; for (auto& q : rim) if (q.second == a || q.second == b) { turns += q.second != last; last = q.second; }
            if (turns >= 4) { if (log) fprintf(log, "x %d %d\n", a, b); return true; }
        }
        return false;
    }
    vector<int> denied;                                        // variables that obstacles make false
    const char* run() {
        if (L == 1 && interleaved()) return "unsat";
        for (int v : denied) if (!val[v]) put(2 * v + 1, -1);
        for (auto& t : tr) for (int s = 0; s < 2; s++) for (int l = 0; l < L; l++) {
            const int x = s ? t.ex : t.sx, y = s ? t.ey : t.sy, p = s ? t.el : t.sl;
            if (p == -2 || (p >= 0 && p != l)) continue;
            cur = t.net;
            if (std::min({x, y, W - 1 - x, H - 1 - y}) < line().a) return "unsat";
            Way pad; cover(pad, line(), 0, l, x, y);
            for (int c : pad.cells) {
                const int v = var(t.net, c);
                if (val[v] < 0) return "unsat";
                if (!val[v]) { put(2 * v, -1); vector<int> bad; if (!propagate(bad)) return "unsat"; }
            }
        }
        for (int t = 0; t < T; t++) {
            if (!reach(tr[t], freeb[tr[t].net].data())) { nopath(t, {}); if (log) fprintf(log, "e %d\n", cause); return "unsat"; }
            way[t] = back(tr[t]); count(t, 1);
        }
        vector<int> bad, order(T); int rounds = 40; long next = 100, step = 100;
        for (int t = 0; t < T; t++) order[t] = t;
        // Negotiation from scratch and the complete search take turns, each as long as the other so far.  What was learned stays.
        double talk = 0, mark = now(); bool talking = true;
        for (;;) {
            if (now() > end) return "unknown";
            if (!talking && now() - mark > talk) {
                undo(0); talking = true; mark = now(); rounds = 40;
                std::fill(hist.begin(), hist.end(), 0); feud.clear(); std::shuffle(order.begin(), order.end(), rng);
                for (int t = 0; t < T; t++) if (reach(tr[t], freeb[tr[t].net].data())) { const Way w = back(tr[t]); count(t, -1); way[t] = w; count(t, 1); }
            }
            bool ok = propagate(bad);
            if (ok) for (int t = 0; t < T && ok; t++) {
                bool cut = false; for (int c : way[t].cells) if (val[var(tr[t].net, c)] < 0) { cut = true; break; }
                if (!cut) continue;
                if (dodge(t)) continue;
                if (!reach(tr[t], freeb[tr[t].net].data())) { bad = explain(t); ok = false; }
                else if (rounds) reroute(t, 40, 4);
                else { Way w = back(tr[t]); count(t, -1); way[t] = w; count(t, 1); }
            }
            if (!ok) {
                if (!learn(bad)) return "unsat";
                if (conflicts >= next) { undo(0); next = conflicts + (step = step * 11 / 10); rounds = 5; }
                continue;
            }
            int least = 1 << 30, last = 0;                     // fewest contested cells so far, and when
            for (int r = 0;; r++) {                            // negotiate, then decide on a contested cell
                vector<char> hot(T, 0); int pick = -1, n = 0;
                for (int t = 0; t < T; t++) for (int c : way[t].cells) if (others(c, tr[t].net)) {
                    hot[t] = 1;
                    if (pick < 0 || act[c] > act[pick]) { pick = c; n = 1; } else if (act[c] == act[pick] && rng() % ++n == 0) pick = c;
                }
                if (pick < 0) return "sat";
                if (rounds) {
                    int m = 0; for (int c = 0; c < C; c++) m += nets[c] > 1;
                    if (m < least) { least = m; last = r; }
                    if (getenv("LAYERS_LOG")) fprintf(stderr, "round %d: %d contested cells, %.1f s\n", r, m, now() - end);
                }
                if (!rounds && !r) {                           // cheap node: only try to dodge
                    bool any = false; for (int t = 0; t < T; t++) if (hot[t]) { bool touch = false; for (int c : way[t].cells) if (others(c, tr[t].net)) { touch = true; break; } any |= touch && dodge(t); }
                    if (any) continue;
                }
                if ((r >= rounds && r - last >= rounds / 2) || now() > end) {
                    if (quick) return "unknown";
                    if (talking) { talking = false; talk += now() - mark; mark = now(); }
                    vector<int> who; for (int i = 0; i < N; i++) if (used[pick * N + i]) who.push_back(i);
                    lim.push_back(trail.size()); decisions++; put(2 * var(who[rng() % who.size()], pick), -1); break;
                }
                for (int t = 0; t < T; t++) for (int c : way[t].cells) if (others(c, tr[t].net)) hist[c]++;
                if (r - last >= 3) {                           // stuck: the pairs of nets that still meet
                    if (feud.empty()) feud.assign(size_t(N) * N, 0);
                    vector<std::pair<int, int>> meet;
                    for (int c = 0; c < C; c++) if (nets[c] > 1) { vector<int> who; for (int i = 0; i < N; i++) if (used[c * N + i]) who.push_back(i); for (int a : who) for (int b : who) if (a != b) meet.push_back({a, b}); }
                    std::sort(meet.begin(), meet.end()); meet.erase(std::unique(meet.begin(), meet.end()), meet.end());
                    for (auto [a, b] : meet) feud[size_t(a) * N + b] += STEP;
                }
                for (int t : order) if (hot[t]) reroute(t, 4 + 4 * r, r);
            }
            rounds = 0;
        }
    }
    Solver(vector<Trace> t, int n, int W, int H, int L, int M, unsigned seed, double limit, vector<Shape> line, vector<Shape> drill, const vector<Block>& blocks)
        : lines(line), drills(drill), T(t.size()), K(n - 1), W(W), H(H), L(L), M(L > 1 ? M : 0), A(W * H), C(2 * L * W * H), tr(t), rng(seed), end(now() + limit) {
        for (auto& x : tr) N = std::max(N, x.net + 1);
        full = ~B(0) >> int(8 * sizeof(B) - W);
        const size_t nv = size_t(C) * N; val.resize(nv); lev.resize(nv); why.resize(nv); seen.resize(nv); spot.resize(2 * nv); act.resize(C); used.resize(nv);
        hist.resize(C); price.resize(C); SP.resize(C); VP.resize(A); OP.resize(size_t(2) * L * H); OV.resize(H); nets.resize(C); freeb.assign(N, vector<B>(size_t(2) * L * H, full)); sure.resize(N); wait.assign(T, 0); last.assign(T, 0); way.resize(T);
        const size_t st = size_t(K + 1) * (this->M + 1) * L; R.resize(st * 8 * H); V.resize(st * H); slot.resize(size_t(this->M + 1) * L * 8 * A);
        novia.assign(T, vector<B>(H, 0));
        for (auto& o : blocks) for (int l = 0; l < L; l++) if (o.l < 0 || o.l == l)
            for (int f = 0; f < 2; f++) for (int y = std::max(0, o.y0); y <= std::min(H - 1, o.y1); y++) for (int x = std::max(0, o.x0); x <= std::min(W - 1, o.x1); x++) {
                const int u = 2 * x + f, v = 2 * y + f, e = std::min(u - 2 * o.x0, 2 * o.x1 - u), g = std::min(v - 2 * o.y0, 2 * o.y1 - v);
                if (e >= 0 && g >= 0 && e + g >= 2 * o.cut) {
                    if (o.kind == 'v') { if (!f) novia[o.net][y] |= B(1) << x; }
                    else for (int i = 0; i < N; i++) if ((i != o.net) == (o.kind == 'o')) denied.push_back(var(i, f ? centre(l, x, y) : cell(l, x, y)));
                }
            }
    }
};
template <class B> static void solve(const vector<Trace>& tr, int n, int X, int Y, int L, int M, int argc, char** argv, const vector<Shape>& line, const vector<Shape>& drill, const vector<Block>& blocks, double t0) {
    const int T = tr.size();
    Solver<B> s(tr, n, X + 1, Y + 1, L, M, argc > 2 ? atoi(argv[2]) : 1, argc > 1 ? atof(argv[1]) : 60, line, drill, blocks);
    if (const char* f = getenv("LAYERS_PROOF"); f && !(s.log = fopen(f, "w"))) { perror(f); exit(2); }
    const char* r = s.run(); const double found = now() - t0;
    if (s.log && fclose(s.log)) { perror("proof"); exit(2); }
    s.log = nullptr;
    if (r[0] == 's' && !getenv("LAYERS_RAW")) s.polish(std::min(s.end, now() + std::max(2., found / 2)));
    printf("{\"result\": \"%s\", \"t_s\": %.6f, \"conflicts\": %ld, \"decisions\": %ld, \"searches\": %ld", r, found, s.conflicts, s.decisions, s.searches);
    if (r[0] == 's') {
        printf(", \"polish_s\": %.3f", now() - t0 - found);
        printf(", \"paths\": [");
        for (int t = 0; t < T; t++) { printf("%s[", t ? ", " : ""); auto& p = s.way[t].pts; for (size_t k = 0; k < p.size(); k++) printf("%s[%d, %d, %d]", k ? ", " : "", p[k].x, p[k].y, p[k].l); printf("]"); }
        printf("]");
    }
}
int main(int argc, char** argv) {
#ifdef __linux__
    prctl(PR_SET_PDEATHSIG, SIGKILL);                          // cancelled with the calling program
#endif
    int T, n, X, Y, L, M; if (scanf("%d %d %d %d %d %d", &T, &n, &X, &Y, &L, &M) != 6 || T < 1 || n < 2 || X < 0 || X > 511 || Y < 0 || L < 1 || L > 8 || M < 0) { fprintf(stderr, "bad input\n"); return 2; }
    vector<Trace> tr(T);
    for (auto& t : tr) {
        if (scanf("%d %d %d %d %d %d %d", &t.net, &t.sx, &t.sy, &t.sl, &t.ex, &t.ey, &t.el) != 7) { fprintf(stderr, "bad input\n"); return 2; }
        if (t.net < 0 || t.net >= T || std::min({t.sx, t.sy, t.ex, t.ey}) < 0 || std::max(t.sx, t.ex) > X || std::max(t.sy, t.ey) > Y || std::max(t.sl, t.el) >= L || (t.sx == t.ex && t.sy == t.ey)) { fprintf(stderr, "bad trace\n"); return 2; }
    }
    int w[4] = {0, 0, 0, 0}; for (int k = 0; k < 4; k++) if (argc > 3 + k) w[k] = atoi(argv[3 + k]); else if (k > 1) w[k] = w[k - 2];
    auto good = [](const int* w) { for (int k = 0; k < 4; k += 2) if (w[k] < 0 || w[k] > 20 || w[k + 1] < w[k] || w[k + 1] > 2 * w[k]) return false; return true; };
    bool ok = good(w); vector<Shape> line(T, Shape(w[0], w[1])), drill(T, Shape(w[2], w[3])); vector<Block> blocks;
    for (char kind; ok && scanf(" %c", &kind) == 1;) {
        int net, q[4]; Block o;
        if (kind == 'w') { ok = scanf("%d %d %d %d %d", &net, q, q + 1, q + 2, q + 3) == 5 && net >= 0 && net < T && good(q); if (ok) { line[net] = Shape(q[0], q[1]); drill[net] = Shape(q[2], q[3]); } }
        else if (kind == 'o' || kind == 'd' || kind == 'v') { o.kind = kind; ok = scanf("%d %d %d %d %d %d %d", &o.net, &o.l, &o.x0, &o.y0, &o.x1, &o.y1, &o.cut) == 7 && o.net < T && (kind == 'o' || o.net >= 0) && o.l < L && o.x0 <= o.x1 && o.y0 <= o.y1 && o.cut >= 0; blocks.push_back(o); }
        else ok = false;
    }
    if (!ok) { fprintf(stderr, "bad width or obstacle\n"); return 2; }
    const double t0 = now();
    auto go = X < 64 ? solve<uint64_t> : X < 128 ? solve<unsigned __int128> : X < 256 ? solve<Wide<4>> : solve<Wide<8>>;
    go(tr, n, X, Y, L, M, argc, argv, line, drill, blocks, t0);
    printf("}\n");
    return 0;
}
