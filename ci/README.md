# Automatische Tests

`.github/workflows/kicad.yml` läuft bei jedem Push und Pull Request:

| Job | Inhalt |
|---|---|
| Router and solver | exakter Löser, KiCad-Import, Router, Varianten (ohne KiCad) |
| Boards | DRC, offene Verbindungen, Schaltplan-Abgleich und ERC für alle Boards in `examples/kicad` |
| Plugin | Plugin in KiCads Python installieren, routen, alle Darstellungen erzeugen, DRC der Ergebnisse |

`ci/test_kicad_check.py` baut Fehler in ein gutes Board ein (fehlende Leiterbahn, Kurzschluss,
falscher Schaltplan, defekte Datei) und verlangt, dass die Prüfung sie meldet.

Eigene Boards prüfen: `python3 ci/kicad_check.py mein/board.kicad_pcb`. Ausnahmen mit Begründung
stehen in `ci/boards.json`.

Lokal wie in der CI (Podman oder Docker):

```bash
podman run --rm --user root -v "$PWD":/w -w /w docker.io/kicad/kicad:10.0.8 bash -c '
  mkdir -p ~/.config/kicad/10.0 && cp /usr/share/kicad/template/*-lib-table ~/.config/kicad/10.0/
  python3 ci/test_kicad_check.py && python3 ci/kicad_check.py'
```
