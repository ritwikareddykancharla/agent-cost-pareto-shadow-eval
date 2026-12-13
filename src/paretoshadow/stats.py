"""Statistics for Project 9: per-configuration metrics with template-clustered bootstrap
intervals, the Pareto frontier, the selection rule and the bootstrap distribution of the
selection itself."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np

B_DEFAULT = 2000
SEED = 20261213


@dataclass
class Grid:
    """Episodes arranged as arrays [config, task, run]."""

    configs: list[str]
    task_ids: list[str]
    clusters: np.ndarray  # [task] cluster (template) index
    correct: np.ndarray  # [config, task, run] float, nan where missing
    cost: np.ndarray
    latency: np.ndarray
    side_effect: np.ndarray

    @property
    def n_runs(self) -> int:
        return self.correct.shape[2]


def build_grid(rows: list[dict], task_cluster: dict[str, str], configs: list[str] | None = None) -> Grid:
    configs = configs or sorted({r["config"] for r in rows})
    task_ids = sorted(task_cluster)
    runs = 1 + max(int(r["run"]) for r in rows)
    ci = {c: i for i, c in enumerate(configs)}
    ti = {t: i for i, t in enumerate(task_ids)}
    shape = (len(configs), len(task_ids), runs)
    arrs = {k: np.full(shape, np.nan) for k in ("correct", "cost", "latency", "side_effect")}
    for r in rows:
        if r["config"] not in ci or r["task_id"] not in ti:
            continue
        idx = (ci[r["config"]], ti[r["task_id"]], int(r["run"]))
        arrs["correct"][idx] = float(r["correct"])
        arrs["cost"][idx] = r["cost_usd"]
        arrs["latency"][idx] = r["model_time_s"]
        arrs["side_effect"][idx] = float(r["side_effect"])
    names = sorted(set(task_cluster.values()))
    cl = np.array([names.index(task_cluster[t]) for t in task_ids])
    return Grid(configs, task_ids, cl, **arrs)


def cluster_resample(clusters: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Task weights from resampling clusters with replacement (all tasks of a drawn cluster)."""
    ids = np.unique(clusters)
    draw = rng.choice(ids, size=len(ids), replace=True)
    counts = np.bincount(draw, minlength=ids.max() + 1)
    return counts[clusters].astype(float)


