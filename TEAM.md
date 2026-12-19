# TEAM.md — Rollen- und Koordinationsprotokoll für Subagenten

Meta-Ebene zu `AGENTS.md` / `AGENT_RULES.md`: Wie ich (Lead) ein kritisches,
aber effizientes Team aus Subagenten einsetze. Rollen sind **Verträge**
(Inputs, Outputs, Grenzen, Abnahmekriterien), keine Persönlichkeiten.
Grundsätze: wenige Rollen, ein Schreiber pro Datei, Ergebnisse als Dateien/
JSON statt Chat-Behauptungen, **Builder ≠ Verifier**, jede Rolle liefert ein
prüfbares Artefakt.

## Wann überhaupt Subagenten?

Ja für:
- unabhängige Arbeitsstränge (z. B. SA9-Einbau vs. STP/Bitwuzla-Test vs.
  unabhängige Gegenprüfung),
- Reasoning-lastige Teilaufgaben, die den Hauptkontext nicht fluten sollen,
- parallele Literatur-/Tool-Recherche,
- adversariales Review / unabhängige Verifikation.

Nein für:
- Einzelne Tool-Calls oder mechanische Arbeit (macht der Lead direkt),
- mehrere Agenten am selben Modell/Datei-Bereich (Schreibkonflikte),
- Aufgaben, die User-Interaktion brauchen (Subagenten können nicht fragen),
- zehn parallele Solverläufe (OOM/Contention; auf dieser Maschine max.
  ~3 schwere Solves gleichzeitig, siehe Skill `sat-pcb-routing`).

Hermes-Mechanik: `delegate_task` gibt jedem Subagenten isolierten Kontext und
ein eigenes Terminal, aber **gemeinsames Dateisystem**; nur der finale Bericht
kommt zurück (selbstberichtet → Lead verifiziert am Artefakt). Bis zu
10 parallele Kinder; Hintergrund-Ergebnisse kommen zwischen Turns.

## Aktuelle Arbeitsstränge (Optimierungsteams, 2026-12-19)

Jedes Team schreibt nur in seinen eigenen Ordner `experiments/team_<name>/`
(Lead integriert); Ergebnisse als `REPORT.md` + `results.json` + Skripte.
Max. 1–2 Solves gleichzeitig pro Team, Summe < 8 GB, Timeouts ≤ 120 s.

| Team | Bereich | Ziel / Frage | Ordner |
|---|---|---|---|
| A | CNF-Encoder/Präprozessor | Endpunkt-Konstprop, Gate-Inlining, kollisionsbewusstes Pattern-Matching/Subsumption; Klausel-/Var-Reduktion messen | `experiments/team_cnf_pp/` (erledigt: −62 % V/−40 % K, netto neutral wegen 17 s Preprocess) |
| B | Solver-Backends | Bitwuzla/STP auf SA9-SMT2/CNF vs. Kissat/CaDiCaL/z3; ehrliche Messung | `experiments/team_backends/` (erledigt: **Bitwuzla 0,73 s bus6_n8**, 3,5 s n16, verifiziert) |
| C | Lazy CEGAR | Near-Overlap-Batching, inkrementelles CaDiCaL/CNF statt z3-QF_BV; Iterationen senken | `experiments/team_lazy/` (erledigt: m3+Tactic bus6_n8 7,9–10,9 s; fanout m3 113 s) |
| D | Verifikation/Review | Unabhängige Prüfung der Artefakte/Behauptungen (Builder ≠ Verifier) | `experiments/team_verify/` (offen) |

## Rollen (Rollenkarten)

### L — Lead / Integrator (ich)
* **Mission:** Ziel, Plan, Priorisierung, Integration, Messhygiene, Doku als
  Single Source of Truth (`AGENT_RULES.md`, `LABORBUCH.md`, `OPTIMIERUNGEN.md`,
  `HIGHLIGHTS.md`).
* **Rechte:** entscheidet Reihenfolge, integriert Commits/Dateien, führt die
  offiziellen Benchmark-Läufe bzw. genehmigt sie; darf Hypothesen streichen.
* **Grenzen:** schreibt nicht ungeprüft Subagenten-Ergebnisse in Doku;
  verifiziert Artefakte, bevor er „erledigt“ meldet.

### E — Experiment-Engineer / Solver-Engineer
* **Mission:** konkrete Optimierung umsetzen (z. B. SA9 in Notebook,
  Encoding-Variante, n-Tuning).
* **Inputs:** Experiment-ID + Hypothese aus `OPTIMIERUNGEN.md`, betroffene
  Dateien, Abbruchkriterium.
* **Outputs:** Skript(e) unter `experiments/<id>/`, `README.md` mit
  Reproduktionskommando, `results.json` (Zeit, Config, Modell-Verify,
  Klausel-/Variablenzahl), kurzer Bericht an Lead.
* **Grenzen:** schreibt nur in `experiments/<id>/` (oder explizit
  freigegebene Dateien); **keine** Doku-Dateien außer eigenem README; kein
  Behaupten von Speedups ohne Rohdaten.

### V — Adversarial Reviewer / Verifier
* **Mission:** versucht, die Behauptung des Builders zu **widerlegen**:
  Korrektheit (Geometrie, Overflow, Nullsegmente, Startpunkt-Pinch),
  Soundness/Unsoundness, Modell-Verifikation, Reproduzierbarkeit.
