// Exact solver for the 45-degree centerline model of routehvd.ipynb.
//
// Same feasible set as the formula: at most n-1 segments of length >= 1, each
// turning by exactly +-45 degrees, padded with null segments; traces of
// different nets share no point.  On the integer grid two segments meet only
// in a lattice point or in the centre of a unit square crossed by both
// diagonals, so "cells" = lattice points + square centres describe collisions
// exactly.
//
// Search: conflict-driven clause learning over a(i,c) = "cell c is reserved
// for net i" (at most one net per cell).  Net i may use every cell not
// reserved for others.  If it has no path left, a minimal set of missing cells
// gives the clause "one of them is reserved for net i".  Disjoint witness
// paths are a solution; a conflict without decisions proves UNSAT.
//
// Second stage for n <= 5, if the first one does not finish: all paths of every
// net are listed.  a(i,c) then means "net i runs through c", so cells common to
// all remaining paths are implied, which makes proofs of UNSAT short.
//
// stdin: T n xmax ymax, then T lines "sx sy ex ey".  stdout: one JSON line.
#include <immintrin.h>
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>
using u16 = uint16_t;
using std::vector;
static const int DX[8] = {0, 1, 1, 1, 0, -1, -1, -1}, DY[8] = {1, 1, 0, -1, -1, -1, 0, 1};
static const u16 INF = 0xFFFF;
static double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }

struct Grid {
    int W, H, S, N;                                  // points per row/column, row stride, array size
    Grid(int w, int h) : W(w), H(h), S((w + 15) / 16 * 16 + 16), N(S * (h + 2)) {}
    int id(int x, int y) const { return (y + 1) * S + x + 8; }
    int x(int p) const { return p % S - 8; }
    int y(int p) const { return p / S - 1; }
};
struct Arr {                                         // aligned u16 array
    u16* p; int n;
    Arr(int m, u16 v) : p((u16*)aligned_alloc(64, (size_t(m) * 2 + 63) / 64 * 64)), n(m) { std::fill(p, p + n, v); }
    Arr(const Arr&) = delete;
    Arr(Arr&& o) : p(o.p), n(o.n) { o.p = nullptr; }
    ~Arr() { free(p); }
    u16& operator[](int i) { return p[i]; }
};
template <class X> struct Lazy {                     // zeroed memory; untouched pages cost nothing
    X* p; size_t n;
    Lazy(size_t n) : p((X*)calloc(n, sizeof(X))), n(n) {}
    Lazy(const Lazy&) = delete;
    ~Lazy() { free(p); }
    X& operator[](size_t i) { return p[i]; }
    const X& operator[](size_t i) const { return p[i]; }
    X* begin() { return p; }
    X* end() { return p + n; }
};
struct Watch { int c, block; };
struct WList {                                       // growing list, valid when zeroed
    Watch* p; unsigned n, cap;
    void push(Watch w) { if (n == cap) { cap = cap ? 2 * cap : 4; p = (Watch*)realloc(p, cap * sizeof(Watch)); } p[n++] = w; }
};
struct Problem { int T, n, W, H; vector<int> sx, sy, ex, ey; };
using V = __m256i;
static inline V ld(const u16* p) { return _mm256_loadu_si256((const V*)p); }
static inline V adds(V a, V b) { return _mm256_adds_epu16(a, b); }
static inline V vmin(V a, V b) { return _mm256_min_epu16(a, b); }
static inline unsigned sat(unsigned a, unsigned b) { return std::min(a + b, 65535u); }
template <int K> static inline V up(V a) {           // shift lanes to higher index by K, fill 0
    V z = _mm256_permute2x128_si256(a, a, 0x08);
    return _mm256_alignr_epi8(a, z, 16 - 2 * K);
}
template <int K> static inline V down(V a) {
    V z = _mm256_permute2x128_si256(a, a, 0x81);
    return _mm256_alignr_epi8(z, a, 2 * K);
}

