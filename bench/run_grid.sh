#!/bin/sh
# The full Project 9 grid, in an order that keeps whole runs together if the cap is reached:
# run 1 of the eight lower-cost configurations, then Sonnet 5.5 (full prompt, one run), then
# runs 2 and 3 of the eight. Resumable: finished episodes are skipped.
set -e
CHEAP=haiku-5.5/short,haiku-5.5/full,qwen3-32b/short,qwen3-32b/full,qwen3-235b/short,qwen3-235b/full,nova-lite/short,nova-lite/full
CAP=${CAP:-9.3}
uv run python bench/run_configs.py --configs $CHEAP --runs 1 --cap $CAP
uv run python bench/run_configs.py --configs sonnet-5.5/full --runs 1 --cap $CAP
uv run python bench/run_configs.py --configs $CHEAP --runs 2 --cap $CAP
uv run python bench/run_configs.py --configs $CHEAP --runs 3 --cap $CAP
