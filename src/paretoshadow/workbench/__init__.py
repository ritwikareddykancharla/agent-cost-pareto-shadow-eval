"""WorkBench tools and grader, vendored from github.com/olly-styles/WorkBench.

Source commit 49c7dfd00c03d384ec59ea57374f50b766aa5613 (MIT licence, see LICENSE-WorkBench).
Changes from upstream: import paths, the data directory is configurable, and the benchmark's
fixed current time lives here instead of in the data-generation module. Tool behaviour and the
grader (`evaluation.is_correct`, `evaluation.has_side_effects`) are unchanged.
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

UPSTREAM_REPO = "olly-styles/WorkBench"
UPSTREAM_COMMIT = "49c7dfd00c03d384ec59ea57374f50b766aa5613"

# The benchmark's "now": every task is phrased relative to this instant (upstream
# src/data_generation/data_generation_utils.py).
HARDCODED_CURRENT_TIME = pd.to_datetime("2023-11-30T00:00:00")


def data_dir() -> Path:
    """Directory holding WorkBench's data/ tree (processed CSVs and task files)."""
    env = os.environ.get("WORKBENCH_DATA")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[3] / "data" / "workbench"
