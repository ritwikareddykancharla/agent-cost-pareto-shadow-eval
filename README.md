# agent-cost-pareto-shadow-eval

Two measurements for a team that runs a tool-using agent, on one task set and one grader.

- Project 9, choosing a configuration offline: five models, each with a short and a full system
  prompt, run on 138 WorkBench workplace tasks with automatic grading. Each configuration is a
  point on the plane of cost per task against accuracy, with 95% intervals on both axes. A rule
  picks the cheapest configuration that reaches an accuracy target, and the selection itself is
  bootstrapped to show how often it would change with a different sample of tasks or runs.
- Project 10, checking a new version online: the request timestamps of a public chatbot log
  (WildChat-1M) are replayed in order as a production stream. A hash of the request id sends 5%
  of requests to a candidate version in shadow; both versions are graded silently, and a
  sequential test (CUSUM) raises an alarm when the candidate does worse. Regressions of known
  size are injected to measure detection delay and false alarms, including with no regression.

The honest name for Project 10's stream: real arrival times with benchmark task contents. No
public log of real agent requests comes with a grader, so the contents of each request are a
WorkBench task drawn at random, and the grades are WorkBench ground truth, which production
traffic would not have.

Design: [doc/system_design.md](doc/system_design.md). API: [doc/api.md](doc/api.md). Viewer:
`make serve`, then http://localhost:8000.

## Contents

