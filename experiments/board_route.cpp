// Fast routing of KiCad boards: the path search and price negotiation of
// exact_route.cpp extended to layers, vias, net classes and net weights.
// Finds and shortens solutions; it does not prove anything ("open" != impossible).
//
// Points lie on the routing grid, bends are 45 degrees (free after a via or at
// a branch).  Clearances are exact: for every class an edge between two
// neighbouring points knows how many foreign shapes it would come too close to.
// Shared places are allowed at first and get more expensive every round.
//
// stdin (written by board_engine.py):
//   g nx ny L K hole_hole hole_copper seconds optimize seed
//   L x: price of a mm on this layer (>= 1)
//   K x: half_width clearance via_radius drill_radius
//   nitems, items: net layers fixed_clearance clr r drill cx cy smd n x y ...   (grid origin = 0, mm)
//   nnets, nets: class weight via_cost plane ncomp {nidx idx...}
//   nroutes, routes to start from: net nseg nvia {layer x y x y} {x y}   (may be moved)
// stdout: lines "U net..." (out of reach even if others may be crossed), "T net layer x y x y", "V net x y", "P seconds cost open", "E"
#include <algorithm>
#include <climits>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <queue>
#include <random>
#include <map>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>
using std::vector;
static const int DX[8] = {0, 1, 1, 1, 0, -1, -1, -1}, DY[8] = {1, 1, 0, -1, -1, -1, 0, 1};
static double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
struct P2 { double x, y; };
static double pseg(P2 p, P2 a, P2 b) {
    const double dx = b.x - a.x, dy = b.y - a.y, l = dx * dx + dy * dy;
    const double t = l > 0 ? std::clamp(((p.x - a.x) * dx + (p.y - a.y) * dy) / l, 0., 1.) : 0;
    return std::hypot(p.x - a.x - t * dx, p.y - a.y - t * dy);
}
static double cross(P2 a, P2 b, P2 c) { return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x); }
static double segseg(P2 a, P2 b, P2 c, P2 d) {
    const double p = cross(a, b, c), q = cross(a, b, d), r = cross(c, d, a), s = cross(c, d, b);
    if (((p > 0 && q < 0) || (p < 0 && q > 0)) && ((r > 0 && s < 0) || (r < 0 && s > 0))) return 0;
    return std::min({pseg(a, c, d), pseg(b, c, d), pseg(c, a, b), pseg(d, a, b)});
}
struct Shape {                                               // convex hull grown by r
    vector<P2> h; double r = 0, x0, y0, x1, y1;
    void box() { x0 = y0 = 1e9; x1 = y1 = -1e9; for (P2 p : h) { x0 = std::min(x0, p.x); x1 = std::max(x1, p.x); y0 = std::min(y0, p.y); y1 = std::max(y1, p.y); } }
    void hull() {
        std::sort(h.begin(), h.end(), [](P2 a, P2 b) { return a.x < b.x || (a.x == b.x && a.y < b.y); });
        if (h.size() > 2) {
            vector<P2> k; for (int pass = 0; pass < 2; pass++) { const size_t s = k.size(); for (P2 p : h) { while (k.size() >= s + 2 && cross(k[k.size() - 2], k.back(), p) <= 0) k.pop_back(); k.push_back(p); } k.pop_back(); std::reverse(h.begin(), h.end()); }
            h = k;
        }
        box();
    }
    bool inside(P2 p) const { if (h.size() < 3) return false; for (size_t i = 0; i < h.size(); i++) if (cross(h[i], h[(i + 1) % h.size()], p) < 0) return false; return true; }
    double dist(P2 a, P2 b) const {                          // centre lines only, r not included
        if (h.size() == 1) return pseg(h[0], a, b);
        if (inside(a)) return 0;
        double d = 1e9; const size_t n = h.size() == 2 ? 1 : h.size();
        for (size_t i = 0; i < n; i++) d = std::min(d, segseg(a, b, h[i], h[(i + 1) % h.size()]));
        return d;
    }
};
struct Item { int net; unsigned lay; bool fixedclr, smd; double clr, drill; P2 c; Shape s; };
struct Class { double w, clr, via, drill; };
struct Net { int cls, plane; double weight, via; vector<vector<int>> comp; };
struct Seg { int l, x0, y0, x1, y1; };
struct Route { vector<Seg> seg; vector<std::pair<int, int>> via; vector<int> state; int pieces = 0; double cost = 0; };

