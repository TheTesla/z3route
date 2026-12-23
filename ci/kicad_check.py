"""KiCad checks for continuous integration: DRC, open connections, schematic parity, ERC.

  python3 ci/kicad_check.py                          all boards of ci/boards.json
  python3 ci/kicad_check.py my/board.kicad_pcb ...   any boards, everything must be clean
  --rules FILE   list of {"boards": glob, ...}; the first matching entry counts:
                 "unrouted": true   open connections are allowed
                 "schematic": true  a schematic of the same name must exist
                 "silk": true       overlapping lettering is allowed (also --silk; freshly placed boards)
                 "erc", "drc": N    number of accepted ERC messages / DRC errors (with "reason")
  --junit FILE, --summary FILE      reports (JUnit XML, Markdown)

Needs kicad-cli (or the KiCad flatpak) and Python only.  Exit code 1 if a board fails.
"""
import argparse
import glob
import json
import os
import sys
import time
from xml.sax.saxutils import escape, quoteattr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
import kicad_drc


def judge(rule, r):
    """List of problems of one report."""
    bad = []
    n = sum(v for k, v in r["errors"].items() if not (rule.get("silk") and k.startswith("silk_")))
    if n > rule.get("drc", 0):
        bad.append(f"{n} DRC errors {dict(r['errors'])}: " + "; ".join(r["samples"]))
    if r["unconnected"] and not rule.get("unrouted"):
        bad.append(f"{r['unconnected']} open connections")
    if r["parity"]:
        bad.append(f"{r['parity']} differences to the schematic")
    if (r["erc"] or 0) > rule.get("erc", 0):
        bad.append(f"{r['erc']} ERC messages {r['erc_types']}")
    if rule.get("schematic") and r["erc"] is None:
        bad.append("schematic is missing")
    return bad


def collect(rules):
    """{board: rule}; every pattern must match something, so a renamed board cannot vanish unnoticed."""
    out = {}
    for rule in rules:
        hit = sorted(glob.glob(os.path.join(ROOT, rule["boards"]), recursive=True))
        if not hit:
            sys.exit(f"no board matches {rule['boards']}")
        for b in hit:
            out.setdefault(b, rule)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("boards", nargs="*")
    ap.add_argument("--rules", default=os.path.join(ROOT, "ci", "boards.json"))
    ap.add_argument("--silk", action="store_true", help="for boards named here: lettering may overlap")
    ap.add_argument("--junit")
    ap.add_argument("--summary")
    a = ap.parse_args()
    if a.boards:
        jobs = {os.path.abspath(b): {"silk": True} if a.silk else {} for b in a.boards}
    else:
        with open(a.rules, encoding="utf-8") as f:
            jobs = collect(json.load(f))
    rows, version = [], "?"
    for board, rule in jobs.items():
        t0, r = time.time(), None
        name = os.path.relpath(board, ROOT) if board.startswith(ROOT) else board
        try:
            r = kicad_drc.drc(board)
            version, bad = r["version"], judge(rule, r)
        except Exception as e:                               # an unreadable board is a failure, not a crash of the check
            bad = [f"check failed: {e}"]
        rows.append((name, rule, r, bad, time.time() - t0))
        print(("FAIL " if bad else "ok   ") + name, *bad, sep="\n       " if bad else "", flush=True)
    failed = sum(bool(x[3]) for x in rows)
    if a.junit:
        with open(a.junit, "w", encoding="utf-8") as f:
            f.write(f'<?xml version="1.0" encoding="UTF-8"?>\n<testsuite name="kicad" tests="{len(rows)}" failures="{failed}">\n')
            for name, _, _, bad, dt in rows:
                f.write(f"  <testcase classname=\"kicad\" name={quoteattr(name)} time=\"{dt:.2f}\">" + (f"<failure>{escape(chr(10).join(bad))}</failure>" if bad else "") + "</testcase>\n")
            f.write("</testsuite>\n")
    if a.summary:
        with open(a.summary, "a", encoding="utf-8") as f:
            f.write(f"### KiCad {version}: {len(rows) - failed} of {len(rows)} boards ok\n\n| Board | DRC | open | parity | ERC | |\n|---|---:|---:|---:|---:|---|\n")
            for name, rule, r, bad, _ in rows:
                v = [sum(r["errors"].values()), r["unconnected"], "" if r["parity"] is None else r["parity"], "" if r["erc"] is None else r["erc"]] if r else [""] * 4
                note = "; ".join(bad).replace("|", "/").replace("\n", " ") if bad else rule.get("reason") or ("unrouted" if rule.get("unrouted") else "")
                f.write(f"| {'❌' if bad else '✅'} {name} | " + " | ".join(map(str, v)) + f" | {note} |\n")
    print(f"KiCad {version}: {len(rows) - failed} of {len(rows)} boards ok")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
