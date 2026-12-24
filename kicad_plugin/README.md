# z3route als KiCad-Plugin

Autorouter mit Netzgewichten und wählbarer Darstellung, direkt im Platineneditor.
Getestet mit KiCad 10.0.8 (Linux), auch bedient im Platineneditor (`ci/gui_test.sh`). Windows und
macOS sind nicht getestet.

**Vor dem 24.12.2026 installiert? Bitte neu installieren:** Die alte Fassung ließ KiCad abstürzen, wenn
sie vorhandene Leiterbahnen ersetzte.

## Installieren

```bash
git clone <dieses Repository> && cd z3route      # falls noch nicht vorhanden
python3 kicad_plugin/install.py
```

Das Skript findet KiCad (Flatpak oder Paket), kopiert das Plugin in den
Plugin-Ordner und lädt die Rechenpakete `bitwuzla`, `shapely`, `scipy`, `numpy`
(rund 220 MB) in einen eigenen Unterordner. Das Python deines Systems bleibt
unverändert. Den schnellen Rechenkern übersetzt es mit `g++`
(`sudo apt install g++`); ohne `g++` arbeitet das Plugin mit dem langsameren
SAT-Router. Danach im Platineneditor:

1. **Werkzeuge > Externe Plugins > Plugins aktualisieren** (oder KiCad neu starten)
2. **Werkzeuge > Externe Plugins > z3route Autorouter** oder der Knopf in der Werkzeugleiste

| | |
|---|---|
| Aktualisieren | `git pull`, dann `install.py` noch einmal |
| Entfernen | `python3 kicad_plugin/install.py --remove` |
| Anderer Ordner | `--target ORDNER --python PROGRAMM` (Python, das KiCad benutzt) |

Flatpak-Ordner: `~/.var/app/org.kicad.KiCad/data/kicad/10.0/scripting/plugins/z3route`.
Taucht das Plugin nicht auf, zeigt **Externe Plugins > Plugin-Ordner öffnen**, wo KiCad sucht.

## Benutzen

Board speichern, Plugin starten, **Start**. Das Board wird erst verändert, wenn ein
Ergebnis da ist, und **Strg+Z** nimmt es zurück.

**Verlegen**

| Einstellung | Bedeutung |
|---|---|
| Aufgabe | offene Verbindungen, alles neu, nur die Netze der Auswahl neu, nur Darstellung ändern |
| Darstellung | Leiterbahnen, Bögen, Isolation, Polygone, beides auch mit Bögen |
| Signallagen | wo Leiterbahnen liegen dürfen; Flächenlagen sind anfangs aus |
| Höchstens suchen | Zeit bis zur ersten vollständigen Lösung; müssen zerschnittene Flächen verbunden werden, bis zum Vierfachen |
| Danach Länge verkürzen | Zeit für die Optimierung; **Jetzt übernehmen** beendet sie früher |
| Raster, Strafe je Via | Raster in mm; ein Via zählt wie so viele mm Leiterbahn |

**Netzgewichte** (je Netzklasse oder Netz)

Kleiner wird die Summe aus `Gewicht x (Länge + Strafe je Via)`. Ein Netz mit Gewicht
10 darf also leichtere zu Umwegen zwingen. Die Höchstlänge ist ein Ziel mit hoher
Strafe, keine Garantie. **Vorschlag** füllt die Tabelle:

* **Strom:** Klassengewicht = Breite geteilt durch die kleinste Breite
* **Frequenz:** Gewicht 5 für Netznamen wie `XTAL`, `OSC`, `CLK`, `SCK`, `SW1`, `USB`, `CANH`
* **Schaltplan:** Bauteilfeld `Route_Gewicht` (z. B. `8`) gilt für alle Netze des Bauteils
  außer Flächen; nach dem Eintragen die Platine aus dem Schaltplan aktualisieren

Gespeichert wird in `<Projekt>.z3route.json` neben dem Projekt.

**Platzieren**

Verschiebt und dreht Bauteile so, dass die Netze (nach den Netzgewichten) kurz werden.

| Einstellung | Bedeutung |
|---|---|
| Bauteile | alle außer Steckern, Tastern, Bohrungen (an Gehäusename oder Kennung wie J1, P1, SW1 erkannt), gesperrten und über den Rand ragenden; nur die Auswahl; oder nur kleine Teile bis 3 Pads (Schraublöcher zählen mit) |
| Beginnen | jetzige Platzierung verbessern oder von vorn |
| Zusätzlicher Abstand | Luft zwischen den Bauteilumrissen für Leiterbahnen |

