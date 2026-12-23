// Can counting capacity prove the open boards unsolvable?  (V203: no.)
//
// Give every cell a price >= 0.  If the cheapest paths of all nets together cost
// more than all cells, no layout exists; the best ratio over all prices is the
// bound of the linear relaxation.  Prices are found by multiplicative weights.
// Valid for one layer, no width, n <= 6: a path turns by at most 180 degrees and
// so cannot meet itself.  Pad cells belong to their net and are free.
// arguments: rounds, step.  stdin as exact_layers.cpp.
#define main exact_layers_main
#include "exact_layers.cpp"
#undef main
#include <cmath>
int main(int argc, char** argv) {
    int T, n, X, Y, L, M;
    if (argc < 3 || scanf("%d %d %d %d %d %d", &T, &n, &X, &Y, &L, &M) != 6 || L != 1 || n > 6 || X > 63) return 2;
    vector<Trace> tr(T);
    for (auto& t : tr) if (scanf("%d %d %d %d %d %d %d", &t.net, &t.sx, &t.sy, &t.sl, &t.ex, &t.ey, &t.el) != 7) return 2;
    Solver<uint64_t> s(tr, n, X + 1, Y + 1, 1, 0, 1, 60, vector<Shape>(T, Shape(0, 0)), vector<Shape>(T, Shape(0, 0)), {});
    s.end = 0;                                               // only reserve the pads
    if (std::string(s.run()) == "unsat") { puts("{\"proof\": true, \"ratio\": null}"); return 0; }
    s.undo(0);
    vector<char> own(s.C, 0); for (int c = 0; c < s.C; c++) for (int i = 0; i < s.N; i++) own[c] |= s.val[s.var(i, c)] > 0;
    vector<double> load(s.C, 0), w(s.C); vector<int> y(s.C); double best = 0; bool proof = false;
    for (int r = 0; r < atoi(argv[1]) && !proof; r++) {
        const double top = *std::max_element(load.begin(), load.end()); double sum = 0; long all = 0, need = 0;
        for (int c = 0; c < s.C; c++) sum += w[c] = own[c] ? 0 : exp(atof(argv[2]) * (load[c] - top));
        for (int c = 0; c < s.C; c++) all += y[c] = int(w[c] / sum * (1 << 27));
        for (int i = 0; i < s.N; i++) {                       // a net costs at least its dearest trace
            long dear = -1; Way keep;
            for (int t = 0; t < T; t++) if (tr[t].net == i) {
                for (int c = 0; c < s.C; c++) s.price[c] = s.val[s.var(i, c)] < 0 ? s.INF : y[c];
                Way q; s.w = X + 1; s.h = Y + 1; if (!s.cheapest(tr[t], q)) { puts("{\"proof\": true, \"ratio\": null}"); return 0; }
                std::sort(q.cells.begin(), q.cells.end()); q.cells.erase(std::unique(q.cells.begin(), q.cells.end()), q.cells.end());
                long c = 0; for (int z : q.cells) c += y[z];
                if (c > dear) { dear = c; keep = q; }
            }
            need += dear; for (int z : keep.cells) if (!own[z]) load[z] += 1;
        }
        best = std::max(best, double(need) / all); proof = need > all;
    }
    printf("{\"proof\": %s, \"ratio\": %.3f}\n", proof ? "true" : "false", best);
}
