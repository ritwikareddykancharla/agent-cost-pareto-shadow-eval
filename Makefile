# Bedrock targets need AWS credentials with Bedrock access in us-west-2, for example
#   export AWS_PROFILE=<profile> AWS_REGION=us-west-2
.PHONY: setup data test lint bench-pilot bench report serve diagram prices

setup:            ## package and dev tools
	uv sync --extra data

data:             ## WorkBench at a pinned commit and the WildChat arrival times, SHA-256 checked
	uv run python bench/fetch_data.py

prices:           ## re-read the AWS Price List API and compare with pricing.py
	uv run python bench/fetch_prices.py

test:             ## unit and integration tests, offline (scripted model)
	uv run pytest -q

lint:
	uv run ruff check src tests bench doc
	uv run ruff format --check src tests bench

bench-pilot: data ## 5 tasks x 1 run x 10 configurations on Bedrock, for the cost estimate
	uv run python bench/run_configs.py --configs all --runs 1 --limit 5 --raw bench/raw/pilot --cap 1.0
	uv run python bench/pilot_estimate.py

bench: data       ## full run: 10 configurations x 138 tasks x 3 runs, then the live shadow run
	bench/run_grid.sh
	uv run python bench/analyze_pareto.py
	uv run python bench/run_live_shadow.py offline --cap 9.6
	uv run python bench/analyze_shadow.py
	uv run python bench/run_live_shadow.py live --cap 2.0
	$(MAKE) report

report:           ## recompute every results file, README table and viewer file from bench/raw/
	uv run python bench/unpack_raw.py
	uv run python bench/analyze_pareto.py
	uv run python bench/analyze_shadow.py
	uv run python bench/spend.py
	uv run python bench/render_readme.py
	uv run python bench/build_ui_data.py

serve:            ## results viewer and API on http://localhost:8000
	uv run uvicorn paretoshadow.api:app --port 8000

diagram:
	python3 doc/make_architecture.py
	node ../scripts/excalidraw-render/render.mjs doc/architecture.excalidraw doc/architecture.svg