* Seiten werden nicht gewechselt, Umrisse überlappen nicht, alles bleibt auf der Platine.
* Stützkondensatoren (beide Netze sind Flächen) bleiben bei einem Versorgungspin.
* Leiterbahnen an bewegten Bauteilen werden entfernt, danach neu **verlegen**.
* Wärme, Störungen, Bedienung und Montage kennt das Plugin nicht. Solche Teile vorher
  sperren (Taste L). Beschriftungen können danach übereinander liegen.
* Auf dichten Platinen ist die Platzierung von Hand bisher besser: Nach dem Platzieren aller
  Teile blieb das Verlegen dort unvollständig. Dann mit Strg+Z zurück oder nur kleine Teile
  bewegen. Ob es passt, zeigt erst das Verlegen.
* Braucht den übersetzten Rechenkern (`g++` beim Installieren).

**Exakt** (kleine Platinen, bis etwa 200 Verbindungen)

Verlegt alles neu oder beweist, dass es mit diesen Vorgaben nicht geht.

| Meldung | Bedeutung |
|---|---|
| vollständig verlegt | fertig, von einer zweiten Rechnung geprüft |
| bewiesen unmöglich | keine Lösung mit diesem Raster, so vielen Segmenten und Vias je Verbindung, aufgerundeten Abständen und Verbindungen von Pin zu nächstem Pin. Andere Vorgaben oder ein anderer Weg können trotzdem gehen |
| ein Pad oder eine einzelne Verbindung findet schon für sich keinen Weg | mehr Segmente erlauben oder ein anderes Raster versuchen |
| nicht entschieden | Zeit abgelaufen, keine Aussage |

Segmente und Vias sind Obergrenzen, zuerst wird mit weniger probiert. Findet sich nichts: mehr Zeit geben
(große Platinen brauchen bis zu 15 Minuten) und ein Raster wählen, das zum Pinabstand passt
(2,54 mm geteilt durch 8, 10 oder 16). Die Raster rechnen gleichzeitig, das
erste mit Lösung gewinnt; je Raster bis etwa 1 GB Speicher.

* Alle Leiterbahnen werden ersetzt; alle Netze werden Leiterbahnen, auch solche mit Fläche.
* Die Wege werden nach dem Lösen einzeln gekürzt, das Ergebnis ist nicht das kürzestmögliche; Netzgewichte wirken nicht. Zum normalen Verlegen ist der
  Reiter **Verlegen** besser. Braucht `g++` beim Installieren.

**Tausch** (Gatter und Pins)

Vor dem Verlegen dürfen gleichwertige Gatter und Pins die Netze tauschen, damit die Wege
kürzer werden. Getauscht wird nur, was du freigibst, im Reiter **Tausch** oder im Bauteilfeld
`Route_Tausch`:

| Eintrag | Bedeutung |
|---|---|
| `Gatter` | die Einheiten des Bauteils (z. B. vier Gatter eines 74xx, zwei OPVs) dürfen Plätze tauschen |
| `10,11,12` | die Netze dieser Pads sind frei tauschbar (z. B. freie Pins eines FPGA oder µC) |
| `Gatter; 10,11; 4,5` | mehreres zusammen |

* Ob Pins wirklich gleichwertig sind, prüft weder das Plugin noch KiCad. Bei Controllern und
  FPGAs muss auch das Programm zur neuen Belegung passen.
* Pads, an deren Netz schon Leiterbahnen liegen, bleiben, wie sie sind. Am besten mit
  „Alles neu verlegen" benutzen.
* Danach **Werkzeuge > Schaltplan aus Platine aktualisieren** (Haken bei „Netznamen"). KiCad 10
  erkennt dort Gatter- und Pintausche. Vorher meldet der DRC Unterschiede zum Schaltplan.
  Dieser Schritt ist laut KiCad-Handbuch so vorgesehen, von uns aber noch nicht durchgespielt.
* Entschieden wird nach einer Schätzung (Luftlinien); unter 10 % Gewinn bleibt alles, wie es ist.
* Gatter kennt KiCad ab Version 10, und nur wenn die Platine aus dem Schaltplan aktualisiert wurde.

## Regeln und Grenzen

* Breite, Abstand und Via-Maße kommen aus den Netzklassen der **gespeicherten**
  `.kicad_pro`. Eigene Regeln (`.kicad_dru`) werden nicht ausgewertet.
* Differentielle Paare und Längenabgleich gibt es nicht.
* Die Suche im Reiter Verlegen ist nicht vollständig: „offen" heißt nicht „unmöglich". Die
  angezeigte untere Schranke ist grob; der Abstand dazu ist kein Beweis für Luft.
* Nach jedem Lauf den DRC von KiCad starten.

## Testen

```bash
flatpak run --command=python3 org.kicad.KiCad kicad_plugin/test_plugin.py PLUGIN_ORDNER ARBEITSORDNER
```

`PLUGIN_ORDNER` ist der Ordner, in dem `z3route/` liegt.
