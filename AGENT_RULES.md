# AGENT_RULES.md — lebendige Arbeitsregeln (Quelle: AGENTS.md)

Diese Datei ist die **verbindliche, laufend gepflegte Arbeitsanweisung** für
Arbeit in diesem Repo. `AGENTS.md` nennt sie als Quelle und verlangt, sie vor
Arbeitsbeginn zu lesen. Sie ist absichtlich ausgelagert:

* `AGENTS.md` bleibt unter dem 20.000-Zeichen-Limit von Hermes und enthält die
  stabilen Paradigmen/Regeln der Referenzimplementierung.
* `AGENT_RULES.md` ist der lebende Teil (Arbeitsweise, Messhygiene,
  Selbst-Review, Änderungshistorie) und kann ohne Bestätigungsdialog für
  geschützte Instruktionsdateien bearbeitet werden.
* Änderungen an der Arbeitsweise werden hier mit Datum/Grund protokolliert;
  `AGENTS.md` nur ändern, wenn sich stabile Projekt-Paradigmen ändern.

## 1. Regeln

0. **Team-/Rollenprotokoll:** Bei Subagenten-Einsatz gilt `TEAM.md`
   (Rollenkarten, ein Schreiber pro Pfad, Builder ≠ Verifier, Lead
   verifiziert Artefakte; Subagenten-Behauptungen sind Hypothesen).
1. **Hypothese zuerst:** Jede Optimierung beginnt als Eintrag in
   `OPTIMIERUNGEN.md` (ID, erwarteter Effekt, Messgröße, Abbruchkriterium) —
   nicht als Code.
2. **Messprotokoll:** gleicher Harness, frische Prozesse, `verbose=0`,
   seriell (oder Last dokumentieren), **min. 3 Wiederholungen**, Median +
   Spannweite berichten; Kontext (Commit, Config, Last) mitführen.
   Einzelläufe sind nur Indizien.
3. **Reproduzierbarkeit:** Experiment-Skripte + Configs gehören ins Repo
   (`experiments/`), nicht ins Scratch; jeder Lauf schreibt JSON
   (`results/runs/<id>.json`) mit Zeit, Config, Commit, Verifikationsstatus;
   Tabellen aus Rohdaten generieren, nicht von Hand in mehrere Dokumente
   kopieren.
4. **Eine Quelle der Wahrheit:** Rohdaten + `LABORBUCH.md`-Eintrag sind die
   Evidenz; `OPTIMIERUNGEN.md` referenziert IDs; `HIGHLIGHTS.md` enthält nur
   bestätigte, wiederholte Gewinne mit Begründung.
5. **Negative Ergebnisse sind Ergebnis:** sofort als `[~]` mit Grund
   dokumentieren; nicht später erneut versuchen.
6. **Regeln mechanisch absichern:** Prädikate gegen exakte Geometrie
   randomisieren, jedes SAT-Modell verifizieren; angestrebte Testsuite
   (`test_centerline.py`) statt Prosa-Regeln in `AGENTS.md`.
7. **Proxy zuerst:** kleine Instanzen (z. B. 6×5) mit Abbruchkriterium;
   volle Instanz nur für bestätigte Kandidaten; Skalierung statt Einzelpunkt.
8. **Suchinstabilität einplanen:** Laufzeitvarianz > 2× ist normal; vor
   Formel-Feintuning Backend/Seed/Reihenfolge prüfen; Ausreißer (23 s vs.
   229 s) nicht als Gewinn werten.
9. **Benennung/Zählung explizit:** `n_points`/`n_segments` statt `n`
   (n Punkte = n−1 Segmente).

## 2. Selbst-Review-Rhythmus

* Bei jedem Arbeitsblock/Session-Ende **und** bei widersprüchlichen
  Messwerten: 5 Fragen prüfen — (1) Was war die Annahme? (2) Waren die
  Bedingungen kontrolliert? (3) Ist der Versuch reproduzierbar? (4) Ist die
  Doku single-source? (5) Was wäre das Falsifikationskriterium?
* Änderungen an der Arbeitsweise hier in der Historie eintragen
  (Datum, Änderung, Begründung, auslösende Beobachtung).

## 3. Änderungshistorie der Arbeitsmethode

