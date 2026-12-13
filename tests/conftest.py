import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("WORKBENCH_DATA", str(ROOT / "data" / "workbench"))
HAS_DATA = (ROOT / "data" / "workbench" / "data" / "processed" / "emails.csv").exists()
needs_data = pytest.mark.skipif(not HAS_DATA, reason="run `make data` to fetch WorkBench")
