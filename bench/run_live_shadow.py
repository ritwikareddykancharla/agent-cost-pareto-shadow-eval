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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["offline", "live"])
    ap.add_argument("--cap", type=float, required=True, help="spend cap for this step (USD)")
    ap.add_argument("--incumbent", default="")
    args = ap.parse_args()
    pareto = json.loads(Path("bench/results/pareto.json").read_text())
    grid = json.loads(Path("bench/results/outcome_grid.json").read_text())
    inc = parse(args.incumbent or shadow_incumbent(grid))
    inc_cost = next(c["cost_per_task"] for c in pareto["configs"] if c["config"] == inc.name)
    cand = candidate_of(inc)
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

    (RAW / "live").mkdir(parents=True, exist_ok=True)
    # Two episodes per shadowed request; 1.5x margin over the incumbent's measured cost per task.
    budget_requests = int(args.cap / (2 * 1.5 * inc_cost))
    res = run_live(
        client, inc, cand, runner, times, stream_tasks, s["p1"], s["h"], SPEEDUP, max_requests=budget_requests
    )
    with open(RAW / "live" / "live_episodes.jsonl", "w") as f:
        for e in res.episodes:
            f.write(json.dumps(e) + "\n")
    doc = {
        "incumbent": inc.name,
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
    Path("bench/results/live_shadow.json").write_text(json.dumps(doc, indent=1))
    print({k: v for k, v in doc.items() if k != "events"})


if __name__ == "__main__":
    main()