- [Why this problem](#why-this-problem)
- [Setup](#setup)
- [Project 9: cost-quality Pareto curves](#project-9-cost-quality-pareto-curves)
- [Project 10: shadow traffic online evaluation](#project-10-shadow-traffic-online-evaluation)
- [Cost and spend](#cost-and-spend)
- [Decisions and trade-offs](#decisions-and-trade-offs)
- [Related work in this portfolio](#related-work-in-this-portfolio)
- [Architecture](#architecture)
- [Reproducing](#reproducing)
- [What was not run or verified](#what-was-not-run-or-verified)
- [Licence](#licence)

## Why this problem

> "First, there is a narrow focus on accuracy without attention to other metrics. As a result, SOTA agents are needlessly complex and costly, and the community has reached mistaken conclusions about the sources of accuracy gains."
>
> Sayash Kapoor, Benedikt Stroebl, Zachary S. Siegel, Nitya Nadgir, Arvind Narayanan, [AI Agents That Matter](https://arxiv.org/abs/2407.01502)

> "Agentic systems often trade latency and cost for better task performance, and you should consider when this tradeoff makes sense."
>
> Erik Schluntz and Barry Zhang, Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)

> "Teams can't distinguish real regressions from noise, automatically test changes against hundreds of scenarios before shipping, or measure improvements."
>
> Mikaela Grace, Jeremy Hadfield, Rodrigo Olivares, Jiri De Jonghe, Anthropic, [Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)

> "We will cover how we score guardrails before they ever enforce: LLM-as-judge labeling of production traffic, tiered golden and holdout datasets, and shadow runs - including a configuration that shadow testing showed would have been over-blocked legitimate user messages."
>
> Weiping Peng, Airbnb, [How Airbnb Guardrailed Its AI Customer Support Agent](https://qconsf.com/presentation/nov2026/how-airbnb-guardrailed-its-ai-customer-support-agent) (QCon San Francisco 2026)

Two questions follow. Offline: when several models and prompts are candidates, which one is
cheapest for the accuracy needed, and would the answer survive a different sample of tasks or a
second run? Online: once a new version runs in shadow on a small share of traffic, how large a
regression can be caught, how fast, and how often does the alarm fire when nothing is wrong?

## Setup

Benchmark. WorkBench (Styles et al., [arXiv 2405.00823](https://arxiv.org/abs/2405.00823),
MIT) at commit `49c7dfd`: an agent acts on five sandbox tables (calendar, email, website
analytics, project board, CRM) through 27 tools. A task is correct when the final state of the
tables equals the state the reference actions produce; an incorrect episode that changed a table
has a side effect. 138 tasks: 2 from each of the 69 templates, seed 20261213. 22 of them require
no change (for example a conditional request whose condition is false). Data files are
downloaded at the pinned commit and checked by SHA-256 (`make data`).

Agent. One loop for every configuration (`src/paretoshadow/agent.py`): Bedrock Converse with
native tool use, the tools of the task's domains (WorkBench's own option; about 70% fewer
prompt tokens than all 27 tools), at most 20 model calls, 2048 output tokens per call. Qwen3 and
Nova Lite run at temperature 0; Claude 5.5 models are run at their default, because Bedrock
rejects a temperature for them. Prompt caching is on for the Claude models (system prompt, tools
and conversation prefix).

Configurations. Five models (Claude Haiku 5.5, Claude Sonnet 5.5, Qwen3-32B, Qwen3-235B-A22B,
Amazon Nova Lite) and two prompts. `short` is WorkBench's prompt for native tool calling: the
date, the meeting-hours rule and an instruction to act without asking for confirmation. `full`
adds nine operating rules written from the tool documentation (resolve people with the
directory, date formats, conditional requests, do no more than asked, which write tool to use);
it contains no worked task and no task's answer. See `src/paretoshadow/prompts.py`.

Runs. Eight configurations ran 3 times per task. Sonnet 5.5 ran once per task with the full
prompt only: the pilot priced all ten configurations at three runs above the $12 cap
([Cost and spend](#cost-and-spend)).

Cost. Bedrock list prices for us-west-2 from the AWS Price List API, read on 2026-12-13,
applied to the token counts Bedrock returns (input, output, cache write, cache read). Latency is
the sum of an episode's successful model-call durations, so throttling waits do not count.

Intervals. Tasks from one template are near-duplicates, so every interval resamples templates
(69 clusters) with replacement, keeping all runs of each drawn task: 2,000 replicates for the
selection and per-configuration intervals.

## Project 9: cost-quality Pareto curves

Question. For a WorkBench-style assistant, which model and prompt is cheapest at the accuracy a
team needs, and how stable is that choice?

Baselines. Two ways a team would choose without this analysis: the configuration with the best
point accuracy, and the cheapest one meeting the target on a single run per configuration. The
first is the "best" column of the rules; the second is the single-run selection share and the
per-run picks below. Both use the same tasks, prompts, tools and grader as the rule, so the
comparison isolates the effect of intervals, repeated runs and the cost axis.

<!-- results:p9-headline -->
Selected under the rule "cheapest configuration with accuracy >= 95% of the best configuration's": Haiku 5.5, short prompt, accuracy 94.4% (95% interval 89.6% to 98.6%) at $0.00102 per task. The most accurate configuration, Sonnet 5.5, full prompt, reaches 98.6% (96.4% to 100.0%) at $0.01627. Over 2000 template-bootstrap replicates the rule picks the same configuration 32% of the time with all runs per task, and 33% of the time with one run per task.
<!-- /results:p9-headline -->

<!-- results:p9-configs -->
| Configuration | Runs | Accuracy (95% CI) | Cost per task (95% CI) | Cost per correct task (95% CI) | Latency p50 / p95 (s) | Side effects | Frontier |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, full prompt | 3 | 93.0% (87% to 98%) | $0.00092 ($0.00074 to $0.00114) | $0.00099 ($0.00076 to $0.00129) | 4.0 / 13.1 | 2.9% | yes |
| Haiku 5.5, short prompt (selected) | 3 | 94.4% (90% to 99%) | $0.00102 ($0.00082 to $0.00126) | $0.00108 ($0.00085 to $0.00138) | 4.2 / 14.4 | 2.4% | yes |
| Nova Lite, short prompt | 3 | 40.1% (31% to 50%) | $0.00102 ($0.00079 to $0.00129) | $0.00255 ($0.00176 to $0.00384) | 3.5 / 8.6 | 36.5% |  |
| Nova Lite, full prompt | 3 | 46.4% (37% to 56%) | $0.00103 ($0.00084 to $0.00126) | $0.00222 ($0.00162 to $0.00313) | 3.3 / 7.8 | 30.0% |  |
| Qwen3-32B, short prompt | 3 | 44.7% (36% to 54%) | $0.00199 ($0.00161 to $0.00246) | $0.00445 ($0.00318 to $0.00644) | 1.9 / 4.5 | 37.2% |  |
| Qwen3-32B, full prompt | 3 | 53.4% (43% to 63%) | $0.00213 ($0.00178 to $0.00253) | $0.00399 ($0.00299 to $0.00546) | 1.8 / 4.0 | 27.1% |  |
| Qwen3-235B, short prompt | 3 | 65.5% (56% to 75%) | $0.00324 ($0.00264 to $0.00394) | $0.00495 ($0.00373 to $0.00674) | 3.9 / 9.5 | 22.9% |  |
| Qwen3-235B, full prompt | 3 | 68.4% (58% to 78%) | $0.00339 ($0.00282 to $0.00407) | $0.00496 ($0.00378 to $0.00671) | 3.2 / 7.7 | 17.9% |  |
| Sonnet 5.5, full prompt | 1 | 98.6% (96% to 100%) | $0.01627 ($0.01276 to $0.02096) | $0.01651 ($0.01289 to $0.02144) | 4.5 / 11.7 | 1.4% | yes |
<!-- /results:p9-configs -->

<!-- results:p9-selection -->
| Rule | Target | Selected | Picked, all runs | Picked, one run | Other picks (all runs) | Pick from each recorded run alone |
| --- | ---: | --- | ---: | ---: | --- | --- |
| cheapest configuration with accuracy >= 95% of the best configuration's | 93.6% | Haiku 5.5, short prompt | 32% | 33% | Haiku 5.5, full prompt 41%; Sonnet 5.5, full prompt 28% | Haiku 5.5, short prompt, Haiku 5.5, short prompt, Sonnet 5.5, full prompt |
| cheapest configuration with accuracy >= 90% of the best configuration's | 88.7% | Haiku 5.5, full prompt | 97% | 92% | Haiku 5.5, short prompt 3%; Sonnet 5.5, full prompt 0% | Haiku 5.5, full prompt, Haiku 5.5, full prompt, Haiku 5.5, full prompt |
| cheapest configuration with accuracy >= 90% (most accurate if none reaches it) | 90.0% | Haiku 5.5, full prompt | 87% | 80% | Haiku 5.5, short prompt 9%; Sonnet 5.5, full prompt 4% | Haiku 5.5, full prompt, Haiku 5.5, full prompt, Haiku 5.5, full prompt |
<!-- /results:p9-selection -->

<!-- results:p9-paired -->
| Configuration minus Haiku 5.5, short prompt | Accuracy, points | 95% CI | Distinguishable |
| --- | ---: | ---: | ---: |
| Haiku 5.5, full prompt | -1.4 | -4.3 to +1.0 | no, within noise |
| Sonnet 5.5, full prompt | +4.1 | +1.2 to +8.0 | yes |
| Qwen3-32B, short prompt | -49.8 | -58.7 to -40.1 | yes |
| Qwen3-32B, full prompt | -41.1 | -51.0 to -31.4 | yes |
| Qwen3-235B, short prompt | -29.0 | -37.9 to -20.3 | yes |
| Qwen3-235B, full prompt | -26.1 | -36.2 to -16.7 | yes |
| Nova Lite, short prompt | -54.3 | -64.0 to -44.7 | yes |
| Nova Lite, full prompt | -48.1 | -57.2 to -38.9 | yes |
<!-- /results:p9-paired -->

<!-- results:p9-subsample -->
| Templates evaluated | Tasks | Share of draws picking Haiku 5.5, short prompt |
| --- | ---: | ---: |
| 17 | 34 | 23% |
| 34 | 68 | 30% |
| 51 | 102 | 45% |
| 69, drawn with replacement | 138 | 32% |
<!-- /results:p9-subsample -->

What the tables say:

- Three configurations are on the frontier: Haiku 5.5 with the full prompt, Haiku 5.5 with the
  short prompt, and Sonnet 5.5. Every Qwen3 and Nova Lite configuration is dominated: Haiku 5.5
  with the full prompt costs less per task than any of them and is at least 24 points more
  accurate. Haiku 5.5 is the cheapest model per task here despite list prices about twice Nova
  Lite's per token, because prompt caching serves 84 to 91% of its input tokens from cache
  (`cache_read_share` in `bench/results/pareto.json`).
- Under the 95%-of-best rule the target (93.6%) falls between the two Haiku configurations, so
  the selection is a near three-way tie: Haiku short, Haiku full and Sonnet 5.5 are picked in
  32%, 41% and 28% of the replicates. The point estimate picks Haiku short, but the bootstrap
  picks Haiku full more often. One run per configuration would not have settled it: the three
  recorded runs alone pick Haiku short, Haiku short and Sonnet 5.5, and Sonnet costs 16 to 18
  times as much per task.
- The difference behind that tie is noise. Haiku full minus Haiku short is -1.4 points with a 95%
  interval from -4.3 to +1.0; the prompts cannot be told apart on these tasks. Sonnet 5.5 is
  distinguishably better than Haiku short (+4.1 points, +1.2 to +8.0).
- A slightly looser rule is stable. At 90% of the best (target 88.7%) Haiku full is picked in 97%
  of replicates and in every single run. The practical reading: state the target, then check
  whether the selection survives the bootstrap; if it does not, the target sits on a tie and the
  cheaper member of the tie is a defensible choice.
- Fewer tasks do not make the 95% rule more decisive (the subsample table): with 17 to 51
  templates the selected configuration's share stays between 23% and 45%.
- Latency does not separate the frontier: p50 is 4.0 to 4.5 s for the three, p95 11.7 to 14.4 s.
  Qwen3-32B is the fastest (p50 1.8 to 1.9 s) and the least accurate after Nova Lite.

Baselines, and why they are fair. Picking the most accurate configuration gives Sonnet 5.5 at 16 to 18
times the cost per task of either Haiku configuration for +4 to +6 points. Picking from one run
per configuration gives a different answer depending on the run. Both baselines see the same
tasks, tools, prompts and grader as the rule; only the decision procedure differs.

Which differences are noise. Every interval above resamples templates. The Haiku full and short
prompts overlap (paired interval includes zero). Within Qwen3-32B and Nova Lite the full prompt
is ahead by 6 to 9 points, but their per-configuration intervals overlap. Sonnet 5.5 ran once
per task, so its interval covers task sampling only.

### Error analysis

Each failed episode gets one category by comparing the write calls the agent made with the
task's expected writes (`src/paretoshadow/analysis.py`). Three example traces per category are
in `bench/traces/` (26 files; the conversation, the expected writes and the calls made).

<!-- results:p9-errors -->
| Category | Haiku 5.5 full | Haiku 5.5 short | Nova Lite short | Nova Lite full | Qwen3-32B short | Qwen3-32B full | Qwen3-235B short | Qwen3-235B full | Sonnet 5.5 full |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| iteration limit or error | 0 | 0 | 11 | 8 | 0 | 0 | 1 | 1 | 0 |
| acted when no change was required | 3 | 3 | 37 | 30 | 46 | 44 | 23 | 20 | 1 |
| required write not made | 17 | 12 | 66 | 62 | 39 | 56 | 26 | 40 | 0 |
| wrong write tool | 0 | 1 | 29 | 19 | 11 | 9 | 8 | 9 | 0 |
| wrong recipient or participant | 3 | 0 | 52 | 34 | 54 | 28 | 16 | 4 | 0 |
| wrong date or time | 3 | 2 | 17 | 32 | 35 | 34 | 28 | 35 | 0 |
| wrong other argument | 3 | 3 | 35 | 36 | 37 | 16 | 28 | 12 | 1 |
| missing some required writes | 0 | 0 | 0 | 1 | 5 | 4 | 13 | 10 | 0 |
| extra writes beyond the required ones | 0 | 2 | 1 | 0 | 2 | 2 | 0 | 0 | 0 |
| total failed | 29 | 23 | 248 | 222 | 229 | 193 | 143 | 131 | 2 |
<!-- /results:p9-errors -->

- Required write not made is the largest category for the two Haiku configurations (12 of 23
  failures with the short prompt, 17 of 29 with the full prompt). In 6 of each, the episode ends with an empty reply after the agent has
  searched but before it writes, for example `multi_domain:11` (add a lead and assign it to the
  person with the fewest tasks): Haiku lists the tasks of every board, then stops.
- Haiku's failures are the same tasks every run. Most of its failed tasks fail in all three runs
  (`multi_domain:11`, `:19`, `:173`, `project_management:70`). This is what makes Project 10's
  incumbent so quiet: two runs of Haiku 5.5 disagree on 0.5% of tasks.
- Wrong recipient or participant dominates Qwen3-32B with the short prompt (54): it writes
  addresses such as `nadia@example.com` instead of looking them up
  (`bench/traces/p9_wrong_recipient_or_participant_qwen3-32b_short_calendar_101_r0.json`). The
  full prompt's rule to resolve people with the directory halves it (28).
- Acted when no change was required is 1 of Sonnet 5.5's 2 failures, and Haiku fails the same
  task: `multi_domain:173` says "if [condition] make a backlog task ... Also schedule a meeting".
  The label treats the meeting as part of the condition; both models read "Also" as an
  unconditional second request and scheduled it. This is a label ambiguity more than a model
  error.
- Iteration limit or error is mostly Nova Lite (19 of 21 across configurations): it repeats a
  cycle of the same calls until the 20-call limit, for example a traffic-source count followed by
  a plot, ten times over (`bench/traces/p9_iteration_limit_or_error_nova-lite_short_analytics_104_r1.json`).

### Negative results

- The full prompt did not help Haiku 5.5. Nine operating rules, written from the tool
  documentation, changed its accuracy by -1.4 points (-4.3 to +1.0). They did help the weaker
  models on the specific failure they target (wrong recipients for Qwen3-32B, 54 to 28), but not
  enough to move any of them onto the frontier.
- The 95%-of-best rule does not give a stable answer on this task set, with three runs or with
  one. More runs of the same 138 tasks would not fix it: the two Haiku configurations are within
  noise of each other and of the target.
- Qwen3-235B is not worth its price here: 3.2 to 3.7 times Haiku's cost per task at 25 to 29
  points lower accuracy.

## Project 10: shadow traffic online evaluation

Question. With 5% of production traffic sent to a candidate in shadow, what is the smallest
accuracy regression detected within one day of replayed traffic, how long does detection take,
and how often does the alarm fire when there is no regression?

Stream. WildChat-1M (allenai/WildChat-1M, ODC-BY) at revision `f12f35c`, shard 7, whose rows are
in time order: request timestamps from 2023-09-16 to 2023-10-13 (27 full days). The arrival times
keep the log's daily cycle and bursts. A blake2b hash of the request index with a fixed salt sends
5% of requests to the shadow (`src/paretoshadow/shadow/stream.py`). Only the timestamps are kept (`bench/data/wildchat_arrivals.csv.gz`,
SHA-256 in `bench/data/wildchat_arrivals.sha256`).

Outcomes. In the Monte Carlo replays each shadowed request draws a task, and both versions' grades
come from the recorded Project 9 runs: the incumbent from one recorded run, the candidate from a
different recorded run of the same configuration (an A/A pair), so run-to-run disagreement is
real. A regression of delta points is injected by turning each of the candidate's successes into a
failure with probability delta / accuracy, from an onset time drawn uniformly in the second
replayed day. Each scenario is replayed from a random start day over a 7-day window. The live
run uses the hash router; the Monte Carlo replays draw the 5% independently per request, which is
what a hash router amounts to, so that each replay sees a different shadow sample.

Detectors. All four work on the discordant pairs, the requests where exactly one version failed.
Under no regression the share of those where the candidate failed is exactly 1/2, whatever the
task mix, so the false-alarm rate is set by simulating a fair coin. CUSUM (the one used for
alerting) and a one-shot SPRT both assume a regression of 5 points at the measured discordance;
the CUSUM threshold gives at most 5% false alarms per 7 days. The baselines are what a team
without a sequential test would run: a one-sided McNemar test at the 5% level each night, on that
day's pairs or on all pairs so far, without correction. Why CUSUM: see
[doc/system_design.md](doc/system_design.md#detector-choice).

Incumbent. The shadow study needs an incumbent with at least two recorded runs (the A/A pairs come
from different runs), so it uses the Project 9 rule restricted to those configurations: Haiku 5.5
with the full prompt, 93.0% accurate. Two of its runs disagree on 0.48% of tasks, which at 88
shadowed requests a day is fewer than one discordant pair every two days when nothing has
changed. The CUSUM is therefore set with p1 = 0.95 and h = 3.85 (`bench/results/shadow.json`).

Answer. With 5% of this log's traffic (88 shadowed requests a day), the CUSUM detects a
regression of 10 accuracy points within 24 hours of its onset in 81% of replays (95% interval 78%
to 84%), with a median delay of 16 hours, and raised no false alarm in 500 7-day runs without a
regression (0.0%, interval 0.0% to 0.8%). Those false-alarm figures assume the incumbent disagrees
with itself as rarely as its recorded runs did; the live A/A control below suggests it disagrees
more often, and then the same threshold gives about 8% false alarms per 7 days. 10 points is on the edge: an independent set of
replays in the volume table gives 80% at 10 points; 12.5 points is detected in 92%. Regressions of 5 points are detected within 24 hours in 30% of replays and within 7 days in
all of them (median 32 hours).

<!-- results:p10-sweep -->
| Injected regression | CUSUM | SPRT, one-shot | Nightly McNemar, that day | Nightly McNemar, cumulative |
| --- | ---: | ---: | ---: | ---: |
| none (A/A) | false alarm 0.0% (0.0% to 0.8%) | false alarm 0.2% (0.0% to 1.1%) | false alarm 0.0% (0.0% to 0.8%) | false alarm 0.2% (0.0% to 1.1%) |
| 2.0 points | 2% (1% to 4%); median 72.2 h | 4% (3% to 7%); median 57.8 h | 0% (0% to 1%); median 80.0 h | 1% (1% to 3%); median 81.1 h |
| 3.0 points | 9% (6% to 11%); median 52.3 h | 13% (10% to 16%); median 37.9 h | 4% (3% to 7%); median 72.9 h | 4% (2% to 6%); median 60.4 h |
| 5.0 points | 30% (26% to 34%); median 32.3 h | 34% (30% to 38%); median 25.0 h | 12% (10% to 16%); median 52.4 h | 13% (10% to 16%); median 41.0 h |
| 7.5 points | 57% (53% to 61%); median 22.1 h | 53% (49% to 58%); median 16.9 h | 23% (20% to 27%); median 33.7 h | 23% (20% to 27%); median 33.5 h |
| 10.0 points | 81% (78% to 84%); median 16.4 h | 65% (61% to 69%); median 12.8 h | 39% (35% to 44%); median 26.8 h | 39% (34% to 43%); median 27.1 h |
| 12.5 points | 92% (89% to 94%); median 13.3 h | 73% (69% to 77%); median 10.7 h | 48% (44% to 53%); median 24.7 h | 47% (42% to 51%); median 25.0 h |
| 15.0 points | 98% (96% to 99%); median 11.1 h | 73% (69% to 77%); median 8.6 h | 59% (54% to 63%); median 22.0 h | 58% (53% to 62%); median 22.3 h |
| 20.0 points | 100% (99% to 100%); median 8.1 h | 75% (71% to 79%); median 6.5 h | 68% (64% to 72%); median 20.2 h | 67% (63% to 71%); median 20.5 h |
| 30.0 points | 100% (99% to 100%); median 5.5 h | 73% (69% to 77%); median 4.4 h | 76% (72% to 80%); median 17.7 h | 76% (72% to 80%); median 17.7 h |
<!-- /results:p10-sweep -->

<!-- results:p10-smallest -->
| Detector | Smallest regression detected within 24 h in at least 80% of replays |
| --- | --- |
| CUSUM | 10.0 points |
| SPRT, one-shot | none up to 30 points |
| Nightly McNemar, that day | none up to 30 points |
| Nightly McNemar, cumulative | none up to 30 points |
<!-- /results:p10-smallest -->

<!-- results:p10-onset -->
| Regression from the first request | CUSUM within 24 h | CUSUM within 7 days | CUSUM median delay | Nightly, that day, within 24 h |
| --- | ---: | ---: | ---: | ---: |
| 5 points | 22% | 100% | 36.8 h | 33% |
| 10 points | 77% | 100% | 16.8 h | 84% |
| 20 points | 99% | 100% | 9.4 h | 100% |
<!-- /results:p10-onset -->

<!-- results:p10-volume -->
| Log volume | Shadowed per day | A/A false alarm | 1 pts | 2 pts | 3 pts | 5 pts | 7.5 pts | 10 pts | 15 pts | 20 pts | Smallest detected in 24 h, pts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1x | 88 | 0.4% | 0% | 3% | 8% | 22% | 56% | 80% | 97% | 99% | 15.0 |
| 3x | 264 | 1.6% | 5% | 28% | 66% | 93% | 100% | 100% | 100% | 100% | 5.0 |
| 10x | 878 | 2.0% | 47% | 91% | 99% | 100% | 100% | 100% | 100% | 100% | 2.0 |
| 30x | 2636 | 2.8% | 82% | 100% | 100% | 100% | 100% | 99% | 99% | 100% | 1.0 |
<!-- /results:p10-volume -->

<!-- results:p10-grader -->
| Grade flipped at random | CUSUM settings | A/A discordance | false alarm, no regression | 10-pt regression, within 24 h | 20-pt regression, within 24 h |
| --- | --- | ---: | ---: | ---: | ---: |
| 0% |  | 0.5% | 0.0% | 85% | 100% |
| 5% | clean-grader calibration | 9.9% | 38.8% | 53% | 86% |
| 5% | recalibrated | 9.9% | 3.2% | 18% | 74% |
| 10% | clean-grader calibration | 18.3% | 61.0% | 39% | 69% |
| 10% | recalibrated | 18.3% | 5.2% | 5% | 34% |
| 20% | clean-grader calibration | 32.2% | 75.0% | 30% | 49% |
| 20% | recalibrated | 32.2% | 3.2% | 0% | 5% |
<!-- /results:p10-grader -->

<!-- results:p10-domains -->
| Domain that breaks | Share of tasks | Overall regression, pts | CUSUM within 24 h | Within 7 days | Median delay |
| --- | ---: | ---: | ---: | ---: | ---: |
| analytics | 17% | 17.4 | 99% | 100% | 9.5 h |
| calendar | 16% | 15.9 | 98% | 100% | 9.9 h |
| customer relationship manager | 12% | 11.6 | 90% | 100% | 13.6 h |
| email | 13% | 13.0 | 95% | 100% | 12.3 h |
| multi domain | 30% | 24.9 | 100% | 100% | 6.6 h |
| project management | 12% | 10.1 | 84% | 100% | 15.7 h |
<!-- /results:p10-domains -->

<!-- results:p10-real -->
| Candidate (incumbent Haiku 5.5, full prompt) | Offline accuracy minus incumbent, pts (95% CI) | CUSUM alarm within 7 days |
| --- | ---: | ---: |
| Nova Lite, short prompt | -52.9 (-62.1 to -43.0) | 100% |
| Qwen3-32B, short prompt | -48.3 (-57.0 to -39.1) | 100% |
| Nova Lite, full prompt | -46.6 (-56.3 to -37.2) | 100% |
| Qwen3-32B, full prompt | -39.6 (-49.5 to -29.7) | 100% |
| Qwen3-235B, short prompt | -27.5 (-36.5 to -19.3) | 100% |
| Qwen3-235B, full prompt | -24.6 (-34.1 to -15.9) | 100% |
| Haiku 5.5, short prompt | +1.5 (-1.0 to +4.3) | 1% |
| Sonnet 5.5, full prompt | +5.6 (+1.9 to +9.9) | 0% |
<!-- /results:p10-real -->

What the tables say:

- The CUSUM detects faster than the nightly tests at every regression size: at 10 points, 81%
  within 24 hours against 39% for the nightly test, and a median of 16 hours against 27. The
  nightly tests wait for the end of the day, and a day's handful of discordant pairs is often too
  few for McNemar at the 5% level.
- The one-shot SPRT never exceeds 76% within 24 hours, whatever the size, and at 10 points and
  above it never alarms at all in 24 to 29% of replays, even within 7 days. A one-shot SPRT stops
  once it accepts "no regression", and in these replays the regression starts after a clean
  stretch of traffic. A sequential test for online monitoring has to keep running; the CUSUM
  does by construction.
- When the regression starts with the first request, the nightly test does as well as the CUSUM
  within 24 hours (84% against 77% at 10 points): its first night coincides with a full day of
  regressed traffic. The CUSUM's advantage is for regressions that start mid-stream.
- The night-time dip in WildChat traffic does not change the delay much: at 10 points the median
  delay is 14.4 hours for onsets between 00:00 and 08:00 UTC and 17.0 hours for the rest of the
  day (`cusum_delay_by_onset_hour`).
- Traffic is the main lever. At 3 times the log's volume (264 shadowed requests a day) 5-point
  regressions are caught within a day in 93% of replays; at 10 times, 2-point regressions in 91%.
  The A/A false-alarm rate rises from 0.4% to 2.8% at 30 times volume, still under the 5% target.
- A regression confined to one domain is caught quickly because breaking a whole domain removes
  10 to 25 points of accuracy: within 24 hours in 84% (project management, the smallest) to 100%
  of replays.
- Real candidates: every Qwen3 and Nova Lite configuration, shadowed against Haiku 5.5, alarms
  within 7 days in all replays. Sonnet 5.5 (5.6 points better) and Haiku 5.5 with the short
  prompt (1.5 points better, within noise) alarm in 0% and 1.2% of replays, which is the A/A rate.

Grader noise. The numbers above use WorkBench's ground truth. A production shadow has to grade
with something noisier, such as an LLM judge. With grades flipped at random, the share of
discordant pairs jumps from 0.5% to 10% at a 5% error rate, and a CUSUM calibrated on the clean
grader alarms falsely in 39% of 7-day runs. Recalibrating p1 and h for the noisy discordance
restores the false-alarm rate (3 to 5%), but detection within 24 hours of a 10-point regression
falls to 18% at 5% grader error and 5% at 10%. A quiet incumbent makes the shadow sensitive only
as long as the grader is as quiet as the incumbent.

The same 10-point regression with a clean grader appears in three tables, each from its own set
of 500 replays: 81% in the sweep, 80% in the volume table and 85% in the grader table. The spread
is replay noise and is within the sweep's interval (78% to 84%) or close to it.

### Live shadow run

The replays above draw outcomes from recorded runs. The live run calls both versions on Bedrock
as the stream is replayed. The candidate is the incumbent with a plausible refactoring mistake:
its system prompt lost the sentences that give the current date and time (everything else,
including the meeting-hours rule, is unchanged). Offline it scores 63.0% against the
incumbent's 93.0% on the 138 tasks, because most WorkBench requests use relative dates. The first
three days of the log were replayed at 200 times real speed with the hash router (salt
`live-2026-12-13`, 217 shadowed requests), and the run stopped at the alarm.

<!-- results:p10-live -->
|  |  |
| --- | --- |
| Incumbent | Haiku 5.5, full prompt |
| Candidate | Haiku 5.5, full prompt without the date |
| Offline, 138 tasks | candidate 63.0%, incumbent 93.0%; difference -29.9 points (-39.9 to -21.0) |
| Replayed window | first 3 days of the log, 217 shadowed requests, 200x real time |
| Pairs graded | 16 |
| Accuracy on those pairs | incumbent 100.0%, candidate 62.5% |
| Only the candidate failed / only the incumbent failed | 6 / 0 |
| CUSUM alarm | at shadowed request 14, 6.5 h into the log |
| Bedrock spend | $0.048 |
<!-- /results:p10-live -->

The alarm fired at the 14th shadowed request, 6.5 hours into the replayed log, after six requests
where only the candidate failed and none where only the incumbent failed. In the Monte Carlo
replays a 30-point regression starting mid-stream has a median delay of 5.5 hours; the live
run's 6.5 hours is consistent with that.

A live A/A control ran the incumbent against itself, two separate Bedrock calls per shadowed
request, over the same three days without stopping:

<!-- results:p10-live-aa -->
|  |  |
| --- | --- |
| Incumbent | Haiku 5.5, full prompt |
| Candidate | Haiku 5.5, full prompt (called separately) |
| Replayed window | first 3 days of the log, 217 shadowed requests, 200x real time |
| Pairs graded | 217 |
| Accuracy on those pairs | incumbent 94.9%, candidate 94.5% |
| Only the candidate failed / only the incumbent failed | 3 / 2 |
| CUSUM alarm | none |
| Bedrock spend | $0.406 |
<!-- /results:p10-live-aa -->

No false alarm, but the control found something the replays could not: in this run, fresh
Bedrock calls of the same configuration disagreed more often than the recorded runs had.

<!-- results:p10-live-aa-check -->
Discordance in the live A/A run: 5 of 217 pairs, 2.3% (95% interval 1.0% to 5.3%), against 2 of 414 task comparisons between recorded runs, 0.5% (0.1% to 1.7%). Simulated false alarms per 7 days for the CUSUM as calibrated (p1 = 0.95, h = 3.85): 0.1% at the recorded discordance, 7.9% at the live one (1.7% to 21.0% across its interval). Recalibrated for the live discordance, the threshold would be h = 4.76 (p1 = 0.95). Source: `bench/results/live_aa_check.json`.
<!-- /results:p10-live-aa-check -->

The two intervals barely overlap, so the live rate is probably higher, but both rest on few
disagreements (2 and 5), and the recorded and live calls were made on the same day with the
same settings, so this run cannot say why. The practical consequence: calibrate the shadow
detector on a live A/A period of the deployed system, with enough traffic to see tens of
disagreements, and repeat that calibration when the model or the serving stack changes.

### Negative results

- 5% of this log's traffic cannot catch small regressions within a day: 2- and 3-point
  regressions are caught within 24 hours in 2% and 9% of replays, 5-point ones in 30%. Catching
  2 points within a day takes about 10 times the traffic.
- The one-shot SPRT is the wrong tool for monitoring, as above: it never exceeds 76% detection.
- The detection numbers depend on a grader as consistent as WorkBench's ground truth. With a
  realistic grader error of 5 to 10%, a correctly calibrated CUSUM needs days, not hours, for a
  10-point regression.
- The detector's calibration did not carry over to live calls. The CUSUM threshold was set from
  the disagreement between two recorded runs (0.48%); the live A/A control disagreed about five
  times as often (wide intervals on both), at which the same threshold gives a false-alarm rate
  above the 5% target (see the live A/A section). Every false-alarm figure from the replays assumes the recorded rate.
- The live run's alarm says little about delay at the edge of detectability: a 30-point
  regression is easy. A live run of a 10-point candidate would have needed several replayed days
  per repetition and many repetitions to estimate a delay distribution; the Monte Carlo replays
  stand in for that.

## Cost and spend

<!-- results:spend -->
| Component | Episode records | USD |
| --- | ---: | ---: |
| pilot | 50 | $0.452 |
| pareto grid (9 configurations) | 3452 | $8.363 |
| candidate offline run | 138 | $0.187 |
| live shadow run, candidate without the date | 32 | $0.048 |
| live shadow run, A/A control | 434 | $0.406 |
| smoke checks (estimated) |  | $0.002 |
| Total Bedrock |  | $9.46 |
| Hugging Face Jobs |  | $0.00 |

Episode records include the ones that ended in a harness error and were re-run: their partial token use was billed.

Pilot estimate written before the full run (`bench/results/pilot_estimate.json`): $37.53 for all ten configurations with three runs, over the cap, so the plan became "8 configurations x 3 runs + sonnet-5.5/full x 1 run, 138 tasks", estimated at $11.12.
<!-- /results:spend -->

## Decisions and trade-offs

| Decision | Alternative | Why |
| --- | --- | --- |
| WorkBench | tau2-bench, AppWorld | Graded by final table state, so no judge; runs on a laptop; MIT. tau2-bench is already used in two other repositories here. |
| Tools of the task's domains | All 27 tools | WorkBench's own option; about 70% fewer prompt tokens; identical for every configuration. |
| 138 tasks, 2 per template | All 690 | Budget. Template-clustered intervals account for the near-duplicate tasks. |
| Sonnet 5.5: full prompt, one run | Ten configurations x 3 runs | The pilot estimate for everything was above the cap. Its interval covers task sampling, not run-to-run variation. |
| Cost per task as the x axis of the rule | Cost per correct task | A team pays per request; cost per correct task is shown as a second view. |
| Template-clustered bootstrap | Task-level bootstrap or a normal approximation | Tasks of one template share structure; treating them as independent narrows the intervals. |
| Real arrival times, benchmark contents | A real agent log | No public agent log has a grader. The arrival times are what drives detection delay. |
| CUSUM on discordant pairs | Nightly z-test on accuracy | Exact null hypothesis; handles a regression that starts mid-stream; can alarm between nights. |
| Shadow incumbent with at least two runs | The Project 9 selection | The A/A replay needs two recorded runs of the same configuration. |
| No agent framework | LangGraph, Strands | The loop is under 200 lines; a framework would add a dependency without changing what is measured. |
| macOS process isolation, no Docker | A container per episode | The tools are pandas operations on in-memory copies of five tables, reset per episode; there is no shell, file system or network access to isolate. |

## Related work in this portfolio

- eval-harness-ci: gates pull requests with a calibrated LLM judge on a fixed set; here the grader
  is ground truth and the question is choosing among configurations and catching regressions online.
- agent-eval-reliability: measures run-to-run noise and judge reliability on tau2-bench for one
  agent; here the noise feeds a cost-accuracy selection and a sequential online test.
- devops-chat-eval: position-swapped LLM judging of incident chat answers; no cost frontier or
  shadow traffic.
- prompt-injection-redteam: attacks and defences for one RAG application; no model or prompt
  selection.
- mcp-scoped-enterprise-tools: guardrails and scope checks on tool calls; here tool calls are
  graded for correctness, not policed.
- llm-gateway-resilient: failover and streaming resilience between providers; it routes traffic,
  this measures which configuration should receive it.
- agent-service-under-load: serving agent sessions under faults and load; latency here is per
  episode, not under contention.
- cost-latency-sprint: one pipeline optimised stage by stage against a fixed gate; here nine
  configurations are compared with intervals and the choice is bootstrapped.
- finops-ai-router: routes requests by budget and SLA at run time; here the configuration is
  chosen offline and checked online.
- text2sql-catalog-abstention: cost per correct answer for text-to-SQL with abstention; a
  different task family and no online part.
- agent-harness-eval-platform: a runtime and trajectory evaluation suite for coding agents; no
  cost-accuracy selection or sequential detection.
- autonomous-agent-tau2-bench: compares a prompt-only agent with a policy-gated graph on
  tau2-bench; here the comparison is across models and prompts on WorkBench.

Outside this portfolio, WorkBench Revisited (in the [WorkBench repository](https://github.com/olly-styles/WorkBench),
2026) re-ran the benchmark on 24 models and plots cost against accuracy. This repository adds
intervals on both axes, repeated runs, prompt variants, and the bootstrap of the selection.

## Architecture

![Architecture](doc/architecture.svg)

Black arrows are the data path, red dashed arrows the failure handling. Source:
`doc/make_architecture.py` (renders `doc/architecture.excalidraw`, which opens at excalidraw.com).

## Reproducing

```sh
make setup        # uv sync, Python 3.12
make data         # WorkBench at the pinned commit and the WildChat arrivals, SHA-256 checked
make test         # unit and integration tests, offline, scripted model
make lint
export AWS_PROFILE=<profile> AWS_REGION=us-west-2
make bench-pilot  # 5 tasks x 10 configurations, writes bench/results/pilot_estimate.json
make bench        # the grid, the candidate's offline run, both analyses, the live shadow run
make report       # recompute the analyses, README tables and ui/data/ from bench/raw/
make serve        # viewer and API on http://localhost:8000
```

Raw episodes are committed compressed (`bench/raw/**/*.jsonl.gz`); `make report` recomputes the
analysis results, the spend table, the README tables and the viewer data without calling a model.
The two live runs (`bench/results/live_shadow*.json`) and the pilot estimate are written by the runs
themselves and kept as recorded. Seeds: task sample 20261213, bootstrap 20261213, replays fixed
per scenario. The Dockerfile and docker-compose.yml were written but not built: Docker is not
installed on the machine this was made on.

## What was not run or verified

- Sonnet 5.5 with the short prompt was not run, and Sonnet 5.5 with the full prompt ran once per
  task. Its interval reflects task sampling only, and the one-run selection share treats its
  single run as every run.
- 138 of WorkBench's 690 tasks were run (2 per template). The intervals account for the sample;
  the other 552 tasks were not checked.
- The production stream has real arrival times but benchmark contents, drawn with replacement.
  Real traffic has its own task mix, repeats and drift, and no ground truth.
- No LLM judge was run in Project 10. Grader noise is simulated by flipping grades at random; a
  real judge's errors are correlated with the task and the answer, which random flips do not model.
- Except for the two live runs, shadow outcomes are drawn from recorded runs, and regressions are
  injected by turning recorded successes into failures at random. A real regression concentrates
  on some tasks; the single-domain rows are the only check of that.
- One live run with a regression and one live A/A run. Neither is repeated, so they illustrate
  the mechanism; the delay and false-alarm rates come from the replays.
- Costs are list prices for us-west-2 from the AWS Price List API (read 2026-12-13) applied to
  Bedrock's token counts. They were not reconciled with an AWS bill.
- One episode in 3,450 (Nova Lite, `multi_domain:208`) hit an exception inside a tool, from a
  malformed date the model wrote, and was re-run under the harness-error rule. The agent loop now
  returns such exceptions to the model as tool errors; the grid was not re-run after that change.
- The Dockerfile and docker-compose.yml were written but not built; Docker is not installed on
  the machine this was made on. Isolation is the Python process: the tools are pandas operations
  on in-memory copies of five tables, reset before every episode, with no shell, file or network
  access, which is enough for a benchmark that only reads and writes those tables.
- CI is configured but has not run (the repository was not pushed).

## Licence

MIT (`LICENSE`). WorkBench code under `src/paretoshadow/workbench/` is MIT, copyright its
authors (`src/paretoshadow/workbench/LICENSE-WorkBench`). The WildChat-1M timestamps are derived
from a dataset released by the Allen Institute for AI under ODC-BY.
