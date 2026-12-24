"""Everything that touches the open board (no user interface)."""
import json
import os
import re

import pcbnew

FIELD = "Route_Gewicht"
SWAP_FIELD = "Route_Tausch"
FAST = re.compile(r"(XTAL|OSC|CLK|CLOCK|SCK|SCLK|(^|[/_])SW\d*$|USB|_[PN]$|CAN\d*[HL]$)", re.I)
MM = pcbnew.ToMM


def vec(p):
    return pcbnew.VECTOR2I(pcbnew.FromMM(float(p[0])), pcbnew.FromMM(float(p[1])))


def settings_path(board):
    return os.path.splitext(board.GetFileName())[0] + ".z3route.json"


def load_settings(board):
    try:
        with open(settings_path(board), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_settings(board, cfg):
    with open(settings_path(board), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1, ensure_ascii=False)


def copper_layers(board):
    return [board.GetLayerName(l) if False else pcbnew.LayerName(l) for l in board.GetEnabledLayers().CuStack()]


def plane_nets(board):
    """{layer: net} of zones covering most of the board."""
    box = board.GetBoardEdgesBoundingBox()
    size, out = max(1, box.GetWidth() * box.GetHeight()), {}
    for z in board.Zones():
        if not z.GetIsRuleArea() and z.GetNetname() and z.GetBoundingBox().GetWidth() * z.GetBoundingBox().GetHeight() > 0.8 * size:
            for l in z.GetLayerSet().CuStack():
                out[pcbnew.LayerName(l)] = z.GetNetname()
    return out


def net_table(board):
    """[(net, class, width in mm, pads)] of nets with at least two pads."""
    count = {}
    for p in board.GetPads():
        if p.GetNetname():
            count[p.GetNetname()] = count.get(p.GetNetname(), 0) + 1
    out = []
    for n, k in sorted(count.items()):
        if k > 1:
            c = board.FindNet(n).GetNetClassSlow() if hasattr(pcbnew.NETINFO_ITEM, "GetNetClassSlow") else None
            name = board.FindNet(n).GetNetClassName().split(",")[0]
            out.append((n, name, MM(c.GetTrackWidth()) if c else 0.0, k))
    return out


def suggestion(board):
    """Weights from the track width (current), net names (frequency) and part fields."""
    rows, planes = net_table(board), set(plane_nets(board).values())
    base = min([w for _, _, w, _ in rows if w] or [1])
    classes = {c: round(w / base, 1) for _, c, w, _ in rows if w > base}
    nets = {n: 5.0 for n, _, _, _ in rows if FAST.search(n) and n not in planes}
    for f in board.GetFootprints():
        if f.HasField(FIELD):
            try:
                w = float(f.GetFieldText(FIELD).replace(",", "."))
            except ValueError:
                continue
            for p in f.Pads():
                if p.GetNetname() and p.GetNetname() not in planes:
                    nets[p.GetNetname()] = max(w, nets.get(p.GetNetname(), 0))
    return {"classes": classes, "nets": nets}


def unit_counts(path):
    """{reference: units} from the saved file; KiCad 10.0 does not hand them to Python."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return {}
    out = {}
    for m in re.finditer(r"^\t\(footprint .*?^\t\)$", text, re.S | re.M):
        ref = re.search(r'\(property "Reference" "([^"]*)"', m.group(0))
        if ref:
            out[ref.group(1)] = len(re.findall(r"^\t{3}\(unit$", m.group(0), re.M))
    return out


def swap_table(board):
    """[(reference, units, text of the part field)] of parts with several units or the swap field."""
    out, count = [], unit_counts(board.GetFileName())
    for f in board.GetFootprints():
        text = f.GetFieldText(SWAP_FIELD).strip() if f.HasField(SWAP_FIELD) else ""
        units = count.get(f.GetReference(), 0)
        if units > 1 or text:
            out.append((f.GetReference(), units, text))
    return sorted(out)


def apply_swap(board, pads):
    """Give the pads [[reference, number, net]] their new nets."""
    new = {(r, p): n for r, p, n in pads}
    for f in board.GetFootprints():
        for p in f.Pads():
            n = new.get((f.GetReference(), p.GetNumber()))
            if n is not None:
                p.SetNet(board.FindNet(n)) if n else p.SetNetCode(0)


def selected_nets(board):
    out = {t.GetNetname() for t in board.GetTracks() if t.IsSelected()} | {p.GetNetname() for p in board.GetPads() if p.IsSelected()}
    for f in board.GetFootprints():
        if f.IsSelected():
            out |= {p.GetNetname() for p in f.Pads()}
    return sorted(out - {""})


def write_copy(board, path, without=None):
    """Save a copy; `without`: None or the nets whose tracks are left out (empty = all).
    Zones made by this plugin are always left out."""
    drop = [z for z in board.Zones() if z.GetZoneName().startswith("z3route")]
    if without is not None:
        drop += [t for t in board.GetTracks() if not without or t.GetNetname() in without]
    hidden = {i.m_Uuid.AsString() for i in drop}
    pcbnew.SaveBoard(path, board, True)
    if hidden:                                               # the open board is not touched for this
        text = open(path, encoding="utf-8").read()
        open(path, "w", encoding="utf-8").write(cut(text, hidden))
    src, dst = (os.path.splitext(p)[0] for p in (board.GetFileName(), path))
    for ext in (".kicad_pro", ".kicad_dru"):
        if os.path.exists(src + ext):
            with open(src + ext, encoding="utf-8") as f, open(dst + ext, "w", encoding="utf-8") as g:
                g.write(f.read())


def cut(text, uuids):
    """Remove top-level items (segment, arc, via, zone) with these ids."""
    out, pos = [], 0
    for m in re.finditer(r"^\t\((segment|arc|via|zone)\n.*?^\t\)\n", text, re.S | re.M):
        u = re.search(r'^\t\t\(uuid "([^"]+)"\)', m.group(0), re.M)
        if u and u.group(1) in uuids:
            out.append(text[pos:m.start()])
            pos = m.end()
    return "".join(out) + text[pos:]


def delete(board, items):
    """In the editor the undo list still needs the items: Delete() would crash it. In a script nobody else holds them."""
    drop = board.Remove if pcbnew.IsActionRunning() else board.Delete
    for i in items:
        drop(i)


def delete_zones(board):
    delete(board, [z for z in board.Zones() if z.GetZoneName().startswith("z3route")])


def add_track(board, net, layer, a, b, w, mid=None):
    t = pcbnew.PCB_ARC(board) if mid else pcbnew.PCB_TRACK(board)
    t.SetStart(vec(a))
    if mid:
        t.SetMid(vec(mid))
    t.SetEnd(vec(b))
    t.SetWidth(pcbnew.FromMM(w))
    t.SetLayer(board.GetLayerID(layer))
    t.SetNet(board.FindNet(net))
    board.Add(t)


def selected_parts(board):
    return [f.m_Uuid.AsString() for f in board.GetFootprints() if f.IsSelected()]


def apply_place(board, res):
    """Move the parts [[id, reference, x, y, angle]] and remove the tracks of their nets."""
    if not res["parts"]:
        return
    delete_zones(board)
    delete(board, [t for t in board.GetTracks() if t.GetNetname() in set(res["nets"])])
    parts = {f.m_Uuid.AsString(): f for f in board.GetFootprints()}
    for uid, _, x, y, angle in res["parts"]:
        parts[uid].SetPosition(vec((x, y)))
        parts[uid].SetOrientationDegrees(angle)
    finish(board)


def apply_route(board, res, nets=None):
    """Replace the tracks of `nets` (None: keep all existing ones)."""
    delete_zones(board)
    if nets is not None:
        delete(board, [t for t in board.GetTracks() if not nets or t.GetNetname() in nets])
    apply_swap(board, (res.get("swap") or {}).get("pads", []))
    for net, layer, a, b, w in res["tracks"]:
        add_track(board, net, layer, a, b, w)
    for net, p, size, drill in res["via_list"]:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(vec(p))
        v.SetWidth(pcbnew.FromMM(size))
        v.SetDrill(pcbnew.FromMM(drill))
        v.SetNet(board.FindNet(net))
        board.Add(v)
    finish(board)


def apply_style(board, items, name):
    delete_zones(board)
    if items["tracks"] is not None:
        delete(board, [t for t in board.GetTracks() if t.Type() != pcbnew.PCB_VIA_T])
        for net, layer, a, b, w in items["tracks"]:
            add_track(board, net, layer, a, b, w)
        for net, layer, a, m, b, w in items["arcs"]:
            add_track(board, net, layer, a, b, w, m)
    for k, (net, layer, pts, clr) in enumerate(items["zones"]):
        z = pcbnew.ZONE(board)
        z.SetLayer(board.GetLayerID(layer))
        z.SetNet(board.FindNet(net))
        z.SetZoneName(f"z3route {name}")
        o = z.Outline()
        o.NewOutline()
        for p in pts:
            v = vec(p)
            o.Append(v.x, v.y)
        z.SetAssignedPriority(k + 1)
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetLocalClearance(pcbnew.FromMM(clr))
        z.SetMinThickness(pcbnew.FromMM(0.2))
        board.Add(z)
    finish(board)


def finish(board):
    board.BuildConnectivity()
    if board.Zones():
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()
