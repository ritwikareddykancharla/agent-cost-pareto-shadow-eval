"""HTTP service: the selection rule and its bootstrap stability over recorded runs, a shadow
replay with an injected regression, and the results viewer at /."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from paretoshadow import stats
from paretoshadow.shadow import replay
from paretoshadow.shadow.stream import load_arrivals

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "bench" / "results"
UI = ROOT / "ui"

app = FastAPI(title="agent-cost-pareto-shadow-eval", version="1.0.0")


@lru_cache(maxsize=1)
def _outcomes() -> dict:
    """Per-config, per-task outcome grid exported by bench/analyze_pareto.py."""
    p = RESULTS / "outcome_grid.json"
    if not p.exists():
        raise HTTPException(503, "bench/results/outcome_grid.json missing; run `make report`")
    return json.loads(p.read_text())


def _grid() -> stats.Grid:
    d = _outcomes()
    arr = {k: np.array(d[k], dtype=float) for k in ("correct", "cost", "latency", "side_effect")}
    return stats.Grid(d["configs"], d["task_ids"], np.array(d["clusters"]), **arr)


class SelectRequest(BaseModel):
    kind: str = Field("relative", pattern="^(relative|absolute)$")
    fraction: float = Field(0.95, gt=0, le=1)
    bootstrap: int = Field(1000, ge=100, le=5000)
    single_run: bool = False


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/results/{name}")
def results(name: str) -> dict:
    p = RESULTS / f"{name}.json"
    if not p.exists() or p.parent != RESULTS:
        raise HTTPException(404, "no such results file")
    return json.loads(p.read_text())


@app.post("/select")
def select(req: SelectRequest) -> dict:
    g = _grid()
    rule = stats.Rule(req.kind, req.fraction)
    m = stats.point_metrics(g)
    chosen = rule.select(m["accuracy"], m["cost_per_task"])
    bs = stats.bootstrap(g, rule, B=req.bootstrap, single_run=req.single_run)
    return {
        "rule": rule.describe(),
        "target_accuracy": rule.target(m["accuracy"]),
        "selected": g.configs[chosen],
        "selection_share": bs["selection_share"],
        "frontier": [c for c, f in zip(g.configs, stats.frontier(m["accuracy"], m["cost_per_task"]), strict=True) if f],
    }


class ReplayRequest(BaseModel):
    incumbent: str
    delta: float = Field(0.05, ge=0, le=0.5)
    onset_hours: float | None = Field(None, ge=0)
    grader_error: float = Field(0.0, ge=0, le=0.4)
    volume: int = Field(1, ge=1, le=30)
    replays: int = Field(200, ge=10, le=2000)
    seed: int = 1


@app.post("/shadow/replay")
def shadow_replay(req: ReplayRequest) -> dict:
    d = _outcomes()
    if req.incumbent not in d["configs"]:
        raise HTTPException(404, f"unknown config {req.incumbent}")
    shadow_file = RESULTS / "shadow.json"
    if not shadow_file.exists():
        raise HTTPException(503, "bench/results/shadow.json missing; run `make report`")
    cal = json.loads(shadow_file.read_text())["detector_settings"]
    i = d["configs"].index(req.incumbent)
    y = np.array(d["correct"][i], dtype=float)
    try:
        bank = replay.Bank(y, y, True, np.array(d["domains"]))
    except ValueError as e:
        raise HTTPException(422, f"{req.incumbent}: {e}") from e
    ds = replay.DetectorSettings(cal["p1"], cal["h"])
    sc = replay.Scenario(
        delta=req.delta,
        onset_s=None if req.onset_hours is None else req.onset_hours * 3600,
        grader_error=req.grader_error,
        volume=req.volume,
    )
    summ, _ = replay.simulate(load_arrivals(), bank, sc, ds, req.replays, req.seed)
    return summ


if UI.exists():
    app.mount("/", StaticFiles(directory=UI, html=True), name="ui")
