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
// Second stage, if the first one does not finish: all paths of every net that
// leave each other net a path are listed (n > 5: within a budget that grows in
// turns with the first stage, as large boards can have too many).  a(i,c) then means "net i runs through c", so cells common to
// all remaining paths are implied, which makes proofs of UNSAT short.
//
// Stage 0, before all this: list the paths with at most 3 segments by solving
// for the segment lengths, no grid needed.  Complete (also for UNSAT) if n <= 4,
// otherwise only a quick attempt at a solution.
//
// Width: with a > 0 every track covers the octagon |x|, |y| <= a, |x|+|y| <= b
// around its centre line (a <= b <= 2a), and these areas must neither touch nor
// leave the board.  Corners of overlapping areas are cells again, so a(i,c)
// means "the area of net i covers c", and a point is open to the centre line if
// no cell of the octagon around it is reserved for others.
//
// arguments: time limit, seed, a, b.
// stdin: T n xmax ymax, then T lines "sx sy ex ey".  stdout: one JSON line.
#include <immintrin.h>
#include <sys/mman.h>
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
// Zeroed memory without system calls; pages never written cost nothing.  Given
// out once and not reused (one Solver per process), calloc if it runs out.
alignas(4096) static char arena[size_t(1) << 28]; static size_t arena_used = 0;
static void* zeroed(size_t bytes) {
    bytes = (bytes + 63) / 64 * 64;
    if (bytes > sizeof arena - arena_used) return calloc(1, bytes);
    void* p = arena + arena_used; arena_used += bytes; return p;
}
// Many small page faults cost more than the search on easy boards: map a range
// that will be written completely in one go (only a hint, may fail).
static void populate(void* p, size_t bytes) {
#ifdef MADV_POPULATE_WRITE
    const uintptr_t a = uintptr_t(p) & ~uintptr_t(4095); madvise((void*)a, uintptr_t(p) + bytes - a, MADV_POPULATE_WRITE);
#endif
}
struct Arr {                                         // aligned u16 array
    u16* p; int n;
    Arr(int m, u16 v) : p((u16*)zeroed(size_t(m) * 2)), n(m) { if (v) std::fill(p, p + n, v); }
    Arr(const Arr&) = delete;
    Arr(Arr&& o) = default;
    u16& operator[](int i) { return p[i]; }
};
template <class X> struct Lazy {                     // zeroed array
    X* p; size_t n;
    Lazy(size_t n) : p((X*)zeroed(n * sizeof(X))), n(n) {}
    Lazy(const Lazy&) = delete;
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
struct Problem { int T, n, W, H; vector<int> sx, sy, ex, ey; int a = 0, b = 0; };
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
            if ((int)f.size() < 8 * k) { populate(arena + arena_used, std::min(sizeof arena - arena_used, size_t(8) * 2 * g.N)); while ((int)f.size() < 8 * k) f.emplace_back(g.N, INF); }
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

// Stage 0.  Two convex sets with edges in the 8 directions are disjoint iff
// their projections on one of x, y, x+y, x-y are disjoint (separating axes).
struct Direct {
    struct Box { __m128i a, b; };                            // a = (min, -max), b = (max, -min) of the 4 projections
    struct Path { Box hull, seg[3]; int n; int16_t x[4], y[4]; };
    const Problem& P; const int K; long tests = 0, budget; const __m128i gap;
    vector<vector<Path>> all;
    Direct(const Problem& P, long budget) : P(P), K(std::min(P.n - 1, 3)), budget(budget), gap(_mm_setr_epi16(2 * P.a, 2 * P.a, 2 * P.b, 2 * P.b, 2 * P.a, 2 * P.a, 2 * P.b, 2 * P.b)), all(P.T) {}
    static Box box(int x0, int y0, int x1, int y1) {
        const __m128i p = _mm_setr_epi16(x0, y0, x0 + y0, x0 - y0, -x0, -y0, -x0 - y0, y0 - x0), q = _mm_setr_epi16(x1, y1, x1 + y1, x1 - y1, -x1, -y1, -x1 - y1, y1 - x1);
        const __m128i a = _mm_min_epi16(p, q), m = _mm_max_epi16(p, q);
        return {a, m};
    }
    bool apart(const Box& p, const Box& q) const {           // min p > max q or -max p > -min q on some axis (more than the width apart)
        return _mm_movemask_epi8(_mm_cmpgt_epi16(p.a, _mm_add_epi16(q.b, gap)));
    }
    bool disjoint(const Path& p, const Path& q) {
        tests++;
        if (apart(p.hull, q.hull)) return true;
        for (int i = 0; i < p.n; i++) for (int j = 0; j < q.n; j++) if (!apart(p.seg[i], q.seg[j])) return false;
        return true;
    }
    void list(int i, const vector<Box>& pads) {
        const int W = P.W, H = P.H, sx = P.sx[i], sy = P.sy[i], tx = P.ex[i], ty = P.ey[i];
        auto inside = [&](int x, int y) { return x >= P.a && y >= P.a && x < W - P.a && y < H - P.a; };
        auto clear = [&](const Box& b) { for (int j = 0; j < 2 * P.T; j++) if (j / 2 != i && !apart(b, pads[j])) return false; return true; };
        Path p;
        auto start = [&] { p.n = 0; p.x[0] = sx; p.y[0] = sy; };
        auto to = [&](int x, int y) { const Box b = box(p.x[p.n], p.y[p.n], x, y); if (!clear(b)) return false; p.seg[p.n++] = b; p.x[p.n] = x; p.y[p.n] = y; return true; };
        auto done = [&] {
            p.hull = p.seg[0]; for (int k = 1; k < p.n; k++) p.hull = {_mm_min_epi16(p.hull.a, p.seg[k].a), _mm_max_epi16(p.hull.b, p.seg[k].b)};
            all[i].push_back(p);
        };
        // b * dir d + c * dir e = (x, y) with b, c >= 1; the determinant is +-1
        auto two = [&](int x, int y, int d, int e, int& b, int& c) { const int D = DX[d] * DY[e] - DY[d] * DX[e]; b = (x * DY[e] - y * DX[e]) * D; c = (DX[d] * y - DY[d] * x) * D; return b > 0 && c > 0; };
        start();
        if (sx == tx && sy == ty) { if (to(tx, ty)) done(); return; }
        const int rx = tx - sx, ry = ty - sy; int b, c;
        if (!rx || !ry || std::abs(rx) == std::abs(ry)) if (to(tx, ty)) done();
        for (int d = 0; d < 8 && K > 1; d++) for (int e : {(d + 1) & 7, (d + 7) & 7}) {
            if (!two(rx, ry, d, e, b, c)) continue;
            const int x = sx + b * DX[d], y = sy + b * DY[d];
            start(); if (inside(x, y) && to(x, y) && to(tx, ty)) done();
        }
        for (int d = 0; d < 8 && K > 2; d++) for (int a = 1, x = sx + DX[d], y = sy + DY[d]; inside(x, y); a++, x += DX[d], y += DY[d]) {
            start(); if (!to(x, y)) break;                   // a longer first segment meets the same pad
            for (int e : {(d + 1) & 7, (d + 7) & 7}) for (int f : {(e + 1) & 7, (e + 7) & 7}) {
                if (!two(tx - x, ty - y, e, f, b, c)) continue;
                const int u = x + b * DX[e], v = y + b * DY[e];
                p.n = 1; if (inside(u, v) && to(u, v) && to(tx, ty)) done();
            }
        }
    }
    void shortest_first(int i, vector<int>& l) const {       // stable, 1 and 2 segments come first anyway
        vector<int> len; for (const Path& p : all[i]) { int n = 0; for (int k = 0; k < p.n; k++) n += std::max(std::abs(p.x[k + 1] - p.x[k]), std::abs(p.y[k + 1] - p.y[k])); len.push_back(n); }
        std::stable_sort(l.begin(), l.end(), [&](int a, int b) { return len[a] < len[b]; });
    }
    vector<int> pick;
    int search(vector<vector<int>>& dom, unsigned open) {    // smallest domain first, forward checking
        if (!open) return 1;
        int i = -1; for (int j = 0; j < P.T; j++) if (open >> j & 1 && (i < 0 || dom[j].size() < dom[i].size())) i = j;
        for (int a : dom[i]) {
            auto d = dom; bool ok = true;
            for (int j = 0; j < P.T && ok; j++) if (j != i && open >> j & 1) {
                auto& l = d[j]; size_t n = 0; for (int q : l) if (disjoint(all[i][a], all[j][q])) l[n++] = q;
                l.resize(n); ok = n;
            }
            if (tests > budget) return 0;
            pick[i] = a;
            if (ok) if (int r = search(d, open & ~(1u << i))) return r;
            if (tests > budget) return 0;
        }
        return -1;
    }
    int run() {                                              // 1 sat, -1 no solution with these paths, 0 gave up
        const int T = P.T; if (T > 32) return 0;
        vector<Box> pads; for (int i = 0; i < T; i++) { pads.push_back(box(P.sx[i], P.sy[i], P.sx[i], P.sy[i])); pads.push_back(box(P.ex[i], P.ey[i], P.ex[i], P.ey[i])); }
        vector<vector<int>> dom(T);
        for (int i = 0; i < T; i++) { list(i, pads); if (all[i].empty()) return -1; for (size_t k = 0; k < all[i].size(); k++) dom[i].push_back(k); if (P.n > 4) shortest_first(i, dom[i]); }
        vector<size_t> hint(T * T);
        for (bool change = P.n <= 4; change;) {              // a path must leave every other net a path
            change = false;
            for (int i = 0; i < T; i++) {
                auto& l = dom[i]; size_t n = 0;
                for (int a : l) {
                    bool ok = true;
                    for (int j = 0; j < T && ok; j++) if (j != i) {
                        size_t& h = hint[i * T + j]; if (h >= dom[j].size()) h = 0;
                        if (disjoint(all[i][a], all[j][dom[j][h]])) continue;
                        ok = false; for (size_t k = 0; k < dom[j].size() && !ok; k++) if (disjoint(all[i][a], all[j][dom[j][k]])) { ok = true; h = k; }
                    }
                    if (ok) l[n++] = a;
                }
                if (n < l.size()) { l.resize(n); change = true; }
                if (!n) return -1;
                if (tests > budget) return 0;
            }
        }
        pick.assign(T, 0);
        return search(dom, T == 32 ? ~0u : (1u << T) - 1);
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
    static constexpr int PRICE = 16, HISTORY = 16, ROUNDS = 20, ROUNDS_DEEP = 3, START = 60, STRICT = 2000, TRIES = 6, NOISE = 8, TRIES_4SEG = 10; static constexpr float GROW = 1.6;
    Lazy<u16> forb, use, hist; Arr off;                      // forb: INF where forbidden, per net; use: witnesses per cell; off: INF outside the board
    vector<vector<B128>> okP, okC, rootP, rootC;             // allowed cells per net: now / before any decision
    // width: offsets from a cell to the cells of the octagon around it, [point or centre][point or centre]
    const bool wide; vector<int> near[2][2], far[2][2]; vector<vector<int>> core, zone; Lazy<u16> cnt, zu; Lazy<char> mk; vector<vector<vector<int>>> cores;
    vector<int> grow(const vector<int>& cells, const vector<int> (&by)[2][2]) {      // union of the octagons inside the board
        vector<int> out;
        for (int c : cells) { const int k = c >= g.N, q = c - k * g.N; for (int m = 0; m < 2; m++) for (int o : by[k][m]) { const int p = q + o; if (p < 0 || p >= g.N) continue; const int x = g.x(p), y = g.y(p); if (x < 0 || y < 0 || x >= g.W - m || y >= g.H - m) continue; const int e = p + m * g.N; if (!mk[e]) { mk[e] = 1; out.push_back(e); } } }
        for (int e : out) mk[e] = 0;
        return out;
    }
    // second stage: explicit paths
    bool table = false; static constexpr int IMPLIED = -2000000000;
    vector<vector<vector<int>>> all; vector<vector<uint64_t>> dom, dom0; vector<vector<uint64_t>> thru; Lazy<int> row, tpos;   // row: 1 + index in thru
    struct Saved { int level, net; vector<uint64_t> d; }; vector<Saved> saved; vector<int> pick; size_t thead = 0;
    long conflicts = 0, cuts = 0, checks = 0, decisions = 0, paths = 0, restarts = 0; bool dead = false;
    Solver(const Problem& P, unsigned seed) : P(P), g(P.W, P.H), dp(g, P.n - 1), bits(P.W, P.H, P.n - 1), pt(g.N, INF), ct(g.N, INF), NC(2 * g.N), T(P.T), rng(seed),
        val(T * NC), lev(T * NC), why(T * NC), watch(2 * T * NC), act(T * NC), wit(T), pts(T), in(size_t(T) * NC), dirty(T, 1), seen(T * NC), forb(size_t(T) * NC), use(NC), hist(NC), off(NC, INF), wide(P.a > 0), core(T), zone(T), cnt(wide ? size_t(T) * NC : 1), zu(wide ? NC : 1), mk(NC), row(T * NC), tpos(T * NC) {
        if (T <= 8) populate(forb.p, size_t(T) * NC * 2);    // read as a whole for every path
        populate(use.p, NC * 2); populate(hist.p, NC * 2);
        const B128 all = wide ? bits.full >> 2 * P.a << P.a : bits.full; const int a = P.a;
        if (wide) for (int k = 0; k < 2; k++) for (int m = 0; m < 2; m++) for (int f = 1; f < 3; f++) for (int y = -2 * a - 1; y <= 2 * a + 1; y++) for (int x = -2 * a - 1; x <= 2 * a + 1; x++) {
            const int u = std::abs(2 * x + m - k), v = std::abs(2 * y + m - k);          // twice the distance
            if (u <= 2 * f * a && v <= 2 * f * a && u + v <= 2 * f * P.b) (f == 1 ? near : far)[k][m].push_back(y * g.S + x);
        }
        for (int y = a; y < g.H - a; y++) { u16* o = off.p + g.id(a, y); std::fill(o, o + g.W - 2 * a, 0); if (y + 1 < g.H - a) std::fill(o + g.N, o + g.N + g.W - 1 - 2 * a, 0); }
        for (int i = 0; i < T; i++) {
            s.push_back(g.id(P.sx[i], P.sy[i])); t.push_back(g.id(P.ex[i], P.ey[i]));
            okP.push_back(vector<B128>(g.H, all)); okC.push_back(vector<B128>(g.H, all & all >> 1)); okC[i][g.H - 1] = 0;
            for (int y = 0; y < g.H; y++) { if (y < a || y >= g.H - a) okP[i][y] = okC[i][y] = 0; if (y == g.H - 1 - a) okC[i][y] = 0; }
            if (off[s[i]] || off[t[i]]) { dead = true; return; }
        }
        for (int i = 0; i < T; i++) for (int j = 0; j < T; j++) if (i != j) for (int c : wide ? grow({s[i], t[i]}, near) : vector<int>{s[i], t[i]}) if (!val[var(j, c)]) put(2 * var(j, c) + 1, -1);
        for (int i = 0; i < T; i++) for (int j = 0; j < i; j++) if (s[i] == s[j] || s[i] == t[j] || t[i] == s[j] || t[i] == t[j]) dead = true;
        if (wide) for (int i = 0; i < T; i++) dead |= forb[var(i, s[i])] || forb[var(i, t[i])];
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
        if (wide) {
            const int c = v % NC, base = v - c, k = c >= g.N, q = c - k * g.N;
            for (int m = 0; m < 2; m++) for (int o : near[k][m]) {
                const int p = q + o; if (p < 0 || p >= g.N || off[p + m * g.N]) continue;
                u16& n = cnt[base + p + m * g.N]; if (allowed ? !--n : !n++) open(base + p + m * g.N, allowed);
            }
        } else open(v, allowed);
    }
    void open(int v, bool allowed) {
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
    vector<int> cut_wide(int i) {                            // the same with one variable blocking many points
        const int ax = P.sx[i], ay = P.sy[i], bx = P.ex[i], by = P.ey[i];
        bits.P = okP[i]; bits.C = okC[i];
        for (int r = 0; r < 4; r++) {
            if (r & 1) bits.run<true>(bx, by, ax, ay); else bits.run<true>(ax, ay, bx, by);
            checks++;
            for (int y = 0; y < g.H; y++) { bits.P[y] = rootP[i][y] & ~(bits.hitP[y] & rootP[i][y]); bits.C[y] = rootC[i][y] & ~(bits.hitC[y] & rootC[i][y]); }
        }
        vector<int> cur, met; vector<u16> n(NC);
        for (int y = 0; y < g.H; y++) for (int k = 0; k < 2; k++) for (B128 b = k ? rootC[i][y] & ~bits.C[y] : rootP[i][y] & ~bits.P[y]; b; b &= b - 1) { const int x = uint64_t(b) ? __builtin_ctzll(uint64_t(b)) : 64 + __builtin_ctzll(uint64_t(b >> 64)); met.push_back(k * g.N + g.id(x, y)); }
        for (int c : grow(met, near)) if (val[var(i, c)] < 0 && lev[var(i, c)] > 0) cur.push_back(c);
        auto cell = [&](int p) -> std::pair<B128*, B128> { const int k = p >= g.N, q = p - k * g.N; return {(k ? &bits.C[g.y(q)] : &bits.P[g.y(q)]), B128(1) << g.x(q)}; };
        bits.P = rootP[i]; bits.C = rootC[i];
        auto change = [&](int c, int by) { const int k = c >= g.N, q = c - k * g.N; for (int m = 0; m < 2; m++) for (int o : near[k][m]) { const int p = q + o, e = p + m * g.N; if (p < 0 || p >= g.N || off[e] || !((m ? rootC : rootP)[i][g.y(p)] >> g.x(p) & 1)) continue; if (by > 0 ? !n[e]++ : !--n[e]) { auto [w, b] = cell(e); *w ^= b; } } };
        for (int c : cur) change(c, 1);
        std::sort(cur.begin(), cur.end(), [&](int a, int b) { return tpos[var(i, a)] > tpos[var(i, b)]; });
        for (size_t block = std::max<size_t>(1, cur.size() / 4);; block = std::max<size_t>(1, block / 4)) {
            for (size_t k = 0; k < cur.size();) {
                const size_t e = std::min(cur.size(), k + block);
                for (size_t j = k; j < e; j++) change(cur[j], -1);
                checks++;
                if (!bits.run<false>(ax, ay, bx, by)) cur.erase(cur.begin() + k, cur.begin() + e);
                else { for (size_t j = k; j < e; j++) change(cur[j], 1); k = e; }
            }
            if (block == 1) break;
        }
        for (int& q : cur) q = 2 * var(i, q);
        return cur;
    }
    vector<int> cut(int i) {                                 // minimal clause: one of these cells is reserved for net i
        if (wide) return cut_wide(i);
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
        if (wide) for (int c : zone[i]) zu[c]--;
        wit[i].clear(); zone[i].clear(); paths++;
        const int far = std::max(std::abs(P.sx[i] - P.ex[i]), std::abs(P.sy[i] - P.ey[i]));
        for (bool plain = false;; plain = true) {            // plain: costs too small for the 16-bit sums to saturate
            const V pr = _mm256_set1_epi16(press), cap = _mm256_set1_epi16(6000);
            for (int k = 0; k < 2; k++) {
                const u16 *u = (wide ? zu : use).p + k * g.N, *b = &forb[size_t(i) * NC + k * g.N], *h = hist.p + k * g.N; u16* o = k ? ct.p : pt.p; const V base = _mm256_set1_epi16(k ? 1 : 4);
                const u16* m = off.p + k * g.N;
                for (int row = g.id(0, 0); row < g.N - g.S; row += g.S) for (int q = row; q < row + g.W; q += 16) {
                    V v = plain ? base : vmin(cap, adds(adds(base, ld(h + q)), _mm256_mullo_epi16(pr, ld(u + q))));
                    _mm256_storeu_si256((V*)(o + q), _mm256_or_si256(_mm256_or_si256(ld(b + q), ld(m + q)), v));
                }
            }
            if (dp.run(s[i], t[i], pt.p, ct.p, quick ? (press == STRICT ? STRICT : 5 * far + press) : 0)) break;
            if (plain) return false;
            bits.P = okP[i]; bits.C = okC[i]; checks++;
            if (!bits.run<false>(P.sx[i], P.sy[i], P.ex[i], P.ey[i])) return false;
        }
        wit[i] = dp.cells; pts[i] = dp.pts;
        if (wide) { core[i] = dp.cells; wit[i] = grow(core[i], near); zone[i] = grow(core[i], this->far); for (int c : zone[i]) zu[c]++; }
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
            for (int i = 0; i < T; i++) for (int c : wide ? core[i] : wit[i]) if ((wide ? zu : use)[c] > 1) { shared = true; hist[c] = std::min(hist[c] + HISTORY, 3000); }
            if (!shared || r == rounds) return !shared;
            for (int i : order) { bool bad = false; for (int c : wit[i]) bad |= use[c] > 1; if (bad) witness(i, press); }
            press = std::min(press * GROW, 1000.f);
        }
    }
    // ---- second stage -------------------------------------------------------
    // Keep only paths beside which every other net still has some path.  This is
    // tested while a path grows, so a blocking prefix ends the whole branch.
    vector<uint64_t> cov, have; vector<int> nw; vector<vector<vector<int>>> sup;      // up to 64 sample paths per net, cov: bit set of samples on a cell
    long nodes = 0, budget = 1L << 60; double until = 1e300; bool over = false;    // prefixes tried; over: given up, the lists are incomplete
    bool list_all() {                                        // false: UNSAT
        nodes = 0; over = false;
        cov.assign(size_t(NC) * T, 0); have.assign(T, 0); nw.assign(T, 0); sup.assign(T, vector<vector<int>>(64));
        for (int j = 0; j < T; j++) if (!wit[j].empty()) { sup[j][0] = wide ? zone[j] : wit[j]; have[j] = 1; nw[j] = 1; for (int c : sup[j][0]) cov[size_t(c) * T + j] |= 1; }
        // the net with the fewest free cells first; what all its paths cover is closed to the others, whose lists get shorter
        vector<char> done(T);
        for (int n = 0; n < T && !over; n++) {
            int i = -1, few = 1 << 30;
            for (int j = 0; j < T; j++) if (!done[j]) { int k = 0; for (B128 r : okP[j]) k += __builtin_popcountll(uint64_t(r)) + __builtin_popcountll(uint64_t(r >> 64)); if (k < few) few = k, i = j; }
            done[i] = 1; list_paths(i);
            if (over) break;
            if (all[i].empty()) return false;
            vector<int> common = all[i][0], both;
            for (size_t p = 1; p < all[i].size() && !common.empty(); p++) { both.clear(); std::set_intersection(common.begin(), common.end(), all[i][p].begin(), all[i][p].end(), std::back_inserter(both)); common.swap(both); }
            const size_t from = trail.size(); vector<int> confl;
            for (int c : common) { const int v = var(i, c); if (val[v] < 0) return false; if (!val[v]) put(2 * v, -1); }
            if (!propagate(confl)) return false;
            for (size_t k = from; k < trail.size(); k++) if (trail[k] & 1) {         // samples through closed cells do not count any more
                const int j = (trail[k] >> 1) / NC, c = (trail[k] >> 1) % NC; have[j] &= ~cov[size_t(c) * T + j];
            }
        }
        for (int i = 0; i < T; i++) { rootP[i] = okP[i]; rootC[i] = okC[i]; }
        return true;
    }
    void add_path(int i, const vector<int>& c) { if (wide) { cores[i].push_back(c); all[i].push_back(grow(c, near)); } else all[i].push_back(c); }
    void list_paths(int i) {                                 // useful paths of net i with at most K segments
        const int K = P.n - 1; auto& out = all[i];
        vector<int> cur; vector<uint64_t> hit(T);            // samples met by cur
        vector<uint64_t> stack;                              // saved hit per open segment
        auto push = [&](int c) { cur.push_back(c); for (int j = 0; j < T; j++) hit[j] |= cov[size_t(c) * T + j]; };
        auto fits = [&] {                                    // does every other net still have a path beside cur?
            if (++nodes > budget || (!(nodes & 1023) && now() > until)) over = true;
            if (over) return false;
            for (int j = 0; j < T; j++) if (j != i && !(have[j] & ~hit[j])) {
                bits.P = okP[j]; bits.C = okC[j]; checks++;
                const vector<int> full = wide ? grow(cur, far) : cur;
                for (int c : full) { const int q = c >= g.N ? c - g.N : c; (c >= g.N ? bits.C : bits.P)[g.y(q)] &= ~(B128(1) << g.x(q)); }
                if (!bits.run<false>(P.sx[j], P.sy[j], P.ex[j], P.ey[j])) return false;
                paths++;
                for (int k = 0; k < 2; k++) { const u16 *b = &forb[size_t(j) * NC + k * g.N], *m = off.p + k * g.N; u16* o = k ? ct.p : pt.p; for (int q = 0; q < g.N; q++) o[q] = b[q] | m[q] | (k ? 1 : 4); }
                for (int c : full) (c >= g.N ? ct[c - g.N] : pt[c]) = INF;
                if (!dp.run(s[j], t[j], pt.p, ct.p, INF)) return false;
                const int k = nw[j]++ % 64; const uint64_t b = 1ull << k;
                for (int c : sup[j][k]) cov[size_t(c) * T + j] &= ~b;
                sup[j][k] = wide ? grow(dp.cells, far) : dp.cells; have[j] |= b; hit[j] &= ~b;
                for (size_t q = j; q < stack.size(); q += T) stack[q] &= ~b;
                for (int c : sup[j][k]) cov[size_t(c) * T + j] |= b;
            }
            return true;
        };
        // ray[k][e]: points from which a straight piece in direction e, the first of k, can still lead to the target
        vector<vector<char>> ray(size_t(K + 1) * 8, vector<char>(g.N, 0));
        auto leads = [&](int k, int d, int p) { return p == t[i] || (k && (ray[k * 8 + ((d + 1) & 7)][p] || ray[k * 8 + ((d + 7) & 7)][p])); };
        for (int k = 1; k <= K; k++) for (int e = 0; e < 8; e++) for (int n = 0; n < g.N; n++) {
            if (forb[var(i, n)] | off[n] || !leads(k - 1, e, n)) continue;
            for (int m = n; !(forb[var(i, m)] | off[m]);) {                  // backwards along the ray while its cells are allowed
                const int p = m - dp.off[e], c = g.N + m + dp.cen[e];
                if ((e & 1 && (forb[var(i, c)] | off[c])) || ray[k * 8 + e][p]) break;
                ray[k * 8 + e][p] = 1; m = p;
            }
        }
        auto rec = [&](auto&& self, int q, int k, int d) -> void {       // k segments left, last direction d (-1: none)
            for (int e = 0; e < 8; e++) {
                if (d >= 0 && e != ((d + 1) & 7) && e != ((d + 7) & 7)) continue;
                if (!ray[k * 8 + e][q]) continue;
                const size_t keep = cur.size(), top = stack.size(); int p = q;
                stack.insert(stack.end(), hit.begin(), hit.end());
                while (true) {
                    const int n = p + dp.off[e], c = g.N + n + dp.cen[e];
                    if (forb[var(i, n)] | off[n] || (e & 1 && (forb[var(i, c)] | off[c]))) break;
                    if (e & 1) push(c);
                    push(n); p = n;
                    if (p == t[i]) { if (!fits()) break; add_path(i, cur); auto& o = out.back(); std::sort(o.begin(), o.end()); o.erase(std::unique(o.begin(), o.end()), o.end()); }
                    else if (k > 1 && leads(k - 1, e, p)) { if (!fits()) break; self(self, p, k - 1, e); }
                    if (k == 1 && p == t[i]) break;
                }
                cur.resize(keep);
                std::copy(stack.begin() + top, stack.end(), hit.begin()); stack.resize(top);
            }
        };
        push(s[i]);
        if (over || !fits()) return;
        if (s[i] == t[i]) add_path(i, cur); else rec(rec, s[i], K, -1);
    }
    int start_table(long most, double end) {                             // -1: UNSAT, 0: too many paths, back to the first stage
        back(0); budget = most; until = end;
        all.assign(T, {}); cores.assign(T, {}); dom.assign(T, {}); pick.assign(T, -1);
        if (!list_all()) return -1;
        if (over) return 0;                                  // before anything of the first stage was changed
        table = true;
        for (int i = 0; i < T; i++) {
            const size_t n = all[i].size(), w = (n + 63) / 64;
            if (!n) return -1;
            dom[i].assign(w, ~0ull); if (n % 64) dom[i][w - 1] = (1ull << (n % 64)) - 1;
            for (size_t p = 0; p < n; p++) for (int c : all[i][p]) {
                int& r = row[var(i, c)];
                if (!r) { thru.emplace_back(w); r = thru.size(); }
                thru[r - 1][p / 64] |= 1ull << (p % 64);
            }
        }
        // a path must leave every other net one of its remaining paths
        vector<vector<int>> last(T); for (int i = 0; i < T; i++) last[i].assign(all[i].size() * T, 0);      // where net j had a free path last time
        vector<const uint64_t*> hs;
        for (bool change = true; change && now() < end;) {
            change = false;
            for (int j = 0; j < T; j++) {
                const size_t w = dom[j].size(); vector<uint64_t> left(w); size_t hint = 0;
                for (int i = 0; i < T; i++) if (i != j) for (size_t p = 0; p < all[i].size(); p++) {
                    if (!(dom[i][p / 64] >> (p % 64) & 1)) continue;
                    hs.clear(); for (int c : all[i][p]) if (int r = row[var(j, c)]) hs.push_back(thru[r - 1].data());
                    auto free_in = [&](size_t k) { uint64_t x = dom[j][k]; for (size_t m = 0; x && m < hs.size(); m++) x &= ~hs[m][k]; return x; };
                    int& seen = last[i][p * T + j];
                    bool ok = free_in(seen) || (free_in(hint) && (seen = hint, true));
                    for (size_t k = 0; k < w && !ok; k++) if (dom[j][k] && free_in(k)) { ok = true; seen = hint = k; }
                    if (!ok) { dom[i][p / 64] &= ~(1ull << (p % 64)); change = true; }
                }
            }
            for (auto& d : dom) if (empty(d)) return -1;
        }
        dom0 = dom;
        cls.clear(); freed.clear(); for (auto& w : watch) w.n = 0;           // clauses of the first stage: same meaning not guaranteed
        for (int i = 0; i < T; i++) if (!implied(i)) return -1;
        return 1;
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
        const size_t w = dom0[i].size(); static vector<uint64_t> x, y, rest;
        // paths removed by literal l: h, or its complement if l reserves the cell
        auto row_of = [&](int l) { return thru[row[l >> 1] - 1].data(); };
        x.assign(dom0[i].begin(), dom0[i].end());
        if (c >= 0) { const uint64_t* h = row_of(2 * var(i, c)); for (size_t k = 0; k < w; k++) x[k] &= ~h[k]; }
        y.assign(x.begin(), x.end());
        vector<int> out;
        if (c >= 0) out.push_back(2 * var(i, c));
        const size_t base = out.size();
        const int lo = i * NC, hi = lo + NC;
        for (size_t p = 0; p < before; p++) {                // earliest literals first
            const int l = trail[p], v = l >> 1;
            if (v < lo || v >= hi || !row[v]) continue;
            const uint64_t *h = row_of(l), flip = l & 1 ? 0 : ~0ull; uint64_t any = 0, left = 0, *a = x.data();
            for (size_t k = 0; k < w; k++) { const uint64_t r = h[k] ^ flip; any |= a[k] & r; a[k] &= ~r; left |= a[k]; }
            if (any) { out.push_back(l ^ 1); if (!left) break; }
        }
        // drop literals made redundant by later ones; rest[j]: paths removed by the literals from j on
        const size_t m = out.size() - base; size_t keep = base;
        rest.resize((m + 1) * w); std::fill(rest.begin() + m * w, rest.end(), 0);
        for (size_t j = m; j-- > 0;) {
            const int l = out[base + j]; const uint64_t *h = row_of(l), flip = l & 1 ? ~0ull : 0, *b = &rest[(j + 1) * w]; uint64_t* a = &rest[j * w];
            for (size_t k = 0; k < w; k++) a[k] = b[k] | (h[k] ^ flip);
        }
        for (size_t j = 0; j < m; j++) {                     // y: paths not removed by the literals kept so far
            const uint64_t* b = rest.data() + (j + 1) * w; uint64_t *a = y.data(), need = 0;
            for (size_t k = 0; k < w; k++) need |= a[k] & ~b[k];
            if (!need) continue;
            const int l = out[base + j]; const uint64_t *h = row_of(l), flip = l & 1 ? ~0ull : 0; out[keep++] = l;
            for (size_t k = 0; k < w; k++) a[k] &= ~(h[k] ^ flip);
        }
        out.resize(keep);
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
            for (int c : wide ? cores[i][pick[i]] : wit[i]) (c >= g.N ? ct[c - g.N] : pt[c]) = 1;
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
                    if (most) {                              // let each net in turn avoid all others strictly
                        for (int i = 0; i < T; i++) { bool bad = false; for (int c : wit[i]) bad |= use[c] > 1; if (bad) witness(i, STRICT, true); }
                        shared = false; for (int i = 0; i < T; i++) for (int c : wit[i]) shared |= use[c] > 1;
                        if (!shared) return 1;
                    }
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
    Problem P; int xm, ym; if (argc > 4) { P.a = atoi(argv[3]); P.b = atoi(argv[4]); if (P.a < 0 || P.a > 3 || P.b < P.a || P.b > 2 * P.a) return 2; }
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
    if (P.a) {                                               // areas of pads: on the board and apart?
        bool bad = false; vector<Direct::Box> pads; Direct D(P, 0);
        for (int i = 0; i < P.T; i++) for (int k = 0; k < 2; k++) { const int x = k ? P.ex[i] : P.sx[i], y = k ? P.ey[i] : P.sy[i]; bad |= x < P.a || y < P.a || x > xm - P.a || y > ym - P.a; pads.push_back(Direct::box(x, y, x, y)); }
        for (int i = 0; i < 2 * P.T; i++) for (int j = 0; j < i; j++) bad |= i / 2 != j / 2 && !D.apart(pads[i], pads[j]);
        if (bad) { printf("{\"result\": \"unsat\", \"t_s\": %.6f, \"stage\": 0}\n", now() - t0); return 0; }
    }
    Direct D(P, P.n <= 4 ? 5000000 : 3000 * P.T);
    if (const int r = P.n > 4 && P.T < 3 ? 0 : D.run(); r > 0 || (r < 0 && P.n <= 4)) {
        printf("{\"result\": \"%s\", \"t_s\": %.6f, \"stage\": 0, \"tests\": %ld", r > 0 ? "sat" : "unsat", now() - t0, D.tests);
        if (r > 0) {
            printf(", \"paths\": [");
            for (int i = 0; i < P.T; i++) {
                const auto& p = D.all[i][D.pick[i]]; printf("%s[", i ? ", " : "");
                const int m = P.sx[i] == P.ex[i] && P.sy[i] == P.ey[i] ? 0 : p.n;
                for (int k = 0; k <= m; k++) printf("%s[%d, %d]", k ? ", " : "", turn ? p.y[k] : p.x[k], turn ? p.x[k] : p.y[k]);
                printf("]");
            }
            printf("]");
        }
        printf("}\n");
        return 0;
    }
    Solver S(P, seed);
    const bool small = P.n <= 5; int stage = 1;
    long most = 10, room = 20000;                             // conflicts and path prefixes per turn, tuned on dense0-199
    int r = S.run(t0 + limit, small ? 0 : most);
    for (; !r && now() < t0 + limit; most *= 4, room *= 4) {
        const int q = S.start_table(small ? 1L << 60 : room, t0 + limit);
        if (q) stage = 2;
        r = q < 0 ? -1 : S.run(t0 + limit, q ? 1L << 60 : S.conflicts + most);
        if (q) break;
    }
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
