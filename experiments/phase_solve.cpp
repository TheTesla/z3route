// Solve a DIMACS CNF with CaDiCaL, optionally starting from phase hints.
// usage: phase_solve file.cnf seconds seed config [hints.txt]
// config: CaDiCaL configuration, "default" or "plain" (no pre-/inprocessing)
// hints.txt holds signed literals; they only steer decisions, never restrict.
// build: g++ -O2 -std=c++11 -I$CADICAL/src phase_solve.cpp $CADICAL/build/libcadical.a -lpthread
#include "cadical.hpp"
#include <chrono>
#include <cstdio>
#include <cstdlib>
using Clock = std::chrono::steady_clock;
struct Limit : CaDiCaL::Terminator {
  Clock::time_point end;
  bool terminate () override { return Clock::now () > end; }
};
int main (int argc, char **argv) {
  if (argc < 5) return 2;
  CaDiCaL::Solver s;
  Limit lim;
  if (!s.configure (argv[4])) return 2;
  s.set ("quiet", 1);
  s.set ("seed", atoi (argv[3]));
  int vars = 0;
  if (const char *e = s.read_dimacs (argv[1], vars, 1)) { fprintf (stderr, "%s\n", e); return 2; }
  if (argc > 5) {
    FILE *f = fopen (argv[5], "r");
    if (!f) return 2;
    for (int lit; fscanf (f, "%d", &lit) == 1;) s.phase (lit);
    fclose (f);
  }
  lim.end = Clock::now () + std::chrono::milliseconds ((long) (1000 * atof (argv[2])));
  s.connect_terminator (&lim);
  auto t0 = Clock::now ();
  int r = s.solve ();
  double dt = std::chrono::duration<double> (Clock::now () - t0).count ();
  printf ("%s %.3f\n", r == 10 ? "sat" : r == 20 ? "unsat" : "unknown", dt);
  if (r == 10) for (int v = 1; v <= vars; v++) printf ("%d ", s.val (v) > 0 ? v : -v);
  s.disconnect_terminator ();
}
