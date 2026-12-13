"""The shared grader: WorkBench's outcome check, unchanged.

A run is correct when executing its tool calls on a fresh sandbox leaves the same database state
as executing the task's ground-truth calls. A side effect is a state change on an incorrect run.
"""

from __future__ import annotations

from dataclasses import dataclass

from paretoshadow.workbench.evaluation import has_side_effects, is_correct


@dataclass(frozen=True)
class Grade:
    correct: bool
    side_effect: bool


def grade(function_calls: list[str], ground_truth: list[str] | tuple[str, ...], error: str = "") -> Grade:
    pred = [a.replace("\n", "\\n") for a in function_calls]
    gt = [a.replace("\n", "\\n") for a in ground_truth]
    # Both checks replay actions on the calling thread's sandbox and reset it afterwards, so call
    # this after the episode has finished, on the same thread or another.
    state_ok = is_correct(pred, gt, "")
    side = has_side_effects(pred, state_ok)
    return Grade(correct=state_ok and not error, side_effect=side)
