"""The shared task set: WorkBench tasks, sampled by template."""

from __future__ import annotations

import ast
import csv
import random
from dataclasses import dataclass, field

from paretoshadow.workbench import data_dir

DOMAINS = (
    "analytics",
    "calendar",
    "customer_relationship_manager",
    "email",
    "multi_domain",
    "project_management",
)
# The multi-domain file labels the CRM as "crm" in 30 rows; upstream's domain tool selection
# silently drops it. It is mapped to the toolkit's name here.
_DOMAIN_ALIASES = {"crm": "customer_relationship_manager"}
TASK_SEED = 20261213
PER_TEMPLATE = 2


@dataclass(frozen=True)
class Task:
    task_id: str  # "<domain>:<row index in the upstream file>"
    domain: str
    template: str  # upstream base_template; ten tasks share each one
    text: str
    outcome: tuple[str, ...] = field(repr=False)
    domains: tuple[str, ...] = ()


def load_all() -> list[Task]:
    tasks: list[Task] = []
    base = data_dir() / "data" / "processed" / "tasks_and_outcomes"
    for domain in DOMAINS:
        with open(base / f"{domain}_tasks_and_outcomes.csv", newline="") as f:
            for i, row in enumerate(csv.DictReader(f)):
                tasks.append(
                    Task(
                        task_id=f"{domain}:{i}",
                        domain=domain,
                        template=row["base_template"],
                        text=row["task"],
                        outcome=tuple(ast.literal_eval(row["outcome"])),
                        domains=tuple(_DOMAIN_ALIASES.get(d, d) for d in ast.literal_eval(row["domains"])),
                    )
                )
    return tasks


def sample(tasks: list[Task], per_template: int = PER_TEMPLATE, seed: int = TASK_SEED) -> list[Task]:
    """`per_template` tasks from every template, chosen with a fixed seed.

    Sampling by template keeps every task family represented; the analysis bootstraps over
    templates because tasks from one template are near-duplicates.
    """
    by_template: dict[str, list[Task]] = {}
    for t in tasks:
        by_template.setdefault(f"{t.domain}|{t.template}", []).append(t)
    rng = random.Random(seed)
    chosen: list[Task] = []
    for key in sorted(by_template):
        group = sorted(by_template[key], key=lambda t: int(t.task_id.split(":")[1]))
        chosen.extend(rng.sample(group, min(per_template, len(group))))
    return chosen


def template_key(t: Task) -> str:
    return f"{t.domain}|{t.template}"


def by_id(tasks: list[Task]) -> dict[str, Task]:
    return {t.task_id: t for t in tasks}
