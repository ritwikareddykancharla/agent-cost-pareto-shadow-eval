"""Failure categories for WorkBench episodes, from the write calls made against the expected ones."""

from __future__ import annotations

import re

from paretoshadow.workbench.tools.toolkits import tools_with_side_effects

WRITE_TOOLS = {t.name for t in tools_with_side_effects}
CATEGORIES = (
    "iteration limit or error",
    "acted when no change was required",
    "required write not made",
    "wrong write tool",
    "wrong recipient or participant",
    "wrong date or time",
    "wrong other argument",
    "missing some required writes",
    "extra writes beyond the required ones",
    "same writes, still graded wrong",
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2}(:\d{2})?)?")


def _fn(action: str) -> str:
    return ".".join(action.split("(")[0].split(".")[:2])


def writes(actions: list[str]) -> list[str]:
    return [a.replace("\n", "\\n").lower() for a in actions if _fn(a) in WRITE_TOOLS]


def classify(function_calls: list[str], outcome: list[str] | tuple[str, ...], error: str) -> str:
    if error:
        return "iteration limit or error"
    pred = writes(function_calls)
    gt = [a.replace("\n", "\\n").lower() for a in outcome]
    if not gt and pred:
        return "acted when no change was required"
    if gt and not pred:
        return "required write not made"
    if sorted({_fn(a) for a in pred}) != sorted({_fn(a) for a in gt}):
        return "wrong write tool"
    sp, sg = set(pred), set(gt)
    if sg < sp:
        return "extra writes beyond the required ones"
    if sp < sg:
        return "missing some required writes"
    if sp == sg:
        return "same writes, still graded wrong"
    miss = sorted(sg - sp)
    got = sorted(sp - sg)
    emails_g = {e for a in miss for e in _EMAIL.findall(a)}
    emails_p = {e for a in got for e in _EMAIL.findall(a)}
    if emails_g != emails_p:
        return "wrong recipient or participant"
    dt_g = {m.group(0) for a in miss for m in _DATETIME.finditer(a)}
    dt_p = {m.group(0) for a in got for m in _DATETIME.finditer(a)}
    if dt_g != dt_p:
        return "wrong date or time"
    return "wrong other argument"