def _wmean(x: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted mean over tasks of the run-mean, per config. x: [config, task, run]."""
    per_task = np.nanmean(x, axis=2)
    return (per_task * w).sum(axis=1) / w.sum()


def take_runs(g: Grid, k: np.ndarray) -> Grid:
    """One run per (config, task): the k-th observed run, k taken modulo the number of runs that
    exist for that cell, so a configuration run fewer times than the others still counts."""
    observed = ~np.isnan(g.correct)
    n_obs = np.maximum(observed.sum(axis=2), 1)
    order = np.argsort(~observed, axis=2, kind="stable")  # observed run indices first
    pick = np.take_along_axis(order, (k % n_obs)[:, :, None], axis=2)
    keys = ("correct", "cost", "latency", "side_effect")
    return Grid(g.configs, g.task_ids, g.clusters, **{x: np.take_along_axis(getattr(g, x), pick, axis=2) for x in keys})


def point_metrics(g: Grid, w: np.ndarray | None = None) -> dict[str, np.ndarray]:
    w = np.ones(len(g.task_ids)) if w is None else w
    acc = _wmean(g.correct, w)
    cost = _wmean(g.cost, w)
    return {
        "accuracy": acc,
        "cost_per_task": cost,
        "cost_per_correct": np.where(acc > 0, cost / np.maximum(acc, 1e-12), np.inf),
        "side_effect_rate": _wmean(g.side_effect, w),
    }


def frontier(acc: np.ndarray, cost: np.ndarray) -> np.ndarray:
    """Boolean mask of configurations not dominated in (higher accuracy, lower cost)."""
    n = len(acc)
    keep = np.ones(n, dtype=bool)
    for i in range(n):
        for j in range(n):
            if i != j and acc[j] >= acc[i] and cost[j] <= cost[i] and (acc[j] > acc[i] or cost[j] < cost[i]):
                keep[i] = False
                break
    return keep


@dataclass(frozen=True)
class Rule:
    """Cheapest configuration whose accuracy reaches the target.

    kind "relative": target = fraction x the best configuration's accuracy (both measured).
    kind "absolute": target = fraction (an accuracy), and if no configuration reaches it the
    most accurate one is chosen.
    """

    kind: str = "relative"
    fraction: float = 0.95

    def target(self, acc: np.ndarray) -> float:
        return self.fraction * float(acc.max()) if self.kind == "relative" else self.fraction

    def select(self, acc: np.ndarray, cost: np.ndarray) -> int:
        ok = np.where(acc >= self.target(acc) - 1e-12)[0]
        if len(ok) == 0:
            return int(np.argmax(acc))
        return int(ok[np.argmin(cost[ok])])

    def describe(self) -> str:
        if self.kind == "relative":
            return f"cheapest configuration with accuracy >= {self.fraction:.0%} of the best configuration's"
        return f"cheapest configuration with accuracy >= {self.fraction:.0%} (most accurate if none reaches it)"


def percentile_ci(samples: np.ndarray, alpha: float = 0.05) -> tuple[float, float]:
    lo, hi = np.nanpercentile(samples, [100 * alpha / 2, 100 * (1 - alpha / 2)], axis=0)
    return lo, hi


def bootstrap(g: Grid, rule: Rule, B: int = B_DEFAULT, seed: int = SEED, single_run: bool = False) -> dict:
    """Template-clustered bootstrap of every metric, the frontier and the selection.

    With `single_run`, each replicate also draws one run per (config, task), which is the
    evaluation a team with one run per configuration would have.
    """
    rng = np.random.default_rng(seed)
    C = len(g.configs)
    accs = np.empty((B, C))
    costs = np.empty((B, C))
    cpcs = np.empty((B, C))
    sel = np.empty(B, dtype=int)
    on_front = np.zeros(C)
    for b in range(B):
        w = cluster_resample(g.clusters, rng)
        gg = g
        if single_run:
            gg = take_runs(g, rng.integers(0, 1 << 30, size=(C, len(g.task_ids))))
        m = point_metrics(gg, w)
        accs[b], costs[b], cpcs[b] = m["accuracy"], m["cost_per_task"], m["cost_per_correct"]
        sel[b] = rule.select(m["accuracy"], m["cost_per_task"])
        on_front += frontier(m["accuracy"], m["cost_per_task"])
    counts = Counter(sel.tolist())
    return {
        "accuracy": accs,
        "cost_per_task": costs,
        "cost_per_correct": cpcs,
        "selection_share": {g.configs[i]: counts.get(i, 0) / B for i in range(C)},
        "frontier_share": {g.configs[i]: float(on_front[i] / B) for i in range(C)},
        "selections": sel,
    }


def latency_percentiles(g: Grid) -> dict[str, tuple[float, float]]:
    out = {}
    for i, c in enumerate(g.configs):
        x = g.latency[i].ravel()
        x = x[~np.isnan(x)]
        out[c] = (float(np.percentile(x, 50)), float(np.percentile(x, 95)))
    return out


def latency_ci(g: Grid, B: int = 1000, seed: int = SEED) -> dict[str, dict[str, tuple[float, float]]]:
    """Cluster-bootstrap intervals for the p50 and p95 episode latency."""
    rng = np.random.default_rng(seed)
    C = len(g.configs)
    p50 = np.empty((B, C))
    p95 = np.empty((B, C))
    for b in range(B):
        w = cluster_resample(g.clusters, rng).astype(int)
        idx = np.repeat(np.arange(len(g.task_ids)), w)
        for i in range(C):
            x = g.latency[i, idx].ravel()
            x = x[~np.isnan(x)]
            p50[b, i], p95[b, i] = np.percentile(x, [50, 95])
    return {
        c: {"p50": tuple(np.percentile(p50[:, i], [2.5, 97.5])), "p95": tuple(np.percentile(p95[:, i], [2.5, 97.5]))}
        for i, c in enumerate(g.configs)
    }


def paired_diff(g: Grid, a: int, b: int, B: int = B_DEFAULT, seed: int = SEED) -> tuple[float, float, float]:
    """Accuracy of config a minus config b on the same tasks, with a cluster-bootstrap 95% CI."""
    rng = np.random.default_rng(seed)
    d = np.nanmean(g.correct[a], axis=1) - np.nanmean(g.correct[b], axis=1)
    point = float(d.mean())
    bs = np.empty(B)
    for i in range(B):
        w = cluster_resample(g.clusters, rng)
        bs[i] = (d * w).sum() / w.sum()
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return point, float(lo), float(hi)


def subsample_selection(g: Grid, rule: Rule, n_clusters: int, B: int = 1000, seed: int = SEED) -> dict[str, float]:
    """Selection shares when only `n_clusters` templates (drawn without replacement) are evaluated."""
    rng = np.random.default_rng(seed)
    ids = np.unique(g.clusters)
    counts: Counter[int] = Counter()
    for _ in range(B):
        keep = rng.choice(ids, size=n_clusters, replace=False)
        w = np.isin(g.clusters, keep).astype(float)
        m = point_metrics(g, w)
        counts[rule.select(m["accuracy"], m["cost_per_task"])] += 1
    return {g.configs[i]: counts.get(i, 0) / B for i in range(len(g.configs))}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, c - h), min(1.0, c + h))
