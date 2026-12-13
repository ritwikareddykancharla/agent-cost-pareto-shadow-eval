"""Copy the results files the viewer reads into ui/data/ (and the example traces it links)."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("bench/results")
DST = Path("ui/data")
FILES = [
    "pareto.json",
    "shadow.json",
    "live_shadow.json",
    "live_shadow_aa.json",
    "spend.json",
    "pilot_estimate.json",
    "live_aa_check.json",
]

if __name__ == "__main__":
    DST.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        p = SRC / name
        if p.exists():
            shutil.copyfile(p, DST / name)
    tdir = DST / "traces"
    tdir.mkdir(exist_ok=True)
    for old in tdir.glob("*.json"):
        old.unlink()
    pareto = SRC / "pareto.json"
    if pareto.exists():
        for t in json.loads(pareto.read_text())["traces"]:
            src = Path(t["file"])
            if src.exists():
                shutil.copyfile(src, tdir / src.name)
    print(f"viewer data written to {DST}")
