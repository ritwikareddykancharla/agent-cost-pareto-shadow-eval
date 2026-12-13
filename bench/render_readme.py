"""Fill the generated blocks of README.md from bench/results/*.json.

Each block sits between <!-- results:NAME --> and <!-- /results:NAME -->; everything between the
markers is replaced. CI re-runs this script and fails if README.md changes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

RES = Path("bench/results")
README = Path("README.md")
MODEL = {
    "haiku-5.5": "Haiku 5.5",
    "sonnet-5.5": "Sonnet 5.5",
    "qwen3-32b": "Qwen3-32B",
    "qwen3-235b": "Qwen3-235B",
    "nova-lite": "Nova Lite",
}
DET = {
    "cusum": "CUSUM",
    "sprt": "SPRT, one-shot",
    "nightly_day": "Nightly McNemar, that day",
    "nightly_cumulative": "Nightly McNemar, cumulative",
}


def name(c: str) -> str:
    m, p = c.split("/")
    return f"{MODEL.get(m, m)}, {p.replace('-nodate', ' prompt without the date')}" + (
        "" if "nodate" in p else " prompt"
    )


def pct(x: float | None, d: int = 1) -> str:
    return "n/a" if x is None else f"{100 * x:.{d}f}%"


def pts(x: float | None, d: int = 1) -> str:
    return "n/a" if x is None else f"{100 * x:+.{d}f}"


def usd(x: float | None, d: int = 5) -> str:
    return "n/a" if x is None else f"${x:.{d}f}"


def hrs(x: float | None) -> str:
    return "none" if x is None else f"{x:.1f} h"


def table(head: list[str], rows: list[list[str]], right: set[int] | None = None) -> str:
    right = right if right is not None else set(range(1, len(head)))
    sep = ["---:" if i in right else "---" for i in range(len(head))]
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join(sep) + " |"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def load(name_: str) -> dict | None:
    p = RES / f"{name_}.json"
    return json.loads(p.read_text()) if p.exists() else None


def blocks() -> dict[str, str]:
    P, S, L, SP, PE = (load(n) for n in ("pareto", "shadow", "live_shadow", "spend", "pilot_estimate"))
    b: dict[str, str] = {}
    if P:
        sel = next(c for c in P["configs"] if c["config"] == P["selected"])
        best = next(c for c in P["configs"] if c["config"] == P["best_config"])
        r0 = P["rules"][0]
        b["p9-headline"] = (
            f'Selected under the rule "{r0["rule"]}": {name(P["selected"])}, accuracy {pct(sel["accuracy"])} '
            f"(95% interval {pct(sel['accuracy_ci'][0])} to {pct(sel['accuracy_ci'][1])}) at {usd(sel['cost_per_task'])} "
            f"per task. The most accurate configuration, {name(P['best_config'])}, reaches {pct(best['accuracy'])} "
            f"({pct(best['accuracy_ci'][0])} to {pct(best['accuracy_ci'][1])}) at {usd(best['cost_per_task'])}. "
            f"Over {P['bootstrap']['B']} template-bootstrap replicates the rule picks the same configuration "
            f"{pct(r0['selection_share'][P['selected']], 0)} of the time with all runs per task, and "
            f"{pct(r0['selection_share_single_run'][P['selected']], 0)} of the time with one run per task."
        )
        rows = []
        for c in sorted(P["configs"], key=lambda c: c["cost_per_task"]):
            rows.append(
                [
                    name(c["config"]) + (" (selected)" if c["config"] == P["selected"] else ""),
                    str(round(c["episodes"] / P["tasks"])),
                    f"{pct(c['accuracy'])} ({pct(c['accuracy_ci'][0], 0)} to {pct(c['accuracy_ci'][1], 0)})",
                    f"{usd(c['cost_per_task'])} ({usd(c['cost_per_task_ci'][0])} to {usd(c['cost_per_task_ci'][1])})",
                    f"{usd(c['cost_per_correct'])} ({usd(c['cost_per_correct_ci'][0])} to "
                    f"{usd(c['cost_per_correct_ci'][1])})",
                    f"{c['latency_p50_s']:.1f} / {c['latency_p95_s']:.1f}",
                    pct(c["side_effect_rate"]),
                    "yes" if c["on_frontier"] else "",
                ]
            )
        b["p9-configs"] = table(
            [
                "Configuration",
                "Runs",
                "Accuracy (95% CI)",
                "Cost per task (95% CI)",
                "Cost per correct task (95% CI)",
                "Latency p50 / p95 (s)",
                "Side effects",
                "Frontier",
            ],
            rows,
        )
        rows = []
        for r in P["rules"]:
            top = sorted(r["selection_share"].items(), key=lambda kv: -kv[1])
            alt = [f"{name(k)} {pct(v, 0)}" for k, v in top[1:3] if v > 0]
            rows.append(
                [
                    r["rule"],
                    pct(r["target_accuracy"]),
                    name(r["selected"]),
                    pct(r["selection_share"][r["selected"]], 0),
                    pct(r["selection_share_single_run"][r["selected"]], 0),
                    "; ".join(alt) or "none",
                    ", ".join(name(x) for x in r["selected_by_each_single_run"]),
                ]
            )
        b["p9-selection"] = table(
            [
                "Rule",
                "Target",
                "Selected",
                "Picked, all runs",
                "Picked, one run",
                "Other picks (all runs)",
                "Pick from each recorded run alone",
            ],
            rows,
            right={1, 3, 4},
        )
        rows = [
            [
                name(p["config"]),
                pts(p["delta"]),
                f"{pts(p['ci'][0])} to {pts(p['ci'][1])}",
                "yes" if p["distinguishable"] else "no, within noise",
            ]
            for p in P["paired_vs_selected"]
        ]
        b["p9-paired"] = table(
            [f"Configuration minus {name(P['selected'])}", "Accuracy, points", "95% CI", "Distinguishable"], rows
        )
        rows = [
            [str(s["templates"]), str(s["tasks_approx"]), pct(s["selection_share"][P["selected"]], 0)]
            for s in P["subsample_selection"]
        ]
        rows.append([str(P["templates"]), str(P["tasks"]), pct(r0["selection_share"][P["selected"]], 0)])
        b["p9-subsample"] = table(
            ["Templates evaluated", "Tasks", f"Share of draws picking {name(P['selected'])}"], rows
        )
        cats = [k for k in P["error_categories"] if any(P["errors"][c["config"]][k] for c in P["configs"])]
        cfgs = [c["config"] for c in sorted(P["configs"], key=lambda c: c["cost_per_task"])]
        short = {c: f"{MODEL[c.split('/')[0]]} {c.split('/')[1]}" for c in cfgs}
        rows = [[k] + [str(P["errors"][c][k]) for c in cfgs] for k in cats]
        rows.append(["total failed"] + [str(sum(P["errors"][c].values())) for c in cfgs])
        b["p9-errors"] = table(["Category"] + [short[c] for c in cfgs], rows)
    if S:
        dets = list(DET)
        rows = []
        for r in S["sweep"]:
            if r["delta"] == 0:
                cells = [
                    f"false alarm {pct(r[d]['false_alarm'])} ({pct(r[d]['false_alarm_ci'][0])} to "
                    f"{pct(r[d]['false_alarm_ci'][1])})"
                    for d in dets
                ]
                rows.append(["none (A/A)"] + cells)
                continue
            cells = [
                f"{pct(r[d]['detect_within_1d'], 0)} ({pct(r[d]['detect_within_1d_ci'][0], 0)} to "
                f"{pct(r[d]['detect_within_1d_ci'][1], 0)}); median {hrs(r[d]['median_delay_h'])}"
                for d in dets
            ]
            rows.append([f"{100 * r['delta']:.1f} points"] + cells)
        b["p10-sweep"] = table(["Injected regression"] + [DET[d] for d in dets], rows)
        sm = S["smallest_detectable_within_1d"]
        b["p10-smallest"] = table(
            ["Detector", "Smallest regression detected within 24 h in at least 80% of replays"],
            [[DET[d], "none up to 30 points" if sm[d] is None else f"{100 * sm[d]:.1f} points"] for d in dets],
            right=set(),
        )
        rows = [
            [
                f"{100 * r['delta']:.0f} points",
                pct(r["cusum"]["detect_within_1d"], 0),
                pct(r["cusum"]["detect_within_horizon"], 0),
                hrs(r["cusum"]["median_delay_h"]),
                pct(r["nightly_day"]["detect_within_1d"], 0),
            ]
            for r in S["onset_at_start"]
        ]
        b["p10-onset"] = table(
            [
                "Regression from the first request",
                "CUSUM within 24 h",
                "CUSUM within 7 days",
                "CUSUM median delay",
                "Nightly, that day, within 24 h",
            ],
            rows,
        )
        vds = sorted({r["delta"] for v in S["volume"] for r in v["by_delta"]})
        rows = []
        for v in S["volume"]:
            by = {r["delta"]: r for r in v["by_delta"]}
            sm_v = v["smallest_detectable_within_1d"]
            rows.append(
                [f"{v['volume']}x", f"{v['shadowed_per_day']:.0f}"]
                + [pct(by[d]["detect_within_1d"], 0) if d in by else "" for d in vds]
                + ["above the largest tested" if sm_v is None else f"{100 * sm_v:.1f}"]
            )
        b["p10-volume"] = table(
            ["Log volume", "Shadowed per day"]
            + [("A/A false alarm" if d == 0 else f"{100 * d:g} pts") for d in vds]
            + ["Smallest detected in 24 h, pts"],
            rows,
        )
        rows = []
        for gerr in S["grader_error"]:
            by = {r["delta"]: r for r in gerr["by_delta"]}
            rows.append(
                [pct(gerr["grader_error"], 0)]
                + [pct(by[d]["false_alarm"]) if d == 0 else pct(by[d]["detect_within_1d"], 0) for d in sorted(by)]
            )
        gd = sorted({r["delta"] for g_ in S["grader_error"] for r in g_["by_delta"]})
        b["p10-grader"] = table(
            ["Grade flipped at random"]
            + [("false alarm, no regression" if d == 0 else f"{100 * d:g}-pt regression, within 24 h") for d in gd],
            rows,
        )
        rows = [
            [
                r["domain"].replace("_", " "),
                pct(r["task_share"], 0),
                f"{100 * r['expected_delta']:.1f}",
                pct(r["detect_within_1d"], 0),
                pct(r["detect_within_horizon"], 0),
                hrs(r["median_delay_h"]),
            ]
            for r in S["domain_regressions"]
        ]
        b["p10-domains"] = table(
            [
                "Domain that breaks",
                "Share of tasks",
                "Overall regression, pts",
                "CUSUM within 24 h",
                "Within 7 days",
                "Median delay",
            ],
            rows,
        )
        rows = [
            [
                name(r["candidate"]),
                f"{pts(r['offline_delta_vs_incumbent'])} ({pts(r['offline_ci'][0])} to {pts(r['offline_ci'][1])})",
                pct(r["alarm_within_7d"], 0),
            ]
            for r in sorted(S["real_candidates"], key=lambda r: r["offline_delta_vs_incumbent"])
        ]
        b["p10-real"] = table(
            [
                f"Candidate (incumbent {name(S['incumbent'])})",
                "Offline accuracy minus incumbent, pts (95% CI)",
                "CUSUM alarm within 7 days",
            ],
            rows,
        )
    if L:
        n = len(L["events"])
        bb = sum(1 for e in L["events"] if e["inc_correct"] and not e["cand_correct"])
        cc = sum(1 for e in L["events"] if e["cand_correct"] and not e["inc_correct"])
        inc_acc = sum(e["inc_correct"] for e in L["events"]) / max(n, 1)
        cand_acc = sum(e["cand_correct"] for e in L["events"]) / max(n, 1)
        rows = [
            ["Incumbent", name(L["incumbent"])],
            ["Candidate", name(L["candidate"])],
            [
                "Replayed window",
                f"first {L['days']} days, {L['shadowed_in_window']} shadowed requests, {L['speedup']:g}x",
            ],
            ["Pairs graded before stopping", str(n)],
            ["Accuracy on those pairs", f"incumbent {pct(inc_acc)}, candidate {pct(cand_acc)}"],
            ["Only the candidate failed / only the incumbent failed", f"{bb} / {cc}"],
            [
                "CUSUM alarm",
                "none"
                if L["alarm_replay_t_h"] is None
                else f"pair {L['alarm_at_request']}, {L['alarm_replay_t_h']:.1f} h into the replayed log",
            ],
            ["Bedrock spend", usd(L["spend_usd"], 2)],
        ]
        b["p10-live"] = table(["", ""], rows, right=set())
    if SP:
        rows = [[k, str(v["episodes"]), usd(v["usd"], 2)] for k, v in SP["components"].items()]
        rows.append(["Total Bedrock", "", usd(SP["total_bedrock_usd"], 2)])
        rows.append(["Hugging Face Jobs", "", usd(SP["hf_jobs_usd"], 2)])
        b["spend"] = table(["Component", "Episodes", "USD"], rows)
        if PE:
            b["spend"] += (
                f"\n\nPilot estimate written before the full run (`bench/results/pilot_estimate.json`): "
                f"{usd(PE['estimate_all_ten_configs_three_runs'], 2)} for all ten configurations with three runs, "
                f'over the cap, so the plan became "{PE["plan"]}", estimated at {usd(PE["estimate_plan"], 2)}.'
            )
    return b


def render(text: str, b: dict[str, str]) -> str:
    def sub(m: re.Match) -> str:
        key = m.group(1)
        return f"<!-- results:{key} -->\n{b[key]}\n<!-- /results:{key} -->" if key in b else m.group(0)

    return re.sub(r"<!-- results:([\w-]+) -->.*?<!-- /results:\1 -->", sub, text, flags=re.S)


if __name__ == "__main__":
    README.write_text(render(README.read_text(), blocks()))
    print("README.md blocks rendered")
