"""Download the pinned public data and check SHA-256 sums.

1. WorkBench (github.com/olly-styles/WorkBench, MIT) at commit 49c7dfd: the five sandbox
   databases, the company directory and the six task/outcome files (690 tasks, ground truth v2).
2. WildChat-1M (huggingface.co/datasets/allenai/WildChat-1M, ODC-BY) at revision f12f35c:
   shard 7 of 14, checked against the LFS SHA-256 that the Hub publishes for it. Only the
   request timestamps and three metadata columns are extracted (no conversation text) into
   bench/data/wildchat_arrivals.csv.gz, which is committed; its own SHA-256 is checked too.

Usage: python bench/fetch_data.py [--skip-wildchat]
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WB_COMMIT = "49c7dfd00c03d384ec59ea57374f50b766aa5613"
WB_BASE = f"https://raw.githubusercontent.com/olly-styles/WorkBench/{WB_COMMIT}/"
WB_FILES = {
    "data/processed/analytics_data.csv": "9f02ac1311812721fa4d521aaf91e2d3a4320d1409cfd5b43f130ee476cae709",
    "data/processed/calendar_events.csv": "9f029b17eb05e6b837946b50f15b63e59c939a544ba293075d98ac301554d636",
    "data/processed/customer_relationship_manager_data.csv": "18427f6443cfd04a9ae95ffb3720c9ee349131666e0ad6c813deaac242968f6f",
    "data/processed/emails.csv": "35c0a3af40acddc9aa48d0289e75cc44785e33abedfa3e48ca3f7b2fb679f4c3",
    "data/processed/project_tasks.csv": "ef4941767aa7ec5c85f481d90d9fc9aef9f7424d972701d2149e0ef55e56b07d",
    "data/raw/email_addresses.csv": "d9227ee1a072e528c3735afea166a56e5d2e88f4c98dc7a0beba035ff0efcc2a",
    "data/processed/tasks_and_outcomes/analytics_tasks_and_outcomes.csv": "d99dd61758a7ab6cd7c81cbc892701c8e54e0fe6711ea86395686a8ac5006290",
    "data/processed/tasks_and_outcomes/calendar_tasks_and_outcomes.csv": "0a2e31639292bc341ad17d1c4917a5becb2f1ae5b3a7109639baa2de38db2758",
    "data/processed/tasks_and_outcomes/customer_relationship_manager_tasks_and_outcomes.csv": "d10dedb1197c55202a551c337cd2a39cef619164fb1f9a8cdf66bbbb376173d8",
    "data/processed/tasks_and_outcomes/email_tasks_and_outcomes.csv": "be57642f3eb74bce2aba8586088e12781aa71eb6b628ba5091db20c0f86c084d",
    "data/processed/tasks_and_outcomes/multi_domain_tasks_and_outcomes.csv": "631491d266a03b71232629ce525c3718d7696c9d3243e1e1a7e00b36f0ac7b91",
    "data/processed/tasks_and_outcomes/project_management_tasks_and_outcomes.csv": "c73d34bdf50cfe2310eb4c8300bca70832bcc909824af2a6a33b835f3b18fd4d",
}

WC_REVISION = "f12f35c1a0a6084770f68fa40a6167d36b1984e1"
WC_SHARD = "data/train-00007-of-00014.parquet"
WC_SHARD_SHA256 = "f498ea6771be5bf00d259ec76bd9fba51ceaa99c76147a0bb95fd7fa1769b984"
WC_URL = f"https://huggingface.co/datasets/allenai/WildChat-1M/resolve/{WC_REVISION}/{WC_SHARD}"
ARRIVALS = ROOT / "bench" / "data" / "wildchat_arrivals.csv.gz"
ARRIVALS_SHA256_FILE = ROOT / "bench" / "data" / "wildchat_arrivals.sha256"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, dest: Path, expected: str) -> None:
    if dest.exists() and sha256(dest) == expected:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"downloading {url}")
    urllib.request.urlretrieve(url, dest)  # noqa: S310 - pinned https URL
    got = sha256(dest)
    if got != expected:
        dest.unlink()
        sys.exit(f"checksum mismatch for {dest}: {got} != {expected}")


def fetch_workbench() -> None:
    base = ROOT / "data" / "workbench"
    for rel, digest in WB_FILES.items():
        fetch(WB_BASE + rel, base / rel, digest)
    print(f"WorkBench data OK ({len(WB_FILES)} files, commit {WB_COMMIT[:7]})")


def extract_arrivals(shard: Path) -> None:
    import pyarrow.parquet as pq

    table = pq.read_table(shard, columns=["timestamp", "model", "turn", "language"])
    df = table.to_pandas().sort_values("timestamp", kind="stable")
    df["timestamp"] = df["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    ARRIVALS.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0 keeps the gzip bytes, and so the checksum, reproducible.
    with gzip.GzipFile(ARRIVALS, "wb", mtime=0) as gz:
        gz.write(df.to_csv(index=False).encode())


def fetch_wildchat() -> None:
    expected = ARRIVALS_SHA256_FILE.read_text().split()[0] if ARRIVALS_SHA256_FILE.exists() else None
    if ARRIVALS.exists() and expected and sha256(ARRIVALS) == expected:
        print("WildChat arrivals OK (committed file matches its checksum)")
        return
    shard = ROOT / "data" / "wildchat" / Path(WC_SHARD).name
    fetch(WC_URL, shard, WC_SHARD_SHA256)
    extract_arrivals(shard)
    got = sha256(ARRIVALS)
    if expected and got != expected:
        sys.exit(f"arrivals checksum mismatch: {got} != {expected}")
    if not expected:
        ARRIVALS_SHA256_FILE.write_text(f"{got}  wildchat_arrivals.csv.gz\n")
    print(f"WildChat arrivals OK ({ARRIVALS.relative_to(ROOT)})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-wildchat", action="store_true")
    args = ap.parse_args()
    fetch_workbench()
    if not args.skip_wildchat:
        fetch_wildchat()


if __name__ == "__main__":
    main()
