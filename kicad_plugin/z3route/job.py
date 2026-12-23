"""Run the router outside of KiCad's own process."""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def python():
    """KiCad's interpreter as a program (sys.executable is KiCad itself inside the editor)."""
    if os.path.basename(sys.executable).lower().startswith("python"):
        return sys.executable
    near = [os.path.join(p, n) for p in (os.path.dirname(sys.executable), os.path.join(sys.prefix, "bin"), sys.prefix) for n in ("python3", "python.exe", "python")]
    return next((p for p in near if os.path.isfile(p)), None) or shutil.which("python3") or "python3"


def installed():
    return bool(glob.glob(os.path.join(HERE, "lib", "bitwuzla*"))) and os.path.exists(os.path.join(HERE, "engine", "kicad_route.py"))


class Job:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="z3route_")
        self.board, self.out = os.path.join(self.dir, "board.kicad_pcb"), os.path.join(self.dir, "out")
        self.stop_file, self.p = os.path.join(self.dir, "stop"), None

    def start(self, script, args):
        env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "lib"), PYTHONUNBUFFERED="1", PYTHONNOUSERSITE="1")
        self.p = subprocess.Popen([python(), os.path.join(HERE, "engine", script), self.board, "--out", self.out, *args], cwd=self.dir, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        return self.p.stdout

    def route(self, cfg, layers, seconds, optimize, jobs, use_planes, nets):
        with open(os.path.join(self.dir, "weights.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        fast = os.path.exists(os.path.join(HERE, "engine", "board_route"))
        args = ["--engine", "negotiate" if fast else "sat", "--layers", ",".join(layers), "--timeout", str(seconds), "--optimize", str(optimize), "--jobs", str(jobs), "--grid", str(cfg.get("grid", 0.25)),
                "--weights", os.path.join(self.dir, "weights.json"), "--progress", "--stop", self.stop_file]
        return self.start("kicad_route.py", args + (["--use-planes"] if use_planes else []) + (["--nets", ",".join(nets)] if nets else []))

    def can(self, program):
        return any(os.path.exists(os.path.join(HERE, "engine", program + e)) for e in ("", ".exe"))

    def can_place(self):
        return self.can("board_place")

    def exact(self, layers, grids, segments, vias, seconds):
        return self.start("kicad_exact.py", ["--layers", ",".join(layers), "--grid", ",".join(map(str, grids)), "--segments", str(segments), "--vias", str(vias), "--timeout", str(seconds)])

    def place(self, cfg, uuids, fresh, seconds, gap, turn, jobs, small=None):
        """uuids: footprints to move, None = all that may move"""
        with open(os.path.join(self.dir, "weights.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        args = ["--weights", os.path.join(self.dir, "weights.json"), "--seconds", str(seconds), "--gap", str(gap), "--jobs", str(jobs)]
        if uuids is not None:
            with open(os.path.join(self.dir, "uuids"), "w") as f:
                f.write("\n".join(uuids))
            args += ["--uuids", os.path.join(self.dir, "uuids"), "--connectors"]          # chosen by hand: connectors, too
        return self.start("kicad_place.py", args + (["--fresh"] if fresh else []) + ([] if turn else ["--no-turn"]) + (["--small", str(small)] if small else []))

    def style(self, name):
        return self.start("kicad_variants.py", ["--only", name])

    def result(self, ext):
        with open(self.out + ext, encoding="utf-8") as f:
            return json.load(f)

    def finish_early(self):
        open(self.stop_file, "w").close()

    def close(self):
        if self.p and self.p.poll() is None:
            self.p.kill()
            self.p.wait()
        shutil.rmtree(self.dir, ignore_errors=True)
