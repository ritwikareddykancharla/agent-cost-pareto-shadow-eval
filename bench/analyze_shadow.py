"""Project 10 analysis: trace-driven replays of the WildChat arrival stream with the incumbent
chosen in Project 9, detectors calibrated without data, injected regressions of known size.
Writes bench/results/shadow.json."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

from paretoshadow import stats
from paretoshadow.shadow import replay
from paretoshadow.shadow.detectors import calibrate_cusum_h
from paretoshadow.shadow.stream import SHADOW_FRACTION, WINDOW, load_arrivals
from paretoshadow.stats import wilson

DELTAS = [0.0, 0.02, 0.03, 0.05, 0.075, 0.10, 0.125, 0.15, 0.20, 0.30]
DESIGN_DELTA = 0.05
FALSE_ALARM_TARGET = 0.05  # per 7-day shadow run
VOLUMES = [1, 3, 10, 30]
GRADER_ERRORS = [0.0, 0.05, 0.10, 0.20]
DAY = 86400.0


def discordance(y: np.ndarray) -> float:
    """P(two different recorded runs of the same task disagree), averaged over tasks."""
    runs = y.shape[1]
    vals = []
    for i in range(runs):
        for j in range(i + 1, runs):
            vals.append(np.mean(y[:, i] != y[:, j]))
    return float(np.mean(vals))


def settings_for(volume: int, per_day: float, D: float, sims: int) -> tuple[replay.DetectorSettings, int]:
    p1 = replay.design_p1(DESIGN_DELTA, D)
    lam = per_day * volume * 7 * D
    horizon = int(math.ceil(lam + 2 * math.sqrt(lam) + 1))  # upper end of the null count
    h = calibrate_cusum_h(p1, horizon, FALSE_ALARM_TARGET, sims=sims)
    return replay.DetectorSettings(p1, h), horizon


def pct(x):
    return None if x is None else round(float(x), 4)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="bench/results")
    ap.add_argument("--replays", type=int, default=500)
    ap.add_argument("--incumbent", default="")
    args = ap.parse_args()
    res_dir = Path(args.results)
    grid = json.loads((res_dir / "outcome_grid.json").read_text())
    configs = grid["configs"]
    inc_name = args.incumbent or replay.shadow_incumbent(grid)
    inc = configs.index(inc_name)
    Y = np.array(grid["correct"], dtype=float)
    domains = np.array(grid["domains"])
    y_inc = Y[inc]
    bank_aa = replay.Bank(y_inc, y_inc, True, domains)
    D = discordance(y_inc)
    arrivals = load_arrivals()
    days = arrivals.max() / DAY
    per_day = len(arrivals) / math.ceil(days) * SHADOW_FRACTION
    R = args.replays
    sims = 20000

    ds1, horizon1 = settings_for(1, per_day, D, sims)
    out: dict = {
        "question": "How quickly does a sequential test on 5% shadow traffic detect a regression, and how often does it alarm when there is none?",
        "incumbent": inc_name,
        "incumbent_rule": "the Project 9 selection rule (95% of the best) applied to the configurations with at least"
        " two recorded runs per task, because the A/A replay draws the two versions from different recorded runs",
        "incumbent_accuracy": pct(np.nanmean(y_inc)),
        "stream": {
            "source": "WildChat-1M shard 7 request timestamps (allenai/WildChat-1M@f12f35c)",
            "window": list(WINDOW),
            "requests": int(len(arrivals)),
            "days": int(math.ceil(days)),
            "requests_per_day": round(len(arrivals) / math.ceil(days), 1),
            "shadow_fraction": SHADOW_FRACTION,
            "shadowed_per_day": round(per_day, 1),
            "hourly_share": [
                round(float(x), 4)
                for x in np.bincount((arrivals % DAY // 3600).astype(int), minlength=24) / len(arrivals)
            ],
        },
        "null_discordance": pct(D),
        "detector_settings": {
            "design_delta": DESIGN_DELTA,
            "p1": round(ds1.p1, 4),
            "h": round(ds1.h, 4),
            "horizon_discordant_pairs": horizon1,
            "false_alarm_target_per_7_days": FALSE_ALARM_TARGET,
            "sprt_alpha": ds1.sprt_alpha,
            "sprt_beta": ds1.sprt_beta,
            "nightly_alpha": ds1.alpha_nightly,
        },
        "replays_per_scenario": R,
    }

    # 1. Regression size against detection, onset during day 2, volume 1.
    sweep = []
    example = None
    for k, d in enumerate(DELTAS):
        summ, res = replay.simulate(arrivals, bank_aa, replay.Scenario(delta=d), ds1, R, seed=100 + k)
        n = len(res)
        row = {
            "delta": d,
            "realized_delta": pct(summ["mean_realized_delta"]),
            "shadowed_per_day": pct(summ["mean_shadowed_per_day"]),
        }
        for det in replay.DETECTORS:
            s = summ[det]
            k1 = round(s["detect_within_1d"] * n)
            row[det] = {
                **{kk: pct(v) for kk, v in s.items()},
                "detect_within_1d_ci": [pct(x) for x in wilson(k1, n)],
                "false_alarm_ci": [pct(x) for x in wilson(round(s["false_alarm"] * n), n)],
            }
        if d > 0:
            # Delay by onset hour (UTC) for the CUSUM: requests are thin at night.
            by_hour = {"night (00-08 UTC)": [], "day (08-24 UTC)": []}
            for r in res:
                a = r["alarms"]["cusum"]
                if a >= r["onset"] and a < math.inf:
                    hr = (r["onset"] % DAY) / 3600
                    by_hour["night (00-08 UTC)" if hr < 8 else "day (08-24 UTC)"].append((a - r["onset"]) / 3600)
            row["cusum_delay_by_onset_hour"] = {kk: pct(np.median(v)) if v else None for kk, v in by_hour.items()}
        sweep.append(row)
    out["sweep"] = sweep

    def smallest(rows, key="cusum", thresh=0.8):
        for r in rows:
            if r["delta"] > 0 and r[key]["detect_within_1d"] >= thresh:
                return r["delta"]
        return None

    out["smallest_detectable_within_1d"] = {
        det: smallest(sweep, det) for det in ("cusum", "sprt", "nightly_day", "nightly_cumulative")
    }

    # 2. Candidate bad from the start (onset 0): where a one-shot SPRT is at its best.
    start = []
    for k, d in enumerate([0.05, 0.10, 0.20]):
        summ, _ = replay.simulate(arrivals, bank_aa, replay.Scenario(delta=d, onset_s=0.0), ds1, R, seed=300 + k)
        start.append({"delta": d, **{det: {kk: pct(v) for kk, v in summ[det].items()} for det in replay.DETECTORS}})
    out["onset_at_start"] = start

    # 3. Traffic volume: the same detector recalibrated for each volume.
    vol = []
    for v in VOLUMES:
        ds_v, hz = settings_for(v, per_day, D, sims)
        row = {"volume": v, "shadowed_per_day": round(per_day * v, 1), "h": round(ds_v.h, 3), "by_delta": []}
        for k, d in enumerate([0.0, 0.01, 0.02, 0.03, 0.05, 0.075, 0.10, 0.15, 0.20]):
            summ, _ = replay.simulate(
                arrivals, bank_aa, replay.Scenario(delta=d, volume=v), ds_v, max(100, R // 2), seed=500 + 10 * v + k
            )
            row["by_delta"].append({"delta": d, **{kk: pct(vv) for kk, vv in summ["cusum"].items()}})
        row["smallest_detectable_within_1d"] = next(
            (r["delta"] for r in row["by_delta"] if r["delta"] > 0 and r["detect_within_1d"] >= 0.8), None
        )
        vol.append(row)
    out["volume"] = vol

    # 4. A noisy grader, as a deployment without ground truth would have.
    ge = []
    for k, e in enumerate(GRADER_ERRORS):
        # Discordance the noisy grader would show in an A/A comparison: each grade flips
        # independently with probability e. The detectors are then either left as calibrated on
        # the clean grader, or recalibrated (p1 and h) for the noisy discordance.
        d_e = D * ((1 - e) ** 2 + e**2) + (1 - D) * 2 * e * (1 - e)
        ds_e, _ = settings_for(1, per_day, d_e, sims) if e > 0 else (ds1, None)
        row = {
            "grader_error": e,
            "noisy_discordance": pct(d_e),
            "recalibrated_p1": pct(ds_e.p1),
            "recalibrated_h": pct(ds_e.h),
            "by_delta": [],
            "by_delta_recalibrated": [],
        }
        for j, d in enumerate([0.0, 0.10, 0.20]):
            for key, ds in (("by_delta", ds1), ("by_delta_recalibrated", ds_e)):
                summ, _ = replay.simulate(
                    arrivals, bank_aa, replay.Scenario(delta=d, grader_error=e), ds, R, seed=700 + 10 * k + j
                )
                row[key].append({"delta": d, **{kk: pct(vv) for kk, vv in summ["cusum"].items()}})
        ge.append(row)
    out["grader_error"] = ge

    # 5. A regression confined to one domain: every success there fails after onset.
    dom = []
    for k, name in enumerate(sorted(set(domains))):
        share = float(np.mean(domains == name))
        size = float(np.nanmean(y_inc[domains == name])) * share
        summ, _ = replay.simulate(arrivals, bank_aa, replay.Scenario(domain=name), ds1, R, seed=900 + k)
        dom.append(
            {
                "domain": name,
                "task_share": pct(share),
                "expected_delta": pct(size),
                **{kk: pct(vv) for kk, vv in summ["cusum"].items()},
            }
        )
    out["domain_regressions"] = dom

    # 6. Real candidates: the other recorded configurations shadowed from the start.
    real = []
    g = stats.Grid(
        configs,
        grid["task_ids"],
        np.array(grid["clusters"]),
        **{k: np.array(grid[k], dtype=float) for k in ("correct", "cost", "latency", "side_effect")},
    )
    for k, c in enumerate(configs):
        if c == inc_name:
            continue
        bank = replay.Bank(y_inc, Y[k], False, domains)
        summ, _ = replay.simulate(
            arrivals, bank, replay.Scenario(delta=0.0, onset_s=0.0), ds1, max(100, R // 2), seed=1100 + k
        )
        # With delta 0 the replay treats every alarm as false; here the candidate truly differs,
        # so read "false_alarm" as "alarm at any time" (onset is the start of the run).
        dlt, lo, hi = stats.paired_diff(g, k, inc, B=1000)
        real.append(
            {
                "candidate": c,
                "offline_delta_vs_incumbent": pct(dlt),
                "offline_ci": [pct(lo), pct(hi)],
                "alarm_within_7d": pct(summ["cusum"]["false_alarm"]),
            }
        )
    out["real_candidates"] = real

    # 7. One example replay for the viewer: delta 0.10, onset during day 2, alarm fired.
    rng = np.random.default_rng(4242)
    for _ in range(50):
        r = replay.one_replay(arrivals, bank_aa, replay.Scenario(delta=0.10), ds1, rng)
        if r["onset"] <= r["alarms"]["cusum"] < math.inf:
            break
    # Re-run the same replay with traces kept.
    rng = np.random.default_rng(4242)
    example = None
    for _ in range(50):
        state = rng.bit_generator.state
        r = replay.one_replay(arrivals, bank_aa, replay.Scenario(delta=0.10), ds1, rng)
        if r["onset"] <= r["alarms"]["cusum"] < math.inf:
            rng2 = np.random.default_rng()
            rng2.bit_generator.state = state
            example = _example_trace(arrivals, bank_aa, ds1, rng2)
            break
    out["example_replay"] = example
    (res_dir / "shadow.json").write_text(json.dumps(out, indent=1))
    print("D", D, "p1", ds1.p1, "h", ds1.h, "per_day", per_day)
    for row in sweep:
        print(
            row["delta"],
            {
                d: (row[d]["false_alarm"], row[d]["detect_within_1d"], row[d]["median_delay_h"])
                for d in replay.DETECTORS
            },
        )
    print("smallest", out["smallest_detectable_within_1d"])


def _example_trace(arrivals, bank, ds, rng) -> dict:
    """Same steps as replay.one_replay, keeping every shadowed request for the timeline."""
    sc = replay.Scenario(delta=0.10)
    total_days = int(arrivals.max() // DAY) + 1
    start_day = int(rng.integers(0, max(1, total_days - sc.horizon_days + 1)))
    lo, hi = start_day * DAY, (start_day + sc.horizon_days) * DAY
    window = arrivals[(arrivals >= lo) & (arrivals < hi)] - lo
    from paretoshadow.shadow.stream import build_stream

    s = build_stream(window, bank.inc.shape[0], rng, sc.fraction, sc.volume)
    y_inc, y_cand = replay.draw_outcomes(bank, s.task_idx, rng)
    onset = DAY + rng.random() * DAY
    y_cand = replay.inject(y_cand, s.task_idx, s.times_s >= onset, bank, sc, rng)
    res = replay.run_detectors(s.times_s, y_inc, y_cand, ds, keep_trace=True)
    return {
        "delta": sc.delta,
        "start_day_offset": start_day,
        "onset_h": round(onset / 3600, 3),
        "alarms_h": {k: (None if v == math.inf else round(v / 3600, 3)) for k, v in res["alarms"].items()},
        "h": ds.h,
        "requests": [
            {"t_h": round(float(t) / 3600, 4), "inc": int(a), "cand": int(b)}
            for t, a, b in zip(s.times_s, y_inc, y_cand, strict=True)
        ],
        "cusum": [{"t_h": round(t / 3600, 4), "x": x, "s": round(v, 4)} for t, x, v in res["trace"]],
    }


if __name__ == "__main__":
    main()
