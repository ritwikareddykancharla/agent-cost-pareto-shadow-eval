"""Compress bench/raw/**/*.jsonl to .jsonl.gz for committing (deterministic: mtime 0)."""

import gzip
from pathlib import Path

for p in sorted(Path("bench/raw").rglob("*.jsonl")):
    data = p.read_bytes()
    gz = p.with_suffix(".jsonl.gz")
    with open(gz, "wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0, compresslevel=9) as z:
        z.write(data)
    print(f"{gz} {len(data) // 1024} KB -> {gz.stat().st_size // 1024} KB")