// Cheapest path of one net for given cell costs, exact over (segments used,
// direction, point).  First and last segment are rays from the pads.
// cell ids: point p -> p, centre of the square with lower left corner p -> N+p
struct Dp {
    const Grid& g; int K; vector<Arr> f; int off[8], cen[8];
    vector<int> pts, cells; unsigned cost = 0;
    Dp(const Grid& g, int seg) : g(g), K(seg) {
        const int S = g.S, o[8] = {S, S + 1, 1, 1 - S, -S, -S - 1, -1, S - 1}, c[8] = {0, -S - 1, 0, -1, 0, 0, 0, -S};
        memcpy(off, o, sizeof o); memcpy(cen, c, sizeof c);  // cen: centre crossed when arriving with direction d
        f.reserve(8 * K);
    }
    template <bool R> static inline V scan(V a, V p, u16& run) {   // run = min(run, a) + p along the lanes
        const V one = _mm256_set1_epi16(-1);
        auto inv = [&](V v) { return _mm256_xor_si256(v, one); };
        a = adds(a, p);
#define STEP(k) { V as = inv(R ? up<k>(inv(a)) : down<k>(inv(a))), ps = R ? up<k>(p) : down<k>(p); a = vmin(a, adds(as, p)); p = adds(p, ps); }
        STEP(1) STEP(2) STEP(4)
        { V as = inv(R ? _mm256_permute2x128_si256(inv(a), inv(a), 0x08) : _mm256_permute2x128_si256(inv(a), inv(a), 0x81)),
            ps = R ? _mm256_permute2x128_si256(p, p, 0x08) : _mm256_permute2x128_si256(p, p, 0x81); a = vmin(a, adds(as, p)); p = adds(p, ps); }
        a = vmin(a, adds(_mm256_set1_epi16(run), p));
        run = R ? _mm256_extract_epi16(a, 15) : _mm256_extract_epi16(a, 0);
        return a;
    }
    void layer(int k, const u16* pt, const u16* ct) {
        for (int d = 0; d < 8; d++) {
            u16* F = f[8 * k + d].p; const int o = off[d];
            const u16 *A = f[8 * (k - 1) + ((d + 1) & 7)].p - o, *B = f[8 * (k - 1) + ((d + 7) & 7)].p - o;
            for (int j = 0; j < g.H; j++) {
                int row = g.id(0, DY[d] >= 0 ? j : g.H - 1 - j);
                if (d == 2) { u16 run = INF; for (int q = row; q < row + g.W; q += 16) _mm256_storeu_si256((V*)(F + q), scan<true>(vmin(ld(A + q), ld(B + q)), ld(pt + q), run)); }
                else if (d == 6) { u16 run = INF; for (int q = row + (g.W - 1) / 16 * 16; q >= row; q -= 16) _mm256_storeu_si256((V*)(F + q), scan<false>(vmin(ld(A + q), ld(B + q)), ld(pt + q), run)); }
                else for (int q = row; q < row + g.W; q += 16) {
                    V v = adds(vmin(ld(F + q - o), vmin(ld(A + q), ld(B + q))), ld(pt + q));
                    if (d & 1) v = adds(v, ld(ct + q + cen[d]));
                    _mm256_storeu_si256((V*)(F + q), v);
                }
            }
        }
    }
    // A path cheaper than `good` ends the search early.
    bool run(int s, int t, const u16* pt, const u16* ct, unsigned good) {
        pts.clear(); cells.clear(); cost = 0;
        if (s == t) { pts = {s}; cells = {s}; return true; }
        auto step = [&](int q, int d) { return unsigned(pt[q]) + (d & 1 ? ct[q + cen[d]] : 0); };
        unsigned best = INF; int bk = 0, bd = 0, bq = 0;
        for (int d = 0; d < 8; d++) {                        // one segment
            unsigned v = 0;
            for (int q = s + off[d]; (v = sat(v, step(q, d))) < best; q += off[d]) if (q == t) { best = v; bk = 1; bd = d; bq = s; break; }
        }
        for (int k = 1; k < K && best >= good; k++) {
            while ((int)f.size() < 8 * k) f.emplace_back(g.N, INF);
            if (k == 1) for (int d = 0; d < 8; d++) {
                u16* F = f[d].p; std::fill(F, F + g.N, INF);
                unsigned v = 0;
                for (int q = s + off[d]; (v = sat(v, step(q, d))) < INF; q += off[d]) F[q] = v;
            } else layer(k - 1, pt, ct);
            for (int d = 0; d < 8; d++) {                    // last segment: from q straight into t
                const u16 *A = f[8 * (k - 1) + ((d + 1) & 7)].p, *B = f[8 * (k - 1) + ((d + 7) & 7)].p;
                unsigned v = 0; int q = t;
                while ((v = sat(v, step(q, d))) < best) {
                    q -= off[d];
                    unsigned w = sat(v, std::min(A[q], B[q]));
                    if (w < best) { best = w; bk = k + 1; bd = d; bq = q; }
                }
            }
        }
        if (best == INF) return false;
        cost = best;
        cells.push_back(t); pts.push_back(t);
        auto walk = [&](int q, int p, int d) { while (q != p) { if (d & 1) cells.push_back(g.N + q + cen[d]); q -= off[d]; cells.push_back(q); } pts.push_back(p); };
        walk(t, bq, bd);
        int q = bq, d = bd;
        for (int k = bk - 2; k >= 0; k--) {
            const int a = (d + 1) & 7, b = (d + 7) & 7;
            d = f[8 * k + a][q] <= f[8 * k + b][q] ? a : b;
            int p = q; unsigned v = f[8 * k + d][q];
            while (true) {                                   // back to where this segment began
                v -= step(p, d); p -= off[d];
                if (k ? std::min(f[8 * (k - 1) + ((d + 1) & 7)][p], f[8 * (k - 1) + ((d + 7) & 7)][p]) == v : p == s) break;
            }
            walk(q, p, d); q = p;
        }
        std::reverse(pts.begin(), pts.end());
        std::sort(cells.begin(), cells.end()); cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
        return true;
    }
};

