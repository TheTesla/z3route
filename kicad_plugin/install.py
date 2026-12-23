"""Install the z3route plugin into KiCad (Linux: flatpak or package).

  python3 kicad_plugin/install.py            find KiCad, install, load the solver packages
  python3 kicad_plugin/install.py --remove   uninstall
  --target DIR    plugin folder to use instead of the detected one
  --python CMD    interpreter KiCad uses, e.g. on macOS or Windows (not tested there)
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = ["kicad_route.py", "board_engine.py", "kicad_io.py", "kicad_variants.py", "kicad_swap.py", "kicad_place.py", "kicad_exact.py", "run_custom_cnf.py", "cnf_encoder.py"]
PACKAGES = ["bitwuzla", "shapely", "scipy", "numpy"]
APP = "org.kicad.KiCad"


def newest(pattern):
    ds = [d for d in glob.glob(os.path.expanduser(pattern)) if os.path.basename(d).replace(".", "").isdigit()]
    return max(ds, key=lambda d: [int(v) for v in os.path.basename(d).split(".")], default=None)


def detect():
    """[(name, plugin folder, python command)]"""
    out = []
    if shutil.which("flatpak") and subprocess.run(["flatpak", "info", APP], capture_output=True).returncode == 0:
        d = newest(f"~/.var/app/{APP}/data/kicad/*")
        if d:
            out.append(("KiCad (Flatpak) " + os.path.basename(d), d + "/scripting/plugins", ["flatpak", "run", "--command=python3", APP]))
    if shutil.which("pcbnew"):
        d = newest("~/.local/share/kicad/*")
        if d:
            out.append(("KiCad " + os.path.basename(d), d + "/scripting/plugins", ["python3"]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target")
    ap.add_argument("--python")
    ap.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    found = detect()
    python = [a.python] if a.python else found[0][2] if found else ["python3"]
    places = [("angegeben", a.target, python)] if a.target else found
    if not places:
        sys.exit("KiCad nicht gefunden. Bitte --target (Plugin-Ordner) und --python angeben.")
    for name, folder, py in places:
        dst = os.path.join(os.path.abspath(os.path.expanduser(folder)), "z3route")
        if os.path.isdir(dst):
            if not os.path.exists(os.path.join(dst, "boardio.py")):
                sys.exit(f"{dst} gehört nicht zu diesem Plugin, nichts geändert.")
            shutil.rmtree(dst)
        if a.remove:
            print(f"{name}: entfernt ({dst})")
            continue
        shutil.copytree(os.path.join(HERE, "z3route"), dst, ignore=shutil.ignore_patterns("__pycache__", "lib", "engine"))
        os.makedirs(dst + "/engine")
        for f in ENGINE:
            shutil.copy(os.path.join(HERE, "..", "experiments", f), dst + "/engine")
        fast = shutil.which("g++") and all(subprocess.run(["g++", "-O3", "-march=native", "-std=c++20", "-static", "-w", os.path.join(HERE, "..", "experiments", n + ".cpp"),
                                                           "-o", dst + "/engine/" + n]).returncode == 0 for n in ("board_route", "board_place", "exact_layers"))
        if not fast:
            print("Hinweis: g++ fehlt, es bleibt beim langsameren SAT-Router, und Platzieren und Exakt gehen nicht.")
        print(f"{name}: {dst}\nLade {', '.join(PACKAGES)} …", flush=True)
        r = subprocess.run([*py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--target", dst + "/lib", *PACKAGES])
        if r.returncode:
            sys.exit("Die Pakete ließen sich nicht laden (Internetverbindung, pip?).")
        print("Fertig. Im Platineneditor: Werkzeuge > Externe Plugins > Plugins aktualisieren, dann z3route Autorouter.")


if __name__ == "__main__":
    main()
