// Geometric preprocessor: board -> small equisatisfiable DIMACS CNF.
//
// The bit-vector formula hides the board: a SAT solver has to rediscover which
// points a segment can reach.  Here this is computed first.  For every net all
// states (segment number k, direction d, point p) = "segment k runs in
// direction d and covers p, not as its first point" are found that lie on some
// path from pad to pad; all others vanish.  Clauses:
//   state -> one of its predecessors          (path back to the start pad)
//   state -> cell p used, square centre used
//   one of the states at the target pad
//   a cell is used by at most one net
// Cells reachable for one net only need no clause at all.
//
// stdin: board as for exact_route.  argv[1]: CNF file, argv[2]: map file with
// lines "variable net k d x y" for decoding.
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <vector>
using std::vector;
static const int DX[8] = {0, 1, 1, 1, 0, -1, -1, -1}, DY[8] = {1, 1, 0, -1, -1, -1, 0, 1};

int main(int argc, char** argv) {
    int T, n, w, h;
    if (argc < 3 || scanf("%d %d %d %d", &T, &n, &w, &h) != 4) return 2;
    const int W = w + 1, H = h + 1, N = W * H, K = n - 1;
    vector<int> s(T), t(T);
    vector<int> pad(N, -1);
    bool clash = false;
    for (int i = 0; i < T; i++) {
        int a, b, c, d; if (scanf("%d %d %d %d", &a, &b, &c, &d) != 4) return 2;
        s[i] = b * W + a; t[i] = d * W + c;
        for (int p : {s[i], t[i]}) { if (pad[p] >= 0 && pad[p] != i) clash = true; pad[p] = i; }
    }
    int nv = 0; vector<int> lits; long nc = 0;               // clauses, 0 terminated
    auto clause = [&](std::initializer_list<int> c) { for (int l : c) lits.push_back(l); lits.push_back(0); nc++; };
    FILE* map = fopen(argv[2], "w"); if (!map) return 2;
    vector<vector<int>> used(T, vector<int>(2 * N));         // variable of a cell per net: points, then square centres
    if (clash) clause({});
    for (int i = 0; i < T && !clash; i++) {
        used[i][s[i]] = ++nv; clause({nv});
        if (s[i] == t[i]) continue;
        auto id = [&](int k, int d, int p) { return ((k - 1) * 8 + d) * N + p; };
        vector<char> f(K * 8 * N), b(K * 8 * N);
        auto from = [&](int p, int d) { const int x = p % W - DX[d], y = p / W - DY[d]; return x < 0 || y < 0 || x >= W || y >= H ? -1 : y * W + x; };
        auto open = [&](int p) { return pad[p] < 0 || pad[p] == i; };
        // forward: states reachable from the start pad, in order of k and along d
        for (int k = 1; k <= K; k++) for (int d = 0; d < 8; d++) for (int a = 0; a < N; a++) {
            const int x0 = a % W, y0 = a / W, x = DX[d] >= 0 ? x0 : w - x0, y = DY[d] >= 0 ? y0 : h - y0, p = y * W + x, q = from(p, d);
            if (q < 0 || !open(p) || !open(q)) continue;
            bool r = f[id(k, d, q)];
            r |= k == 1 ? q == s[i] : f[id(k - 1, (d + 1) & 7, q)] || f[id(k - 1, (d + 7) & 7, q)];
            f[id(k, d, p)] = r;
        }
        // backward: states from which the target pad can be reached
        for (int k = K; k >= 1; k--) for (int d = 0; d < 8; d++) for (int a = N - 1; a >= 0; a--) {
            const int x0 = a % W, y0 = a / W, x = DX[d] >= 0 ? x0 : w - x0, y = DY[d] >= 0 ? y0 : h - y0, p = y * W + x;
            if (!f[id(k, d, p)]) continue;
            bool r = p == t[i];
            const int nx = x + DX[d], ny = y + DY[d];
            if (nx >= 0 && ny >= 0 && nx < W && ny < H) r |= b[id(k, d, ny * W + nx)];
            if (k < K) for (int e : {(d + 1) & 7, (d + 7) & 7}) { const int u = x + DX[e], v = y + DY[e]; if (u >= 0 && v >= 0 && u < W && v < H) r |= b[id(k + 1, e, v * W + u)]; }
            b[id(k, d, p)] = r;
        }
        vector<int> var(K * 8 * N), goal;
        for (size_t z = 0; z < var.size(); z++) if (b[z]) { var[z] = ++nv; const int p = z % N; fprintf(map, "%d %d %d %d %d %d\n", nv, i, int(z / N / 8) + 1, int(z / N % 8), p % W, p / W); }
        auto cell = [&](int c) { if (!used[i][c]) used[i][c] = ++nv; return used[i][c]; };
        for (int k = 1; k <= K; k++) for (int d = 0; d < 8; d++) for (int p = 0; p < N; p++) if (int v = var[id(k, d, p)]) {
            const int q = from(p, d);
            clause({-v, cell(p)});
            if (d & 1) clause({-v, cell(N + std::min(p / W, q / W) * W + std::min(p % W, q % W))});
            if (p == t[i]) goal.push_back(v);
            if (k == 1 && q == s[i]) continue;               // starts at the pad
            lits.push_back(-v);
            for (int u : {var[id(k, d, q)], k > 1 ? var[id(k - 1, (d + 1) & 7, q)] : 0, k > 1 ? var[id(k - 1, (d + 7) & 7, q)] : 0}) if (u) lits.push_back(u);
            lits.push_back(0); nc++;
        }
        for (int v : goal) lits.push_back(v);
        lits.push_back(0); nc++;
    }
    for (int c = 0; c < 2 * N && !clash; c++) for (int i = 0; i < T; i++) if (used[i][c]) for (int j = 0; j < i; j++) if (used[j][c]) clause({-used[i][c], -used[j][c]});
    fclose(map);
    FILE* o = fopen(argv[1], "w"); if (!o) return 2;
    fprintf(o, "p cnf %d %ld\n", nv, nc);
    for (int l : lits) if (l) fprintf(o, "%d ", l); else fputs("0\n", o);
    fclose(o);
    printf("{\"vars\": %d, \"clauses\": %ld}\n", nv, nc);
}
