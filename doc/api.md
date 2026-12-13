# HTTP API

`make serve` (or `uv run uvicorn paretoshadow.api:app --port 8000`). The service reads the files
that `make report` writes to `bench/results/`; it never calls a model, so it runs offline.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Static results viewer (`ui/`) |
| GET | `/health` | `{"ok": true}` |
| GET | `/results/{name}` | One results file: `pareto`, `shadow`, `live_shadow`, `live_shadow_aa`, `spend`, `pilot_estimate`, `outcome_grid` |
| POST | `/select` | Apply a selection rule to the recorded runs and bootstrap the selection |
| POST | `/shadow/replay` | Replay the arrival stream with an injected regression and report detection |

## POST /select

```json
{"kind": "relative", "fraction": 0.95, "bootstrap": 1000, "single_run": false}
```

`kind` is `relative` (target = `fraction` times the best configuration's accuracy) or `absolute`
(target = `fraction`; the most accurate configuration if none reaches it). `bootstrap` is the
number of template-clustered replicates (100 to 5000). With `single_run`, each replicate also
draws one recorded run per configuration and task, which is the evaluation a team running each
configuration once would have.

Returns:

```json
{
  "rule": "cheapest configuration with accuracy >= 95% of the best configuration's",
  "target_accuracy": 0.87,
  "selected": "haiku-5.5/full",
  "selection_share": {"haiku-5.5/full": 0.71, "sonnet-5.5/full": 0.22, "...": 0.0},
  "frontier": ["nova-lite/short", "haiku-5.5/full", "sonnet-5.5/full"]
}
```

## POST /shadow/replay

```json
{"incumbent": "haiku-5.5/full", "delta": 0.10, "onset_hours": null, "grader_error": 0.0,
 "volume": 1, "replays": 200, "seed": 1}
```

`delta` is the accuracy drop injected into the candidate (0 gives an A/A run, where every alarm
is false). `onset_hours` is hours from the start of the replayed window; `null` draws a uniform
time in the second day. `grader_error` flips each grade with that probability. `volume`
superposes the log that many times. The detectors use the `p1` and `h` stored in
`bench/results/shadow.json` (calibrated for volume 1).

The incumbent must have at least two recorded runs per task, because the candidate's outcomes
are drawn from a different recorded run of the same configuration; otherwise 422. An unknown
configuration gives 404; a missing results file gives 503.

Returns, per detector (`cusum`, `sprt`, `nightly_day`, `nightly_cumulative`): `false_alarm`,
`detect_within_1d`, `detect_within_horizon`, `median_delay_h`, `median_delay_requests`, plus
`mean_realized_delta` and `mean_shadowed_per_day` for the replays.