* **Inputs:** Artefakt + Behauptung + Referenzmodell.
* **Outputs:** unabhängige Testdatei (nicht vom Builder importiert!) unter
  `experiments/<id>/verify_*`, Testergebnis mit Zähler/Beispielen,
  PASS/FAIL/VETO.
* **Rechte:** **Veto** gegen jede Korrektheitsbehauptung, solange ein
  Gegenbeispiel oder ein nicht verifiziertes SAT-Modell existiert.
* **Grenzen:** implementiert den Test unabhängig (kein Copy-Paste der
  Formel), schreibt keinen Produktionscode.

### A — Measurement-Auditor
* **Mission:** prüft Messprotokoll: frische Prozesse, seriell/gleiche Last,
  `verbose=0`, ≥3 Wiederholungen, Median+Spanne, Kontext dokumentiert,
  Rohdaten vorhanden; sucht Widersprüche zwischen Doku und JSON.
* **Outputs:** Audit-Notiz (Tabelle + Auffälligkeiten) in `LABORBUCH.md`-Vorschlag
  / `experiments/<id>/AUDIT.md` (Lead trägt ein).
* **Grenzen:** ändert keine Modelle; darf Messungen als „nicht belastbar“
  ablehnen (z. B. Einzellauf, Parallelkontamination).

### B — Backend-/Tool-Scout
* **Mission:** externe Solver/Features evaluieren (STP, Bitwuzla, Kissat,
  CaDiCaL, z3-Tactics/Params): API/CLI, Modellrückgabe, Build/Install,
  Lizenzen, Messwerte auf der aktuellen SA9-Formel.
* **Outputs:** `experiments/backends/<tool>/` mit Skript + JSON + kurzem
  Steckbrief (Aufruf, Vor-/Nachteile, Modellpfad).
* **Grenzen:** berührt nicht die Hauptpipeline; keine Behauptung ohne
  gemessenen Lauf; keine Installationen ohne Lead-Freigabe.

### R — Research-/Decompositions-Scout (optional, projektbezogen)
* **Mission:** Struktur-/Suchraum-Ideen recherchieren und klein prüfen:
  Kanäle/Korridore, hierarchische/sequentielle Zerlegung, n-Optimierung,
  Bounding-Box-/Monotonie-Heuristiken, Literatur (SAT-Encoding, Octilinear).
* **Outputs:** Design-Notiz mit Aufwand/erwartetem Effekt/Risiko und ggf.
  Mini-Prototyp in eigenem Ordner; keine Stilllegung des Hauptpfads.

## Koordinationsprotokoll

1. **Auftrag** enthält: Rolle (Karte oben), Experiment-ID/Hypothese, Inputs,
   Grenzen (welche Pfade schreiben), Output-Schema, Deadline/Timeout,
   Abbruchkriterium. Keine vagen „experte für X“-Prompts.
2. **Ein Schreiber pro Pfad**; gemeinsame Dateien nur Lead. Subagenten
   schreiben in `experiments/<id>/`; Kollisionen vermeiden.
3. **Ergebnis = Artefakt + kurze Nachricht**: Pfade, Zahlen mit Kontext,
   was funktioniert hat, was nicht, offene Risiken. Kein „erledigt“ ohne
   reproduzierbares Kommando.
4. **Lead verifiziert** selbst (Datei lesen, Lauf wiederholen/Log prüfen);
   Subagenten-Behauptungen sind Hypothesen.
5. **Compute-Budget:** Solves single-threaded; max. ~3 schwere Jobs parallel;
   kurze Proxys (6×5) zuerst; große 6×8-Läufe nur seriell/abgesprochen.
6. **Konfliktentscheidung:** vorregistrierte Metrik + frische Wiederholungen
   entscheiden; Reviewer-Veto auf Korrektheit bleibt bis Widerlegung.
7. **Retrospektive:** nach jedem Block 5 Selbst-Review-Fragen
   (`AGENT_RULES.md`); Rollen/Protokoll anpassen und dort mit Begründung
   dokumentieren.

## Beispielbesetzung für den nächsten Block (SA9 + Backends)

* **Lead (ich):** SA9 einbauen, Harness/Test anlegen, Doku/Integration.
* **Builder:** `experiments/sa9/` — reproduzierbares SA9-Modell + JSON-Läufe
  (oder Vorbereitung für Notebook-Patch).
* **Verifier:** unabhängiger Geometrie-/Overflow-/Modell-Verify-Test gegen
  SA9 (Veto-Recht).
* **Backend-Scout:** STP/Bitwuzla (und Kissat/CaDiCaL) auf SA9-Formel messen.
* **Auditor:** Benchmark-Protokoll und Doku-Konsistenz prüfen.
* **Decompositions-Scout (danach):** n-Optimierung + Per-Trace-Box/Korridore
  als nächstes Standalone-Experiment.

## Anti-Patterns (verboten)

* Rollen ohne Artefakt/Veto-Recht (reine „Berater“).
* Builder und Verifier in derselben Rolle.
* Mehrere Agenten editieren dieselbe Datei.
* Subagenten-Zahlen ungeprüft in HIGHLIGHTS/LABORBUCH übernehmen.
* 10 Agenten parallel rechnen lassen und dann Einzelwerte vergleichen.
* Endlose Diskussion ohne Messung — bei Unklarheit: kleines Experiment mit
  Proxy-Instanz.
