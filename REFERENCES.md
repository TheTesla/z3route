# REFERENCES.md — Quellen zu den Optimierungsansätzen

Kurze, geprüfte Literatureinstiege für die in diesem Projekt verwendeten bzw.
vorgeschlagenen Optimierungen. Kein Anspruch auf Vollständigkeit; Titel/DOIs
wurden per Websuche am 2026-12-19 geprüft.

## Geometrie & Kollision

* **Christer Ericson, _Real-Time Collision Detection_, Morgan Kaufmann 2005**,
  Kapitel 5, §5.2.1 „Separating-axis test“ (S. 156–159, Bild 5.13: Trennlinie
  P, Achse L, nicht überlappende Projektionen) und §5.2.1.1 „Robustness of
  the Separating-axis Test“:
  zwei konvexe Polygone sind disjunkt gdw. eine Achse senkrecht zu einer Kante
  des einen oder anderen Polygons existiert, auf der die Projektionen
  disjunkt sind. Grundlage für **SA9** mit den vier Normalen `x, y, x+y, x−y`
  der 45°-Gitterrichtungen.
* **S. Gottschalk, M. C. Lin, D. Manocha, „OBBTree: A Hierarchical Structure
  for Rapid Interference Detection“, SIGGRAPH 1996, S. 171–180,
  DOI 10.1145/237170.237244** — etabliert/popularisiert den
  Separating-Axis-Test (15 Achsen in 3D; „axial projection ... disjoint“);
  zitiert den Beweis in **S. Gottschalk, „Separating axis theorem“, Technical
  Report TR96-024, UNC Chapel Hill 1996**.
* **Hyperplane Separation Theorem** (Trennungssatz für konvexe Mengen,
  Minkowski/Rockafellar) — der allgemeine mathematische Satz hinter SAT.

## SAT-basiertes Routing

* **L. Luo, M. D. F. Wong, „Ordered Escape Routing Based on Boolean
  Satisfiability“, ASP-DAC 2008, S. 244–249,
  DOI 10.1109/ASP-DAC.2008.4483950** — exakte SAT-Formulierung für
  Ordered-Escape-Routing; nutzt Ordnungs-/Kanalstruktur der Pads.
* **G.-J. Nam, K. A. Sakallah, R. A. Rutenbar, „A New FPGA Detailed Routing
  Approach via Search-Based Boolean Satisfiability“, IEEE TCAD 21(6), 2002,
  S. 674–684, DOI 10.1109/TCAD.2002.1004311** — klassische gleichzeitige
  SAT-Formulierung für Detail-Routing.
* **M. N. Velev, P. Gao, „Comparison of Boolean Satisfiability Encodings on
  FPGA Detailed Routing Problems“, DATE 2008, S. 1268–1273,
  DOI 10.1109/DATE.2008.4484853** — Vergleich von SAT-Encodings und
  Symmetriebrechung.
* **„Scalable, high-quality, SAT-based multi-layer escape routing“,
  ICCAD 2016, DOI 10.1145/2966986.2967072** — SAT/MonoSAT für mehrlagiges
  PCB-Escape-Routing mit 45°/90°-Routing und Vias.
* **S.-T. Lin, H.-H. Wang, C.-Y. Kuo, Y. Chen, Y.-L. Li, „A Complete PCB
  Routing Methodology with Concurrent Hierarchical Routing“, DAC 2021,
  DOI 10.1109/DAC18074.2021.9586143** — hierarchische/parallele Zerlegung
  (simultaneous escape routing, post-SER refinement, gridless area routing) —
  Vorbild für Kanal-/Regionen-Dekomposition (O15/O31).

## SAT-Solver / Bit-Vektor-Backends

* **A. Niemetz, M. Preiner, „Bitwuzla“, CAV 2023, LNCS 13965, S. 3–17,
  DOI 10.1007/978-3-031-37703-7_1** — QF_BV/Array/FP-SMT-Solver; frühere
  Messungen auf der alten Centerline-Formel: ~143 s statt 328 s (z3-Pipeline).
* **A. Biere, K. Fazekas, M. Fleury, M. Heisinger, „CaDiCaL, Kissat,
  Paracooba, Plingeling and Treengeling Entering the SAT Competition 2020“,
  Proc. SAT Competition 2020, S. 50–53** — u. a. Kissat/CaDiCaL; Kissat war
  auf der alten Formel ~105 s solve-only (Modellrekonstruktion teuer),
  CaDiCaL als inkrementeller Kandidat.
* **Parallel solving — STP (`stp-p`)**, <https://stp.github.io/stp/parallel-solving.html>
  — paralleles Portfolio (ein Encoding, geforkte SAT-Solver mit kurzem
  Clause-Sharing, erster SAT/UNSAT gewinnt); SMT-COMP-2026-QF_BV-Parallel-Track.
* **D. Schreiber, A. Niemetz, M. Preiner, „Massively Parallel Bit-Precise
  Verification with Bitwuzla and Mallob“, TACAS 2026,
  DOI 10.1007/978-3-032-22752-2_9** — Bitwuzllob: Bitwuzla mit verteiltem
  inkrementellem SAT über Mallob; Gimsatul-Backend (nicht inkrementell) war
  in den Messungen langsamer als sequentielles Bitwuzla.

## Einordnung / was davon in diesem Projekt umgesetzt wurde

* **SA9** = Ericson/Gottschalk-SAT spezialisiert auf die 4 Oktilinear-Achsen
  plus eigene QF_BV-Optimierung (geteilte Projektionsintervalle pro Segment,
  9-Bit-signed, strikte Ungleichung ⇒ Berührung = Kollision). Keine
  Publikation gefunden, die genau dieses Encoding beschreibt.
* **Kanäle/Regionen** (O15/O31): Disjunkte konvexe Korridore pro Netz ⇒ alle
  Cross-Netz-Kollisionschecks entfallen (Soundness: Punkte im Korridor ⇒
  Segment im Korridor). Vorbild: hierarchische/escape-routing-Zerlegung
  (Lin et al. DAC 2021; Luo & Wong 2008).
* **Sequentielles Routing + Envelope** (O32): Netz-für-Netz mit fixierten
  Vorgängernetzen (SAT gegen Konstanten), um Nullsegmente deduplizierte
  Hindernisse; Heuristik (ordnungsabhängig), im Benchmark verifiziert.
* **SA9 + externe Solver** (O14): Kandidat für weitere Beschleunigung,
  Solver-Quellen siehe oben.