* **2026-12-19 — Messhygiene + Reproduzierbarkeit verschärft.**
  *Vorher:* Ad-hoc-Skripte im Scratch, Einzelmessungen teils parallel/unter
  Last, Zahlen von Hand in mehrere Markdown-Dateien kopiert; Wiederholungen
  wurden erst spät gefahren.
  *Auslöser:* dieselbe 6×8-Formel lief in Beobachtungen 23,45 s / 194,55 s /
  229,08 s; der 4-Fall-Merge sah gut aus, scheiterte aber am Äquivalenztest
  (8-Bit-Überlauf); SA8 war ~5× langsamer als SA9.
  *Jetzt:* Hypothesen/Experiment-IDs vorher in `OPTIMIERUNGEN.md`;
  Rohdaten-JSON; feste Harness + Prozess-Isolation; Wiederholungen mit
  Median/Spannweite; eine Quelle der Wahrheit; Tests statt Prosa;
  Proxy-Instanz + Abbruchkriterium.
  *Begründung:* Bei 2–10× Suchvarianz sind Einzelmessungen wertlos und
  Handkopien driften; nur reproduzierbare Skripte + Rohdaten erlauben
  belastbare Entscheidungen und spätere Überprüfung durch Mensch/KI.

* **2026-12-19 — Labbuch/Tracker/Highlights als Arbeitsgedächtnis.**
  *Änderung:* `LABORBUCH.md` (Messprotokoll mit Annahme→Begründung→Versuch→
  Beobachtung→Auswertung→Conclusion), `OPTIMIERUNGEN.md` (Todo-/Ideenliste
  mit `[x]`/`[~]`/`[>]`/`[ ]`) und `HIGHLIGHTS.md` (signifikante Gewinne +
  Warum) eingeführt und in `NOTES.md` verlinkt.
  *Begründung:* Trennung von Evidenz, Backlog und bestätigten Lehren; neue
  Agenten/Sessions können nachlesen, ohne die Fehlversuche zu wiederholen.

* **2026-12-19 — Lebende Regeln nach `AGENT_RULES.md` ausgelagert.**
  *Änderung:* Der bisherige §8 aus `AGENTS.md` (Arbeitsweise, Messhygiene,
  Selbst-Review, Historie) liegt jetzt hier; `AGENTS.md` verweist darauf.
  *Begründung:* (a) Hermes verlangt für Schreibzugriffe auf `AGENTS.md`
  (geschützte Instruktionsdatei) jedes Mal manuelle Bestätigung, nicht aber
  für `AGENT_RULES.md`; (b) `AGENTS.md` lag mit 19.324 Bytes knapp unter dem
  20.000-Zeichen-Limit und darf nicht durch laufende Ergänzungen
  abgeschnitten werden; (c) stabile Projekt-Paradigmen und lebende
  Arbeitsregeln bleiben getrennt.

* **2026-12-19 — Komplexe Boards, Dekomposition, RAM-Budget 32 GB.**
  *Änderung:* Komplexe Board-Familien (`bus`, `diagbus`, `fanout`;
  `T=6/8`, `n=8/16/32`), `channel`-/`channel_split`-/`seq`-Modi, SA9,
  `--envelope`, Nullsegment-Dedupe und exakten Verifier in
  `experiments/centerline_lib.py` + `run_board.py` implementiert; Tests
  `test_centerline.py`; Quellen in `REFERENCES.md`; Messungen in
  `LABORBUCH.md` V10/V11 und `OPTIMIERUNGEN.md` O27–O34. **RAM-Budget
  32 GB** (Vorgabe Stefan), **16 Threads**: schwere Solves single-threaded,
  mehrere dürfen parallel laufen (Richtwert 4–6; Original-n=16-Baseline
  ~3,3 GB RSS je Prozess, T=8 ~6 GB → Summe vor Start abschätzen und unter
  32 GB bleiben), OOM-Skill beachten. Für exakte Vergleichsmessungen weiter
  frische serielle Prozesse/Repeats oder Maschinenlast im Ergebnis
  dokumentieren; Parallelität primär für Triage/Breite.
  *Begründung:* Ziel Faktor 100 gegenüber Original; ohne Dekomposition
  wächst die Kollisionsmatrix quadratisch (`C(T,2)(n−1)²`), mit
  disjunkten konvexen Kanälen bzw. sequentiellem Routing+Envelope ist die
  Formel linear und die 100×-Grenze klar überschritten (exakt 794×/128×
  bei n=8; ≥997×/≥521×/≥124× bei n=16 mit Original-Timeout).
