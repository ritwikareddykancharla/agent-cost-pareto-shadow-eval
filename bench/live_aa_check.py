"""What the live A/A run says about the shadow detector's calibration.

The CUSUM was calibrated on the discordance between two recorded runs of the incumbent. The live
A/A run measures the same quantity on fresh Bedrock calls. This script compares the two and
simulates the false-alarm rate per 7 days of the calibrated CUSUM at the live discordance
(fair coin on a Poisson number of discordant pairs), and the threshold a recalibration would set.
Writes bench/results/live_aa_check.json. No model calls.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from paretoshadow.shadow import replay
from paretoshadow.shadow.detectors import calibrate_cusum_h

RESULTS = Path("bench/results")
SIMS = 50_000
SEED = 20261213


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    hw = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - hw), min(1.0, c + hw)


def false_alarm_7d(p1: float, h: float, lam: float, rng: np.random.Generator) -> float:
    up, down = math.log(2 * p1), math.log(2 * (1 - p1))
    alarms = 0
    for k in rng.poisson(lam, SIMS):
        s = 0.0
        for x in rng.random(k) < 0.5:
            s = max(0.0, s + (up if x else down))
            if s >= h:
                alarms += 1
                break
    return alarms / SIMS


def main() -> None:
    aa = json.loads((RESULTS / "live_shadow_aa.json").read_text())
    sh = json.loads((RESULTS / "shadow.json").read_text())
    ev = aa["events"]
    n = len(ev)
    k = sum(e["inc_correct"] != e["cand_correct"] for e in ev)
    d_live = k / n
    lo, hi = wilson(k, n)
    per_day = sh["stream"]["shadowed_per_day"]
    ds = sh["detector_settings"]
    p1, h = ds["p1"], ds["h"]
    # the recorded rate, with its own interval: every pair of recorded runs of the incumbent
    grid = json.loads((RESULTS / "outcome_grid.json").read_text())
    y = np.array(grid["correct"][grid["configs"].index(sh["incumbent"])], dtype=float)
    y = y[:, ~np.isnan(y).any(axis=0)]
    rk = rn = 0
    for a in range(y.shape[1]):
        for b in range(a + 1, y.shape[1]):
            rk += int(np.sum(y[:, a] != y[:, b]))
            rn += y.shape[0]
    rlo, rhi = wilson(rk, rn)
    rng = np.random.default_rng(SEED)
    fa = {
        name: round(false_alarm_7d(p1, h, d * per_day * 7, rng), 4)
        for name, d in (
            ("recorded", sh["null_discordance"]),
            ("live", d_live),
            ("live_ci_low", lo),
            ("live_ci_high", hi),
        )
    }
    lam = per_day * 7 * d_live
    horizon = int(math.ceil(lam + 2 * math.sqrt(lam) + 1))
    p1_live = replay.design_p1(ds["design_delta"], d_live)
    doc = {
        "pairs": n,
        "discordant": k,
        "live_discordance": round(d_live, 4),
        "live_discordance_ci": [round(lo, 4), round(hi, 4)],
        "recorded_discordance": sh["null_discordance"],
        "recorded_comparisons": rn,
        "recorded_discordant": rk,
        "recorded_discordance_ci": [round(rlo, 4), round(rhi, 4)],
        "shadowed_per_day": per_day,
        "calibrated_p1": p1,
        "calibrated_h": h,
        "false_alarm_per_7d_calibrated_cusum": fa,
        "recalibrated_for_live": {
            "p1": round(p1_live, 4),
            "horizon_discordant_pairs": horizon,
            "h": round(
                calibrate_cusum_h(p1_live, horizon, sh["detector_settings"]["false_alarm_target_per_7_days"]), 4
            ),
        },
        "sims": SIMS,
        "seed": SEED,
    }
    (RESULTS / "live_aa_check.json").write_text(json.dumps(doc, indent=1))
    print(json.dumps(doc, indent=1))


if __name__ == "__main__":
    main()
