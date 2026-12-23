#!/bin/bash
# Install the plugin into an empty folder of the KiCad container, route and
# restyle a board with it, and let KiCad check the results.
set -euo pipefail
cd "$(dirname "$0")/.."
apt-get update -qq
apt-get install -y -qq g++ python3-pip xvfb xauth > /dev/null
work=$(mktemp -d)
python3 kicad_plugin/install.py --target "$work/plugins" --python python3
test -x "$work/plugins/z3route/engine/board_route"
xvfb-run -a python3 kicad_plugin/test_plugin.py "$work/plugins" "$work/boards" 2>&1 | tee "$work/log"
grep -q "PLUGIN TEST OK" "$work/log"
python3 ci/kicad_check.py "$work"/boards/{iso,arc-iso,poly,arc-poly,arc,swap,exact}.kicad_pcb
python3 ci/kicad_check.py --silk "$work"/boards/place.kicad_pcb
python3 kicad_plugin/install.py --target "$work/plugins" --remove
test ! -e "$work/plugins/z3route"
