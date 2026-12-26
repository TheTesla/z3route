// Placement of parts by simulated annealing: short weighted nets, no overlap of
// courtyards, everything on the board.  Input and output: see kicad_place.py.
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <random>
#include <vector>
using std::vector;
struct Rect { double a, b, c, d; bool none() const { return a > c; } };       // x0 y0 x1 y1, relative to the anchor
struct Pad { double x, y; int net; };
// movable: bit 0 yes, 1 capacitor of a supply pin, 2 or 3 the front or back rectangle is only the room opposite to a ball grid: bit 1 may be there
struct Part { int movable, kind; double x, y; int r = 0; Rect side[2]; vector<Pad> pads; double x0, y0; bool moved() const { return r || x != x0 || y != y0; } };
struct Pin { int part, pad; };
static void turn(int r, double x, double y, double& u, double& v) {            // quarter turns counter-clockwise, y points down
    switch (r & 3) { case 0: u = x; v = y; break; case 1: u = y; v = -x; break; case 2: u = -x; v = -y; break; default: u = -y; v = x; }
}
static double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }

struct Placer {
    bool strict = false;                                     // every overlap counts, also between parts that never moved
    double gap, grid; int turns; vector<Part> p; vector<vector<Pin>> net; vector<double> weight, price; vector<vector<int>> nets_of; vector<double> ex; Rect box{1e9, 1e9, -1e9, -1e9};
    std::mt19937_64 rng; vector<double> area; double ghost = 0;      // parts smaller than ghost hardly count yet: big ones find their place first
    double solid(int i, int j) const { return std::min(area[i], area[j]) < ghost ? 0.05 : 1; }
    double uni() { return std::uniform_real_distribution<double>(0, 1)(rng); }
    Rect at(int i, int s) const {
        const Part& q = p[i]; if (q.side[s].none()) return q.side[s];
        double a, b, c, d; turn(q.r, q.side[s].a, q.side[s].b, a, b); turn(q.r, q.side[s].c, q.side[s].d, c, d);
        return {q.x + std::min(a, c), q.y + std::min(b, d), q.x + std::max(a, c), q.y + std::max(b, d)};
    }
    double overlap(int i, int j) const {                     // pairs that were never moved are the designer's business
        if (!((p[i].movable | p[j].movable) & 1)) return 0;
        if (!strict && !p[i].moved() && !p[j].moved()) return 0;
        double o = 0;
        for (int s = 0; s < 2; s++) {
            if ((p[i].movable >> s & 4 && p[j].movable & 2) || (p[j].movable >> s & 4 && p[i].movable & 2)) continue;
            const Rect a = at(i, s), b = at(j, s); if (a.none() || b.none()) continue;
            const double u = std::min(a.c, b.c) - std::max(a.a, b.a) + gap, v = std::min(a.d, b.d) - std::max(a.b, b.b) + gap;
            if (u > 1e-7 && v > 1e-7) o += std::min(u, v) + 0.3;
        }
        return o * solid(i, j);
    }
    // Squares of the board with the parts on them, per side, so that only neighbours are compared; safe: wholly on the board.
    double cs = 2; int cx = 1, cy = 1; vector<vector<int>> on[2]; vector<char> safe; vector<std::array<int, 8>> put_at; mutable vector<int> stamp; mutable int turn_no = 0;
    void range(const Rect& a, int* q) const {
        q[0] = std::clamp(int((a.a - gap - box.a) / cs), 0, cx - 1); q[1] = std::clamp(int((a.b - gap - box.b) / cs), 0, cy - 1);
        q[2] = std::clamp(int((a.c + gap - box.a) / cs), 0, cx - 1); q[3] = std::clamp(int((a.d + gap - box.b) / cs), 0, cy - 1);
    }
    void put(int i) { for (int s = 0; s < 2; s++) { int* q = &put_at[i][4 * s]; const Rect a = at(i, s); if (a.none()) { q[0] = 0; q[2] = -1; continue; } range(a, q); for (int y = q[1]; y <= q[3]; y++) for (int x = q[0]; x <= q[2]; x++) on[s][y * cx + x].push_back(i); } }
    void take(int i) { for (int s = 0; s < 2; s++) { const int* q = &put_at[i][4 * s]; if (q[2] < q[0]) continue; for (int y = q[1]; y <= q[3]; y++) for (int x = q[0]; x <= q[2]; x++) { auto& v = on[s][y * cx + x]; *std::find(v.begin(), v.end(), i) = v.back(); v.pop_back(); } } }
    void index() {
        cx = std::max(1, int((box.c - box.a) / cs) + 1); cy = std::max(1, int((box.d - box.b) / cs) + 1);
        for (auto& o : on) o.assign(size_t(cx) * cy, {});
        put_at.resize(p.size()); stamp.assign(p.size(), 0); safe.assign(size_t(cx) * cy, 0);
        for (int y = 0; y < cy; y++) for (int x = 0; x < cx; x++) {
            const Rect a{box.a + x * cs, box.b + y * cs, box.a + (x + 1) * cs, box.b + (y + 1) * cs};
            safe[y * cx + x] = a.c <= box.c && a.d <= box.d && inside((a.a + a.c) / 2, (a.b + a.d) / 2) && !crossed(a);
        }
        for (int i = 0; i < (int)p.size(); i++) put(i);
    }
    bool crossed(const Rect& a) const {                      // an outline segment through the rectangle?
        for (size_t k = 0; k < ex.size(); k += 4) {
            double t0 = 0, t1 = 1; const double dx = ex[k + 2] - ex[k], dy = ex[k + 3] - ex[k + 1];
            const double P[4] = {-dx, dx, -dy, dy}, Q[4] = {ex[k] - a.a, a.c - ex[k], ex[k + 1] - a.b, a.d - ex[k + 1]};
            bool hit = true;
            for (int m = 0; m < 4 && hit; m++) { if (P[m] == 0) hit = Q[m] > 1e-7; else { const double t = Q[m] / P[m]; if (P[m] < 0) t0 = std::max(t0, t); else t1 = std::min(t1, t); } }
            if (hit && t0 < t1 - 1e-9) return true;
        }
        return false;
    }
    bool inside(double x, double y) const { bool in = false; for (size_t k = 0; k < ex.size(); k += 4) if ((ex[k + 1] > y) != (ex[k + 3] > y) && x < (ex[k + 2] - ex[k]) * (y - ex[k + 1]) / (ex[k + 3] - ex[k + 1]) + ex[k]) in = !in; return in; }
    double outside(int i) const {
        if (!(p[i].movable & 1)) return 0;
        double o = 0;
        for (int s = 0; s < 2; s++) {
            Rect a = at(i, s); if (a.none()) continue;
            const double far = std::max(0., box.a - a.a) + std::max(0., box.b - a.b) + std::max(0., a.c - box.c) + std::max(0., a.d - box.d);
            if (far > 0) { if (strict || p[i].moved() || a.a > box.c || a.c < box.a || a.b > box.d || a.d < box.b) o += far + 0.3; continue; }
            if (!strict && !p[i].moved()) continue;
            const int x0 = int((a.a - box.a) / cs), y0 = int((a.b - box.b) / cs), x1 = int((a.c - box.a) / cs), y1 = int((a.d - box.b) / cs);
            bool fine = true; for (int y = y0; y <= y1 && fine; y++) for (int x = x0; x <= x1 && fine; x++) fine = safe[y * cx + x];
            if (fine) continue;
            const bool bad = !inside((a.a + a.c) / 2, (a.b + a.d) / 2) || crossed(a);
            if (bad) o += 2;
        }
        return o;
    }
    double length(int n) const {                             // spanning tree, octilinear; box for big nets
        const auto& v = net[n]; const int m = v.size(); if (m < 2) return 0;
        static thread_local double x[4096], y[4096], d[4096];
        for (int k = 0; k < m; k++) { const Part& q = p[v[k].part]; double a, b; turn(q.r, q.pads[v[k].pad].x, q.pads[v[k].pad].y, a, b); x[k] = q.x + a; y[k] = q.y + b; }
        if (m > 24) { const auto a = std::minmax_element(x, x + m), b = std::minmax_element(y, y + m); return (*a.second - *a.first + *b.second - *b.first) * std::sqrt(m) / 2; }
        for (int k = 1; k < m; k++) d[k] = 1e18;
        double sum = 0; int c = 0, left = m;
        while (--left) {
            const double cx = x[c], cy = y[c]; x[c] = x[left]; y[c] = y[left]; d[c] = d[left];
            int b = 0;
            for (int k = 0; k < left; k++) { const double u = std::fabs(x[k] - cx), w = std::fabs(y[k] - cy); d[k] = std::min(d[k], std::max(u, w) + 0.41421356 * std::min(u, w)); if (d[k] < d[b]) b = k; }
            sum += d[b]; c = b;
        }
        return sum;
    }
    double clash_of(int i, int skip = -1) const {            // others are looked up where put() left them
        double o = outside(i); turn_no++;
        for (int s = 0; s < 2; s++) { const Rect a = at(i, s); if (a.none()) continue; int q[4]; range(a, q); for (int y = q[1]; y <= q[3]; y++) for (int x = q[0]; x <= q[2]; x++) for (int j : on[s][y * cx + x]) if (j != i && j != skip && stamp[j] != turn_no) { stamp[j] = turn_no; o += overlap(i, j); } }
        return o;
    }
    // Tracks must get away from parts with many pads: every mm2 of another part within ring[i] mm, on either side,
    // costs like quiet mm of tracks, twice that in the inner half.
    double quiet = 0; vector<double> ring; vector<int> large;
    double crowd(int b, int k) const {                       // part k in the ring of b
        const Rect x = at(b, 0), y = at(b, 1), o = x.none() ? y : x; if (b == k || o.none()) return 0;
        double a = 0; for (int s = 0; s < 2; s++) if (const Rect q = at(k, s); !q.none()) for (double e : {ring[b] / 2, ring[b]}) {
            const double u = std::min(q.c, o.c + e) - std::max(q.a, o.a - e), v = std::min(q.d, o.d + e) - std::max(q.b, o.b - e); if (u > 0 && v > 0) a += u * v;
        }
        return quiet * (p[k].movable & 2 ? 0.5 : 1) * a;
    }
    double crowds(int i) const { double a = 0; for (int b : large) a += crowd(b, i); if (ring[i] > 0) for (int k = 0; k < (int)p.size(); k++) a += crowd(i, k); return a; }
    double full() const { double a = 0; for (int b : large) for (int k = 0; k < (int)p.size(); k++) a += crowd(b, k); return a; }
    double total() { double s = 0; for (size_t n = 0; n < net.size(); n++) s += price[n] = weight[n] * length(n); return s + full(); }
    double bad() const { double o = 0; for (int i = 0; i < (int)p.size(); i++) o += (outside(i) + clash_of(i)) / 2; return o; }

