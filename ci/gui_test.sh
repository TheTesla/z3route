#!/bin/bash
# Operate the plugin in the real board editor on a virtual screen: toolbar button,
# exact tab, placement tab, close, undo, save. The editor has to survive all of it and the
# undone board has to equal the original. test_plugin.py cannot see this: without the editor
# there is no undo list. Positions belong to the KiCad version of the container.
set -euo pipefail
cd "$(dirname "$0")/.."
shots=${1:-/tmp/shots}; mkdir -p "$shots"
apt-get update -qq
apt-get install -y -qq g++ python3-pip xvfb xauth xdotool imagemagick openbox > /dev/null
python3 kicad_plugin/install.py --target "$HOME/.local/share/kicad/10.0/scripting/plugins" --python python3 | tail -1
w=$(mktemp -d)
cp examples/kicad/oshw/ecc83-pp.kicad_pcb "$w/e.kicad_pcb"; cp examples/kicad/oshw/ecc83-pp.kicad_pro "$w/e.kicad_pro"; cp "$w/e.kicad_pcb" "$w/before.kicad_pcb"
export DISPLAY=:7
Xvfb :7 -screen 0 1500x950x24 > /dev/null 2>&1 &
sleep 3; openbox > /dev/null 2>&1 &
sleep 1; pcbnew "$w/e.kicad_pcb" > "$w/log" 2>&1 &
editor=$!
shot() { import -window root "$shots/$1.png"; }
fail() { echo "FAILED: $1"; shot failed; tail -5 "$w/log"; exit 1; }
alive() { sleep 3; kill -0 $editor 2> /dev/null || fail "the editor crashed: $1"; }
window() { xdotool search --onlyvisible --name "$1" 2> /dev/null | tail -1; }
await() { for _ in $(seq "$3"); do [ -n "$(window "$1")" ] && return; sleep 1; done; fail "$2"; }
click() { xdotool mousemove "$1" "$2" click 1; sleep 1; }
dialog() { # open it at a fixed place
    click 1232 63; await "z3route Autorouter" "dialog does not open" 20
    xdotool windowmove "$(window 'z3route Autorouter')" 0 20; sleep 1
}
saved() { rm -f "$w/e.kicad_pcb"; click 1190 860; xdotool key Escape key ctrl+s; for _ in $(seq 20); do sleep 1; [ -s "$w/e.kicad_pcb" ] && { sleep 2; return; }; done; fail "not saved"; }
undo() { click 1190 860; xdotool key Escape; for _ in $(seq "$1"); do xdotool key ctrl+z; sleep 3; done; }
same() { python3 - "$w/before.kicad_pcb" "$w/e.kicad_pcb" "$1" 2>> "$w/log" <<'PY' || fail "$2"
import sys, pcbnew
def read(p):
    b = pcbnew.LoadBoard(p)
    return (sorted((t.GetClass(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y, t.GetLayer(), t.GetNetname()) for t in b.GetTracks()),
            sorted((f.GetReference(), f.GetPosition().x, f.GetPosition().y, f.GetOrientationDegrees()) for f in b.GetFootprints()))
a, b = read(sys.argv[1]), read(sys.argv[2])
r = f"tracks {'same' if a[0] == b[0] else 'changed'}, parts {'same' if a[1] == b[1] else 'moved'}"
print(r, file=sys.stdout)
sys.exit(r != sys.argv[3])
PY
}
await "KiCad Setup|PCB Editor" "the editor does not start" 120
sleep 15
for _ in $(seq 8); do [ -n "$(window 'KiCad Setup')" ] || break; click 942 703; done             # first start: Next ... Finish
await "PCB Editor" "no editor window" 60
sleep 10; shot editor
dialog; click 225 211                                         # both layers
click 355 67; shot exact; click 195 278; sleep 25; shot exact_done
click 622 754; alive "after an exact layout"; shot routed
saved; same "tracks changed, parts same" "the exact layout did not arrive"
undo 1; alive "after undo"; saved; same "tracks same, parts same" "undo does not restore the board"
dialog; click 272 67; click 69 305; sleep 32; shot placed
click 622 754; alive "after placement"
saved; same "tracks changed, parts moved" "the placement did not arrive"
undo 1; alive "after undoing the placement"; saved; same "tracks same, parts same" "undo does not restore the placement"
echo "GUI TEST OK"
