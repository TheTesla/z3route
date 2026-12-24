"""Settings and progress window."""
import os
import threading
import traceback

import wx
import wx.grid

from . import boardio as bio
from .job import Job, installed

STYLES = [("Leiterbahnen", None), ("Leiterbahnen mit Bögen", "arc"), ("Isolation (45°)", "iso"), ("Isolation mit Bögen", "arc-iso"),
          ("Kupferpolygone (45°)", "poly"), ("Kupferpolygone mit Bögen", "arc-poly")]


def number(text, default=None):
    try:
        return float(str(text).replace(",", "."))
    except ValueError:
        return default


def exact_text(t):
    """One line per grid; only a real proof is called impossible."""
    if t["result"] == "unsat":
        return "ein Pad oder eine einzelne Verbindung findet schon für sich keinen Weg: zu wenige Segmente, oder das Aufrunden auf dieses Raster" if t.get("note") else "bewiesen unmöglich (mit diesen Segmenten und Vias)"
    if t["result"] == "unknown":
        return "nicht entschieden, die Zeit hat nicht gereicht" if not t.get("problems") else "Ergebnis von der Regelprüfung abgelehnt"
    return "nicht anwendbar: " + t.get("message", t["result"])


class Dialog(wx.Dialog):
    def __init__(self, parent, board):
        super().__init__(parent, title="z3route Autorouter", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.board, self.job, self.stage = board, None, None
        cfg = bio.load_settings(board) if board.GetFileName() else {}
        opt = cfg.get("dialog", {})
        planes, self.selected = bio.plane_nets(board), bio.selected_nets(board)
        self.rows = bio.net_table(board)
        top = wx.BoxSizer(wx.VERTICAL)
        book = wx.Notebook(self)
        # --- routing
        p = wx.Panel(book)
        g = wx.FlexGridSizer(cols=2, vgap=6, hgap=10)
        g.AddGrowableCol(1)

        def row(label, w, tip=""):
            g.Add(wx.StaticText(p, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(w, 1, wx.EXPAND)
            w.SetToolTip(tip)
            return w
        self.what = row("Aufgabe", wx.Choice(p, choices=["Offene Verbindungen verlegen", "Alles neu verlegen", f"Nur Netze der Auswahl neu ({len(self.selected)})", "Nur Darstellung ändern"]))
        self.what.SetSelection(2 if self.selected else 0)
        self.style = row("Darstellung", wx.Choice(p, choices=[t for t, _ in STYLES]))
        self.style.SetSelection(next((k for k, (_, s) in enumerate(STYLES) if s == opt.get("style")), 0))
        self.names = bio.copper_layers(board)
        self.layers = row("Signallagen", wx.CheckListBox(p, choices=[n + (f"  (Fläche {planes[n]})" if n in planes else "") for n in self.names]))
        for k, n in enumerate(self.names):
            self.layers.Check(k, n in opt["layers"] if "layers" in opt else n not in planes)
        self.seconds = row("Höchstens suchen (s)", wx.SpinCtrl(p, min=5, max=3600, initial=int(opt.get("seconds", 60))))
        self.optimize = row("Danach Länge verkürzen (s)", wx.SpinCtrl(p, min=0, max=3600, initial=int(opt.get("optimize", 30))), "0 = erste vollständige Lösung nehmen")
        self.jobs = row("Prozesse", wx.SpinCtrl(p, min=1, max=64, initial=int(opt.get("jobs", max(1, (os.cpu_count() or 2) // 2)))))
        self.grid = row("Raster (mm)", wx.TextCtrl(p, value=str(cfg.get("grid", 0.25))))
        self.via = row("Strafe je Via (mm)", wx.TextCtrl(p, value=str(cfg.get("via_mm", 3))), "Ein Via zählt so viel wie diese Leiterbahnlänge")
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(g, 1, wx.EXPAND | wx.ALL, 10)
        box.Add(wx.StaticText(p, label="Breiten, Abstände und Vias kommen aus den Netzklassen des gespeicherten Projekts."), 0, wx.ALL, 10)
        p.SetSizer(box)
        book.AddPage(p, "Verlegen")
        # --- weights
        p = wx.Panel(book)
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(wx.StaticText(p, label="Hohes Gewicht = kurzer Weg geht vor (Strom, Frequenz). Leer = Wert der Klasse, sonst 1."), 0, wx.ALL, 8)
        self.classes = sorted({c for _, c, _, _ in self.rows})
        self.cg = self.table(p, ["Netzklasse", "Gewicht"], [(c,) for c in self.classes])
        self.ng = self.table(p, ["Netz", "Klasse", "Pads", "Gewicht", "Höchstlänge mm"], [(n, c, str(k)) for n, c, _, k in self.rows])
        box.Add(self.cg, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        box.Add(self.ng, 3, wx.EXPAND | wx.ALL, 8)
        b = wx.Button(p, label="Vorschlag aus Breite, Netznamen und Bauteilfeld")
        b.Bind(wx.EVT_BUTTON, lambda e: self.fill(bio.suggestion(self.board)))
        box.Add(b, 0, wx.ALL, 8)
        p.SetSizer(box)
        book.AddPage(p, "Netzgewichte")
        # --- placement
        p = wx.Panel(book)
        g = wx.FlexGridSizer(cols=2, vgap=6, hgap=10)
        g.AddGrowableCol(1)
        self.chosen = bio.selected_parts(board)

        def row(label, w):
            g.Add(wx.StaticText(p, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(w, 1, wx.EXPAND)
            return w
        self.p_what = row("Bauteile", wx.Choice(p, choices=["Alle außer Steckern, Tastern, Bohrungen, Gesperrten", f"Nur die Auswahl ({len(self.chosen)})", "Nur kleine Teile (bis 3 Pads), ICs bleiben"]))
        self.p_what.SetSelection(1 if self.chosen else 0)
        self.p_fresh = row("Beginnen", wx.Choice(p, choices=["mit der jetzigen Platzierung (verbessern)", "von vorn"]))
        self.p_fresh.SetSelection(0)
        self.p_seconds = row("Rechenzeit (s)", wx.SpinCtrl(p, min=2, max=3600, initial=int(opt.get("place_seconds", 20))))
        self.p_gap = row("Zusätzlicher Abstand (mm)", wx.TextCtrl(p, value=str(opt.get("place_gap", 0.25))))
        self.p_turn = row("Drehen", wx.CheckBox(p, label="in 90°-Schritten erlaubt"))
        self.p_turn.SetValue(bool(opt.get("place_turn", True)))
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(g, 0, wx.EXPAND | wx.ALL, 10)
        self.b_place = wx.Button(p, label="Platzieren")
        self.b_place.Bind(wx.EVT_BUTTON, self.on_place)
        box.Add(self.b_place, 0, wx.LEFT | wx.BOTTOM, 10)
        box.Add(wx.StaticText(p, label="Ziel sind kurze Netze nach den Netzgewichten, ohne überlappende Bauteilumrisse.\n"
                              "Leiterbahnen an bewegten Bauteilen werden entfernt, danach neu verlegen.\n"
                              "Wärme, Störungen, Bedienung und Montage kennt das Plugin nicht.\nSolche Bauteile vorher sperren (Taste L). Stecker werden an Namen erkannt, bitte prüfen."), 0, wx.ALL, 10)
        p.SetSizer(box)
        book.AddPage(p, "Platzieren")
        # --- exact answer
        p = wx.Panel(book)
        g = wx.FlexGridSizer(cols=2, vgap=6, hgap=10)
        g.AddGrowableCol(1)

        def row(label, w):
            g.Add(wx.StaticText(p, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(w, 1, wx.EXPAND)
            return w
        self.e_grids = row("Raster (mm), gleichzeitig", wx.TextCtrl(p, value=str(opt.get("exact_grids", "0.635; 0.3175; 0.254; 0.15875; 0.5; 0.25"))))
        self.e_segments = row("Segmente je Verbindung, höchstens", wx.SpinCtrl(p, min=1, max=12, initial=int(opt.get("exact_segments", 12))))
        self.e_vias = row("Vias je Verbindung, höchstens", wx.SpinCtrl(p, min=0, max=4, initial=int(opt.get("exact_vias", 4))))
        self.e_seconds = row("Höchstens rechnen (s)", wx.SpinCtrl(p, min=5, max=7200, initial=int(opt.get("exact_seconds", 120))))
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(g, 0, wx.EXPAND | wx.ALL, 10)
        self.b_exact = wx.Button(p, label="Alles neu verlegen oder Unmöglichkeit beweisen")
        self.b_exact.Bind(wx.EVT_BUTTON, self.on_exact)
        box.Add(self.b_exact, 0, wx.LEFT | wx.BOTTOM, 10)
        box.Add(wx.StaticText(p, label="Für kleine Platinen (bis etwa 200 Verbindungen). Lagen: wie im Reiter Verlegen.\n"
                              "Ersetzt alle Leiterbahnen. Alle Netze werden Leiterbahnen, auch die von Flächen.\n"
                              "„Unmöglich“ gilt nur für diese Raster, Segmente und Vias, mit aufgerundeten Abständen\n"
                              "und Verbindungen von Pin zu nächstem Pin. Wege werden danach nur einzeln gekürzt."), 0, wx.ALL, 10)
        p.SetSizer(box)
        book.AddPage(p, "Exakt")
        # --- exchange of gates and pins
        p = wx.Panel(book)
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(wx.StaticText(p, label="Hier eintragen, was gleichwertig ist und vor dem Verlegen getauscht werden darf:\n"
                              "Gatter = die Einheiten des Bauteils;  10,11,12 = die Netze dieser Pads;  mehreres mit ; trennen.\n"
                              "Leer = nichts tauschen. Ob ein Tausch erlaubt ist (Programm, Datenblatt), prüft niemand außer dir.\n"
                              "Wirkt nur auf Netze ohne Leiterbahnen. Danach: Werkzeuge > Schaltplan aus Platine aktualisieren."), 0, wx.ALL, 8)
        self.parts = bio.swap_table(board)
        known = {r for r, _, _ in self.parts}
        self.parts += [(r, 0, "") for r in sorted(cfg.get("swap") or {}) if r not in known]
        self.sg = self.table(p, ["Bauteil", "Gatter", "Tausch erlaubt"], [(r, str(k or "")) for r, k, _ in self.parts] + [("", "")] * 5)
        for i in range(len(self.parts), len(self.parts) + 5):
            self.sg.SetReadOnly(i, 0, False)                 # other parts, e.g. a controller with free pins
        self.sg.SetColSize(2, 330)
        box.Add(self.sg, 1, wx.EXPAND | wx.ALL, 8)
        line = wx.BoxSizer(wx.HORIZONTAL)
        self.gain = wx.TextCtrl(p, value=str(cfg.get("swap_gain", 10)))
        line.Add(wx.StaticText(p, label="Nur tauschen, wenn die betroffenen Netze geschätzt mindestens so viel kürzer werden (%):"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        line.Add(self.gain, 0)
        box.Add(line, 0, wx.ALL, 8)
        p.SetSizer(box)
        book.AddPage(p, "Tausch")
        self.fill({**cfg, "swap": {**{r: s for r, _, s in self.parts if s}, **(cfg.get("swap") or {})}})
        top.Add(book, 1, wx.EXPAND | wx.ALL, 8)
        self.log = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 110))
        top.Add(self.log, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        line = wx.BoxSizer(wx.HORIZONTAL)
        self.b_save, self.b_go, self.b_stop, self.b_close = (wx.Button(self, label=t) for t in ("Einstellungen speichern", "Start", "Jetzt übernehmen", "Schließen"))
        for b, f in ((self.b_save, self.on_save), (self.b_go, self.on_start), (self.b_stop, self.on_stop), (self.b_close, self.on_close)):
            b.Bind(wx.EVT_BUTTON, f)
            line.Add(b, 0, wx.ALL, 5)
        self.b_stop.Disable()
        top.Add(line, 0, wx.ALIGN_RIGHT | wx.ALL, 3)
        self.SetSizer(top)
        self.SetSize((680, 760))
        self.Bind(wx.EVT_CLOSE, self.on_close)
        if not board.GetFileName():
            self.say("Bitte das Board zuerst speichern.")
            self.b_go.Disable()
            self.b_save.Disable()
        elif not installed():
            self.say("Rechenkern fehlt. Bitte kicad_plugin/install.py ausführen.")
            self.b_go.Disable()

    def table(self, parent, head, rows):
        t = wx.grid.Grid(parent)
        t.CreateGrid(len(rows), len(head))
        t.SetRowLabelSize(0)
        for k, h in enumerate(head):
            t.SetColLabelValue(k, h)
        for i, r in enumerate(rows):
            for k, v in enumerate(r):
                t.SetCellValue(i, k, v)
                t.SetReadOnly(i, k)
        t.AutoSizeColumns()
        t.SetColSize(0, max(170, t.GetColSize(0)))
        return t

    def fill(self, cfg):
        s = lambda v: "" if v is None else f"{v:g}"
        for i, c in enumerate(self.classes):
            self.cg.SetCellValue(i, 1, s((cfg.get("classes") or {}).get(c)))
        for i, r in enumerate(self.rows):
            self.ng.SetCellValue(i, 3, s((cfg.get("nets") or {}).get(r[0])))
            if "max_mm" in cfg:
                self.ng.SetCellValue(i, 4, s(cfg["max_mm"].get(r[0])))

        if "swap" in cfg:
            for i, r in enumerate(self.parts):
                self.sg.SetCellValue(i, 2, cfg["swap"].get(r[0], ""))

    def swaps(self):
        self.sg.SaveEditControlValue()
        cell = lambda i, k: self.sg.GetCellValue(i, k).strip()
        return {cell(i, 0): cell(i, 2) for i in range(self.sg.GetNumberRows()) if cell(i, 0) and cell(i, 2)}

    def settings(self):
        self.cg.SaveEditControlValue()
        self.ng.SaveEditControlValue()
        col = lambda g, names, k: {n: v for i, n in enumerate(names) if (v := number(g.GetCellValue(i, k))) is not None and v > 0}
        nets = [r[0] for r in self.rows]
        return {"via_mm": max(0, number(self.via.GetValue(), 3)), "grid": number(self.grid.GetValue(), 0.25) or 0.25, "classes": col(self.cg, self.classes, 1),
                "nets": col(self.ng, nets, 3), "max_mm": col(self.ng, nets, 4), "swap": self.swaps(), "swap_gain": max(0, number(self.gain.GetValue(), 10)),
                "dialog": {"style": STYLES[self.style.GetSelection()][1], "layers": self.checked(), "seconds": self.seconds.GetValue(),
                           "optimize": self.optimize.GetValue(), "jobs": self.jobs.GetValue(), "place_seconds": self.p_seconds.GetValue(),
                           "place_gap": max(0, number(self.p_gap.GetValue(), 0.25)), "place_turn": self.p_turn.GetValue(),
                           "exact_grids": self.e_grids.GetValue(), "exact_segments": self.e_segments.GetValue(), "exact_vias": self.e_vias.GetValue(), "exact_seconds": self.e_seconds.GetValue()}}

    def checked(self):
        return [n for k, n in enumerate(self.names) if self.layers.IsChecked(k)]

    def say(self, text):
        self.log.AppendText(text + "\n")

    def on_save(self, _):
        bio.save_settings(self.board, self.settings())
        self.say("Gespeichert: " + os.path.basename(bio.settings_path(self.board)))

    def busy(self, on):
        self.b_go.Enable(not on)
        self.b_place.Enable(not on)
        self.b_exact.Enable(not on)
        self.b_save.Enable(not on)
        self.b_stop.Enable(on and self.stage == "route")
        self.b_close.SetLabel("Abbrechen" if on else "Schließen")

    def on_start(self, _):
        if not self.checked():
            return self.say("Mindestens eine Signallage wählen.")
        what = self.what.GetSelection()
        if what == 2 and not self.selected:
            return self.say("Es ist nichts ausgewählt.")
        self.on_save(None)
        self.cfg = self.settings()
        # nets whose tracks are replaced: None = none, [] = all
        self.redo = {0: None, 1: [], 2: self.selected, 3: None}[what]
        try:
            self.next_style() if what == 3 else self.start_route()
        except Exception:
            self.failed()

    def on_place(self, _):
        only = self.p_what.GetSelection() == 1
        if only and not self.chosen:
            return self.say("Es ist kein Bauteil ausgewählt.")
        self.on_save(None)
        d = (cfg := self.settings())["dialog"]
        try:
            job = Job()
            if not job.can_place():
                job.close()
                return self.say("Zum Platzieren fehlt der übersetzte Rechenkern: g++ installieren, dann install.py noch einmal ausführen.")
            self.stage, self.job = "place", job
            bio.write_copy(self.board, job.board)
            self.listen(job.place(cfg, self.chosen if only else None, self.p_fresh.GetSelection() == 1, d["place_seconds"], d["place_gap"], d["place_turn"], d["jobs"], 3 if self.p_what.GetSelection() == 2 else None))
            self.say(f"Platzieren läuft, {d['place_seconds']} s …")
        except Exception:
            self.failed()

    def on_exact(self, _):
        grids = [v for t in self.e_grids.GetValue().replace(";", " ").split() if (v := number(t)) and v > 0]
        if not self.checked() or not grids:
            return self.say("Mindestens eine Signallage und ein Raster angeben.")
        self.on_save(None)
        d = self.settings()["dialog"]
        try:
            job = Job()
            if not job.can("exact_layers"):
                job.close()
                return self.say("Dafür fehlt der übersetzte Rechenkern: g++ installieren, dann install.py noch einmal ausführen.")
            self.stage, self.job = "exact", job
            bio.write_copy(self.board, job.board, [])
            self.listen(job.exact(d["layers"], grids, d["exact_segments"], d["exact_vias"], d["exact_seconds"]))
            self.say("Exakte Suche läuft …")
        except Exception:
            self.failed()

    def start_route(self):
        self.stage, self.job = "route", Job()
        bio.write_copy(self.board, self.job.board, self.redo)
        planes = bio.plane_nets(self.board)
        d = self.cfg["dialog"]
        self.listen(self.job.route(self.cfg, d["layers"], d["seconds"], d["optimize"], d["jobs"], any(l in planes for l in d["layers"]), self.redo))
        self.say("Suche läuft …")

    def next_style(self):
        style = STYLES[self.style.GetSelection()][1]
        if not style:
            if self.what.GetSelection() == 3:
                bio.delete_zones(self.board)
                bio.finish(self.board)
            return self.end("Fertig. Mit Strg+Z lässt sich alles zurücknehmen.")
        self.stage, self.job = "style", Job()
        bio.write_copy(self.board, self.job.board)
        self.listen(self.job.style(style))
        self.say("Darstellung wird abgeleitet …")

    def listen(self, stream):
        self.busy(True)
        job = self.job

        def read():
            for text in stream:
                wx.CallAfter(self.line, job, text.rstrip())
            wx.CallAfter(self.done, job, job.p.wait())
        threading.Thread(target=read, daemon=True).start()

    def line(self, job, text):
        if job is not self.job:
            return
        w = text.split()
        if w[:1] == ["open"]:
            self.say(f"{float(w[1]):.0f} s: noch {w[2]} Netze offen")
        elif w[:1] == ["progress"]:
            self.say(f"{float(w[1]):.0f} s: gewichtete Länge {float(w[2]):.0f} ({100 * (1 - float(w[2]) / max(float(w[3]), 1e-9)):.1f} % kürzer als die erste Lösung)")
        elif w[:1] == ["swap"]:
            self.say(f"Tausch: {w[1]} Pads bekommen ein anderes Netz, geschätzte Länge {w[2]} -> {w[3]}" if w[1] != "0" else "Tausch: kein ausreichender Gewinn, alles bleibt")
        elif text.startswith(("warning", "Traceback", "ValueError")) or "Error" in text:
            self.say(text)

    def done(self, job, code):
        if job is not self.job:
            return
        try:
            if self.stage == "place":
                r = job.result(".json") if os.path.exists(job.out + ".json") else {"result": "error", "message": f"Rechenkern endete mit {code}"}
                if r["result"] != "ok":
                    return self.end("Keine Platzierung gefunden: " + r["message"])
                bio.apply_place(self.board, r)
                self.what.SetSelection(0)
                self.end(f"{r['moved']} Bauteile bewegt, geschätzte gewichtete Länge {r['estimate_before']:.0f} -> {r['estimate_after']:.0f}. "
                         "Bitte ansehen, dann im Reiter Verlegen auf Start. Beschriftungen können übereinander liegen." if r["moved"] else "Nichts Besseres gefunden, alles bleibt.")
            elif self.stage == "exact":
                r = job.result(".json") if os.path.exists(job.out + ".json") else {"result": "error", "tried": [{"grid_mm": 0, "result": "error", "message": f"Rechenkern endete mit {code}"}]}
                if r["result"] == "sat":
                    bio.apply_route(self.board, r, [])
                    return self.end(f"Vollständig verlegt: Raster {r['grid_mm']} mm, {r['vias']} Vias, {r['track_mm']} mm. Bitte Flächen füllen (B) und den DRC starten.")
                for t in r["tried"]:
                    self.say(f"Raster {t['grid_mm']} mm: " + exact_text(t))
                self.end("Keine Lösung, das Board bleibt unverändert.")
            elif self.stage == "route":
                r = job.result(".json")
                if "tracks" not in r or r["result"] == "error":
                    return self.end("Keine Lösung gefunden: " + "; ".join(r.get("problems", [])[:3]))
                bio.apply_route(self.board, r, self.redo)
                if (r.get("swap") or {}).get("pads"):
                    self.say("Getauscht: " + ", ".join(f"{a}.{b} = {n or 'frei'}" for a, b, n in r["swap"]["pads"]) + ". Bitte den Schaltplan aus der Platine aktualisieren.")
                self.say(f"{r['vias']} Vias, {r['track_mm']} mm. Gewichtete Länge {r['cost']}, untere Schranke {r['cost_bound']}.")
                if r["result"] != "sat":
                    return self.end("Unvollständig, offen: " + ", ".join(sorted({n.partition('|')[0] for n in r["missing"]})[:12]))
                self.close_job()
                self.next_style()
            else:
                if code or not os.path.exists(job.out + ".items.json"):
                    return self.end("Darstellung nicht möglich, das Board bleibt bei Leiterbahnen.")
                bio.apply_style(self.board, job.result(".items.json"), STYLES[self.style.GetSelection()][1])
                self.end("Fertig. Mit Strg+Z lässt sich alles zurücknehmen.")
        except Exception:
            self.failed()

    def failed(self):
        self.end(traceback.format_exc())

    def end(self, text):
        self.close_job()
        self.busy(False)
        self.say(text)

    def close_job(self):
        if self.job:
            job, self.job = self.job, None
            job.close()

    def on_stop(self, _):
        if self.job:
            self.job.finish_early()
            self.b_stop.Disable()

    def on_close(self, _):
        if self.job:
            self.end("Abgebrochen.")
        else:
            self.EndModal(wx.ID_CLOSE)