    double pull(int i) const { double s = crowds(i); for (int n : nets_of[i]) s += weight[n] * length(n); return s; }
    // Big parts first, each to the free place near its present one with the shortest nets.  False: no room for some part.
    bool legalize(const vector<int>& mv) {
        vector<int> order = mv; std::sort(order.begin(), order.end(), [&](int a, int b) { return area[a] > area[b]; });
        for (int i : order) take(i);
        bool all = true; const double span = std::max(box.c - box.a, box.d - box.b), st = std::max(grid, 0.2);
        for (int i : order) {
            const Part was = p[i]; Part best = was; double least = 1e18; int stop = int(span / st);
            for (int R = 0; R <= stop; R++) for (int k = 0; k < std::max(1, 8 * R); k++) {        // rings of growing distance
                const int m = R ? k % (2 * R) : 0, e = R ? k / (2 * R) : 0, dx = e == 0 ? m - R : e == 1 ? R : e == 2 ? R - m : -R, dy = e == 0 ? -R : e == 1 ? m - R : e == 2 ? R : R - m;
                for (int r = 0; r < (turns ? 4 : 1); r++) {
                    p[i] = was; p[i].x = std::round((was.x + dx * st) / grid) * grid; p[i].y = std::round((was.y + dy * st) / grid) * grid; p[i].r = (was.r + r) & 3;
                    if (clash_of(i) > 0) continue;
                    if (least > 1e17) stop = std::min(stop, R + R / 3 + 3);
                    if (const double c = pull(i); c < least) { least = c; best = p[i]; }
                }
            }
            p[i] = best; put(i); all &= least < 1e17;
        }
        return all;
    }
    // mode 0: improve; 1: from random places; 2: from the present ones, but all overlaps count and must go
    void run(double seconds, int mode) {
        const bool fresh = mode == 1, warm = mode == 2; strict = mode > 0;
        vector<int> mv; for (int i = 0; i < (int)p.size(); i++) if (p[i].movable & 1) mv.push_back(i);
        for (const Part& q : p) { double a = 0; for (const Rect& r : q.side) if (!r.none()) a = std::max(a, (r.c - r.a + gap) * (r.d - r.b + gap)); area.push_back(q.movable & 1 ? a : 1e18); }
        vector<double> sizes; for (int i : mv) sizes.push_back(area[i]); std::sort(sizes.begin(), sizes.end());
        index(); const double span = std::max(box.c - box.a, box.d - box.b); auto snap = [&](double v) { return std::round(v / grid) * grid; };
        double len = total(), over = bad(), best = over < 1e-9 ? len : 1e18; auto keep = p; const double first = len - full(), first_bad = over; if (fresh) best = 1e18; bool any = best < 1e17, tidy = !strict, firm = false;
        if (fresh) { for (int i : mv) { take(i); p[i].x = snap(box.a + uni() * (box.c - box.a)); p[i].y = snap(box.b + uni() * (box.d - box.b)); if (turns) p[i].r = rng() % 4; put(i); } len = total(); over = bad(); }
        double w = 0; for (int i : mv) for (int n : nets_of[i]) w += weight[n]; w = mv.empty() ? 1 : std::max(1., w / mv.size());
        const double t0 = now(); const double hot = (fresh ? 0.12 * span : 0.01 * span) * w, cold = 0.02 * w; long step = 0; double T = hot, press = 0, this_reach = span; vector<int> hit; vector<double> old;
        while (!mv.empty()) {
            if (!(step++ & 255)) {
                const double f = (now() - t0) / seconds; if (f >= 1) break;
                if (!(step - 1 & 16383)) { over = bad(); len = total(); }        // no rounding errors piling up
                T = hot * std::pow(cold / hot, std::min(1., f / 0.92)); if (f > 0.92) T = 1e-9;
                if (!tidy && f > (warm ? 0.5 : 0.7)) { tidy = true; ghost = 0; if (over > 1e-6 && legalize(mv)) firm = true; over = bad(); len = total(); }
                press = w * (firm ? 1e4 : warm ? 3 * std::pow(100., f) : fresh ? 1.5 * std::pow(100., f) : 40); if (fresh && f < 0.92 && !tidy) { const double g = f < 0.5 ? sizes[size_t((1 - f / 0.5) * (sizes.size() - 1))] : 0; if (g != ghost) { ghost = g; over = bad(); } }  this_reach = std::max(4 * grid, span * (fresh ? 1 : 0.25) * std::pow(0.01, f));
            }
            int i = mv[rng() % mv.size()]; if (over > 1e-6 && uni() < 0.3) for (int k = 0; k < 8 && clash_of(i) <= 0; k++) i = mv[rng() % mv.size()];
            int j = -1; const Part a = p[i]; Part b = a; const double u = uni();
            double x = a.x, y = a.y, reach = this_reach; int r = a.r;
            const double stuck = clash_of(i); if (stuck > 0 && uni() < 0.5) reach = span * std::pow(0.02, uni());        // colliding parts may still jump far
            if (u < 0.12 && mv.size() > 1) { j = mv[rng() % mv.size()]; if (j == i || (p[j].kind != a.kind && uni() < 0.5)) continue; }
            else if (u < 0.25 && turns) r = (r + 1 + rng() % 3) & 3;
            else if (u < 0.4 && !nets_of[i].empty()) {       // next to a pad of one of its nets
                const auto& v = net[nets_of[i][rng() % nets_of[i].size()]]; const Pin q = v[rng() % v.size()]; if (q.part == i) continue;
                double c, d; turn(p[q.part].r, p[q.part].pads[q.pad].x, p[q.part].pads[q.pad].y, c, d); x = snap(p[q.part].x + c + (uni() - .5) * reach); y = snap(p[q.part].y + d + (uni() - .5) * reach);
            } else { x = snap(x + (uni() - .5) * reach); y = snap(y + (uni() - .5) * reach); if (u > 0.9 && turns) r = rng() & 3; }
            double o0, o1, d = 0;
            d -= crowds(i); if (j >= 0) d -= crowds(j) - crowd(i, j) - crowd(j, i);
            if (j >= 0) { b = p[j]; o0 = stuck + clash_of(j, i);  p[i].x = b.x; p[i].y = b.y; if (b.kind == a.kind) { p[i].r = b.r; p[j].r = a.r; } p[j].x = a.x; p[j].y = a.y; o1 = clash_of(i, j) + clash_of(j, i) + overlap(i, j); }
            else { if (x == a.x && y == a.y && r == a.r) continue; o0 = stuck; p[i].x = x; p[i].y = y; p[i].r = r; o1 = clash_of(i); }
            d += crowds(i); if (j >= 0) d += crowds(j) - crowd(i, j) - crowd(j, i);
            const double c = d; d += press * (o1 - o0); hit.clear(); old.clear();
            const double limit = T > 1e-6 ? -T * std::log(uni() + 1e-300) : 0;
            for (int k : {i, j}) if (k >= 0) for (int n : nets_of[k]) if (std::find(hit.begin(), hit.end(), n) == hit.end()) { hit.push_back(n); old.push_back(price[n]); price[n] = weight[n] * length(n); d += price[n] - old.back(); }
            const bool ok = d < 0 || d <= limit;
            if (!ok) { p[i] = a; if (j >= 0) p[j] = b; for (size_t k = 0; k < hit.size(); k++) price[hit[k]] = old[k]; continue; }
            for (size_t k = 0; k < hit.size(); k++) len += price[hit[k]] - old[k];
            len += c;
            over += o1 - o0;
            for (int k : {i, j}) if (k >= 0) { take(k); put(k); }
            if (!ghost && over < 1e-6 && len < best - 1e-6 && (T < 0.3 * hot || !fresh)) { best = len; keep = p; any = true; }
        }
        if (getenv("PLACE_LOG") || (strict && !any)) for (int i : mv) if (const double o = clash_of(i); o > 1e-6) {
            fprintf(stderr, "part %d overlaps by %.2f, off the board by %.2f, with", i, o, outside(i)); for (int j = 0; j < (int)p.size(); j++) if (j != i && overlap(i, j) > 0) fprintf(stderr, " %d", j); fputc('\n', stderr);
        }
        p = keep;
        printf("%d %.4f %.4f %.4f %ld\n", any, first, first_bad, any ? total() - full() : 0., step);
        for (auto& q : p) printf("%.6f %.6f %d\n", q.x, q.y, q.r);
    }
};
int main() {
    Placer P; double seconds; int fresh, ne, n, m; unsigned long seed;
    if (scanf("%lf %lf %lf %d %d %lu %lf", &P.gap, &P.grid, &seconds, &P.turns, &fresh, &seed, &P.quiet) != 7 || scanf("%d", &ne) != 1) return 2;
    P.rng.seed(seed); P.ex.resize(4 * ne);
    for (auto& v : P.ex) if (scanf("%lf", &v) != 1) return 2;
    for (int k = 0; k < 2 * ne; k++) { P.box.a = std::min(P.box.a, P.ex[2 * k]); P.box.c = std::max(P.box.c, P.ex[2 * k]); P.box.b = std::min(P.box.b, P.ex[2 * k + 1]); P.box.d = std::max(P.box.d, P.ex[2 * k + 1]); }
    if (scanf("%d %d", &n, &m) != 2) return 2;
    P.weight.resize(m); P.price.resize(m); P.net.resize(m); P.p.resize(n); P.ring.resize(n); P.nets_of.resize(n);
    for (auto& v : P.weight) if (scanf("%lf", &v) != 1) return 2;
    for (int i = 0; i < n; i++) {
        Part& q = P.p[i]; int k; if (scanf("%d %d %lf %lf %lf", &q.movable, &q.kind, &q.x, &q.y, &P.ring[i]) != 5) return 2;
        if (P.ring[i] > 0) P.large.push_back(i);
        q.x0 = q.x; q.y0 = q.y;
        for (auto& r : q.side) if (scanf("%lf %lf %lf %lf", &r.a, &r.b, &r.c, &r.d) != 4) return 2;
        if (scanf("%d", &k) != 1) return 2;
        q.pads.resize(k);
        for (int j = 0; j < k; j++) {
            Pad& d = q.pads[j]; if (scanf("%lf %lf %d", &d.x, &d.y, &d.net) != 3 || d.net >= m) return 2;
            if (d.net >= 0) { P.net[d.net].push_back({i, j}); auto& v = P.nets_of[i]; if (std::find(v.begin(), v.end(), d.net) == v.end()) v.push_back(d.net); }
        }
    }
    int extra; if (scanf("%d", &extra) != 1) return 2;       // pairs of pads to keep together
    while (extra--) { int a, b, c, d; double w; if (scanf("%d %d %d %d %lf", &a, &b, &c, &d, &w) != 5) return 2; const int k = P.net.size(); P.net.push_back({{a, b}, {c, d}}); P.weight.push_back(w); P.price.push_back(0); P.nets_of[a].push_back(k); P.nets_of[c].push_back(k); }
    for (const auto& v : P.net) if (v.size() > 4096) return 2;
    P.run(seconds, fresh);
}
