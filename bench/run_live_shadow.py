"""Live shadow run on Bedrock and the offline measurement of the same candidate.

  python bench/run_live_shadow.py offline --cap 1.0   # candidate on the 138 tasks, one run
  python bench/run_live_shadow.py live --cap 3.0      # replay days 1-3 of the window live

The candidate is the incumbent configuration with a prompt that lost its current-date sentences
(prompts.PROMPTS["<name>-nodate"]); everything else is identical.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from paretoshadow.agent import run_episode
from paretoshadow.configs import Config, parse
from paretoshadow.llm import BedrockClient
from paretoshadow.runner import run_grid
from paretoshadow.shadow.live import run_live
from paretoshadow.shadow.replay import shadow_incumbent
from paretoshadow.shadow.stream import load_arrivals, shadowed
from paretoshadow.tasks import load_all, sample

RAW = Path("bench/raw")
LIVE_DAYS = 3
SALT = "live-2026-12-13"
SPEEDUP = 200.0


def candidate_of(inc: Config) -> Config:
    return Config(inc.model_key, inc.prompt + "-nodate")


def offline_delta(grid: dict, cand: Config) -> dict:
    """Candidate (one run on the 138 tasks) minus the incumbent's per-task mean over its runs,
    with a template-bootstrap 95% interval."""
    from paretoshadow.runner import load_episodes
    from paretoshadow.shadow.replay import shadow_incumbent

    inc = shadow_incumbent(grid)
    i = grid["configs"].index(inc)
    y_inc = np.nanmean(np.array(grid["correct"][i], dtype=float), axis=1)
    got = {e["task_id"]: float(e["correct"]) for e in load_episodes(RAW / "candidate") if e["config"] == cand.name}
    keep = np.array([t in got for t in grid["task_ids"]])
    y_c = np.array([got.get(t, np.nan) for t in grid["task_ids"]])
    d = (y_c - y_inc)[keep]
    cl = np.array(grid["clusters"])[keep]
    rng = np.random.default_rng(20261213)
    ids = np.unique(cl)
    bs = []
    for _ in range(2000):
        pick = rng.choice(ids, size=len(ids))
        w = np.array([np.sum(pick == c) for c in cl], dtype=float)
        bs.append((d * w).sum() / w.sum())
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return {
        "tasks": int(keep.sum()),
        "candidate_accuracy": round(float(y_c[keep].mean()), 4),
        "incumbent_accuracy": round(float(y_inc[keep].mean()), 4),
        "delta": round(float(d.mean()), 4),
        "ci": [round(float(lo), 4), round(float(hi), 4)],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["offline", "live"])
    ap.add_argument("--cap", type=float, required=True, help="spend cap for this step (USD)")
    ap.add_argument("--incumbent", default="")
    ap.add_argument("--aa", action="store_true", help="live A/A control: the candidate is the incumbent itself")
    args = ap.parse_args()
    pareto = json.loads(Path("bench/results/pareto.json").read_text())
    grid = json.loads(Path("bench/results/outcome_grid.json").read_text())
    inc = parse(args.incumbent or shadow_incumbent(grid))
    inc_cost = next(c["cost_per_task"] for c in pareto["configs"] if c["config"] == inc.name)
    cand = inc if args.aa else candidate_of(inc)
    tag = "_aa" if args.aa else ""
    tasks = sample(load_all())
    client = BedrockClient()

    if args.mode == "offline":
        out = run_grid(client, [cand], tasks, 1, RAW / "candidate", args.cap, selection="domains")
        print(out)
        return

    arrivals = load_arrivals()
    window = arrivals[arrivals < LIVE_DAYS * 86400]
    idx = [i for i in range(len(window)) if shadowed(i, SALT)]
    times = window[idx]
    rng = np.random.default_rng(20261213)
    stream_tasks = [tasks[j] for j in rng.integers(0, len(tasks), size=len(times))]
    s = json.loads(Path("bench/results/shadow.json").read_text())["detector_settings"]

    def runner(c, cfg, task, i):
        return run_episode(c, cfg, task, i, "domains")

    live_dir = RAW / f"live{tag}"
    live_dir.mkdir(parents=True, exist_ok=True)
    # Two episodes per shadowed request; 1.5x margin over the incumbent's measured cost per task.
    budget_requests = int(args.cap / (2 * 1.5 * inc_cost))
    res = run_live(
        client, inc, cand, runner, times, stream_tasks, s["p1"], s["h"], SPEEDUP, max_requests=budget_requests
    )
    with open(live_dir / "live_episodes.jsonl", "w") as f:
        for e in res.episodes:
            f.write(json.dumps(e) + "\n")
    doc = {
        "incumbent": inc.name,
        "candidate_offline": None if args.aa else offline_delta(grid, cand),
        "candidate": cand.name,
        "salt": SALT,
        "speedup": SPEEDUP,
        "days": LIVE_DAYS,
        "shadowed_in_window": len(times),
        "p1": s["p1"],
        "h": s["h"],
        "alarm_at_request": res.alarm_at_request,
        "alarm_replay_t_h": None if res.alarm_replay_t_s is None else res.alarm_replay_t_s / 3600,
        "events": [asdict(e) for e in res.events],
        "spend_usd": sum(e["cost_usd"] for e in res.episodes),
    }
    Path(f"bench/results/live_shadow{tag}.json").write_text(json.dumps(doc, indent=1))
    print({k: v for k, v in doc.items() if k != "events"})


if __name__ == "__main__":
    main()
