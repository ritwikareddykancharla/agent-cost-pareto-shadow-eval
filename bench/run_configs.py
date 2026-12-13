"""Run agent configurations on the sampled WorkBench tasks on Bedrock.

python bench/run_configs.py --configs all --runs 3 --cap 9.0
python bench/run_configs.py --configs haiku-5.5/short --limit 5 --raw bench/raw/pilot   # pilot
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from paretoshadow.configs import ALL_CONFIGS, parse
from paretoshadow.llm import BedrockClient
from paretoshadow.runner import run_grid
from paretoshadow.tasks import load_all, sample


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", default="all")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0, help="first N sampled tasks only (pilot)")
    ap.add_argument("--raw", default="bench/raw")
    ap.add_argument("--cap", type=float, required=True, help="stop when spend in --raw reaches this (USD)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--tools", default="domains", choices=["all", "domains"])
    args = ap.parse_args()
    cfgs = ALL_CONFIGS if args.configs == "all" else [parse(c) for c in args.configs.split(",")]
    tasks = sample(load_all())
    if args.limit:
        # Spread the pilot over domains: take tasks at even strides through the sample.
        step = max(1, len(tasks) // args.limit)
        tasks = tasks[::step][: args.limit]
    out = run_grid(BedrockClient(), cfgs, tasks, args.runs, Path(args.raw), args.cap, args.workers, args.tools)
    print(out)
    sys.exit(0 if out["remaining"] == 0 else 3)


if __name__ == "__main__":
    main()
