"""The replayed production stream.

Arrival times are real: the request timestamps of WildChat-1M shard 7 (users of a public chatbot,
September and October 2023), replayed in timestamp order. Request contents are not: each arrival
is assigned a task from the shared WorkBench sample, because no public log of real agent
requests comes with an automatic grader. The router sends a fixed fraction of requests to the
candidate in shadow by hashing the request id, so the same request is always routed the same way.
"""

from __future__ import annotations

import gzip
import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
ARRIVALS = ROOT / "bench" / "data" / "wildchat_arrivals.csv.gz"
# 27 full, contiguous UTC days; the shard's first and last days are partial and 2023-10-13 has no
# requests, so the window ends on 2023-10-12.
WINDOW = ("2023-09-16", "2023-10-13")
SHADOW_FRACTION = 0.05


def load_arrivals(path: Path = ARRIVALS, window: tuple[str, str] = WINDOW) -> np.ndarray:
    """Seconds since the window start, sorted."""
    with gzip.open(path, "rt") as f:
        df = pd.read_csv(f, usecols=["timestamp"])
    ts = pd.to_datetime(df["timestamp"], utc=True)
    start, end = pd.Timestamp(window[0], tz="UTC"), pd.Timestamp(window[1], tz="UTC")
    ts = ts[(ts >= start) & (ts < end)]
    return np.sort((ts - start).dt.total_seconds().to_numpy())


def shadowed(request_index: int, salt: str, fraction: float = SHADOW_FRACTION) -> bool:
    h = hashlib.blake2b(f"{salt}:{request_index}".encode(), digest_size=8).digest()
    return int.from_bytes(h, "big") / 2**64 < fraction


@dataclass
class ShadowStream:
    times_s: np.ndarray  # arrival time of each shadowed request, seconds from window start
    task_idx: np.ndarray  # index into the task list
    n_requests: int  # all requests in the window (served by the incumbent)


def build_stream(
    arrivals_s: np.ndarray,
    n_tasks: int,
    rng: np.random.Generator,
    fraction: float = SHADOW_FRACTION,
    volume: int = 1,
    salt: str = "",
) -> ShadowStream:
    """Shadowed requests of one replay. `volume` > 1 replays the log that many times over,
    superposed, as a stand-in for a busier service with the same daily shape."""
    times = np.repeat(arrivals_s, volume) if volume > 1 else arrivals_s
    if salt:
        mask = np.array([shadowed(i, salt, fraction) for i in range(len(times))])
    else:  # Monte Carlo replays: the hash router is equivalent to an independent draw per request
        mask = rng.random(len(times)) < fraction
    t = times[mask]
    return ShadowStream(times_s=t, task_idx=rng.integers(0, n_tasks, size=len(t)), n_requests=len(times))
