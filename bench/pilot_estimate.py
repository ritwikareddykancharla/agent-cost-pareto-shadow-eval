"""Cost estimate for the full plan from the pilot episodes; written before the full run."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from paretoshadow.runner import load_episodes
from paretoshadow.tasks import load_all, sample

RUNS = 3
CAP = 12.0

if __name__ == "__main__":
    rows = load_episodes(Path("bench/raw/pilot"))
    n_tasks = len(sample(load_all()))
    by = defaultdict(list)
    for r in rows:
        by[r["config"]].append(r)
    per = {
        c: {
            "episodes": len(v),
            "correct": sum(r["correct"] for r in v),
            "mean_cost": sum(r["cost_usd"] for r in v) / len(v),
            "mean_model_time_s": sum(r["model_time_s"] for r in v) / len(v),
            "mean_model_calls": sum(r["n_model_calls"] for r in v) / len(v),
        }
        for c, v in sorted(by.items())
    }
    grid = sum(p["mean_cost"] for p in per.values()) * n_tasks * RUNS
    # The plan actually run (decided from this pilot): the eight lower-cost configurations with
    # three runs each and Sonnet 5.5 with the full prompt only, one run.
    plan = (
        sum(p["mean_cost"] for c, p in per.items() if not c.startswith("sonnet")) * n_tasks * RUNS
        + per["sonnet-5.5/full"]["mean_cost"] * n_tasks
    )
    pilot = sum(r["cost_usd"] for r in rows)
    doc = {
        "pilot_tasks": len({r["task_id"] for r in rows}),
        "pilot_spend": round(pilot, 4),
        "per_config": per,
        "full_grid_tasks": n_tasks,
        "full_grid_runs": RUNS,
        "estimate_all_ten_configs_three_runs": round(grid, 2),
        "plan": "8 configurations x 3 runs + sonnet-5.5/full x 1 run, 138 tasks",
        "estimate_plan": round(plan, 2),
        "grid_cap": 9.3,
        "cap_bedrock": CAP,
    }
    Path("bench/results").mkdir(parents=True, exist_ok=True)
    Path("bench/results/pilot_estimate.json").write_text(json.dumps(doc, indent=1))
    for c, p in per.items():
        print(
            f"{c:18s} ${p['mean_cost']:.5f}/episode  {p['correct']}/{p['episodes']}  {p['mean_model_time_s']:.1f}s  {p['mean_model_calls']:.1f} calls"
        )
    print(f"pilot spend ${pilot:.3f}; all ten x {RUNS} runs ${grid:.2f}; plan ${plan:.2f}")
