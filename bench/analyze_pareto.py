"""Project 9 analysis: per-configuration accuracy, cost and latency with template-clustered
bootstrap intervals, the Pareto frontier, the selection and its bootstrap stability.
Writes bench/results/pareto.json, bench/results/outcome_grid.json and example traces."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from paretoshadow import stats
from paretoshadow.agent import compact_messages
from paretoshadow.analysis import CATEGORIES, classify
from paretoshadow.configs import ALL_CONFIGS, MODELS
from paretoshadow.pricing import PRICE_SOURCE, PRICES_READ_ON, price_table
from paretoshadow.runner import load_episodes
from paretoshadow.tasks import by_id, load_all, sample, template_key

RULES = [stats.Rule("relative", 0.95), stats.Rule("relative", 0.90), stats.Rule("absolute", 0.90)]
PRIMARY = 0


def r4(x):
    return None if x is None or (isinstance(x, float) and not np.isfinite(x)) else round(float(x), 6)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="bench/raw")
    ap.add_argument("--out", default="bench/results")
    ap.add_argument("--traces", default="bench/traces")
    ap.add_argument("--B", type=int, default=stats.B_DEFAULT)
    args = ap.parse_args()
    raw, out = Path(args.raw), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    tasks = sample(load_all())
    tmap = by_id(tasks)
    rows = [r for r in load_episodes(raw) if r["task_id"] in tmap]
    configs = [c.name for c in ALL_CONFIGS if any(r["config"] == c.name for r in rows)]
    g = stats.build_grid(rows, {t.task_id: template_key(t) for t in tasks}, configs)
    missing = int(np.isnan(g.correct).sum())

    pm = stats.point_metrics(g)
    rule = RULES[PRIMARY]
    bs = stats.bootstrap(g, rule, B=args.B)
    bs1 = stats.bootstrap(g, rule, B=args.B, single_run=True, seed=stats.SEED + 1)
    lat = stats.latency_percentiles(g)
    latci = stats.latency_ci(g, B=min(1000, args.B))
    front = stats.frontier(pm["accuracy"], pm["cost_per_task"])
    chosen = rule.select(pm["accuracy"], pm["cost_per_task"])
    best = int(np.argmax(pm["accuracy"]))

    per_config = []
    for i, c in enumerate(configs):
        lo_a, hi_a = stats.percentile_ci(bs["accuracy"][:, i])
        lo_c, hi_c = stats.percentile_ci(bs["cost_per_task"][:, i])
        lo_k, hi_k = stats.percentile_ci(bs["cost_per_correct"][:, i])
        eps = [r for r in rows if r["config"] == c]
        per_config.append(
            {
                "config": c,
                "model_id": MODELS[c.split("/")[0]],
                "episodes": len(eps),
                "accuracy": r4(pm["accuracy"][i]),
                "accuracy_ci": [r4(lo_a), r4(hi_a)],
                "cost_per_task": r4(pm["cost_per_task"][i]),
                "cost_per_task_ci": [r4(lo_c), r4(hi_c)],
                "cost_per_correct": r4(pm["cost_per_correct"][i]),
                "cost_per_correct_ci": [r4(lo_k), r4(hi_k)],
                "side_effect_rate": r4(pm["side_effect_rate"][i]),
                "latency_p50_s": r4(lat[c][0]),
                "latency_p95_s": r4(lat[c][1]),
                "latency_p50_ci": [r4(x) for x in latci[c]["p50"]],
                "latency_p95_ci": [r4(x) for x in latci[c]["p95"]],
                "model_calls_per_task": r4(np.mean([r["n_model_calls"] for r in eps])),
                "input_tokens_per_task": r4(
                    np.mean([r["input_tokens"] + r["cache_read"] + r["cache_write"] for r in eps])
                ),
                "cache_read_share": r4(
                    sum(r["cache_read"] for r in eps)
                    / max(1, sum(r["input_tokens"] + r["cache_read"] + r["cache_write"] for r in eps))
                ),
                "output_tokens_per_task": r4(np.mean([r["output_tokens"] for r in eps])),
                "iteration_limit_rate": r4(np.mean([bool(r["error"]) for r in eps])),
                "on_frontier": bool(front[i]),
                "frontier_share": r4(bs["frontier_share"][c]),
                "selection_share": r4(bs["selection_share"][c]),
                "selection_share_single_run": r4(bs1["selection_share"][c]),
                "pass_all_runs": r4(np.mean(np.nanmin(g.correct[i], axis=1))),
            }
        )

    # The selection under each rule, from all runs and from each single run.
    rules_out = []
    for rl in RULES:
        k = rl.select(pm["accuracy"], pm["cost_per_task"])
        b = bs if rl is rule else stats.bootstrap(g, rl, B=args.B)
        b1 = bs1 if rl is rule else stats.bootstrap(g, rl, B=args.B, single_run=True, seed=stats.SEED + 1)
        per_run = []
        for r in range(g.n_runs):
            sl = slice(r, r + 1)
            gr = stats.Grid(
                g.configs,
                g.task_ids,
                g.clusters,
                g.correct[:, :, sl],
                g.cost[:, :, sl],
                g.latency[:, :, sl],
                g.side_effect[:, :, sl],
            )
            m = stats.point_metrics(gr)
            per_run.append(configs[rl.select(m["accuracy"], m["cost_per_task"])])
        rules_out.append(
            {
                "rule": rl.describe(),
                "kind": rl.kind,
                "fraction": rl.fraction,
                "target_accuracy": r4(rl.target(pm["accuracy"])),
                "selected": configs[k],
                "selection_share": {c: r4(v) for c, v in b["selection_share"].items()},
                "selection_share_single_run": {c: r4(v) for c, v in b1["selection_share"].items()},
                "selected_by_each_single_run": per_run,
            }
        )

    # Paired accuracy differences against the selected configuration.
    paired = []
    for i, c in enumerate(configs):
        if i == chosen:
            continue
        d, lo, hi = stats.paired_diff(g, i, chosen, B=args.B)
        paired.append(
            {
                "config": c,
                "minus": configs[chosen],
                "delta": r4(d),
                "ci": [r4(lo), r4(hi)],
                "distinguishable": bool(lo > 0 or hi < 0),
            }
        )

    # How the selection behaves with fewer templates evaluated.
    n_cl = len(np.unique(g.clusters))
    subsample = []
    for n in sorted({max(5, n_cl // 4), n_cl // 2, (3 * n_cl) // 4}):
        shares = stats.subsample_selection(g, rule, n, B=1000)
        subsample.append(
            {
                "templates": n,
                "tasks_approx": int(round(n * len(g.task_ids) / n_cl)),
                "selection_share": {c: r4(v) for c, v in shares.items()},
            }
        )

    # Error analysis.
    cat_counts: dict[str, Counter] = defaultdict(Counter)
    examples: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        if r["correct"]:
            continue
        cat = classify(r["function_calls"], tmap[r["task_id"]].outcome, r["error"])
        cat_counts[r["config"]][cat] += 1
        examples[(cat, r["config"].split("/")[0])].append(r)
    tdir = Path(args.traces)
    tdir.mkdir(parents=True, exist_ok=True)
    for p in tdir.glob("p9_*.json"):
        p.unlink()
    trace_index = []
    for cat in CATEGORIES:
        picked = []
        for model in MODELS:
            picked += sorted(examples.get((cat, model), []), key=lambda r: (r["task_id"], r["run"], r["config"]))[:1]
        for r in picked[:3]:
            t = tmap[r["task_id"]]
            name = f"p9_{cat.replace(' ', '_').replace(',', '')}_{r['config'].replace('/', '_')}_{t.task_id.replace(':', '_')}_r{r['run']}.json"
            doc = {
                "category": cat,
                "config": r["config"],
                "task_id": t.task_id,
                "run": r["run"],
                "task": t.text,
                "expected_writes": list(t.outcome),
                "agent_calls": r["function_calls"],
                "side_effect": r["side_effect"],
                "error": r["error"],
                "conversation": compact_messages(r.get("messages", [])),
            }
            (tdir / name).write_text(json.dumps(doc, indent=1, ensure_ascii=False))
            trace_index.append(
                {"category": cat, "config": r["config"], "task_id": t.task_id, "file": f"bench/traces/{name}"}
            )

    by_domain = {}
    domains = sorted({t.domain for t in tasks})
    for i, c in enumerate(configs):
        by_domain[c] = {d: r4(np.nanmean(g.correct[i][[tmap[t].domain == d for t in g.task_ids]])) for d in domains}

    result = {
        "question": "Which agent configuration is the cheapest one that meets an accuracy target, and how stable is that choice?",
        "benchmark": "WorkBench (olly-styles/WorkBench@49c7dfd), ground truth v2, tool selection by task domain",
        "tasks": len(g.task_ids),
        "templates": n_cl,
        "runs_per_task": g.n_runs,
        "missing_cells": missing,
        "bootstrap": {"B": args.B, "unit": "template (cluster) bootstrap, all runs of a drawn task kept"},
        "prices_per_million_tokens": price_table(),
        "prices_read_on": PRICES_READ_ON,
        "price_source": PRICE_SOURCE,
        "configs": per_config,
        "frontier": [c for c, f in zip(configs, front, strict=True) if f],
        "best_config": configs[best],
        "selected": configs[chosen],
        "rules": rules_out,
        "paired_vs_selected": paired,
        "subsample_selection": subsample,
        "accuracy_by_domain": by_domain,
        "errors": {c: {k: cat_counts[c].get(k, 0) for k in CATEGORIES} for c in configs},
        "error_categories": list(CATEGORIES),
        "traces": trace_index,
        "bootstrap_cloud": {
            c: {
                "accuracy": [r4(x) for x in bs["accuracy"][:200, i]],
                "cost_per_task": [r4(x) for x in bs["cost_per_task"][:200, i]],
            }
            for i, c in enumerate(configs)
        },
    }
    (out / "pareto.json").write_text(json.dumps(result, indent=1))
    grid = {
        "configs": configs,
        "task_ids": g.task_ids,
        "clusters": g.clusters.tolist(),
        "domains": [tmap[t].domain for t in g.task_ids],
        "correct": np.nan_to_num(g.correct, nan=0).tolist(),
        "cost": np.nan_to_num(g.cost, nan=0).tolist(),
        "latency": np.nan_to_num(g.latency, nan=0).tolist(),
        "side_effect": np.nan_to_num(g.side_effect, nan=0).tolist(),
    }
    (out / "outcome_grid.json").write_text(json.dumps(grid))
    print(f"selected {configs[chosen]}; best {configs[best]}; frontier {result['frontier']}")
    for pc in per_config:
        print(
            f"{pc['config']:18s} acc {pc['accuracy']:.3f} {pc['accuracy_ci']} cost/task ${pc['cost_per_task']:.5f} sel {pc['selection_share']} sel1 {pc['selection_share_single_run']}"
        )


if __name__ == "__main__":
    main()