static const uint16_t FREE = 0, MANY = 0xFFFF;
static const double EPS = 1e-6;
struct Router {
    double g, hh, hc; int nx, ny, L, K, N; vector<Class> cls; vector<Item> items; vector<Net> nets; std::mt19937 rng;
    // per class: who blocks an edge / a via for good (net + 1, MANY = everybody), and how many routed nets do
    vector<uint16_t> es, vs, eu, vu; vector<Route> route;
    vector<vector<uint32_t>> me, mv; vector<uint32_t> se, sv; uint32_t mt = 0;    // places taken by each net; stamps against counting twice
    struct Node { float g; uint32_t stamp; int from, self; };      // self: state, -1 - state once it is final
    struct Queue {                                           // nearly the smallest key first: shelves of equal width, the last one put there first
        vector<vector<int>> b; vector<int> full; size_t at = 0, n = 0; float scale = 1;       // full: shelves ever used since clear()
        void clear(double width) { for (int i : full) b[i].clear(); full.clear(); at = n = 0; scale = 1 / width; if (b.empty()) b.resize(1 << 18); }
        bool empty() const { return !n; }
        void push(float key, int s) { const size_t i = std::clamp(size_t(key * scale), at, b.size() - 1); if (b[i].empty()) full.push_back(i); b[i].push_back(s); n++; }
        int pop() { while (b[at].empty()) at++; const int s = b[at].back(); b[at].pop_back(); n--; return s; }
    } q;
    struct Guess { float h; uint32_t stamp; };
    struct Work {                                            // what one search needs for itself, one per thread
        vector<Node> node, fine; uint32_t tick = 0;          // fine: one state per direction, only made when needed
        vector<Guess> guess;                                 // per point: distance to the nearest open piece
        vector<int16_t> goal; vector<uint8_t> hold; Queue q; vector<int> left; const uint8_t* fence = nullptr; long most = LONG_MAX; Route* out = nullptr;      // out: where the route goes, if not to route[n]; most: steps of one search before it gives up
    };
    vector<Work> work;
    // All that a step looks at first, side by side: directions closed by fixed copper, directions used by routed nets, price of the past.
    struct Cell { uint8_t shut, use; uint16_t past : 14, viashut : 1, viause : 1; }; vector<Cell> cell;       // per class, layer, point
    vector<int> colsq, rowsq;                                // square column of x, first square of the row of y
    void close(int k, int l, int d, int p) { Cell* c = &cell[(size_t(k) * L + l) * N]; c[p].shut |= 1 << d; c[p + DY[d] * nx + DX[d]].shut |= 1 << (d + 4); }
    void used(size_t i, bool on) {                           // i: eidx()
        const int d = i & 3; const size_t q = i >> 2; Cell &a = cell[q], &b = cell[q + DY[d] * nx + DX[d]];
        if (on) { a.use |= 1 << d; b.use |= 1 << (d + 4); } else { a.use &= ~(1 << d); b.use &= ~(1 << (d + 4)); }
    }
    void learn(int l, int p) { for (int k = 0; k < K; k++) { Cell& c = cell[(size_t(k) * L + l) * N + p]; if (c.past < 16383) c.past++; } }
    size_t eidx(int k, int l, int d, int p) const { return ((size_t(k) * L + l) * N + p) * 4 + d; }     // the edges of a point side by side
    int id(int x, int y) const { return y * nx + x; }
    P2 mm(int x, int y) const { return {x * g, y * g}; }
    void block(uint16_t& v, int net) { v = net < 0 ? MANY : v == FREE || v == net + 1 ? net + 1 : MANY; }
    // f(cell, direction 0..3) for edges, f(cell, -1) for points closer than `need` to the shape
    template <class F> void near(const Shape& s, double need, bool edges, F&& f) {
        const double R = need + s.r;
        const int X0 = std::max(0, int(std::floor((s.x0 - R) / g)) - 1), X1 = std::min(nx - 1, int(std::ceil((s.x1 + R) / g)) + 1);
        const int Y0 = std::max(0, int(std::floor((s.y0 - R) / g)) - 1), Y1 = std::min(ny - 1, int(std::ceil((s.y1 + R) / g)) + 1);
        for (int y = Y0; y <= Y1; y++) {
          int A = X0, B = X1;
          if (s.h.size() == 2 && Y1 - Y0 > 3) {              // a track: only the strip along it, not its whole box
            const P2 p = s.h[0], q = s.h[1]; const double m = R + 1.5 * g, dy = q.y - p.y; double t0 = 0, t1 = 1;
            if (std::abs(dy) > 1e-9) { t0 = (y * g - m - p.y) / dy; t1 = (y * g + m - p.y) / dy; if (t0 > t1) std::swap(t0, t1); t0 = std::max(t0, 0.); t1 = std::min(t1, 1.); if (t0 > t1) continue; }
            const double u = p.x + t0 * (q.x - p.x), v = p.x + t1 * (q.x - p.x);
            A = std::max(A, int(std::floor((std::min(u, v) - m) / g))); B = std::min(B, int(std::ceil((std::max(u, v) + m) / g)));
          }
          for (int x = A; x <= B; x++) {
            const P2 a = mm(x, y);
            if (!edges) { if (s.dist(a, a) < R - EPS) f(id(x, y), -1); continue; }
            if (s.h.size() < 3 && s.dist(a, a) > R + 1.5 * g) continue;
            for (int d = 0; d < 4; d++) { const int u = x + DX[d], v = y + DY[d]; if (u < 0 || v < 0 || u >= nx || v >= ny) continue; if (s.dist(a, mm(u, v)) < R - EPS) f(id(x, y), d); }
          }
        }
    }
    void setup() {
        N = nx * ny; es.assign(size_t(K) * L * 4 * N, 0); eu = es; vs.assign(size_t(K) * N, 0); vu = vs; cell.assign(size_t(K) * L * N, Cell{0, 0, 0, 0, 0}); cut.resize(nets.size()); route.resize(nets.size()); me.resize(nets.size()); mv.resize(nets.size()); se.assign(es.size(), 0); sv.assign(vs.size(), 0);
        for (auto& it : items) for (int k = 0; k < K; k++) {
            const double c = it.fixedclr ? it.clr : std::max(it.clr, cls[k].clr);
            for (int l = 0; l < L; l++) if (it.lay >> l & 1) near(it.s, c + cls[k].w, true, [&](int p, int d) { block(es[eidx(k, l, d, p)], it.net); });
            near(it.s, it.fixedclr ? c + cls[k].via : std::max(c + cls[k].via, cls[k].drill + hc), false, [&](int p, int) { block(vs[size_t(k) * N + p], it.net); });
            if (it.smd) near(it.s, cls[k].via, false, [&](int p, int) { vs[size_t(k) * N + p] = MANY; });             // no via in pad
            if (it.drill > 0) { Shape h; h.h = {it.c}; h.box(); near(h, it.drill + cls[k].drill + hh, false, [&](int p, int) { vs[size_t(k) * N + p] = MANY; }); }
        }
        for (int k = 0; k < K; k++) for (int l = 0; l < L; l++) for (int p = 0; p < N; p++) {
            for (int d = 0; d < 4; d++) { const int x = p % nx + DX[d], y = p / nx + DY[d]; if (x < 0 || y < 0 || x >= nx || y >= ny) es[eidx(k, l, d, p)] = MANY; else if (es[eidx(k, l, d, p)] != FREE) close(k, l, d, p); }
            Cell& c = cell[(size_t(k) * L + l) * N + p]; const int x = p % nx, y = p / nx;
            for (int d = 0; d < 8; d++) if (x + DX[d] < 0 || y + DY[d] < 0 || x + DX[d] >= nx || y + DY[d] >= ny) c.shut |= 1 << d;
            c.viashut = vs[size_t(k) * N + p] != FREE;
        }
        if (work.empty()) work.resize(1);
        for (Work& w : work) { w.node.assign(size_t(L) * N, Node{0, 0, -1, 0}); w.guess.assign(N, Guess{0, 0}); w.goal.assign(size_t(L) * N, -1); w.hold.assign(N, 0); }
    }
    void mark(int n, int sign) {                             // add or remove the route of a net from the use counts
        auto &e = me[n], &v = mv[n];                         // each net counts once per place, whatever the number of its pieces
        if (sign < 0) { for (uint32_t i : e) if (!--eu[i]) used(i, false); for (uint32_t i : v) if (!--vu[i]) for (int l = 0; l < L; l++) cell[(size_t(i / N) * L + l) * N + i % N].viause = 0; e.clear(); v.clear(); return; }
        const Class& c = cls[nets[n].cls]; const Route& r = route[n];
        mt++;
        auto E = [&](size_t i) { if (se[i] != mt) { se[i] = mt; e.push_back(i); if (!eu[i]++) used(i, true); } };
        auto V = [&](size_t i) { if (sv[i] != mt) { sv[i] = mt; v.push_back(i); if (!vu[i]++) for (int l = 0; l < L; l++) cell[(i / N * L + l) * N + i % N].viause = 1; } };
        for (int k = 0; k < K; k++) {
            const double clr = std::max(c.clr, cls[k].clr);
            for (auto& s : r.seg) { Shape h; h.h = {mm(s.x0, s.y0), mm(s.x1, s.y1)}; h.box(); near(h, c.w + clr + cls[k].w, true, [&](int p, int d) { E(eidx(k, s.l, d, p)); }); near(h, c.w + std::max(clr + cls[k].via, hc + cls[k].drill), false, [&](int p, int) { V(size_t(k) * N + p); }); }
            for (auto [x, y] : r.via) {
                Shape h; h.h = {mm(x, y)}; h.box();
                near(h, std::max(c.via + clr, c.drill + hc) + cls[k].w, true, [&](int p, int d) { for (int l = 0; l < L; l++) E(eidx(k, l, d, p)); });
                near(h, std::max({c.via + clr + cls[k].via, c.drill + hc + cls[k].via, c.via + hc + cls[k].drill, c.drill + cls[k].drill + hh}), false, [&](int p, int) { V(size_t(k) * N + p); });
            }
        }
    }
    int shared(int n, bool note) {                          // places where the route is too close to others (its own mark counts 1)
        const Net& t = nets[n]; int bad = 0;
        for (auto& s : route[n].seg) {
            const int d = dir(s.x1 - s.x0, s.y1 - s.y0), len = std::max(std::abs(s.x1 - s.x0), std::abs(s.y1 - s.y0));
            for (int i = 0; i < len; i++) { const int x = s.x0 + i * DX[d], y = s.y0 + i * DY[d]; if (eu[edge(t.cls, s.l, d, x, y)] > 1) { bad++; if (note) { learn(s.l, id(x, y)); learn(s.l, id(x + DX[d], y + DY[d])); } } }
        }
        for (auto [x, y] : route[n].via) if (vu[size_t(t.cls) * N + id(x, y)] > 1) { bad++; if (note) for (int l = 0; l < L; l++) learn(l, id(x, y)); }
        return bad;
    }
    void places(int n) {                                     // "C net layer x y" for the middle of every run of contested places
        const Net& t = nets[n];
        for (auto& s : route[n].seg) {
            const int d = dir(s.x1 - s.x0, s.y1 - s.y0), len = std::max(std::abs(s.x1 - s.x0), std::abs(s.y1 - s.y0)); int run = 0;
            for (int i = 0; i <= len; i++) { const bool b = i < len && eu[edge(t.cls, s.l, d, s.x0 + i * DX[d], s.y0 + i * DY[d])] > 1; if (b) run++; else if (run) { const int m = i - (run + 1) / 2; printf("C %d %d %d %d\n", n, s.l, s.x0 + m * DX[d], s.y0 + m * DY[d]); run = 0; } }
        }
        for (auto [x, y] : route[n].via) if (vu[size_t(t.cls) * N + id(x, y)] > 1) printf("C %d -1 %d %d\n", n, x, y);
    }
    static int dir(int x, int y) { for (int d = 0; d < 8; d++) if ((x > 0) - (x < 0) == DX[d] && (y > 0) - (y < 0) == DY[d]) return d; return 0; }
    size_t edge(int k, int l, int d, int x, int y) const { return d < 4 ? eidx(k, l, d, id(x, y)) : eidx(k, l, d - 4, id(x + DX[d], y + DY[d])); }
    vector<std::pair<int, int>> touch(const vector<int>& comp, int l) {     // grid points on the copper of a piece
        vector<std::pair<int, int>> out;
        for (int i : comp) if (items[i].lay >> l & 1) near(items[i].s, 2 * EPS, false, [&](int p, int) { out.push_back({p, l}); });
        return out;
    }
    // --- rough plan: negotiation on squares of about 1 mm with room for so many tracks and vias ---
    // Its way, widened by a square or more, is where the fine search may go (the corridor of the net).
    int gs = 1, gx = 0, gy = 0, thin = 0; vector<int> square;    // steps per square, squares per row and column, class with the least pitch; square of a point
    vector<float> room, busy, past;                          // per layer, square and direction (0 right, 1 up), then per square for vias
    vector<vector<std::pair<int, float>>> plan; vector<vector<uint8_t>> corridor, core; vector<int> wide;
    double pitch(int k) const { return 2 * cls[k].w + cls[k].clr; }
    void squares() {
        gs = std::max(4, int(std::lround(1.0 / g))); gx = (nx + gs - 1) / gs; gy = (ny + gs - 1) / gs; const int C = gx * gy;
        colsq.resize(nx); rowsq.resize(ny); for (int x = 0; x < nx; x++) colsq[x] = x / gs; for (int y = 0; y < ny; y++) rowsq[y] = y / gs * gx;
        square.resize(N); for (int p = 0; p < N; p++) square[p] = p / nx / gs * gx + p % nx / gs;
        for (const Net& t : nets) if (pitch(t.cls) < pitch(thin)) thin = t.cls;
        room.assign(size_t(2) * L * C + C, 0); busy = past = room;
        const double a = g / pitch(thin), v = g * g / std::pow(2 * cls[thin].via + cls[thin].clr, 2);
        for (int p = 0; p < N; p++) {
            const int c = square[p], x = p % nx, y = p / nx;
            for (int l = 0; l < L; l++) {
                if (x % gs == gs - 1 && es[eidx(thin, l, 2, p)] == FREE) room[(size_t(l) * C + c) * 2] += a;
                if (y % gs == gs - 1 && es[eidx(thin, l, 0, p)] == FREE) room[(size_t(l) * C + c) * 2 + 1] += a;
            }
            if (vs[size_t(thin) * N + p] == FREE) room[size_t(2) * L * C + c] += v;
        }
        plan.resize(nets.size()); wide.assign(nets.size(), 1); corridor.resize(nets.size()); core.resize(nets.size());
    }
    template <class F> void borders(int l, int c, int e, F&& f) const {        // borders crossed by a step from square c in direction e
        const int C = gx * gy, dx = DX[e], dy = DY[e];
        auto right = [&](int c, int d) { return (l * C + (d > 0 ? c : c - 1)) * 2; }; auto up = [&](int c, int d) { return (l * C + (d > 0 ? c : c - gx)) * 2 + 1; };
        if (!dy) f(right(c, dx), 1.f); else if (!dx) f(up(c, dy), 1.f);
        else { f(right(c, dx), .5f); f(right(c + dy * gx, dx), .5f); f(up(c, dy), .5f); f(up(c + dx, dy), .5f); }
    }
    double overflow() const { double o = 0; for (size_t i = 0; i < room.size(); i++) o += std::max(0.f, busy[i] - room[i]); return o; }
    void rough(int n, double press) {                        // cheapest way over the squares, joining one piece after the other
        static vector<float> dist; static vector<int> from, stamp; static int turn = 0; static vector<int8_t> goal;
        const Net& t = nets[n]; const int C = gx * gy; const float need = pitch(t.cls) / pitch(thin), step = gs * g; auto& out = plan[n]; out.clear();
        dist.resize(size_t(L) * C); from.resize(size_t(L) * C); stamp.resize(size_t(L) * C);
        vector<vector<int>> at(t.comp.size()); for (size_t j = 0; j < at.size(); j++) { for (int l = 0; l < L; l++) for (auto [p, m] : touch(t.comp[j], l)) at[j].push_back(l * C + square[p]); std::sort(at[j].begin(), at[j].end()); at[j].erase(std::unique(at[j].begin(), at[j].end()), at[j].end()); }
        auto price = [&](int i, float w) { const float o = busy[i] + need * w - room[i]; return w * past[i] + (o > 0 ? press * o / need : 0) * step + (o > -1 ? 0.3f * w * step : 0); };
        auto use = [&](int i, float w) { busy[i] += need * w; out.push_back({i, need * w}); };
        auto& way = core[n]; way.assign(C, 0); vector<int> tree = at[0]; vector<char> open(at.size(), 1); open[0] = 0; size_t left = at.size() - 1; for (int q : at[0]) way[q % C] = 1;
        while (left) {
            turn++; goal.assign(size_t(L) * C, 0); for (size_t j = 0; j < at.size(); j++) if (open[j]) for (int q : at[j]) goal[q] = 1;
            q.clear(0.05 * step);
            struct Box { int x0, y0, x1, y1; }; vector<Box> box; for (size_t j = 0; j < at.size(); j++) if (open[j]) { Box o{gx, gy, -1, -1}; for (int s : at[j]) { const int x = s % C % gx, y = s % C / gx; o = {std::min(o.x0, x), std::min(o.y0, y), std::max(o.x1, x), std::max(o.y1, y)}; } box.push_back(o); }
            auto far = [&](int s) { const int x = s % C % gx, y = s % C / gx; float m = 1e9; for (const Box& o : box) { const int dx = std::max({0, o.x0 - x, x - o.x1}), dy = std::max({0, o.y0 - y, y - o.y1}); m = std::min(m, std::max(dx, dy) + 0.4142f * std::min(dx, dy)); } return m * step; };
            auto relax = [&](int s, float d, int f) { if (stamp[s] == turn && d >= dist[s]) return; stamp[s] = turn; dist[s] = d; from[s] = f; q.push(d + far(s), s); };
            for (int s : tree) relax(s, 0, -1);
            vector<char> done(size_t(L) * C, 0); int end = -1;
            while (!q.empty()) {
                const int s = q.pop(); if (done[s]) continue;
                done[s] = 1; if (goal[s]) { end = s; break; }
                const int l = s / C, c = s % C, x = c % gx, y = c / gx; const float d = dist[s];
                for (int e = 0; e < 8; e++) { const int u = x + DX[e], v = y + DY[e]; if (u < 0 || v < 0 || u >= gx || v >= gy) continue; float p = (e & 1 ? 1.4142f : 1.f) * step; borders(l, c, e, [&](int i, float w) { p += price(i, w); }); relax(l * C + v * gx + u, d + p, s); }
                const int i = 2 * L * C + c; const float o = busy[i] + 1 - room[i], p = t.via + past[i] + (o > 0 ? press * o * step : 0);
                for (int m = 0; m < L; m++) if (m != l) relax(m * C + c, d + p, s);
            }
            if (end < 0) break;
            for (int s = end; s >= 0; s = from[s]) {
                tree.push_back(s); way[s % C] = 1; const int f = from[s]; if (f < 0) break;
                if (f % C == s % C) { const int i = 2 * L * C + s % C; busy[i] += 1; out.push_back({i, 1}); }
                else { const int dx = s % C % gx - f % C % gx, dy = s % C / gx - f % C / gx; borders(f / C, f % C, dir(dx, dy), use); }
            }
            for (size_t j = 0; j < at.size(); j++) if (open[j] && std::binary_search(at[j].begin(), at[j].end(), end)) { open[j] = 0; left--; for (int q : at[j]) { tree.push_back(q); way[q % C] = 1; } }
        }
    }
    void corridor_of(int n) {                                // squares of the plan and those up to wide[n] away
        auto& a = corridor[n]; a.assign(gx * gy, 0); const int w = wide[n];
        for (int c = 0; c < gx * gy; c++) if (core[n][c]) for (int y = std::max(0, c / gx - w); y <= std::min(gy - 1, c / gx + w); y++) for (int x = std::max(0, c % gx - w); x <= std::min(gx - 1, c % gx + w); x++) a[y * gx + x] = 1;
    }
    void survey(int rounds) {
        squares(); vector<int> todo; for (size_t n = 0; n < nets.size(); n++) if (!nets[n].plane && nets[n].comp.size() > 1) todo.push_back(n);
        const double t0 = now(); double press = 0.5; int r = 0;
        for (int n : todo) rough(n, press);
        for (; r < rounds && overflow() > 0; r++) {
            press = std::min(press * 1.4, 30.); for (size_t i = 0; i < room.size(); i++) if (busy[i] > room[i] + 1e-3) past[i] += 0.5f * gs * g * std::min(3.f, busy[i] - room[i]);
            std::shuffle(todo.begin(), todo.end(), rng);
            for (int n : todo) { bool bad = false; for (auto [i, w] : plan[n]) if (busy[i] > room[i] + 1e-3) { bad = true; break; } if (!bad) continue; for (auto [i, w] : plan[n]) busy[i] -= w; rough(n, press); }
        }
        for (int n : todo) corridor_of(n);
        fprintf(stderr, "plan: %d x %d squares, overflow %.1f after %d rounds, %.1f s\n", gx, gy, overflow(), r, now() - t0);
    }
    // First with one state per point (the direction of its cheapest way, 9 times
    // less memory), then, if a piece is out of reach, with one per direction.
    std::mutex rare;
    bool path(int n, double press, double lim, int thread = 0, bool keep = false, bool quick = false) {
        Work& w = work[thread]; Route& mine = w.out ? *w.out : route[n]; if (!keep) mine = Route();
        const Route old = mine; w.most = quick ? 60000 : LONG_MAX;
        if (!corridor.empty() && !corridor[n].empty() && fights[n] < LEAD) { w.fence = corridor[n].data(); const bool ok = search<true>(n, press, lim, w); w.fence = nullptr; if (ok) return std::find(cut[n].begin(), cut[n].end(), 1) == cut[n].end(); mine = old; }      // a pad that is shut in stays open
        bool ok = search<true>(n, press, lim, w);
        if (!ok && !quick) {
            mine = Route(); std::lock_guard<std::mutex> one(rare);           // much memory: not several at a time
            if (cut[n].empty()) enclosed(n);
            bool all = true; for (int c : w.left) all &= cut[n][c];
            if (!all) { std::swap(w.fine, spare); if (w.fine.empty()) w.fine.assign(size_t(L) * N * 9, Node{0, 0, -1, 0}); w.tick = std::max(w.tick, spare_tick); ok = search<false>(n, press, lim, w); spare_tick = w.tick; std::swap(w.fine, spare); } else ok = true;
        }
        for (char c : cut[n]) ok &= !c;
        return ok;
    }
    vector<Node> spare; uint32_t spare_tick = 0;
    // Pieces that fixed copper and the board edge cut off for good (whatever the other routes do) are found once and left out from then on.
    vector<vector<char>> cut;              // per net and piece
    void enclosed(int n) {
        const Net& t = nets[n]; const int k = t.cls; cut[n].assign(t.comp.size(), 0);
        vector<vector<int>> at(t.comp.size()); vector<int> owner(size_t(L) * N, -1), stack; vector<char> seen(size_t(L) * N, 0), met(t.comp.size(), 0);
        std::multimap<int, int> more;                        // points on several pieces
        for (size_t c = 0; c < t.comp.size(); c++) for (int l = 0; l < L; l++) for (auto [p, m] : touch(t.comp[c], l)) { const int q = l * N + p; at[c].push_back(q); if (owner[q] < 0) owner[q] = c; else more.insert({q, c}); }
        auto visit = [&](int q) { if (!seen[q]) { seen[q] = 1; stack.push_back(q); } };
        auto meet = [&](int c) { if (!met[c]) { met[c] = 1; for (int q : at[c]) visit(q); } };
        auto flood = [&](bool via) {                         // true: got to a place for a via
            while (!stack.empty()) {
                const int q = stack.back(), p = q % N, l = q / N, x = p % nx, y = p / nx; stack.pop_back();
                const bool open = vs[size_t(k) * N + p] == FREE || vs[size_t(k) * N + p] == n0(n) + 1;
                if (via && open) return true;
                if (!via && owner[q] >= 0) { meet(owner[q]); for (auto [a, b] = more.equal_range(q); a != b; ++a) meet(a->second); }
                if (open) for (int m = 0; m < L; m++) visit(m * N + p);
                for (int e = 0; e < 8; e++) { const int u = x + DX[e], v = y + DY[e]; if (u < 0 || v < 0 || u >= nx || v >= ny) continue; const auto b = es[edge(k, l, e, x, y)]; if (b == FREE || b == n0(n) + 1) visit(l * N + id(u, v)); }
            }
            return false;
        };
        if (!t.plane) { meet(0); flood(false); for (size_t c = 0; c < met.size(); c++) cut[n][c] = !met[c]; return; }
        for (size_t c = 0; c < at.size(); c++) { std::fill(seen.begin(), seen.end(), 0); stack.clear(); for (int q : at[c]) visit(q); cut[n][c] = !flood(true); }
    }
    // Take only the contested parts out of a route, and what then leads nowhere; path() joins the rest again.
    void trim(int n) {
        const Net& t = nets[n]; Route& r = route[n]; const int k = t.cls;
        std::unordered_set<long> edges; std::unordered_map<int, vector<long>> at; std::unordered_set<int> vias, pads;      // edge: (layer * N + point) * 4 + direction; at: edges of a node
        for (auto [x, y] : r.via) if (vu[size_t(k) * N + id(x, y)] <= 1) vias.insert(id(x, y));
        auto node = [&](int q) { return vias.count(q % N) ? -1 - q % N : q; };                                           // a via is one node on all layers
        const int hop[4] = {nx, nx + 1, 1, 1 - nx};
        for (auto& s : r.seg) {
            int d = dir(s.x1 - s.x0, s.y1 - s.y0), x = s.x0, y = s.y0; const int len = std::max(std::abs(s.x1 - s.x0), std::abs(s.y1 - s.y0));
            if (d >= 4) { d -= 4; x = s.x1; y = s.y1; }
            for (int i = 0; i < len; i++) { const int p = id(x, y) + i * hop[d]; if (eu[eidx(k, s.l, d, p)] <= 1) edges.insert((long(s.l) * N + p) * 4 + d); }
        }
        auto ends = [&](long e) { const int q = e / 4; return std::pair<int, int>{node(q), node(q + hop[e & 3])}; };
        for (long e : edges) { auto [a, b] = ends(e); at[a].push_back(e); at[b].push_back(e); }
        for (auto& c : t.comp) for (int l = 0; l < L; l++) for (auto [p, m] : touch(c, l)) pads.insert(node(m * N + p));
        vector<int> loose; for (auto& [q, v] : at) if (v.size() == 1 && !pads.count(q)) loose.push_back(q);
        while (!loose.empty()) {
            const int q = loose.back(); loose.pop_back(); auto& v = at[q]; if (v.size() != 1 || pads.count(q)) continue;
            const long e = v[0]; v.clear(); edges.erase(e); auto [a, b] = ends(e); const int o = a == q ? b : a; auto& w = at[o]; w.erase(std::find(w.begin(), w.end(), e)); if (w.size() == 1) loose.push_back(o);
        }
        r = Route(); for (int p : vias) if (auto i = at.find(-1 - p); i != at.end() && !i->second.empty()) r.via.push_back({p % nx, p / nx});
        std::sort(r.via.begin(), r.via.end()); vector<long> all(edges.begin(), edges.end()); std::sort(all.begin(), all.end());
        for (long e : all) {
            const long h = 4L * hop[e & 3]; if (edges.count(e - h)) continue;
            int len = 1; while (edges.count(e + len * h)) len++;
            const int q = e / 4, p = q % N, z = p + len * hop[e & 3]; r.seg.push_back({q / N, p % nx, p / nx, z % nx, z / nx});
        }
    }
    struct Piece { vector<int> comps; vector<std::pair<int, int>> at; };     // pads joined by what is left of the route, and all points on it
    vector<Piece> pieces(int n, const Route& r) {
        const Net& t = nets[n]; vector<Piece> all;
        for (size_t c = 0; c < t.comp.size(); c++) { all.push_back({{int(c)}, {}}); for (int l = 0; l < L; l++) for (auto q : touch(t.comp[c], l)) all.back().at.push_back(q); }
        if (r.seg.empty() && r.via.empty()) return all;
        for (auto& s : r.seg) { all.push_back({}); const int d = dir(s.x1 - s.x0, s.y1 - s.y0), len = std::max(std::abs(s.x1 - s.x0), std::abs(s.y1 - s.y0)); for (int i = 0; i <= len; i++) all.back().at.push_back({id(s.x0 + i * DX[d], s.y0 + i * DY[d]), s.l}); }
        for (auto [x, y] : r.via) { all.push_back({}); for (int l = 0; l < L; l++) all.back().at.push_back({id(x, y), l}); }
        vector<int> up(all.size()); for (size_t i = 0; i < up.size(); i++) up[i] = i;
        auto root = [&](int i) { while (up[i] != i) i = up[i] = up[up[i]]; return i; };
        std::unordered_map<long, int> first; for (size_t i = 0; i < all.size(); i++) for (auto [p, l] : all[i].at) { auto [o, fresh] = first.insert({long(l) * N + p, int(i)}); if (!fresh) { const int a = root(o->second), b = root(i); up[std::max(a, b)] = std::min(a, b); } }
        vector<Piece> out; vector<int> where(all.size(), -1);
        for (size_t i = 0; i < all.size(); i++) { const int q = root(i); if (where[q] < 0) { where[q] = out.size(); out.push_back({}); } Piece& o = out[where[q]]; o.comps.insert(o.comps.end(), all[i].comps.begin(), all[i].comps.end()); o.at.insert(o.at.end(), all[i].at.begin(), all[i].at.end()); }
        std::erase_if(out, [](const Piece& o) { return o.comps.empty(); });
        std::stable_sort(out.begin(), out.end(), [](const Piece& a, const Piece& b) { return a.at.size() < b.at.size(); });       // from the smallest one to the others
        return out;
    }
    // Connect all pieces of the net; false if some piece cannot be reached at all.
    template <bool few> bool search(int n, double press, double lim, Work& w) {
        auto& node = few ? w.node : w.fine; auto& tick = w.tick; auto &goal = w.goal; auto& hold = w.hold; auto& q = w.q; auto& left = w.left; auto& guess = w.guess; const uint8_t* fence = w.fence;
        auto key = [](int s) { return few ? s / 9 : s; };
        Net& t = nets[n]; Route& r = w.out ? *w.out : route[n]; const int k = t.cls; if (t.plane) r = Route();
        const double unit = g * t.weight, viac = t.via * t.weight, turn = 0.15 * unit;
        vector<Piece> piece; if (!t.plane) piece = pieces(n, r); else for (size_t c = 0; c < t.comp.size(); c++) { piece.push_back({{int(c)}, {}}); for (int l = 0; l < L; l++) for (auto q : touch(t.comp[c], l)) piece.back().at.push_back(q); }
        vector<int> todo; for (size_t c = 0; c < piece.size(); c++) { bool in = cut[n].empty(); if (!in) for (int q : piece[c].comps) in |= !cut[n][q]; if (in) todo.push_back(c); else r.pieces++; }
        left.clear(); if (todo.empty()) return true;
        vector<std::pair<int, int>> tree; bool ok = true;
        if (!t.plane) { tree = piece[todo[0]].at; todo.erase(todo.begin()); }
        vector<int> aims, held;                              // entries of goal and hold to clear again
        struct Clean { vector<int16_t>& g; vector<uint8_t>& h; vector<int>&a, &b; ~Clean() { for (int i : a) g[i] = -1; for (int i : b) h[i] = 0; } } clean{goal, hold, aims, held};      // hold: own vias of this route, hole distance
        const Cell* cells = &cell[size_t(k) * L * N]; const uint16_t own = n0(n) + 1;
        auto drilled = [&](int x, int y) { Shape o; o.h = {mm(x, y)}; o.box(); near(o, 2 * cls[k].drill + hh, false, [&](int p, int) { hold[p] = 1; held.push_back(p); }); };
        for (auto [x, y] : r.via) drilled(x, y);             // of the part that was kept
        while (!todo.empty()) {
            // from the tree to the nearest open piece; plane nets: from each pad to a via
            for (int i : aims) goal[i] = -1;
            aims.clear();
            struct Box { int x0, y0, x1, y1; }; vector<Box> box(todo.size(), {nx, ny, -1, -1});
            vector<std::pair<int, int>> src = tree;
            if (t.plane) src = piece[todo.back()].at;
            else for (size_t j = 0; j < todo.size(); j++) for (auto [p, l] : piece[todo[j]].at) {
                goal[size_t(l) * N + p] = j; aims.push_back(l * N + p); Box& b = box[j]; b = {std::min(b.x0, p % nx), std::min(b.y0, p / nx), std::max(b.x1, p % nx), std::max(b.y1, p / nx)};
            }
            auto h = [&](int x, int y) {
                if (t.plane) return 0.f;
                Guess& u = guess[id(x, y)]; if (u.stamp == tick) return u.h;
                double m = 1e9;                              // the nearest open piece
                for (const Box& b : box) { const int dx = std::max({0, b.x0 - x, x - b.x1}), dy = std::max({0, b.y0 - y, y - b.y1}); m = std::min(m, std::max(dx, dy) + 0.41421356 * std::min(dx, dy)); }
                u = {float(m * unit), tick}; return u.h;
            };
            tick++;
            q.clear(SHELF * unit);
            auto relax = [&](int s, double c, int f) {
                Node& o = node[key(s)];
                if (o.stamp == tick && (o.self < 0 || c >= o.g - 1e-6)) return;
                o = {float(c), tick, f, s};
                const int p = s / 9 % N; q.push(float(c + h(p % nx, p / nx)), s);
            };
            for (auto [p, l] : src) relax((l * N + p) * 9 + 8, 0, -1);
            int end = -1, found = -1; long steps = 0;
            while (!q.empty()) {
                const int s = q.pop();
                Node& o = node[key(s)];
                if (o.self != s) continue;
                o.self = -1 - s; if (++steps > w.most) break;
                const int d = s % 9, p = s / 9 % N, l = s / 9 / N, x = p % nx, y = p / nx, back = o.from; const double c = o.g;
                if (t.plane) { if (d == 8 && back >= 0 && back / 9 / N != l) { end = s; break; } }
                else if (goal[size_t(l) * N + p] >= 0) { end = s; found = goal[size_t(l) * N + p]; break; }
                const Cell* here = &cells[size_t(l) * N + p]; const Cell now_ = *here;
                for (int e = 0; e < 8; e++) {
                    if (d < 8 && e != d && e != ((d + 1) & 7) && e != ((d + 7) & 7)) continue;
                    const int u = x + DX[e], v = y + DY[e];
                    if (now_.shut >> e & 1) { if (u < 0 || v < 0 || u >= nx || v >= ny || es[edge(k, l, e, x, y)] != own) continue; }
                    if (fence && !fence[rowsq[v] + colsq[u]]) continue;
                    const int use = now_.use >> e & 1 ? eu[edge(k, l, e, x, y)] : 0; if (use && press >= lim) continue;
                    relax((l * N + id(u, v)) * 9 + e, c + (e & 1 ? 1.41421356 : 1) * unit * price[l] + (d < 8 && e != d ? turn : 0) + (use ? press * use * g : 0) + here[DY[e] * nx + DX[e]].past * hprice * g, s);
                }
                if (back >= 0 && back / 9 / N == l && (!now_.viashut || vs[size_t(k) * N + p] == own) && !hold[p]) {
                    const int use = now_.viause ? vu[size_t(k) * N + p] : 0; if (use && press >= lim) continue;
                    for (int m = 0; m < L; m++) if (m != l) relax((m * N + p) * 9 + 8, c + viac + use * press * 4 * g, s);
                }
            }
            if (end < 0) { ok = false; r.pieces++; if (t.plane) { left.push_back(piece[todo.back()].comps[0]); todo.pop_back(); continue; } for (int j : todo) left.insert(left.end(), piece[j].comps.begin(), piece[j].comps.end()); return false; }
            r.cost += node[key(end)].g;
            // back along the parents: straight runs become one segment
            vector<int> st; for (int s = end; s >= 0; s = node[key(s)].from) st.push_back(s);
            std::reverse(st.begin(), st.end());
            for (size_t i = 1; i < st.size(); i++) {
                const int a = st[i - 1] / 9, b = st[i] / 9, pa = a % N, pb = b % N;
                if (pa == pb) { r.via.push_back({pa % nx, pa / nx}); drilled(pa % nx, pa / nx); continue; }
                Seg sg{a / N, pa % nx, pa / nx, pb % nx, pb / nx};
                if (!r.seg.empty() && i > 1 && st[i - 1] / 9 % N != st[i - 2] / 9 % N) { Seg& o = r.seg.back(); if (dir(o.x1 - o.x0, o.y1 - o.y0) == dir(sg.x1 - sg.x0, sg.y1 - sg.y0)) { o.x1 = sg.x1; o.y1 = sg.y1; goto next; } }
                r.seg.push_back(sg);
                next:;
            }
            if (t.plane) todo.pop_back();
            else {
                for (int s : st) tree.push_back({s / 9 % N, s / 9 / N});
                tree.insert(tree.end(), piece[todo[found]].at.begin(), piece[todo[found]].at.end());
                todo.erase(todo.begin() + found);
            }
        }
        std::sort(r.via.begin(), r.via.end()); r.via.erase(std::unique(r.via.begin(), r.via.end()), r.via.end());
        return ok;
    }
    vector<double> price;                                    // per layer
    vector<char> given;                                      // nets with a route to start from
    vector<int> real; int n0(int n) const { return real[n]; }
    double hprice = 0; const int stall = getenv("STALL") ? atoi(getenv("STALL")) : 10;      // stop negotiating after so many rounds without progress, see rescue()
    double length(int n) const { double s = 0; for (auto& e : route[n].seg) { const int a = std::abs(e.x1 - e.x0), b = std::abs(e.y1 - e.y0); s += (std::max(a, b) + 0.41421356 * std::min(a, b)) * g * price[e.l]; } return nets[n].weight * (s + nets[n].via * route[n].via.size()); }
    double total() const { double s = 0; for (size_t n = 0; n < nets.size(); n++) s += length(n); return s; }
    void print(double t0, const vector<Route>& r, const vector<int>& open, double cost) {
        for (size_t n = 0; n < nets.size(); n++) { for (auto& s : r[n].seg) printf("T %zu %d %d %d %d %d\n", n, s.l, s.x0, s.y0, s.x1, s.y1); for (auto [x, y] : r[n].via) printf("V %zu %d %d\n", n, x, y); }
        for (int n : open) printf("O %d\n", n);
        printf("P %.3f %.3f %zu\n", now() - t0, cost, open.size()); fflush(stdout);
    }
    vector<int> fights; static constexpr int LEAD = 5;      // conflicts of a net so far; the plan binds it only for the first few
    vector<uint8_t> around(int n) const {                    // squares of the present route and their neighbours
        vector<uint8_t> m(gx * gy, 0);
        auto put = [&](int x, int y) { const int a = x / gs, b = y / gs; for (int v = std::max(0, b - 1); v <= std::min(gy - 1, b + 1); v++) for (int u = std::max(0, a - 1); u <= std::min(gx - 1, a + 1); u++) m[v * gx + u] = 1; };
        for (auto& s : route[n].seg) {
            const int len = std::max(std::abs(s.x1 - s.x0), std::abs(s.y1 - s.y0)), d = dir(s.x1 - s.x0, s.y1 - s.y0);
            for (int i = 0; i <= len; i += gs) put(s.x0 + i * DX[d], s.y0 + i * DY[d]);
            put(s.x1, s.y1);
        }
        return m;
    }
    static constexpr size_t BATCH = 16; static constexpr double SHELF = 0.25;
    template <class F> void together(const vector<int>& jobs, F&& f) {
        const int T = std::min(work.size(), jobs.size()); std::atomic<size_t> next{0}; vector<std::thread> ts;
        auto go = [&](int t) { for (size_t i; (i = next++) < jobs.size();) f(jobs[i], t); };
        for (int t = 1; t < T; t++) ts.emplace_back(go, t);
        go(0);
        for (auto& t : ts) t.join();
    }
    // A legal board with open nets: lay one of them across others, lay those again without any conflict,
    // and keep it if no more nets are open than before. Contested places get dearer, so it does not repeat itself.
    int rescue(vector<int>& open, double end, double t0) {     // number of nets that are out of reach whatever is moved
        const int M = nets.size(); vector<int> hopeless; long tries = 0, last = 0; const size_t first = open.size();
        for (Cell& c : cell) c.past = 0;
        hprice = 0.3; long fade = 0;
        for (int o : open) if (cut[o].empty()) enclosed(o);     // not by several threads at once
        while (!open.empty() && now() < end && tries - last < std::min<long>(600, 100 + 50 * open.size())) {
            if (tries - fade >= 60) { fade = tries; for (Cell& c : cell) c.past /= 2; }      // else every search floods the board
            // up to 8 open nets look for a way on the same board at once (this takes most of the time), then one after the other is tried
            std::shuffle(open.begin(), open.end(), rng); constexpr int T = 8; const vector<int> nets_now(open.begin(), open.begin() + std::min<size_t>(T, open.size()));
            struct Try { int o; double press; Route way; bool ok; }; vector<Try> tr; vector<int> all;
            for (int i = 0; i < T; i++) { const int o = nets_now[i % nets_now.size()]; const double press = 1 << rng() % 6; tr.push_back({o, press, press < 20 ? route[o] : Route(), false}); all.push_back(i); }
            for (int o : nets_now) mark(o, -1);
            together(all, [&](int i, int thread) { work[thread].out = &tr[i].way; tr[i].ok = path(tr[i].o, tr[i].press, 1e9, thread, true); work[thread].out = nullptr; });
            for (int o : nets_now) mark(o, 1);
            for (int i = 0; i < T && now() < end; i++) {
                const int o = tr[i].o; if (std::find(open.begin(), open.end(), o) == open.end()) continue;       // completed on the way
                tries++;
                if (!tr[i].ok) { hopeless.push_back(o); std::erase(open, o); continue; }
                vector<std::pair<int, Route>> undo{{o, route[o]}}; mark(o, -1); route[o] = tr[i].way; mark(o, 1);
                shared(o, true); vector<int> hit, lost;
                for (int m = 0; m < M; m++) if (m != o && shared(m, false)) hit.push_back(m);
                const bool many = hit.size() > 12;           // too many to be worth it
                if (!many) {
                    std::shuffle(hit.begin(), hit.end(), rng); vector<char> keep(M, 0);
                    for (int m : hit) { undo.push_back({m, route[m]}); keep[m] = !nets[m].plane && nets[m].comp.size() > 2; if (keep[m]) trim(m); }
                    for (int m : hit) mark(m, -1);
                    for (int m : hit) if (!keep[m]) route[m] = Route();
                    for (int m : hit) if (keep[m]) mark(m, 1);
                    for (int m : hit) {
                        if (keep[m]) mark(m, -1);
                        if (!path(m, 1, 0, 0, true, true)) lost.push_back(m);      // the part that fits stays
                        mark(m, 1);
                    }
                }
                vector<int> after = open; std::erase(after, o);      // open nets keep a part of their route, so they can be hit, too
                for (int m : hit) {
                    const bool gone = std::find(lost.begin(), lost.end(), m) != lost.end(), in = std::find(after.begin(), after.end(), m) != after.end();
                    if (gone && !in) after.push_back(m); else if (!gone && in) std::erase(after, m);
                }
                if (!many && after.size() <= open.size()) {
                    if (after.size() < open.size()) last = tries, fprintf(stderr, "rescue: %zu open after %ld tries, %.1f s\n", after.size(), tries, now() - t0);
                    open = after;
                } else for (size_t u = undo.size(); u-- > 0;) { mark(undo[u].first, -1); route[undo[u].first] = undo[u].second; mark(undo[u].first, 1); }
            }
        }
        fprintf(stderr, "rescue: %zu -> %zu open, %ld tries, %.1f s\n", first, open.size() + hopeless.size(), tries, now() - t0);
        open.insert(open.end(), hopeless.begin(), hopeless.end()); for (Cell& c : cell) c.past = 0; hprice = 0; return hopeless.size();
    }
    double born = 0;                                         // start of the program: reading and setup belong to the time limit
    void run(double seconds, double optimize) {
        fprintf(stderr, "setup %.1f s\n", now() - born);
        const double t0 = born; const int M = nets.size(); fights.assign(M, 0); double press = 1, best = 1e18; vector<int> order(M), fails(M);
        for (int i = 0; i < M; i++) order[i] = i;
        std::sort(order.begin(), order.end(), [&](int a, int b) { return nets[a].plane != nets[b].plane ? nets[a].plane > nets[b].plane : nets[a].weight > nets[b].weight; });
        bool any = false; for (char c : given) any |= c;
        if (!any && !getenv("NOPLAN")) survey(30);
        for (int n : order) { if (given[n]) fails[n] = 0; else fails[n] = !path(n, press, 1e9); mark(n, 1); }
        vector<int> open; vector<Route> kept; vector<int> left;                       // best legal board so far and its open nets
        for (int again = 0;; again++) {
        size_t fewest = M + 1; int since = 0; press = again ? 20 : 1; hprice = 0;
        for (int round = 0; now() - t0 < seconds; round++) {
            vector<int> bad; for (int n = 0; n < M; n++) if (shared(n, true)) { bad.push_back(n); fights[n]++; }
            size_t open = 0; for (int f : fails) open += f;
            if (!again && !round && open) { printf("U"); for (int n = 0; n < M; n++) if (fails[n]) printf(" %d", n); puts(""); fflush(stdout); }     // out of reach even with all others passable: grid too coarse, or impossible
            if (bad.empty() || (stall && round - since > (bad.size() <= 8 ? stall / 4 : stall))) {
                if (!bad.empty()) fprintf(stderr, "gave up in round %d: %zu in conflict, %.1f s\n", round, bad.size(), now() - t0);
                break;
            }
            if (round % 10 == 0) fprintf(stderr, "round %d: %zu in conflict, %zu unreachable, %.1f s\n", round, bad.size(), open, now() - t0);
            press = std::min(press * 1.3, 200.);
            // the same few nets push each other to and fro: let the past count more
            if (bad.size() < fewest) { fewest = bad.size(); since = round; }
            hprice = 0.5 * std::pow(1.25, std::clamp(round - since - 5, 0, 6));
            std::shuffle(bad.begin(), bad.end(), rng);
            if (!corridor.empty() && round % 4 == 3) for (int n : bad) if (!corridor[n].empty() && wide[n] < 8) { wide[n]++; corridor_of(n); }
            // nets whose present routes lie apart are searched at the same time; the result does not depend on the number of threads
            std::map<int, vector<uint8_t>> area; for (int n : bad) area[n] = around(n);
            while (!bad.empty()) {
                vector<int> batch, rest; vector<uint8_t> taken(gx * gy, 0);
                for (int n : bad) {
                    if (batch.size() >= BATCH) { rest.push_back(n); continue; }
                    const auto& m = area[n]; bool apart = true; for (size_t c = 0; c < taken.size() && apart; c++) apart = !(taken[c] & m[c]);
                    if (!apart) { rest.push_back(n); continue; }
                    if (!shared(n, false)) continue;
                    batch.push_back(n); for (size_t c = 0; c < taken.size(); c++) taken[c] |= m[c];
                }
                vector<char> part(M, 0); for (int n : batch) if (!nets[n].plane && nets[n].comp.size() > 2 && rng() % 8) { trim(n); part[n] = 1; }
                for (int n : batch) mark(n, -1);
                together(batch, [&](int n, int thread) { fails[n] = !path(n, press, 1e9, thread, part[n]); });
                for (int n : batch) mark(n, 1);
                bad = rest;
            }
        }
        if (!again) for (int n = 0; n < M; n++) if (shared(n, false)) places(n);
        // without agreement: drop nets until the rest fits, then put back what still fits
        open.clear(); for (Cell& c : cell) c.past = 0; hprice = 0;
        while (true) { int w = -1, most = 0; for (int n = 0; n < M; n++) if (int b = shared(n, false); b > most) { most = b; w = n; } if (w < 0) break; if (nets[w].plane) route[w] = Route(); else trim(w); mark(w, -1); mark(w, 1); fails[w] = 1; }      // what is not contested stays
        for (int n = 0; n < M; n++) if (fails[n]) { mark(n, -1); if (now() - t0 < seconds && path(n, 1, 0, 0, true, true)) fails[n] = 0; else open.push_back(n); mark(n, 1); }
        for (int n = 0; n < M; n++) if (route[n].seg.empty() && fails[n] == 0 && nets[n].comp.size() > 1) open.push_back(n);
        if (!open.empty() && (!again || open.size() < left.size())) print(t0, route, open, total());
        const int gone = rescue(open, t0 + seconds, t0);
        if (!again || open.size() < left.size()) { left = open; kept = route; print(t0, route, open, total()); }
        if (left.empty() || now() - t0 > seconds || int(open.size()) <= gone) break;
        if (open.size() > left.size() + 2) { for (int n = 0; n < M; n++) mark(n, -1); route = kept; open = left; for (int n = 0; n < M; n++) mark(n, 1); std::fill(fails.begin(), fails.end(), 0); }      // lost its way: back to the best
        // stuck: from this board, with the open nets laid across the others, negotiate once more
        for (int n : open) { mark(n, -1); fails[n] = !path(n, 1, 1e9, 0, true); mark(n, 1); }
        std::fill(fights.begin(), fights.end(), LEAD);
        }
        for (int n = 0; n < M; n++) mark(n, -1);
        route = kept; open = left; for (int n = 0; n < M; n++) mark(n, 1);
        best = total(); print(t0, route, open, best);
        if (!open.empty()) { printf("E\n"); return; }
        // shorten: single nets with all others fixed, now and then a net may push lighter ones away
        const double end = now() + optimize; vector<double> score(M, 1);
        while (now() < end) {
            vector<double> w(M); for (int n = 0; n < M; n++) w[n] = score[n] * length(n) + 1e-9;
            const int n = std::discrete_distribution<int>(w.begin(), w.end())(rng);
            const bool push = rng() % 3; vector<std::pair<int, Route>> undo{{n, route[n]}};
            const double before = total();
            score[n] *= 0.7; mark(n, -1);
            bool ok = path(n, push ? 0.5 * nets[n].weight * (1 + rng() % 8) : 1, push ? 1e9 : 0);
            mark(n, 1);
            for (int step = 0; ok && step < 12; step++) {
                int v = -1; for (int m = 0; m < M; m++) if (m != n && shared(m, false)) { v = m; break; }
                if (v < 0) { ok = !shared(n, false); break; }
                bool seen = false; for (auto& u : undo) seen |= u.first == v;
                if (!seen) undo.push_back({v, route[v]});
                mark(v, -1); ok = path(v, 1, 0); mark(v, 1);
                if (total() > before) ok = false;
                if (step == 11) ok = false;
            }
            if (ok) for (auto& u : undo) ok = ok && !shared(u.first, false);
            if (ok && total() < before - 1e-6) {
                for (auto& u : undo) score[u.first] = 1;
                if (total() < best * 0.998) { best = total(); print(t0, route, open, best); }
            } else for (size_t i = undo.size(); i-- > 0;) { mark(undo[i].first, -1); route[undo[i].first] = undo[i].second; mark(undo[i].first, 1); }
        }
        print(t0, route, open, total()); printf("E\n");
    }
};

