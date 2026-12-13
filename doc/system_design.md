# System design

The repository holds two measurements that share one task set (138 WorkBench tasks) and one
grader (WorkBench's final-state comparison). Project 9 runs configurations offline and chooses
one by cost and accuracy. Project 10 checks a new version of an agent online, on shadow traffic.

## Components

| Component | Code | Role |
| --- | --- | --- |
| Task sample | `paretoshadow.tasks` | 2 tasks from each of WorkBench's 69 templates, seed 20261213 |
| Sandbox tools | `paretoshadow.workbench` (vendored, MIT) | 5 pandas tables, 27 tools, reset per episode |
| Agent loop | `paretoshadow.agent` | Bedrock Converse tool use, at most 20 model calls, tools of the task's domains |
| Model client | `paretoshadow.llm` | Bounded semaphore (6 in flight), retries with jittered backoff, cache points for Claude |
| Grid runner | `paretoshadow.runner` | Resumable JSONL per configuration, spend cap checked before each episode |
| Grader | `paretoshadow.grader` | WorkBench `is_correct` and `has_side_effects` on the calls the agent made |
| Statistics | `paretoshadow.stats` | Template-clustered bootstrap, frontier, selection rule, paired differences |
| Stream | `paretoshadow.shadow.stream` | WildChat arrival times, hash router for the 5% shadow share |
| Detectors | `paretoshadow.shadow.detectors` | Bernoulli CUSUM, Wald SPRT, McNemar |
| Replay | `paretoshadow.shadow.replay` | Monte Carlo replays driven by recorded outcomes |
| Live run | `paretoshadow.shadow.live` | Both versions called on Bedrock as the stream is replayed |
| Service | `paretoshadow.api` | Viewer, `/select`, `/shadow/replay` |

## Ground truth

WorkBench grades by state: the tool calls an episode made are replayed on fresh tables, and the
final tables are compared with those produced by the task's reference calls. An episode is
correct when the states match. It has a side effect when it is incorrect and changed a table.
No model judges anything, so grading noise is zero in the offline study. The grader-error
sweep in Project 10 adds noise on purpose to stand in for an online grader without ground truth.

## Uncertainty

Tasks from one WorkBench template differ only in names and dates, so they are not independent.
Every interval resamples templates (69 clusters) with replacement and keeps all runs of each
drawn task. Cost and accuracy are resampled together, so a replicate's cost per correct task is
consistent with its accuracy. The selection is recomputed in every replicate; the share of
replicates choosing each configuration is the selection's stability. A second bootstrap also
draws one recorded run per configuration and task, to show what a single run would have given.

## Why the detectors work on discordant pairs

Each shadowed request yields a pair (incumbent correct, candidate correct). Pairs where both
versions agree carry no information about which is better. Among the pairs where exactly one
failed, the share where the candidate failed is 1/2 when the versions are equally good,
whatever the task mix or the base accuracy. That makes the null hypothesis exact: the
detectors test a fair coin, and their false-alarm rate can be computed by simulation of a coin
instead of depending on a model of the traffic. A regression of size delta at discordance D
moves the coin to about 1/2 + delta / (2D).

## Detector choice

The CUSUM is the one used for alerting. A shadow candidate is usually fine when it starts and
may regress later (a dependency changes, a prompt drifts), and the CUSUM is the sequential test
built for a change at an unknown time: its statistic resets at zero, so evidence collected while
the candidate was fine does not delay detection after the change. Wald's SPRT is reported as a
comparison; run as a one-shot test it stops when it accepts "no regression", after which a later
regression goes unnoticed unless it is restarted. Nightly McNemar tests are the baseline a team
without a sequential test would run. They are run uncorrected, so their false-alarm rate grows
with the number of nights.

The CUSUM threshold h is calibrated by simulating a fair coin for the number of discordant pairs
expected in 7 days, so that at most 5% of 7-day runs without a regression alarm.

## Concurrency and throughput

At most 6 Bedrock requests are in flight across all workers (a bounded semaphore in the client).
Throttling, service unavailability and transient signature errors are retried with exponential
backoff and jitter. Latency is the sum of successful model-call durations, so retries and
throttling waits do not count against a model. The live shadow run replays 3 days of arrivals at
200 times real speed; both versions are called for each shadowed request, and the CUSUM is
updated in the order the pairs complete. A second live run, the A/A control, calls the incumbent twice per shadowed
request over the same 3 days without stopping (`run_live_shadow.py live --aa`).

## Failure handling

| Failure | Handling |
| --- | --- |
| Throttling or transient service error | Retry with backoff (2 s doubling, at most 60 s, jittered), up to 10 tries |
| Exception inside an episode | Recorded as a harness error, not graded, re-run on resume |
| Spend reaches the cap | The runner stops before starting another episode |
| Agent does not finish in 20 model calls | Episode ends and is graded on the calls made so far |
| Missing or changed data file | Download fails its SHA-256 check and stops |

## Trade-offs

| Decision | Alternative | Why this one |
| --- | --- | --- |
| WorkBench | tau2-bench, AppWorld | State-based grading, runs on a laptop, MIT; tau2 is used in other repositories here |
| Tools of the task's domains only | All 27 tools | Prompt about 70% smaller; WorkBench's own option; same for every configuration |
| 2 tasks per template | All 690 tasks | Budget; template-clustered intervals keep the reduced sample honest |
| Sonnet 5.5 full prompt, 1 run | All configurations x 3 runs | Pilot estimate for everything was above the cap |
| Real arrival times, benchmark contents | A real agent log | No public agent log has a grader |
| CUSUM on discordant pairs | Accuracy-difference z-test each night | Exact null, handles mid-stream onset, alarms between nights |
| Incumbent with at least 2 runs | The Project 9 selection | The A/A replay needs two recorded runs |
