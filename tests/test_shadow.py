import math

import numpy as np

from paretoshadow.scipy_free import binom_sf
from paretoshadow.shadow import replay
from paretoshadow.shadow.detectors import Cusum, Sprt, calibrate_cusum_h, mcnemar_one_sided_p
from paretoshadow.shadow.stream import build_stream, shadowed


def test_binom_sf_matches_direct_sum():
    assert abs(binom_sf(2, 4, 0.5) - 5 / 16) < 1e-12
    assert mcnemar_one_sided_p(5, 0) == 1 / 32


def test_cusum_resets_and_alarms():
    c = Cusum(p1=0.75, h=2.0)
    for _ in range(20):
        c.update(0)
    assert c.s == 0.0
    fired = [c.update(1) for _ in range(5)]
    assert any(fired)


def test_sprt_stops_after_accepting_null():
    s = Sprt(p1=0.75)
    for _ in range(30):
        s.update(0)
    assert s.decided == "no regression"
    assert not any(s.update(1) for _ in range(50))


def test_calibrated_threshold_controls_false_alarms():
    h = calibrate_cusum_h(0.7, horizon=150, target=0.05, sims=4000, seed=1)
    rng = np.random.default_rng(99)
    alarms = 0
    for _ in range(2000):
        c = Cusum(0.7, h)
        alarms += any(c.update(int(rng.random() < 0.5)) for _ in range(150))
    assert alarms / 2000 < 0.08


def test_router_fraction_and_determinism():
    hits = sum(shadowed(i, "salt") for i in range(20000))
    assert 0.04 < hits / 20000 < 0.06
    assert shadowed(123, "salt") == shadowed(123, "salt")


def test_stream_volume_multiplies_requests():
    arr = np.sort(np.random.default_rng(0).random(1000) * 86400)
    s = build_stream(arr, 10, np.random.default_rng(1), 0.05, volume=3)
    assert s.n_requests == 3000 and 100 < len(s.times_s) < 200


def _bank(acc=0.8, n_tasks=60, runs=3, seed=0):
    rng = np.random.default_rng(seed)
    y = (rng.random((n_tasks, runs)) < acc).astype(float)
    return replay.Bank(y, y, True, np.array(["calendar", "email"] * (n_tasks // 2)))


def test_aa_replay_rarely_alarms_and_large_regression_is_caught():
    arr = np.sort(np.random.default_rng(0).random(7 * 3000) * 7 * 86400)
    bank = _bank()
    ds = replay.DetectorSettings(p1=0.75, h=calibrate_cusum_h(0.75, 200, 0.05, sims=3000))
    null, _ = replay.simulate(arr, bank, replay.Scenario(delta=0.0), ds, 60, seed=3)
    assert null["cusum"]["false_alarm"] <= 0.15
    big, _ = replay.simulate(arr, bank, replay.Scenario(delta=0.3), ds, 40, seed=4)
    assert big["cusum"]["detect_within_1d"] > 0.8
    assert big["mean_realized_delta"] > 0.2


def test_domain_injection_only_hits_that_domain():
    bank = _bank(acc=1.0)
    rng = np.random.default_rng(0)
    idx = np.arange(60)
    y = np.ones(60, dtype=int)
    out = replay.inject(y, idx, np.ones(60, dtype=bool), bank, replay.Scenario(domain="email"), rng)
    assert out[1::2].sum() == 0 and out[0::2].sum() == 30


def test_no_regression_means_no_onset():
    arr = np.sort(np.random.default_rng(0).random(5000) * 7 * 86400)
    r = replay.one_replay(arr, _bank(), replay.Scenario(), replay.DetectorSettings(0.75, 3.0), np.random.default_rng(0))
    assert r["onset"] == math.inf


def test_shadow_incumbent_skips_configurations_run_once() -> None:
    nan = float("nan")
    # three configurations, two tasks, three runs; "best" was run once and is the most accurate
    grid = {
        "configs": ["cheap", "mid", "best"],
        "correct": [
            [[1, 0, 1], [0, 0, 1]],
            [[1, 1, 1], [1, 1, 0]],
            [[1, nan, nan], [1, nan, nan]],
        ],
        "cost": [
            [[1, 1, 1], [1, 1, 1]],
            [[2, 2, 2], [2, 2, 2]],
            [[9, nan, nan], [9, nan, nan]],
        ],
    }
    assert replay.shadow_incumbent(grid) == "mid"


def test_bank_drops_unrecorded_runs_and_rejects_single_run_aa() -> None:
    import pytest

    nan = float("nan")
    y = np.array([[1, nan, nan], [0, nan, nan]])
    b = replay.Bank(np.array([[1, 0, 1], [0, 1, 1]]), y, False, np.array(["a", "b"]))
    assert b.cand.shape == (2, 1)
    inc, cand = replay.draw_outcomes(b, np.array([0, 1, 0, 1]), np.random.default_rng(0))
    assert set(cand.tolist()) <= {0, 1}
    with pytest.raises(ValueError):
        replay.Bank(y, y, True, np.array(["a", "b"]))