int main() {
    Router R; R.born = now(); double seconds, optimize; int seed, n;
    if (scanf("%lf %d %d %d %d %lf %lf %lf %lf %d", &R.g, &R.nx, &R.ny, &R.L, &R.K, &R.hh, &R.hc, &seconds, &optimize, &seed) != 10) return 2;
    R.rng.seed(seed); R.cls.resize(R.K); R.price.resize(R.L);
    for (double& p : R.price) if (scanf("%lf", &p) != 1) return 2;
    for (auto& c : R.cls) if (scanf("%lf %lf %lf %lf", &c.w, &c.clr, &c.via, &c.drill) != 4) return 2;
    if (scanf("%d", &n) != 1) return 2;
    R.items.resize(n);
    for (auto& i : R.items) { int fix, smd, m; if (scanf("%d %u %d %lf %lf %lf %lf %lf %d %d", &i.net, &i.lay, &fix, &i.clr, &i.s.r, &i.drill, &i.c.x, &i.c.y, &smd, &m) != 10) return 2; i.fixedclr = fix; i.smd = smd; i.s.h.resize(m); for (auto& p : i.s.h) if (scanf("%lf %lf", &p.x, &p.y) != 2) return 2; i.s.hull(); }
    if (scanf("%d", &n) != 1) return 2;
    R.nets.resize(n); R.real.resize(n);
    for (int j = 0; j < n; j++) { auto& t = R.nets[j]; int c; if (scanf("%d %d %lf %lf %d %d", &R.real[j], &t.cls, &t.weight, &t.via, &t.plane, &c) != 6) return 2; t.comp.resize(c); for (auto& v : t.comp) { int m; if (scanf("%d", &m) != 1) return 2; v.resize(m); for (int& i : v) if (scanf("%d", &i) != 1) return 2; } }
    if (const char* t = getenv("THREADS")) R.work.resize(std::clamp(atoi(t), 1, 64));
    R.setup(); R.given.assign(R.nets.size(), 0);
    if (scanf("%d", &n) != 1) return 2;
    while (n--) {
        int j, s, v; if (scanf("%d %d %d", &j, &s, &v) != 3) return 2;
        R.given[j] = 1; auto& r = R.route[j]; r.seg.resize(s); r.via.resize(v);
        for (auto& e : r.seg) if (scanf("%d %d %d %d %d", &e.l, &e.x0, &e.y0, &e.x1, &e.y1) != 5) return 2;
        for (auto& [x, y] : r.via) if (scanf("%d %d", &x, &y) != 2) return 2;
    }
    R.run(seconds, optimize);
}
