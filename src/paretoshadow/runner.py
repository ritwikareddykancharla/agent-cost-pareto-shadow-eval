"""Run configurations over tasks and repeats, append episodes to JSONL, resume, stop at a cap."""

from __future__ import annotations

import gzip
import json
import threading
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from paretoshadow.agent import Episode, dumps, run_episode
from paretoshadow.configs import Config
from paretoshadow.llm import LLMClient
from paretoshadow.tasks import Task


def raw_path(raw_dir: Path, cfg: Config) -> Path:
    return raw_dir / f"episodes.{cfg.model_key}.{cfg.prompt}.jsonl"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if path.exists():
        with open(path) as f:
            rows = [json.loads(line) for line in f if line.strip()]
    elif path.with_suffix(path.suffix + ".gz").exists():
        with gzip.open(path.with_suffix(path.suffix + ".gz"), "rt") as f:
            rows = [json.loads(line) for line in f if line.strip()]
    return rows


def load_episodes(raw_dir: Path, pattern: str = "episodes.*.jsonl") -> list[dict[str, Any]]:
    """All completed episodes (no harness error); for a repeated (config, task, run) the last wins."""
    seen: dict[tuple[str, str, int], dict[str, Any]] = {}
    paths = {p.with_suffix("") if p.suffix == ".gz" else p for p in raw_dir.glob(pattern + "*")}
    for p in sorted(paths):
        for r in read_jsonl(p):
            if r.get("harness_error"):
                continue
            seen[(r["config"], r["task_id"], int(r["run"]))] = r
    return list(seen.values())


def spent(raw_dir: Path) -> float:
    total = 0.0
    paths = {p.with_suffix("") if p.suffix == ".gz" else p for p in raw_dir.glob("*.jsonl*")}
    for p in paths:
        total += sum(r.get("cost_usd", 0.0) for r in read_jsonl(p))
    return total


class CapReached(Exception):
    pass


def run_grid(
    client: LLMClient,
    configs: Iterable[Config],
    tasks: list[Task],
    runs: int,
    raw_dir: Path,
    cap_usd: float,
    workers: int = 6,
    selection: str = "all",
    log: Any = print,
) -> dict[str, int]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    base_spend = spent(raw_dir)
    lock = threading.Lock()
    state = {"spend": base_spend, "done": 0, "errors": 0}
    jobs: list[tuple[Config, Task, int]] = []
    for cfg in configs:
        have = {(r["task_id"], int(r["run"])) for r in read_jsonl(raw_path(raw_dir, cfg)) if not r.get("harness_error")}
        for run in range(runs):
            for t in tasks:
                if (t.task_id, run) not in have:
                    jobs.append((cfg, t, run))
    log(f"{len(jobs)} episodes to run; spend so far ${base_spend:.2f}, cap ${cap_usd:.2f}")

    def work(cfg: Config, t: Task, run: int) -> Episode:
        if state["spend"] >= cap_usd:
            raise CapReached
        return run_episode(client, cfg, t, run, selection)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(work, *j): j for j in jobs}
        for fut in as_completed(futs):
            cfg, t, run = futs[fut]
            try:
                ep = fut.result()
            except CapReached:
                continue
            with lock:
                with open(raw_path(raw_dir, cfg), "a") as f:
                    f.write(dumps(ep.to_row()) + "\n")
                state["spend"] += ep.cost_usd
                state["done"] += 1
                if ep.harness_error:
                    state["errors"] += 1
                if state["done"] % 50 == 0 or ep.harness_error:
                    log(
                        f"{state['done']}/{len(jobs)} spend ${state['spend']:.2f}"
                        + (f" harness error: {ep.harness_error[:120]}" if ep.harness_error else "")
                    )
    if state["spend"] >= cap_usd:
        log(f"stopped at the cap: ${state['spend']:.2f}")
    return {"done": state["done"], "errors": state["errors"], "remaining": len(jobs) - state["done"]}