// Does a net have a path inside the allowed cells?  One machine word per row.
using B128 = unsigned __int128;
struct Bits {
    int W, H, K; B128 full; vector<B128> P, C, hitP, hitC;
    Bits(int w, int h, int k) : W(w), H(h), K(k), full(w >= 128 ? ~B128(0) : (B128(1) << w) - 1), P(h), C(h), hitP(h), hitC(h) {}
    static B128 mirror(B128 v) {
        auto m = [](uint64_t x) { x = __builtin_bswap64(x); x = (x >> 4 & 0x0f0f0f0f0f0f0f0full) | (x & 0x0f0f0f0f0f0f0f0full) << 4; x = (x >> 2 & 0x3333333333333333ull) | (x & 0x3333333333333333ull) << 2; return (x >> 1 & 0x5555555555555555ull) | (x & 0x5555555555555555ull) << 1; };
        return B128(m(uint64_t(v))) << 64 | m(uint64_t(v >> 64));
    }
    // hits: collect the forbidden cells met; forbidding only them blocks too
    template <bool hits> bool run(int sx, int sy, int tx, int ty) { return W <= 64 ? go<uint64_t, hits>(sx, sy, tx, ty) : go<B128, hits>(sx, sy, tx, ty); }
    template <class Q, bool hits> bool go(int sx, int sy, int tx, int ty) {
        alignas(32) Q p[130], c[130], F[8][130], st[8][130], g[130], q[130], hp[130], hc[130];
        const Q all = Q(full), sq = all >> 1;                // valid points and square centres of a row
        const int H = this->H;
        for (int y = 0; y < H; y++) { p[y] = Q(P[y]); c[y] = Q(C[y]); }
        if (hits) for (int y = 0; y < H; y++) hp[y] = hc[y] = 0;
        for (int d = 0; d < 8; d++) { for (int y = 0; y < H; y++) st[d][y] = 0; st[d][sy] = Q(1) << sx; }
        bool ok = false;
        for (int k = 1; k <= K && !ok; k++) {
            for (int d = 0; d < 8; d++) {
                Q *f = F[d], *s = st[d];
                if (d == 2 || d == 6) {
                    const bool r = d == 2;
                    for (int y = 0; y < H; y++) { q[y] = p[y]; g[y] = (r ? s[y] << 1 : s[y] >> 1) & p[y]; }
                    if constexpr (sizeof(Q) == 16) for (int y = 0; y < H; y++) {       // a carry runs through free cells
                        if (!g[y]) continue;
                        const Q a = r ? p[y] : mirror(p[y]), b = r ? g[y] : mirror(g[y]), x = (a & ~(a + b)) | b;
                        g[y] = r ? x : mirror(x);
                    } else for (int j = 1; j < W; j <<= 1) {
                        if (r) for (int y = 0; y < H; y++) { g[y] |= q[y] & (g[y] << j); q[y] &= q[y] << j; }
                        else for (int y = 0; y < H; y++) { g[y] |= q[y] & (g[y] >> j); q[y] &= q[y] >> j; }
                    }
                    for (int y = 0; y < H; y++) f[y] = g[y];
                    if (hits) for (int y = 0; y < H; y++) hp[y] |= (r ? (g[y] | s[y]) << 1 : (g[y] | s[y]) >> 1) & all & ~p[y];
                } else {
                    const int e = DY[d], y0 = e > 0 ? 0 : H - 1; Q in = s[y0];
                    f[y0] = 0;
                    for (int y = y0 + e; y >= 0 && y < H; y += e) {
                        if (d & 1) {                         // bit = lower left x of the crossed square
                            const int cy = e > 0 ? y - 1 : y;
                            Q m = (DX[d] > 0 ? in : in >> 1) & sq;
                            if (hits) hc[cy] |= m & ~c[cy];
                            m &= c[cy];
                            in = DX[d] > 0 ? m << 1 : m;
                        }
                        if (hits) hp[y] |= in & all & ~p[y];
                        f[y] = in & p[y];
                        in = f[y] | s[y];
                    }
                }
                ok |= bool(f[ty] >> tx & 1);
            }
            for (int d = 0; d < 8; d++) for (int y = 0; y < H; y++) st[d][y] = F[(d + 1) & 7][y] | F[(d + 7) & 7][y];
        }
        if (hits) for (int y = 0; y < H; y++) { hitP[y] = hp[y]; hitC[y] = hc[y]; }
        return ok;
    }
};

