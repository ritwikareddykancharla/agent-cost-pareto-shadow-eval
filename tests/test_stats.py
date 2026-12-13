import numpy as np

from paretoshadow import stats


def _grid(acc_by_config, costs, n_tasks=40, runs=3, seed=0):
    rng = np.random.default_rng(seed)
    C = len(acc_by_config)
    correct = np.stack([(rng.random((n_tasks, runs)) < a).astype(float) for a in acc_by_config])
    cost = np.stack([np.full((n_tasks, runs), c) for c in costs])
    lat = rng.random((C, n_tasks, runs)) * 10
    names = [f"c{i}" for i in range(C)]
    tids = [f"t{i}" for i in range(n_tasks)]
    return stats.Grid(names, tids, np.arange(n_tasks) // 2, correct, cost, lat, np.zeros_like(cost))


def test_frontier_drops_dominated():
    acc = np.array([0.9, 0.8, 0.7, 0.85])
    cost = np.array([1.0, 0.5, 0.6, 1.2])
    assert stats.frontier(acc, cost).tolist() == [True, True, False, False]


def test_rule_relative_and_absolute():
    acc = np.array([0.9, 0.86, 0.5])
    cost = np.array([1.0, 0.2, 0.01])
    assert stats.Rule("relative", 0.95).select(acc, cost) == 1
    assert stats.Rule("absolute", 0.95).select(acc, cost) == 0  # unreachable: most accurate
    assert stats.Rule("absolute", 0.5).select(acc, cost) == 2


def test_bootstrap_selection_shares_sum_to_one_and_favour_clear_winner():
    g = _grid([0.95, 0.94, 0.3], [1.0, 0.1, 0.01], n_tasks=200)
    bs = stats.bootstrap(g, stats.Rule(), B=300)
    assert abs(sum(bs["selection_share"].values()) - 1) < 1e-9
    assert bs["selection_share"]["c1"] > 0.8


def test_single_run_bootstrap_is_wider():
    g = _grid([0.8, 0.78], [1.0, 0.5], n_tasks=60)
    a = stats.bootstrap(g, stats.Rule(), B=400)["accuracy"][:, 0]
    b = stats.bootstrap(g, stats.Rule(), B=400, single_run=True)["accuracy"][:, 0]
    assert b.std() > a.std()


def test_cluster_resample_keeps_whole_clusters():
    rng = np.random.default_rng(1)
    clusters = np.array([0, 0, 1, 1, 2, 2])
    w = stats.cluster_resample(clusters, rng)
    assert all(w[2 * i] == w[2 * i + 1] for i in range(3)) and w.sum() == 6


def test_paired_diff_sign():
    g = _grid([0.9, 0.5], [1, 1], n_tasks=100)
    d, lo, hi = stats.paired_diff(g, 0, 1, B=300)
    assert lo > 0 and d > 0.3


def test_wilson():
    lo, hi = stats.wilson(5, 10)
    assert 0.2 < lo < 0.5 < hi < 0.8


def test_take_runs_uses_the_only_run_of_a_configuration_run_once() -> None:
    nan = np.nan
    correct = np.array([[[1, 0, 1], [0, 1, 1]], [[1, nan, nan], [0, nan, nan]]])
    g = stats.Grid(["a", "b"], ["t1", "t2"], np.array([0, 1]), correct, correct.copy(), correct.copy(), correct.copy())
    for r in range(3):
        one = stats.take_runs(g, np.full((2, 2), r))
        assert not np.isnan(one.correct).any()
        assert one.correct[1, :, 0].tolist() == [1, 0]
        assert one.correct[0, :, 0].tolist() == correct[0, :, r].tolist()
