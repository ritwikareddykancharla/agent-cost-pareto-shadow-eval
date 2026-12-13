"""A live shadow run: the stream is replayed in timestamp order at an accelerated clock, every
shadowed request is sent to the incumbent and to the candidate on Bedrock at the same moment,
both episodes are graded when they finish, and the CUSUM is updated in completion order, as a
deployed monitor would see them. The run stops at the first alarm or at the end of the window.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from paretoshadow.agent import Episode
from paretoshadow.configs import Config
from paretoshadow.llm import LLMClient
from paretoshadow.shadow.detectors import Cusum
from paretoshadow.tasks import Task


@dataclass
class LiveEvent:
    request: int  # index of the shadowed request in the stream
    replay_t_s: float  # arrival time in the replayed log, seconds from window start
    task_id: str
    inc_correct: bool
    cand_correct: bool
    cusum: float
    alarm: bool
    wall_done_s: float
    cost_usd: float
    completion: int = 0  # order in which the pair finished; the CUSUM follows this order


@dataclass
class LiveResult:
    events: list[LiveEvent] = field(default_factory=list)
    alarm_at_request: int | None = None
    alarm_replay_t_s: float | None = None
    episodes: list[dict[str, Any]] = field(default_factory=list)


def run_live(
    client: LLMClient,
    incumbent: Config,
    candidate: Config,
    runner: Any,
    times_s: np.ndarray,
    tasks: list[Task],
    p1: float,
    h: float,
    speedup: float,
    workers: int = 6,
    max_requests: int | None = None,
    log: Any = print,
) -> LiveResult:
    """`runner(client, cfg, task, i) -> Episode` runs one episode for either version."""
    res = LiveResult()
    cus = Cusum(p1, h)
    lock = threading.Lock()
    stop = threading.Event()
    t0 = time.perf_counter()
    n = len(times_s) if max_requests is None else min(len(times_s), max_requests)

    def handle(i: int, task: Task, fi: Future, fc: Future) -> None:
        ei: Episode = fi.result()
        ec: Episode = fc.result()
        with lock:
            res.episodes += [ei.to_row(with_messages=False), ec.to_row(with_messages=False)]
            if ei.harness_error or ec.harness_error:
                log(f"request {i}: harness error, pair skipped")
                return
            alarm = False
            if ei.correct != ec.correct and not stop.is_set():
                alarm = cus.update(int(not ec.correct))
            res.events.append(
                LiveEvent(
                    i,
                    float(times_s[i]),
                    task.task_id,
                    ei.correct,
                    ec.correct,
                    cus.s,
                    alarm,
                    time.perf_counter() - t0,
                    ei.cost_usd + ec.cost_usd,
                    len(res.events),
                )
            )
            if alarm and res.alarm_at_request is None:
                res.alarm_at_request = i
                res.alarm_replay_t_s = float(times_s[i])
                log(f"ALARM after request {i} (replay t = {times_s[i] / 3600:.1f} h), CUSUM {cus.s:.2f}")
                stop.set()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = []
        for i in range(n):
            if stop.is_set():
                break
            due = times_s[i] / speedup
            wait = due - (time.perf_counter() - t0)
            if wait > 0:
                time.sleep(wait)
            task = tasks[i]
            fi = pool.submit(runner, client, incumbent, task, i)
            fc = pool.submit(runner, client, candidate, task, i)
            th = threading.Thread(target=handle, args=(i, task, fi, fc))
            th.start()
            pending.append(th)
            if i % 25 == 0:
                log(f"dispatched {i + 1}/{n}; CUSUM {cus.s:.2f}")
        for th in pending:
            th.join()
    res.events.sort(key=lambda e: e.request)
    if res.alarm_at_request is None:
        log("no alarm in the window")
    return res
