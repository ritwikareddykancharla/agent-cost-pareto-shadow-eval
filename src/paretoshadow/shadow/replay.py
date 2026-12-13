"""Trace-driven Monte Carlo replays of the shadow stream.

Graded outcomes come from recorded runs: each shadowed request draws one recorded run of the
incumbent and one of the candidate on its task. In an A/A replay the candidate is the incumbent
itself and the two runs are different recorded runs, so the null includes real run-to-run noise.
A regression is injected by turning the candidate's correct outcomes into failures after the
onset time, either uniformly (each correct outcome fails with probability delta / accuracy) or in
one domain only. Detection times and false alarms are counted over many replays.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from paretoshadow.shadow.detectors import Cusum, Sprt, mcnemar_one_sided_p
from paretoshadow.shadow.stream import SHADOW_FRACTION, build_stream

DAY = 86400.0
DETECTORS = ("cusum", "sprt", "nightly_day", "nightly_cumulative")


@dataclass
class Bank:
    """Recorded outcomes, [task, run] in {0, 1}; `domain` per task for concentrated regressions."""

    inc: np.ndarray
    cand: np.ndarray
    same_config: bool  # A/A: candidate and incumbent are the same configuration
    domain: np.ndarray

    def __post_init__(self) -> None:
        # Keep only runs recorded for every task: the outcome grid pads configurations run fewer
        # times than the others with NaN columns.
        for name in ("inc", "cand"):
            a = np.asarray(getattr(self, name), dtype=float)
            a = a[:, ~np.isnan(a).any(axis=0)]
            if a.shape[1] == 0:
                raise ValueError(f"{name}: no run recorded for every task")
            object.__setattr__(self, name, a)
        if self.same_config and self.inc.shape[1] < 2:
            raise ValueError("an A/A bank needs at least two recorded runs")


@dataclass(frozen=True)
class Scenario:
    delta: float = 0.0  # absolute accuracy drop injected into the candidate
    onset_s: float | None = None  # None: uniform time in the second day of the window
    domain: str | None = None  # inject only into tasks of this domain (all their successes fail)
    grader_error: float = 0.0  # each grade flipped with this probability
    volume: int = 1
    fraction: float = SHADOW_FRACTION
    horizon_days: int = 7


@dataclass(frozen=True)
class DetectorSettings:
    p1: float  # CUSUM / SPRT alternative for P(only candidate failed | discordant)
    h: float  # CUSUM threshold
    alpha_nightly: float = 0.05
    sprt_alpha: float = 0.05
    sprt_beta: float = 0.2


def design_p1(delta_design: float, discordance: float) -> float:
    return min(0.95, 0.5 + delta_design / (2 * discordance))


def draw_outcomes(bank: Bank, task_idx: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    runs = bank.inc.shape[1]
    ri = rng.integers(0, runs, size=len(task_idx))
    if bank.same_config and runs > 1:
        rc = (ri + rng.integers(1, runs, size=len(task_idx))) % runs  # a different recorded run
    else:
        rc = rng.integers(0, bank.cand.shape[1], size=len(task_idx))
    return bank.inc[task_idx, ri].astype(int), bank.cand[task_idx, rc].astype(int)


def inject(
    y_cand: np.ndarray, task_idx: np.ndarray, after: np.ndarray, bank: Bank, sc: Scenario, rng: np.random.Generator
) -> np.ndarray:
    y = y_cand.copy()
    if sc.domain is not None:
        hit = after & (bank.domain[task_idx] == sc.domain) & (y == 1)
        y[hit] = 0
    elif sc.delta > 0:
        acc = float(np.nanmean(bank.cand))
        f = min(1.0, sc.delta / max(acc, 1e-9))
        hit = after & (y == 1) & (rng.random(len(y)) < f)
        y[hit] = 0
    return y


def run_detectors(
    t: np.ndarray, y_inc: np.ndarray, y_cand: np.ndarray, ds: DetectorSettings, keep_trace: bool = False
) -> dict:
    """Alarm time (seconds) per detector, np.inf if none; optionally the CUSUM path."""
    alarms = {d: math.inf for d in DETECTORS}
    cus, spr = Cusum(ds.p1, ds.h), Sprt(ds.p1, ds.sprt_alpha, ds.sprt_beta)
    trace = []
    disc = y_inc != y_cand
    for i in np.flatnonzero(disc):
        x = int(y_cand[i] == 0)
        if cus.update(x) and alarms["cusum"] == math.inf:
            alarms["cusum"] = t[i]
        if spr.update(x) and alarms["sprt"] == math.inf:
            alarms["sprt"] = t[i]
        if keep_trace:
            trace.append((float(t[i]), x, cus.s))
    # Nightly checks at the end of each replayed day.
    if len(t):
        days = int(math.ceil(t.max() / DAY)) + 1
        cum_b = cum_c = 0
        for d in range(days):
            m = (t >= d * DAY) & (t < (d + 1) * DAY)
            b = int(((y_cand == 0) & (y_inc == 1) & m).sum())
            c = int(((y_cand == 1) & (y_inc == 0) & m).sum())
            cum_b, cum_c = cum_b + b, cum_c + c
            end = (d + 1) * DAY
            if alarms["nightly_day"] == math.inf and b + c > 0 and mcnemar_one_sided_p(b, c) < ds.alpha_nightly:
                alarms["nightly_day"] = end
            if (
                alarms["nightly_cumulative"] == math.inf
                and cum_b + cum_c > 0
                and mcnemar_one_sided_p(cum_b, cum_c) < ds.alpha_nightly
            ):
                alarms["nightly_cumulative"] = end
    out: dict = {"alarms": alarms}
    if keep_trace:
        out["trace"] = trace
    return out


def one_replay(
    arrivals_s: np.ndarray, bank: Bank, sc: Scenario, ds: DetectorSettings, rng: np.random.Generator
) -> dict:
    total_days = int(arrivals_s.max() // DAY) + 1
    start_day = int(rng.integers(0, max(1, total_days - sc.horizon_days + 1)))
    lo, hi = start_day * DAY, (start_day + sc.horizon_days) * DAY
    window = arrivals_s[(arrivals_s >= lo) & (arrivals_s < hi)] - lo
    s = build_stream(window, bank.inc.shape[0], rng, sc.fraction, sc.volume)
    y_inc, y_cand = draw_outcomes(bank, s.task_idx, rng)
    onset = sc.onset_s if sc.onset_s is not None else DAY + rng.random() * DAY
    if sc.delta > 0 or sc.domain is not None:
        y_cand = inject(y_cand, s.task_idx, s.times_s >= onset, bank, sc, rng)
    else:
        onset = math.inf  # no regression: every alarm is false
    if sc.grader_error > 0:
        y_inc = np.where(rng.random(len(y_inc)) < sc.grader_error, 1 - y_inc, y_inc)
        y_cand = np.where(rng.random(len(y_cand)) < sc.grader_error, 1 - y_cand, y_cand)
    res = run_detectors(s.times_s, y_inc, y_cand, ds)
    n_after = int((s.times_s >= onset).sum()) if onset != math.inf else 0
    return {
        "alarms": res["alarms"],
        "onset": onset,
        "n_shadowed": len(s.times_s),
        "n_after_onset": n_after,
        "realized_delta": float(y_inc[s.times_s >= onset].mean() - y_cand[s.times_s >= onset].mean())
        if n_after
        else 0.0,
        "times": s.times_s,
    }


def summarize(results: list[dict], horizon_s: float) -> dict:
    """Per detector: false-alarm probability (alarm before onset), detection probability within 1
    day and within the horizon after onset, and the median delay in hours and in shadowed requests."""
    out = {}
    for d in DETECTORS:
        false = 0
        within_day = within_h = 0
        delays, delays_req = [], []
        for r in results:
            a, on = r["alarms"][d], r["onset"]
            if a < on:
                false += 1
                continue
            if a == math.inf:
                continue
            delay = a - on
            within_h += 1  # the replay ends at the horizon, so any alarm after onset is within it
            within_day += delay <= DAY
            delays.append(delay / 3600)
            delays_req.append(int(((r["times"] >= on) & (r["times"] <= a)).sum()))
        n = len(results)
        out[d] = {
            "false_alarm": false / n,
            "detect_within_1d": within_day / n,
            "detect_within_horizon": within_h / n,
            "median_delay_h": float(np.median(delays)) if delays else None,
            "median_delay_requests": float(np.median(delays_req)) if delays_req else None,
        }
    return out


def simulate(
    arrivals_s: np.ndarray, bank: Bank, sc: Scenario, ds: DetectorSettings, n: int, seed: int
) -> tuple[dict, list[dict]]:
    rng = np.random.default_rng(seed)
    res = [one_replay(arrivals_s, bank, sc, ds, rng) for _ in range(n)]
    summ = summarize(res, sc.horizon_days * DAY)
    summ["mean_shadowed_per_day"] = float(np.mean([r["n_shadowed"] for r in res]) / sc.horizon_days)
    deltas = [r["realized_delta"] for r in res if r["n_after_onset"]]
    summ["mean_realized_delta"] = float(np.mean(deltas)) if deltas else 0.0
    for r in res:
        r.pop("times", None)
    return summ, res


def shadow_incumbent(outcome_grid: dict, kind: str = "relative", fraction: float = 0.95) -> str:
    """The incumbent for the shadow study: the selection rule applied to the configurations that
    have at least two recorded runs per task. The A/A replay draws the incumbent's and the
    candidate's outcomes from different recorded runs, so a configuration run once cannot serve."""
    from paretoshadow.stats import Rule

    correct = np.array(outcome_grid["correct"], dtype=float)  # [config, task, run]
    runs = (~np.isnan(correct)).any(axis=1).sum(axis=1)
    keep = np.where(runs >= 2)[0]
    if len(keep) == 0:
        raise ValueError("no configuration has two or more runs per task")
    acc = np.array([np.nanmean(correct[i]) for i in keep])
    cost = np.array([np.nanmean(np.array(outcome_grid["cost"], dtype=float)[i]) for i in keep])
    return outcome_grid["configs"][int(keep[Rule(kind, fraction).select(acc, cost)])]
