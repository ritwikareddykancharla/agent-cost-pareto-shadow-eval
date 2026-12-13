"""Decompress committed bench/raw/**/*.jsonl.gz next to themselves (no-op when already present)."""

import gzip
import shutil
from pathlib import Path

for gz in Path("bench/raw").rglob("*.jsonl.gz"):
    dest = gz.with_suffix("")
    if not dest.exists():
        with gzip.open(gz, "rb") as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out)
