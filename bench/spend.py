"""Actual Bedrock spend by component, from the token counts in bench/raw/."""

from __future__ import annotations

import json
from pathlib import Path

from paretoshadow.runner import read_jsonl

COMPONENTS = {
    "pilot": "bench/raw/pilot",
    "pareto grid (9 configurations)": "bench/raw",
    "candidate offline run": "bench/raw/candidate",
    "live shadow run, candidate without the date": "bench/raw/live",
    "live shadow run, A/A control": "bench/raw/live_aa",
}


def total(d: Path, recursive: bool = False) -> tuple[float, int]:
    paths = {p.with_suffix("") if p.suffix == ".gz" else p for p in d.glob("*.jsonl*")}
    rows = [r for p in paths for r in read_jsonl(p)]
    return sum(r.get("cost_usd", 0.0) for r in rows), len(rows)


if __name__ == "__main__":
    out = {}
    for name, d in COMPONENTS.items():
        cost, n = total(Path(d)) if Path(d).exists() else (0.0, 0)
        out[name] = {"usd": round(cost, 4), "episodes": n}
    smoke = (
        json.loads(Path("bench/results/smoke.json").read_text()) if Path("bench/results/smoke.json").exists() else {}
    )
    out["smoke checks (estimated)"] = {"usd": smoke.get("usd", 0.0), "episodes": 0}
    doc = {
        "components": out,
        "total_bedrock_usd": round(sum(v["usd"] for v in out.values()), 4),
        "cap_bedrock_usd": 12.0,
        "hf_jobs_usd": 0.0,
        "cap_hf_jobs_usd": 2.0,
        "note": "Episode records include the ones that ended in a harness error and were re-run: "
        "their partial token use was billed.",
    }
    Path("bench/results/spend.json").write_text(json.dumps(doc, indent=1))
    print(json.dumps(doc, indent=1))
