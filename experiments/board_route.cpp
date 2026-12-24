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
//   g nx ny L K hole_hole seconds optimize seed
//   L x: price of a mm on this layer (>= 1)
//   K x: half_width clearance via_radius drill_radius
//   nitems, items: net layers fixed_clearance clr r drill cx cy smd n x y ...   (grid origin = 0, mm)
//   nnets, nets: class weight via_cost plane ncomp {nidx idx...}
//   nroutes, routes to start from: net nseg nvia {layer x y x y} {x y}   (may be moved)
// stdout: lines "U net..." (out of reach even if others may be crossed), "T net layer x y x y", "V net x y", "P seconds cost open", "E"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <queue>
#include <random>
#include <map>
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
    double g, hh; int nx, ny, L, K, N; vector<Class> cls; vector<Item> items; vector<Net> nets; std::mt19937 rng;
    // per class: who blocks an edge / a via for good (net + 1, MANY = everybody), and how many routed nets do
    vector<uint16_t> es, vs, eu, vu; vector<float> hist; vector<Route> route;
    vector<vector<uint32_t>> me, mv; vector<uint32_t> se, sv; uint32_t mt = 0;    // places taken by each net; stamps against counting twice
    struct Node { float g; uint32_t stamp; int from, self; };      // self: state, -1 - state once it is final
    struct Queue {                                           // smallest key first, then smallest state; a key below the last one taken counts as that one
        vector<std::pair<unsigned, int>> b[33]; unsigned last = 0; size_t n = 0;                   // positive floats sort like their bits
        static int of(unsigned x) { return x ? 32 - __builtin_clz(x) : 0; }
        void clear() { for (auto& v : b) v.clear(); last = 0; n = 0; }
        bool empty() const { return !n; }
        void push(float key, int s) { unsigned u; std::memcpy(&u, &key, 4); u = std::max(u, last); put({u, s}); n++; }
        void put(std::pair<unsigned, int> e) { auto& v = b[of(e.first ^ last)]; v.push_back(e); if (&v == b) std::push_heap(v.begin(), v.end(), std::greater<>()); }
        int pop() {
            if (b[0].empty()) {
                int i = 1; while (b[i].empty()) i++;
                last = std::min_element(b[i].begin(), b[i].end())->first;
                for (auto& e : b[i]) put(e);
                b[i].clear();
            }
            std::pop_heap(b[0].begin(), b[0].end(), std::greater<>()); const int s = b[0].back().second; b[0].pop_back(); n--; return s;
        }
    } q;
    struct Guess { double h; uint32_t stamp; }; vector<Guess> guess;             // per point: distance to the nearest open piece
    vector<Node> node; uint32_t tick = 0;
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
        N = nx * ny; es.assign(size_t(K) * L * 4 * N, 0); eu = es; vs.assign(size_t(K) * N, 0); vu = vs; hist.assign(size_t(L) * N, 0);
        node.assign(size_t(L) * N * 9, Node{0, 0, -1, 0});
        guess.assign(N, Guess{0, 0}); cut.resize(nets.size()); route.resize(nets.size()); me.resize(nets.size()); mv.resize(nets.size()); se.assign(es.size(), 0); sv.assign(vs.size(), 0);
        for (auto& it : items) for (int k = 0; k < K; k++) {
            const double c = it.fixedclr ? it.clr : std::max(it.clr, cls[k].clr);
            for (int l = 0; l < L; l++) if (it.lay >> l & 1) near(it.s, c + cls[k].w, true, [&](int p, int d) { block(es[eidx(k, l, d, p)], it.net); });
            near(it.s, c + cls[k].via, false, [&](int p, int) { block(vs[size_t(k) * N + p], it.net); });
            if (it.smd) near(it.s, cls[k].via, false, [&](int p, int) { vs[size_t(k) * N + p] = MANY; });             // no via in pad
            if (it.drill > 0) { Shape h; h.h = {it.c}; h.box(); near(h, it.drill + cls[k].drill + hh, false, [&](int p, int) { vs[size_t(k) * N + p] = MANY; }); }
        }
    }
    void mark(int n, int sign) {                             // add or remove the route of a net from the use counts
        auto &e = me[n], &v = mv[n];                         // each net counts once per place, whatever the number of its pieces
        if (sign < 0) { for (uint32_t i : e) eu[i]--; for (uint32_t i : v) vu[i]--; e.clear(); v.clear(); return; }
        const Class& c = cls[nets[n].cls]; const Route& r = route[n];
        mt++;
        auto E = [&](size_t i) { if (se[i] != mt) { se[i] = mt; e.push_back(i); eu[i]++; } };
        auto V = [&](size_t i) { if (sv[i] != mt) { sv[i] = mt; v.push_back(i); vu[i]++; } };
        for (int k = 0; k < K; k++) {
            const double clr = std::max(c.clr, cls[k].clr);
            for (auto& s : r.seg) { Shape h; h.h = {mm(s.x0, s.y0), mm(s.x1, s.y1)}; h.box(); near(h, c.w + clr + cls[k].w, true, [&](int p, int d) { E(eidx(k, s.l, d, p)); }); near(h, c.w + clr + cls[k].via, false, [&](int p, int) { V(size_t(k) * N + p); }); }
            for (auto [x, y] : r.via) {
                Shape h; h.h = {mm(x, y)}; h.box();
                near(h, c.via + clr + cls[k].w, true, [&](int p, int d) { for (int l = 0; l < L; l++) E(eidx(k, l, d, p)); });
                near(h, std::max(c.via + clr + cls[k].via, c.drill + cls[k].drill + hh), false, [&](int p, int) { V(size_t(k) * N + p); });
            }
        }
    }
    int shared(int n, bool learn) {                          // places where the route is too close to others (its own mark counts 1)
        const Net& t = nets[n]; int bad = 0;
        for (auto& s : route[n].seg) {
            const int d = dir(s.x1 - s.x0, s.y1 - s.y0), len = std::max(std::abs(s.x1 - s.x0), std::abs(s.y1 - s.y0));
            for (int i = 0; i < len; i++) { const int x = s.x0 + i * DX[d], y = s.y0 + i * DY[d]; if (eu[edge(t.cls, s.l, d, x, y)] > 1) { bad++; if (learn) { hist[size_t(s.l) * N + id(x, y)] += 1; hist[size_t(s.l) * N + id(x + DX[d], y + DY[d])] += 1; } } }
        }
        for (auto [x, y] : route[n].via) if (vu[size_t(t.cls) * N + id(x, y)] > 1) { bad++; if (learn) for (int l = 0; l < L; l++) hist[size_t(l) * N + id(x, y)] += 1; }
        return bad;
    }
    static int dir(int x, int y) { for (int d = 0; d < 8; d++) if ((x > 0) - (x < 0) == DX[d] && (y > 0) - (y < 0) == DY[d]) return d; return 0; }
    size_t edge(int k, int l, int d, int x, int y) const { return d < 4 ? eidx(k, l, d, id(x, y)) : eidx(k, l, d - 4, id(x + DX[d], y + DY[d])); }
    vector<std::pair<int, int>> touch(const vector<int>& comp, int l) {     // grid points on the copper of a piece
        vector<std::pair<int, int>> out;
        for (int i : comp) if (items[i].lay >> l & 1) near(items[i].s, 2 * EPS, false, [&](int p, int) { out.push_back({p, l}); });
        return out;
    }
    // First with one state per point (the direction of its cheapest way, 9 times
    // less memory), then, if a piece is out of reach, with one per direction.
    bool path(int n, double press, double lim) {
        bool ok = search<true>(n, press, lim);
        if (!ok) {
            if (cut[n].empty()) enclosed(n);
            bool all = true; for (int c : left) all &= cut[n][c];
            ok = all || search<false>(n, press, lim);
        }
        for (char c : cut[n]) ok &= !c;
        return ok;
    }
    // Pieces that fixed copper and the board edge cut off for good (whatever the other routes do) are found once and left out from then on.
    vector<vector<char>> cut; vector<int> left;              // per net and piece; pieces the last search did not reach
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
    // Connect all pieces of the net; false if some piece cannot be reached at all.
    template <bool few> bool search(int n, double press, double lim) {
        auto key = [](int s) { return few ? s / 9 : s; };
        Net& t = nets[n]; Route& r = route[n]; r = Route(); const int k = t.cls;
        const double unit = g * t.weight, viac = t.via * t.weight, turn = 0.15 * unit;
        vector<int> todo; for (size_t c = 0; c < t.comp.size(); c++) if (cut[n].empty() || !cut[n][c]) todo.push_back(c); else r.pieces++;
        left.clear();
        vector<std::pair<int, int>> tree; bool ok = true;
        if (!t.plane) { for (int l = 0; l < L; l++) for (auto q : touch(t.comp[0], l)) tree.push_back(q); todo.erase(todo.begin()); }
        static vector<int8_t> goal; goal.assign(size_t(L) * N, -1);
        static vector<uint8_t> hold; hold.assign(N, 0);      // own vias of this route: hole distance
        while (!todo.empty()) {
            // from the tree to the nearest open piece; plane nets: from each pad to a via
            std::fill(goal.begin(), goal.end(), -1);
            struct Box { int x0, y0, x1, y1; }; vector<Box> box(todo.size(), {nx, ny, -1, -1});
            vector<std::pair<int, int>> src = tree;
            if (t.plane) { src.clear(); for (int l = 0; l < L; l++) for (auto q : touch(t.comp[todo.back()], l)) src.push_back(q); }
            else for (size_t j = 0; j < todo.size(); j++) for (int l = 0; l < L; l++) for (auto [p, m] : touch(t.comp[todo[j]], l)) {
                goal[size_t(l) * N + p] = j; Box& b = box[j]; b = {std::min(b.x0, p % nx), std::min(b.y0, p / nx), std::max(b.x1, p % nx), std::max(b.y1, p / nx)};
            }
            auto h = [&](int x, int y) {
                if (t.plane) return 0.;
                Guess& u = guess[id(x, y)]; if (u.stamp == tick) return u.h;
                double m = 1e9;                              // the nearest open piece
                for (const Box& b : box) { const int dx = std::max({0, b.x0 - x, x - b.x1}), dy = std::max({0, b.y0 - y, y - b.y1}); m = std::min(m, std::max(dx, dy) + 0.41421356 * std::min(dx, dy)); }
                u = {m * unit, tick}; return u.h;
            };
            tick++;
            q.clear();
            auto relax = [&](int s, double c, int f) {
                Node& o = node[key(s)];
                if (o.stamp == tick && (o.self < 0 || c >= o.g - 1e-6)) return;
                o = {float(c), tick, f, s};
                const int p = s / 9 % N; q.push(float(c + h(p % nx, p / nx)), s);
            };
            for (auto [p, l] : src) relax((l * N + p) * 9 + 8, 0, -1);
            int end = -1, found = -1;
            while (!q.empty()) {
                const int s = q.pop();
                Node& o = node[key(s)];
                if (o.self != s) continue;
                o.self = -1 - s;
                const int d = s % 9, p = s / 9 % N, l = s / 9 / N, x = p % nx, y = p / nx, back = o.from; const double c = o.g;
                if (t.plane) { if (d == 8 && back >= 0 && back / 9 / N != l) { end = s; break; } }
                else if (goal[size_t(l) * N + p] >= 0) { end = s; found = goal[size_t(l) * N + p]; break; }
                for (int e = 0; e < 8; e++) {
                    if (d < 8 && e != d && e != ((d + 1) & 7) && e != ((d + 7) & 7)) continue;
                    const int u = x + DX[e], v = y + DY[e]; if (u < 0 || v < 0 || u >= nx || v >= ny) continue;
                    const size_t ix = edge(k, l, e, x, y);
                    if (es[ix] != FREE && es[ix] != n0(n) + 1) continue;
                    const int use = eu[ix]; if (use && press >= lim) continue;
                    relax((l * N + id(u, v)) * 9 + e, c + (e & 1 ? 1.41421356 : 1) * unit * price[l] + (d < 8 && e != d ? turn : 0) + (use ? press * use * g : 0) + hist[size_t(l) * N + id(u, v)] * hprice * g, s);
                }
                const size_t vi = size_t(k) * N + p;
                if (back >= 0 && back / 9 / N == l && !hold[p] && (vs[vi] == FREE || vs[vi] == n0(n) + 1) && !(vu[vi] && press >= lim)) for (int m = 0; m < L; m++) if (m != l)
                    relax((m * N + p) * 9 + 8, c + viac + vu[vi] * press * 4 * g, s);
            }
            if (end < 0) { ok = false; r.pieces++; if (t.plane) { left.push_back(todo.back()); todo.pop_back(); continue; } left = todo; return false; }
            r.cost += node[key(end)].g;
            // back along the parents: straight runs become one segment
            vector<int> st; for (int s = end; s >= 0; s = node[key(s)].from) st.push_back(s);
            std::reverse(st.begin(), st.end());
            for (size_t i = 1; i < st.size(); i++) {
                const int a = st[i - 1] / 9, b = st[i] / 9, pa = a % N, pb = b % N;
                if (pa == pb) { r.via.push_back({pa % nx, pa / nx}); Shape o; o.h = {mm(pa % nx, pa / nx)}; o.box(); near(o, 2 * cls[k].drill + hh, false, [&](int p, int) { hold[p] = 1; }); continue; }
                Seg sg{a / N, pa % nx, pa / nx, pb % nx, pb / nx};
                if (!r.seg.empty() && i > 1 && st[i - 1] / 9 % N != st[i - 2] / 9 % N) { Seg& o = r.seg.back(); if (dir(o.x1 - o.x0, o.y1 - o.y0) == dir(sg.x1 - sg.x0, sg.y1 - sg.y0)) { o.x1 = sg.x1; o.y1 = sg.y1; goto next; } }
                r.seg.push_back(sg);
                next:;
            }
            if (t.plane) todo.pop_back();
            else {
                for (int s : st) tree.push_back({s / 9 % N, s / 9 / N});
                for (int l = 0; l < L; l++) for (auto q : touch(t.comp[todo[found]], l)) tree.push_back(q);
                todo.erase(todo.begin() + found);
            }
        }
        std::sort(r.via.begin(), r.via.end()); r.via.erase(std::unique(r.via.begin(), r.via.end()), r.via.end());
        return ok;
    }
    vector<double> price;                                    // per layer
    vector<char> given;                                      // nets with a route to start from
    vector<int> real; int n0(int n) const { return real[n]; }
    double hprice = 0;
    double length(int n) const { double s = 0; for (auto& e : route[n].seg) { const int a = std::abs(e.x1 - e.x0), b = std::abs(e.y1 - e.y0); s += (std::max(a, b) + 0.41421356 * std::min(a, b)) * g * price[e.l]; } return nets[n].weight * (s + nets[n].via * route[n].via.size()); }
    double total() const { double s = 0; for (size_t n = 0; n < nets.size(); n++) s += length(n); return s; }
    void print(double t0, const vector<Route>& r, const vector<int>& open, double cost) {
        for (size_t n = 0; n < nets.size(); n++) { for (auto& s : r[n].seg) printf("T %zu %d %d %d %d %d\n", n, s.l, s.x0, s.y0, s.x1, s.y1); for (auto [x, y] : r[n].via) printf("V %zu %d %d\n", n, x, y); }
        for (int n : open) printf("O %d\n", n);
        printf("P %.3f %.3f %zu\n", now() - t0, cost, open.size()); fflush(stdout);
    }
    void run(double seconds, double optimize) {
        const double t0 = now(); const int M = nets.size(); double press = 1, best = 1e18; vector<int> order(M), fails(M);
        for (int i = 0; i < M; i++) order[i] = i;
        std::sort(order.begin(), order.end(), [&](int a, int b) { return nets[a].plane != nets[b].plane ? nets[a].plane > nets[b].plane : nets[a].weight > nets[b].weight; });
        for (int n : order) { if (given[n]) fails[n] = 0; else fails[n] = !path(n, press, 1e9); mark(n, 1); }
        size_t fewest = M + 1; int since = 0;
        for (int round = 0; now() - t0 < seconds; round++) {
            vector<int> bad; for (int n = 0; n < M; n++) if (shared(n, true)) bad.push_back(n);
            size_t open = 0; for (int f : fails) open += f;
            if (!round && open) { printf("U"); for (int n = 0; n < M; n++) if (fails[n]) printf(" %d", n); puts(""); fflush(stdout); }     // out of reach even with all others passable: grid too coarse, or impossible
            if (bad.empty()) break;
            if (round % 10 == 0) fprintf(stderr, "round %d: %zu in conflict, %zu unreachable, %.1f s\n", round, bad.size(), open, now() - t0);
            press = std::min(press * 1.3, 200.);
            // the same few nets push each other to and fro: let the past count more
            if (bad.size() < fewest) { fewest = bad.size(); since = round; }
            hprice = 0.5 * std::pow(1.25, std::clamp(round - since - 5, 0, 20));
            std::shuffle(bad.begin(), bad.end(), rng);
            for (int n : bad) { if (!shared(n, false)) continue; mark(n, -1); fails[n] = !path(n, press, 1e9); mark(n, 1); }
        }
        // without agreement: drop nets until the rest fits, then put back what still fits
        vector<int> open; std::fill(hist.begin(), hist.end(), 0); hprice = 0;
        while (true) { int w = -1, most = 0; for (int n = 0; n < M; n++) if (int b = shared(n, false); b > most) { most = b; w = n; } if (w < 0) break; mark(w, -1); route[w] = Route(); fails[w] = 1; }
        for (int n = 0; n < M; n++) if (fails[n]) { if (!route[n].seg.empty()) mark(n, -1); Route old = route[n]; if (path(n, 1, 0)) fails[n] = 0; else { route[n] = nets[n].plane ? route[n] : Route(); open.push_back(n); } mark(n, 1); }
        for (int n = 0; n < M; n++) if (route[n].seg.empty() && fails[n] == 0 && nets[n].comp.size() > 1) open.push_back(n);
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
    Router R; double seconds, optimize; int seed, n;
    if (scanf("%lf %d %d %d %d %lf %lf %lf %d", &R.g, &R.nx, &R.ny, &R.L, &R.K, &R.hh, &seconds, &optimize, &seed) != 9) return 2;
    R.rng.seed(seed); R.cls.resize(R.K); R.price.resize(R.L);
    for (double& p : R.price) if (scanf("%lf", &p) != 1) return 2;
    for (auto& c : R.cls) if (scanf("%lf %lf %lf %lf", &c.w, &c.clr, &c.via, &c.drill) != 4) return 2;
    if (scanf("%d", &n) != 1) return 2;
    R.items.resize(n);
    for (auto& i : R.items) { int fix, smd, m; if (scanf("%d %u %d %lf %lf %lf %lf %lf %d %d", &i.net, &i.lay, &fix, &i.clr, &i.s.r, &i.drill, &i.c.x, &i.c.y, &smd, &m) != 10) return 2; i.fixedclr = fix; i.smd = smd; i.s.h.resize(m); for (auto& p : i.s.h) if (scanf("%lf %lf", &p.x, &p.y) != 2) return 2; i.s.hull(); }
    if (scanf("%d", &n) != 1) return 2;
    R.nets.resize(n); R.real.resize(n);
    for (int j = 0; j < n; j++) { auto& t = R.nets[j]; int c; if (scanf("%d %d %lf %lf %d %d", &R.real[j], &t.cls, &t.weight, &t.via, &t.plane, &c) != 6) return 2; t.comp.resize(c); for (auto& v : t.comp) { int m; if (scanf("%d", &m) != 1) return 2; v.resize(m); for (int& i : v) if (scanf("%d", &i) != 1) return 2; } }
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