struct Solver {
    const Problem& P; Grid g; Dp dp; Bits bits; Arr pt, ct; const int NC, T; std::mt19937 rng;
    Lazy<int8_t> val; Lazy<int> lev, why; vector<int> trail, lim; size_t head = 0;       // why: clause, -1 none, -2-v owner v
    struct Clause { vector<int> l; int lbd; };
    vector<Clause> cls; vector<int> freed; Lazy<WList> watch; Lazy<float> act; float inc = 1;
    vector<vector<int>> wit, pts; Lazy<char> in; vector<char> dirty; Lazy<char> seen; vector<int> s, t;
    // prices for shared cells (first, factor per round, history), rounds, attempts; tuned on shuffle/tangle/rand boards
    static constexpr int PRICE = 16, HISTORY = 16, ROUNDS = 20, ROUNDS_DEEP = 3, START = 60, TRIES = 6, NOISE = 8, TRIES_4SEG = 10; static constexpr float GROW = 1.6;
    Lazy<u16> forb, use, hist; Arr off;                      // forb: INF where forbidden, per net; use: witnesses per cell; off: INF outside the board
    vector<vector<B128>> okP, okC, rootP, rootC;             // allowed cells per net: now / before any decision
    // second stage: explicit paths
    bool table = false; static constexpr int IMPLIED = -2000000000;
    vector<vector<vector<int>>> all; vector<vector<uint64_t>> dom, dom0; vector<vector<uint64_t>> thru; Lazy<int> row, tpos;   // row: 1 + index in thru
    struct Saved { int level, net; vector<uint64_t> d; }; vector<Saved> saved; vector<int> pick; size_t thead = 0;
    long conflicts = 0, cuts = 0, checks = 0, decisions = 0, paths = 0, restarts = 0; bool dead = false;
    Solver(const Problem& P, unsigned seed) : P(P), g(P.W, P.H), dp(g, P.n - 1), bits(P.W, P.H, P.n - 1), pt(g.N, INF), ct(g.N, INF), NC(2 * g.N), T(P.T), rng(seed),
        val(T * NC), lev(T * NC), why(T * NC), watch(2 * T * NC), act(T * NC), wit(T), pts(T), in(size_t(T) * NC), dirty(T, 1), seen(T * NC), forb(size_t(T) * NC), use(NC), hist(NC), off(NC, INF), row(T * NC), tpos(T * NC) {
        const B128 all = bits.full;
        for (int y = 0; y < g.H; y++) { u16* o = off.p + g.id(0, y); std::fill(o, o + g.W, 0); if (y + 1 < g.H) std::fill(o + g.N, o + g.N + g.W - 1, 0); }
        for (int i = 0; i < T; i++) {
            s.push_back(g.id(P.sx[i], P.sy[i])); t.push_back(g.id(P.ex[i], P.ey[i]));
            okP.push_back(vector<B128>(g.H, all)); okC.push_back(vector<B128>(g.H, all >> 1)); okC[i][g.H - 1] = 0;
        }
        for (int i = 0; i < T; i++) for (int j = 0; j < T; j++) if (i != j) for (int c : {s[i], t[i]}) if (!val[var(j, c)]) put(2 * var(j, c) + 1, -1);
        for (int i = 0; i < T; i++) for (int j = 0; j < i; j++) if (s[i] == s[j] || s[i] == t[j] || t[i] == s[j] || t[i] == t[j]) dead = true;
        dead |= forced_crossing();
        rootP = okP; rootC = okC;
    }
    // Two nets with all pads on the board edge in alternating order must cross
    // (Jordan curve theorem), whatever the number of segments.
    bool forced_crossing() const {
        const int w = P.W - 1, h = P.H - 1;
        auto along = [&](int x, int y) { return y == 0 ? x : x == w ? w + y : y == h ? 2 * w + h - x : x == 0 ? 2 * (w + h) - y : -1; };     // position on the edge
        for (int i = 0; i < T; i++) for (int j = 0; j < i; j++) {
            int a = along(P.sx[i], P.sy[i]), b = along(P.ex[i], P.ey[i]), c = along(P.sx[j], P.sy[j]), d = along(P.ex[j], P.ey[j]);
            if (std::min({a, b, c, d}) < 0 || a == b || c == d) continue;
            if (a > b) std::swap(a, b);
            if ((a < c && c < b) != (a < d && d < b)) return true;
        }
        return false;
    }
    int var(int i, int c) const { return i * NC + c; }
    int8_t value(int l) const { int8_t v = val[l >> 1]; return l & 1 ? -v : v; }
    void mark(int v, bool allowed) {
        const int i = v / NC, c = v % NC, q = c >= g.N ? c - g.N : c, x = q % g.S - 8, y = q / g.S - 1;
        forb[v] = allowed ? 0 : INF;
        B128& r = c >= g.N ? okC[i][y] : okP[i][y];
        if (allowed) r |= B128(1) << x; else r &= ~(B128(1) << x);
    }
    void put(int l, int r) {                                 // literal 2v: reserved, 2v+1: forbidden
        const int v = l >> 1;
        val[v] = l & 1 ? -1 : 1; lev[v] = lim.size(); why[v] = r; tpos[v] = trail.size(); trail.push_back(l);
        if (l & 1) { mark(v, false); if (in[v]) dirty[v / NC] = 1; }
    }
    int add(vector<int> l, int lbd) {
        int k;
        if (freed.empty()) { k = cls.size(); cls.push_back({std::move(l), lbd}); } else { k = freed.back(); freed.pop_back(); cls[k] = {std::move(l), lbd}; }
        auto& c = cls[k].l;
        if (c.size() > 1) { watch[c[0]].push({k, c[1]}); watch[c[1]].push({k, c[0]}); }
        return k;
    }
    bool propagate(vector<int>& confl) {
        while (head < trail.size()) {
            const int l = trail[head++], v = l >> 1;
            if (!(l & 1)) for (int o = v % NC; o < T * NC; o += NC) if (o != v) {
                if (val[o] > 0) { confl = {2 * v + 1, 2 * o + 1}; return false; }
                if (!val[o]) put(2 * o + 1, -2 - v);
            }
            const int f = l ^ 1; WList& wl = watch[f]; Watch* w = wl.p; unsigned n = 0;
            for (unsigned i = 0; i < wl.n; i++) {
                if (value(w[i].block) > 0) { w[n++] = w[i]; continue; }
                const int id = w[i].c; auto& c = cls[id].l;
                if (c[0] == f) std::swap(c[0], c[1]);
                if (value(c[0]) > 0) { w[n++] = {id, c[0]}; continue; }
                size_t k = 2; while (k < c.size() && value(c[k]) < 0) k++;
                if (k < c.size()) { std::swap(c[1], c[k]); watch[c[1]].push({id, c[0]}); continue; }
                w[n++] = {id, c[0]};
                if (value(c[0]) < 0) { confl = c; for (i++; i < wl.n; i++) w[n++] = w[i]; wl.n = n; return false; }
                put(c[0], id);
            }
            wl.n = n;
        }
        return true;
    }
    void back(int L) {
        if ((int)lim.size() <= L) return;
        for (size_t k = trail.size(); k-- > (size_t)lim[L];) { const int l = trail[k]; val[l >> 1] = 0; if (l & 1) mark(l >> 1, true); }
        trail.resize(lim[L]); lim.resize(L); head = trail.size();
        if (table) { thead = std::min(thead, trail.size()); while (!saved.empty() && saved.back().level > L) { dom[saved.back().net].swap(saved.back().d); saved.pop_back(); } }
        if (!L) for (int i = 0; i < T; i++) { rootP[i] = okP[i]; rootC[i] = okC[i]; }
    }
    vector<int> cut(int i) {                                 // minimal clause: one of these cells is reserved for net i
        const int ax = P.sx[i], ay = P.sy[i], bx = P.ex[i], by = P.ey[i];
        bits.P = okP[i]; bits.C = okC[i];
        int last = 1 << 30;
        for (int r = 0; r < 6; r++) {
            if (r & 1) bits.run<true>(bx, by, ax, ay); else bits.run<true>(ax, ay, bx, by);
            checks++;
            int n = 0;
            for (int y = 0; y < g.H; y++) {
                B128 p = bits.hitP[y] & rootP[i][y], c = bits.hitC[y] & rootC[i][y];
                bits.P[y] = rootP[i][y] & ~p; bits.C[y] = rootC[i][y] & ~c;
                n += __builtin_popcountll(p) + __builtin_popcountll(p >> 64) + __builtin_popcountll(c) + __builtin_popcountll(c >> 64);
            }
            if (r > 1 && n >= last) break;
            last = n;
        }
        vector<int> cur;
        for (int y = 0; y < g.H; y++) {
            auto each = [&](B128 b, int base) { for (int h = 0; h < 2; h++) for (uint64_t u = b >> (64 * h); u; u &= u - 1) cur.push_back(base + g.id(64 * h + __builtin_ctzll(u), y)); };
            each(rootP[i][y] & ~bits.P[y], 0); each(rootC[i][y] & ~bits.C[y], g.N);
        }
        auto flip = [&](int c) { int q = c >= g.N ? c - g.N : c; (c >= g.N ? bits.C : bits.P)[q / g.S - 1] ^= B128(1) << (q % g.S - 8); };
        std::sort(cur.begin(), cur.end(), [&](int a, int b) { return lev[var(i, a)] > lev[var(i, b)]; });    // drop the latest first
        for (size_t block = std::max<size_t>(1, cur.size() / 4);; block = std::max<size_t>(1, block / 4)) {
            for (size_t k = 0; k < cur.size();) {
                const size_t e = std::min(cur.size(), k + block);
                for (size_t j = k; j < e; j++) flip(cur[j]);
                checks++;
                if (!bits.run<false>(ax, ay, bx, by)) cur.erase(cur.begin() + k, cur.begin() + e);
                else { for (size_t j = k; j < e; j++) flip(cur[j]); k = e; }
            }
            if (block == 1) break;
        }
        for (int& q : cur) q = 2 * var(i, q);
        return cur;
    }
    // Cheapest path; a cell costs its base, its history and `press` per other
    // witness on it.  False only if no path exists at all.
    bool witness(int i, int press, bool quick = false) {
        for (int c : wit[i]) { use[c]--; in[var(i, c)] = 0; }
        wit[i].clear(); paths++;
        const int far = std::max(std::abs(P.sx[i] - P.ex[i]), std::abs(P.sy[i] - P.ey[i]));
        for (bool plain = false;; plain = true) {            // plain: costs too small for the 16-bit sums to saturate
            const V pr = _mm256_set1_epi16(press), cap = _mm256_set1_epi16(6000);
            for (int k = 0; k < 2; k++) {
                const u16 *u = use.p + k * g.N, *b = &forb[size_t(i) * NC + k * g.N], *h = hist.p + k * g.N; u16* o = k ? ct.p : pt.p; const V base = _mm256_set1_epi16(k ? 1 : 4);
                const u16* m = off.p + k * g.N;
                for (int row = g.id(0, 0); row < g.N - g.S; row += g.S) for (int q = row; q < row + g.W; q += 16) {
                    V v = plain ? base : vmin(cap, adds(adds(base, ld(h + q)), _mm256_mullo_epi16(pr, ld(u + q))));
                    _mm256_storeu_si256((V*)(o + q), _mm256_or_si256(_mm256_or_si256(ld(b + q), ld(m + q)), v));
                }
            }
            if (dp.run(s[i], t[i], pt.p, ct.p, quick ? 5 * far + press : 0)) break;
            if (plain) return false;
            bits.P = okP[i]; bits.C = okC[i]; checks++;
            if (!bits.run<false>(P.sx[i], P.sy[i], P.ex[i], P.ey[i])) return false;
        }
        wit[i] = dp.cells; pts[i] = dp.pts;
        for (int c : wit[i]) { use[c]++; in[var(i, c)] = 1; }
        dirty[i] = 0;
        return true;
    }
    // Reroute nets with shared cells under growing prices; true: all disjoint.
    bool negotiate(int rounds) {
        float press = PRICE;
        vector<int> order(T); for (int i = 0; i < T; i++) order[i] = i;
        std::shuffle(order.begin(), order.end(), rng);
        for (int r = 0;; r++) {
            bool shared = false;
            for (int i = 0; i < T; i++) for (int c : wit[i]) if (use[c] > 1) { shared = true; hist[c] = std::min(hist[c] + HISTORY, 3000); }
            if (!shared || r == rounds) return !shared;
            for (int i : order) { bool bad = false; for (int c : wit[i]) bad |= use[c] > 1; if (bad) witness(i, press); }
            press = std::min(press * GROW, 1000.f);
        }
    }
    // ---- second stage -------------------------------------------------------
    // Keep only paths beside which every other net still has some path.  This is
    // tested while a path grows, so a blocking prefix ends the whole branch.
    vector<uint64_t> cov, have; vector<int> nw; vector<vector<vector<int>>> sup;      // up to 64 sample paths per net, cov: bit set of samples on a cell
    void list_all() {
        cov.assign(size_t(NC) * T, 0); have.assign(T, 0); nw.assign(T, 0); sup.assign(T, vector<vector<int>>(64));
        for (int j = 0; j < T; j++) if (!wit[j].empty()) { sup[j][0] = wit[j]; have[j] = 1; nw[j] = 1; for (int c : wit[j]) cov[size_t(c) * T + j] |= 1; }
        for (int i = 0; i < T; i++) list_paths(i);
    }
    void list_paths(int i) {                                 // useful paths of net i with at most K segments
        const int K = P.n - 1, tx = g.x(t[i]), ty = g.y(t[i]); auto& out = all[i];
        vector<int> cur; vector<uint64_t> hit(T);            // samples met by cur
        vector<uint64_t> stack;                              // saved hit per open segment
        auto push = [&](int c) { cur.push_back(c); for (int j = 0; j < T; j++) hit[j] |= cov[size_t(c) * T + j]; };
        auto fits = [&] {                                    // does every other net still have a path beside cur?
            for (int j = 0; j < T; j++) if (j != i && !(have[j] & ~hit[j])) {
                bits.P = okP[j]; bits.C = okC[j]; checks++;
                for (int c : cur) { const int q = c >= g.N ? c - g.N : c; (c >= g.N ? bits.C : bits.P)[g.y(q)] &= ~(B128(1) << g.x(q)); }
                if (!bits.run<false>(P.sx[j], P.sy[j], P.ex[j], P.ey[j])) return false;
                paths++;
                for (int k = 0; k < 2; k++) { const u16 *b = &forb[size_t(j) * NC + k * g.N], *m = off.p + k * g.N; u16* o = k ? ct.p : pt.p; for (int q = 0; q < g.N; q++) o[q] = b[q] | m[q] | (k ? 1 : 4); }
                for (int c : cur) (c >= g.N ? ct[c - g.N] : pt[c]) = INF;
                if (!dp.run(s[j], t[j], pt.p, ct.p, INF)) return false;
                const int k = nw[j]++ % 64; const uint64_t b = 1ull << k;
                for (int c : sup[j][k]) cov[size_t(c) * T + j] &= ~b;
                sup[j][k] = dp.cells; have[j] |= b; hit[j] &= ~b;
                for (size_t q = j; q < stack.size(); q += T) stack[q] &= ~b;
                for (int c : dp.cells) cov[size_t(c) * T + j] |= b;
            }
            return true;
        };
        auto rec = [&](auto&& self, int q, int k, int d) -> void {       // k segments left, last direction d (-1: none)
            for (int e = 0; e < 8; e++) {
                if (d >= 0 && e != ((d + 1) & 7) && e != ((d + 7) & 7)) continue;
                const int rx = tx - g.x(q), ry = ty - g.y(q);
                if (k == 1 && (rx * DY[e] != ry * DX[e] || rx * DX[e] + ry * DY[e] <= 0)) continue;
                const size_t keep = cur.size(), top = stack.size(); int p = q;
                stack.insert(stack.end(), hit.begin(), hit.end());
                while (true) {
                    const int n = p + dp.off[e], c = g.N + n + dp.cen[e];
                    if (forb[var(i, n)] | off[n] || (e & 1 && (forb[var(i, c)] | off[c]))) break;
                    if (e & 1) push(c);
                    push(n); p = n;
                    if (p == t[i]) { if (!fits()) break; out.push_back(cur); auto& o = out.back(); std::sort(o.begin(), o.end()); o.erase(std::unique(o.begin(), o.end()), o.end()); }
                    else if (k > 1) {
                        const int ax = std::abs(tx - g.x(p)), ay = std::abs(ty - g.y(p));
                        if (k > 2 || !ax || !ay || ax == ay) { if (!fits()) break; self(self, p, k - 1, e); }      // the last segment is a straight line
                    }
                    if (k == 1 && p == t[i]) break;
                }
                cur.resize(keep);
                std::copy(stack.begin() + top, stack.end(), hit.begin()); stack.resize(top);
            }
        };
        push(s[i]);
        if (!fits()) return;
        if (s[i] == t[i]) out.push_back(cur); else rec(rec, s[i], K, -1);
    }
    bool start_table() {                                     // false: UNSAT
        back(0);
        table = true; all.resize(T); dom.resize(T); pick.assign(T, -1);
        list_all();
        for (int i = 0; i < T; i++) {
            const size_t n = all[i].size(), w = (n + 63) / 64;
            if (!n) return false;
            dom[i].assign(w, ~0ull); if (n % 64) dom[i][w - 1] = (1ull << (n % 64)) - 1;
            for (size_t p = 0; p < n; p++) for (int c : all[i][p]) {
                int& r = row[var(i, c)];
                if (!r) { thru.emplace_back(w); r = thru.size(); }
                thru[r - 1][p / 64] |= 1ull << (p % 64);
            }
        }
        // a path must leave every other net one of its remaining paths
        for (bool change = true; change;) {
            change = false;
            for (int j = 0; j < T; j++) {
                const size_t w = dom[j].size(); vector<uint64_t> left(w); size_t hint = 0;
                for (int i = 0; i < T; i++) if (i != j) for (size_t p = 0; p < all[i].size(); p++) {
                    if (!(dom[i][p / 64] >> (p % 64) & 1)) continue;
                    auto free_in = [&](size_t k) { uint64_t x = dom[j][k]; for (int c : all[i][p]) if (int r = row[var(j, c)]) if (!(x &= ~thru[r - 1][k])) break; return x; };
                    bool ok = free_in(hint);
                    for (size_t k = 0; k < w && !ok; k++) if (dom[j][k] && free_in(k)) { ok = true; hint = k; }
                    if (!ok) { dom[i][p / 64] &= ~(1ull << (p % 64)); change = true; }
                }
            }
            for (auto& d : dom) if (empty(d)) return false;
        }
        dom0 = dom;
        cls.clear(); freed.clear(); for (auto& w : watch) w.n = 0;           // clauses of the first stage: same meaning not guaranteed
        for (int i = 0; i < T; i++) if (!implied(i)) return false;
        return true;
    }
    static bool empty(const vector<uint64_t>& d) { for (uint64_t x : d) if (x) return false; return true; }
    bool implied(int i) {                                    // cells on all remaining paths; false: no path left
        const auto& d = dom[i]; size_t k = 0;
        while (k < d.size() && !d[k]) k++;
        if (k == d.size()) return false;
        for (int c : all[i][k * 64 + __builtin_ctzll(d[k])]) {
            const int v = var(i, c);
            if (val[v]) continue;
            const auto& h = thru[row[v] - 1]; bool every = true;
            for (size_t j = k; j < d.size() && every; j++) every = !(d[j] & ~h[j]);
            if (every) put(2 * v, IMPLIED);
        }
        return true;
    }
    // Earlier literals of net i that remove every path (avoiding cell c >= 0).
    vector<int> explain(int i, int c, size_t before) {
        vector<uint64_t> x = dom0[i];
        if (c >= 0) { const auto& h = thru[row[var(i, c)] - 1]; for (size_t k = 0; k < x.size(); k++) x[k] &= ~h[k]; }
        vector<int> out; vector<uint64_t> gone(x.size());
        auto kills = [&](int l, size_t k) { const uint64_t h = thru[row[l >> 1] - 1][k]; return l & 1 ? h : ~h; };
        if (c >= 0) out.push_back(2 * var(i, c));
        const size_t base = out.size();
        for (size_t p = 0; p < before; p++) {                // earliest literals first
            const int l = trail[p];
            if ((l >> 1) / NC != i || !row[l >> 1]) continue;
            uint64_t any = 0;
            for (size_t k = 0; k < x.size(); k++) { const uint64_t y = x[k] & kills(l, k); any |= y; x[k] &= ~y; }
            if (any) { out.push_back(l ^ 1); if (empty(x)) break; }
        }
        // drop literals made redundant by later ones
        vector<uint64_t> all_x = dom0[i];
        if (c >= 0) { const auto& h = thru[row[var(i, c)] - 1]; for (size_t k = 0; k < all_x.size(); k++) all_x[k] &= ~h[k]; }
        for (size_t j = base; j < out.size() && out.size() - base < 400;) {
            bool need = false;
            for (size_t k = 0; k < all_x.size() && !need; k++) {
                uint64_t y = all_x[k];
                for (size_t m = out.size(); y && m-- > base;) if (m != j) y &= ~kills(out[m] ^ 1, k);
                need = y;
            }
            if (need) j++; else out.erase(out.begin() + j);
        }
        return out;
    }
    bool theory(vector<int>& confl) {                        // new literals -> remaining paths -> implied cells
        vector<char> hit(T);
        for (; thead < trail.size(); thead++) {
            const int l = trail[thead], v = l >> 1, i = v / NC, L = lim.size();
            if (!row[v]) { if (!(l & 1)) std::fill(dom[i].begin(), dom[i].end(), 0); continue; }
            const auto& h = thru[row[v] - 1]; auto& d = dom[i];
            bool saves = false; for (size_t k = 0; k < d.size() && !saves; k++) saves = d[k] & (l & 1 ? h[k] : ~h[k]);
            if (!saves) continue;
            bool have = !L; for (size_t k = saved.size(); k-- > 0 && saved[k].level == L && !have;) have = saved[k].net == i;
            if (!have) saved.push_back({L, i, d});
            for (size_t k = 0; k < d.size(); k++) d[k] &= l & 1 ? ~h[k] : h[k];
            hit[i] = 1;
        }
        for (int i = 0; i < T; i++) if (hit[i] && !implied(i)) { confl = explain(i, -1, trail.size()); cuts++; return false; }
        return true;
    }
    void pick_paths() {                                      // a remaining path per net, few shared cells
        for (int i = 0; i < T; i++) {
            if (pick[i] >= 0 && dom[i][pick[i] / 64] >> (pick[i] % 64) & 1) continue;
            for (int c : wit[i]) { use[c]--; in[var(i, c)] = 0; }
            int best = 1 << 30, b = -1; vector<int> from; int left = 0; for (uint64_t x : dom[i]) left += __builtin_popcountll(x);
            const int stride = std::max(1, left / 32); int m = rng() % stride;
            for (size_t k = 0; k < dom[i].size(); k++) for (uint64_t x = dom[i][k]; x; x &= x - 1) if (m-- == 0) {
                m = stride - 1; const int p = k * 64 + __builtin_ctzll(x); int n = 0;
                for (int c : all[i][p]) n += use[c];
                if (n < best) { best = n; b = p; }
            }
            pick[i] = b; wit[i] = all[i][b];
            for (int c : wit[i]) { use[c]++; in[var(i, c)] = 1; }
        }
    }
    // turn the chosen cell sets into polylines
    void finish_table() {
        for (int i = 0; i < T; i++) {
            pt.p[0] = INF; std::fill(pt.p, pt.p + g.N, INF); std::fill(ct.p, ct.p + g.N, INF);
            for (int c : wit[i]) (c >= g.N ? ct[c - g.N] : pt[c]) = 1;
            dp.run(s[i], t[i], pt.p, ct.p, 0); pts[i] = dp.pts;
        }
    }
    vector<int> reason(int v) {
        const int r = why[v];
        return r == IMPLIED ? explain(v / NC, v % NC, tpos[v]) : r <= -2 ? vector<int>{2 * v + 1, 2 * (-2 - r) + 1} : cls[r].l;
    }
    void bump(int v) { if ((act[v] += inc) > 1e20f) { for (auto& a : act) a *= 1e-20f; inc *= 1e-20f; } }
    int lbd(const vector<int>& c) { static vector<int> l; l.clear(); for (int q : c) l.push_back(lev[q >> 1]); std::sort(l.begin(), l.end()); return std::unique(l.begin(), l.end()) - l.begin(); }
    bool learn(vector<int> c) {                              // false: UNSAT
        conflicts++;
        int L = 0; for (int l : c) L = std::max(L, lev[l >> 1]);
        if (!L) return false;
        back(L);
        vector<int> out{0}, clean; int open = 0, l = -1; size_t k = trail.size();
        while (true) {
            for (int q : c) {
                const int v = q >> 1;
                if (q == l || seen[v] || !lev[v]) continue;
                seen[v] = 1; clean.push_back(v); bump(v);
                if (lev[v] == L) open++; else out.push_back(q);
            }
            while (!seen[trail[--k] >> 1]);
            l = trail[k];
            if (!--open) break;
            c = reason(l >> 1);
        }
        out[0] = l ^ 1;
        size_t n = 1;                                        // drop literals implied by the others
        for (size_t j = 1; j < out.size(); j++) {
            const int v = out[j] >> 1, r = why[v]; bool red = r != -1 && r != IMPLIED;
            if (!red) ; else if (r <= -2) red = seen[-2 - r] || !lev[-2 - r];
            else if (r >= 0) for (int q : cls[r].l) red &= (q >> 1) == v || seen[q >> 1] || !lev[q >> 1];
            if (!red) out[n++] = out[j];
        }
        out.resize(n);
        for (int v : clean) seen[v] = 0;
        int B = 0;
        for (size_t j = 1; j < out.size(); j++) if (lev[out[j] >> 1] > B) { B = lev[out[j] >> 1]; std::swap(out[1], out[j]); }
        const int q = lbd(out);
        back(B);
        const int id = add(out, q);
        if (val[out[0] >> 1]) { if (value(out[0]) < 0) return false; } else put(out[0], id);
        inc *= 1.05f;
        return true;
    }
    void reduce() {                                          // at level 0: forget the longer half of the clauses
        vector<int> k;
        for (size_t i = 0; i < cls.size(); i++) if (cls[i].l.size() > 2 && cls[i].lbd > 3) k.push_back(i);
        std::sort(k.begin(), k.end(), [&](int a, int b) { return cls[a].lbd != cls[b].lbd ? cls[a].lbd > cls[b].lbd : cls[a].l.size() > cls[b].l.size(); });
        k.resize(k.size() / 2);
        for (int i : k) { bool lock = false; for (int l : cls[i].l) lock |= why[l >> 1] == i && val[l >> 1]; if (!lock) { vector<int>().swap(cls[i].l); freed.push_back(i); } }
        for (auto& w : watch) w.n = 0;
        for (size_t i = 0; i < cls.size(); i++) {
            auto& c = cls[i].l;
            if (c.size() < 2) continue;
            std::partition(c.begin(), c.end(), [&](int l) { return value(l) >= 0; });     // everything true here is permanent
            watch[c[0]].push({(int)i, c[1]}); watch[c[1]].push({(int)i, c[0]});
        }
    }
    // 1 sat, -1 unsat, 0 time (or `most` conflicts) used up
    int run(double end, long most) {
        if (dead) return -1;
        bool tried = false;
        vector<int> order(T); for (int i = 0; i < T; i++) order[i] = i;
        long next = 100, luby = 1, nred = 4000;
        while (true) {
            vector<int> c;
            if (!propagate(c)) { if (!learn(std::move(c))) { dead = true; return -1; } continue; }
            bool bad = false;
            if (table) {
                if (!theory(c)) { bad = true; if (!learn(std::move(c))) { dead = true; return -1; } }
                else if (head < trail.size()) continue;
                else pick_paths();
            } else for (int i = 0; i < T && !bad; i++) if (dirty[i] && !witness(i, START, !tried)) {
                bad = true; dirty[i] = 1; cuts++;
                c = cut(i);
                if (c.size() > 1) {
                    std::sort(c.begin(), c.end(), [&](int a, int b) { return lev[a >> 1] > lev[b >> 1]; });
                    add(c, std::min(lbd(c), 6));
                }
                if (!learn(std::move(c))) { dead = true; return -1; }
            }
            if (bad) {
                if (now() > end || conflicts > most) return 0;
                if (conflicts > next) {
                    restarts++; luby++;
                    long x = luby, u = 1; while (true) { long m = 1; while (m < x + 1) m *= 2; if (m == x + 1) { u = m / 2; break; } x -= m / 2 - 1; }
                    next = conflicts + 100 * u; back(0);
                    if (conflicts > nred) { vector<int> z; if (!propagate(z)) { dead = true; return -1; } reduce(); nred = conflicts + 4000 + 300 * restarts / 10; }
                }
                continue;
            }
            if (!table && (!lim.empty() || !tried)) {
                if (!tried) {                                // the first paths took the first way without sharing
                    bool shared = false; for (int i = 0; i < T; i++) for (int c : wit[i]) shared |= use[c] > 1;
                    if (!shared) return 1;
                    tried = true;
                    for (int i = 0; i < T; i++) witness(i, START);
                }
                const bool root = lim.empty();
                for (int a = 0; a < (!root ? 1 : most ? TRIES : P.n == 5 ? TRIES_4SEG : 1); a++) {  // fresh attempts at the root
                    if (a) { for (u16& h : hist) h = rng() % NOISE; std::shuffle(order.begin(), order.end(), rng); for (int i : order) witness(i, START); }
                    if (negotiate(!root ? ROUNDS_DEEP : most ? ROUNDS : 4 * (P.n - 2))) return 1;
                }
                if (!most) return 0;
            }
            int best = -1; float ba = -1;                    // branch on a cell shared by two witnesses
            for (int i = 0; i < T; i++) for (int q : wit[i]) if (use[q] > 1 && !val[var(i, q)]) { float a = act[var(i, q)] + 1e-3f * inc * (rng() & 255); if (a > ba) { ba = a; best = var(i, q); } }
            if (best < 0) { if (table) finish_table(); return 1; }
            if (now() > end) return 0;
            decisions++;
            lim.push_back(trail.size());
            put(2 * best, -1);
        }
    }
};

int main(int argc, char** argv) {
    const double t0 = now(), limit = argc > 1 ? atof(argv[1]) : 60; const unsigned seed = argc > 2 ? atoi(argv[2]) : 1;
    Problem P; int xm, ym;
    if (scanf("%d %d %d %d", &P.T, &P.n, &xm, &ym) != 4 || xm > 126 || ym > 126 || xm < 0 || ym < 0 || P.n < 2) return 2;
    const bool turn = xm > 63 && ym <= 63;                    // rows of at most 64 points are faster; the model is symmetric
    if (turn) std::swap(xm, ym);
    P.W = xm + 1; P.H = ym + 1;
    for (int i = 0; i < P.T; i++) {
        int a, b, c, d;
        if (scanf("%d %d %d %d", &a, &b, &c, &d) != 4) return 2;
        if (turn) { std::swap(a, b); std::swap(c, d); }
        if (std::min({a, b, c, d}) < 0 || std::max(a, c) > xm || std::max(b, d) > ym) return 2;
        P.sx.push_back(a); P.sy.push_back(b); P.ex.push_back(c); P.ey.push_back(d);
    }
    Solver S(P, seed);
    const bool small = P.n <= 5; int stage = 1;
    int r = S.run(t0 + limit, small ? 0 : 1L << 60);
    if (!r && small && now() < t0 + limit) { stage = 2; r = S.start_table() ? S.run(t0 + limit, 1L << 60) : -1; }
    printf("{\"result\": \"%s\", \"t_s\": %.6f, \"stage\": %d, \"conflicts\": %ld, \"cuts\": %ld, \"checks\": %ld, \"decisions\": %ld, \"paths_computed\": %ld, \"restarts\": %ld",
           r > 0 ? "sat" : r < 0 ? "unsat" : "unknown", now() - t0, stage, S.conflicts, S.cuts, S.checks, S.decisions, S.paths, S.restarts);
    if (r > 0) {
        printf(", \"paths\": [");
        for (int i = 0; i < P.T; i++) {
            printf("%s[", i ? ", " : "");
            for (size_t k = 0; k < S.pts[i].size(); k++) { int x = S.g.x(S.pts[i][k]), y = S.g.y(S.pts[i][k]); if (turn) std::swap(x, y); printf("%s[%d, %d]", k ? ", " : "", x, y); }
            printf("]");
        }
        printf("]");
    }
    printf("}\n");
}
