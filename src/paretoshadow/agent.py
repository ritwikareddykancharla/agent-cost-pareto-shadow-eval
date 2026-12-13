"""The agent under test: one tool-calling loop, as in WorkBench's `run_agent_structured`.

The model sees all 27 WorkBench tools on every task (upstream `--tool_selection all`). Each tool
call is executed on the calling thread's sandbox and recorded in WorkBench's action-string form,
which is what the grader replays.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from paretoshadow.configs import Config
from paretoshadow.grader import grade
from paretoshadow.llm import LLMClient
from paretoshadow.pricing import price_for
from paretoshadow.prompts import PROMPTS
from paretoshadow.tasks import Task
from paretoshadow.workbench.actions import convert_intermediate_step_to_function_call
from paretoshadow.workbench.tools.state import reset_state
from paretoshadow.workbench.tools.tool import Tool, _args_schema_to_json_schema
from paretoshadow.workbench.tools.toolkits import all_tools

MAX_ITERATIONS = 20  # upstream default
MAX_TOKENS = 2048
STOPPED = "Agent stopped due to iteration limit or time limit."


def _sanitize(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", name)


def tool_specs(tools: list[Tool]) -> tuple[list[dict[str, Any]], dict[str, Tool]]:
    """Converse tool specs (upstream descriptions and schemas) and a map back to the tools."""
    specs = []
    by_name: dict[str, Tool] = {}
    for t in tools:
        n = _sanitize(t.name)
        by_name[n] = t
        specs.append(
            {
                "toolSpec": {
                    "name": n,
                    "description": t.description.strip() or t.name,
                    "inputSchema": {"json": _args_schema_to_json_schema(t.args_schema)},
                }
            }
        )
    return specs, by_name


TOOL_SPECS, TOOLS_BY_NAME = tool_specs(all_tools)
# "all": every tool on every task (upstream default). "domains": the toolkits of the task's
# domains plus the company directory (upstream --tool_selection domains).
TOOL_SELECTION = "all"


def tools_for(task: Task, selection: str = TOOL_SELECTION) -> list[dict[str, Any]]:
    if selection == "all":
        return TOOL_SPECS
    prefixes = set(task.domains) | {"company_directory"}
    return [s for s in TOOL_SPECS if TOOLS_BY_NAME[s["toolSpec"]["name"]].name.split(".")[0] in prefixes]


@dataclass
class Episode:
    config: str
    task_id: str
    run: int
    correct: bool = False
    side_effect: bool = False
    function_calls: list[str] = field(default_factory=list)
    final_text: str = ""
    error: str = ""
    harness_error: str = ""
    n_model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cost_usd: float = 0.0
    model_time_s: float = 0.0
    wall_s: float = 0.0
    retries: int = 0
    messages: list[dict[str, Any]] = field(default_factory=list)

    def to_row(self, with_messages: bool = True) -> dict[str, Any]:
        d = dict(self.__dict__)
        if not with_messages:
            d.pop("messages")
        return d


def _text_of(content: list[dict[str, Any]]) -> str:
    return "\n".join(b["text"] for b in content if "text" in b).strip()


def run_episode(client: LLMClient, cfg: Config, task: Task, run: int, selection: str = TOOL_SELECTION) -> Episode:
    ep = Episode(config=cfg.name, task_id=task.task_id, run=run)
    price = price_for(cfg.model_id)
    system = PROMPTS[cfg.prompt]
    temperature = 0.0 if cfg.accepts_temperature else None
    specs = tools_for(task, selection)
    messages: list[dict[str, Any]] = [{"role": "user", "content": [{"text": task.text}]}]
    reset_state()
    t0 = time.perf_counter()
    try:
        for _ in range(MAX_ITERATIONS):
            reply = client.converse(cfg.model_id, system, messages, specs, cfg.is_claude, temperature, MAX_TOKENS)
            ep.n_model_calls += 1
            ep.retries += reply.retries
            u = reply.usage
            ep.input_tokens += u.input_tokens
            ep.output_tokens += u.output_tokens
            ep.cache_read += u.cache_read
            ep.cache_write += u.cache_write
            ep.cost_usd += price.cost(u.input_tokens, u.output_tokens, u.cache_read, u.cache_write)
            ep.model_time_s += reply.latency_s
            # Keep only text and tool calls; reasoning blocks are not sent back.
            content = [b for b in reply.content if "text" in b or "toolUse" in b]
            content = [b for b in content if not ("text" in b and not b["text"].strip())]
            uses = [b["toolUse"] for b in content if "toolUse" in b]
            if not content:
                content = [{"text": "(empty reply)"}]
            messages.append({"role": "assistant", "content": content})
            if not uses:
                ep.final_text = _text_of(content)
                break
            results = []
            for use in uses:
                tool = TOOLS_BY_NAME.get(use["name"])
                args = use.get("input") if isinstance(use.get("input"), dict) else {}
                if tool is None:
                    observation = f"Tool '{use['name']}' not found."
                else:
                    str_args = {k: str(v) for k, v in args.items()}
                    try:
                        observation = str(tool(**str_args))
                    except Exception as e:  # bad argument names or values: the model sees the error
                        observation = f"Error: {type(e).__name__}: {e}"
                    ep.function_calls.append(convert_intermediate_step_to_function_call(tool.name, args))
                results.append({"toolResult": {"toolUseId": use["toolUseId"], "content": [{"text": observation}]}})
            messages.append({"role": "user", "content": results})
        else:
            ep.error = STOPPED
    except Exception as e:  # model API failure after retries: not the agent's fault
        ep.harness_error = f"{type(e).__name__}: {e}"[:500]
    ep.wall_s = time.perf_counter() - t0
    reset_state()
    ep.messages = messages
    if not ep.harness_error:
        g = grade(ep.function_calls, task.outcome, ep.error)
        ep.correct, ep.side_effect = g.correct, g.side_effect
    return ep


def compact_messages(messages: list[dict[str, Any]], limit: int = 1500) -> list[dict[str, Any]]:
    """Trace form for checked-in examples: long tool results are truncated."""
    out = []
    for m in messages:
        blocks = []
        for b in m["content"]:
            if "toolResult" in b:
                txt = b["toolResult"]["content"][0]["text"]
                blocks.append({"tool_result": txt if len(txt) <= limit else txt[:limit] + " ...[truncated]"})
            elif "toolUse" in b:
                blocks.append({"tool_call": b["toolUse"]["name"], "input": b["toolUse"].get("input")})
            elif "text" in b:
                blocks.append({"text": b["text"]})
        out.append({"role": m["role"], "content": blocks})
    return out


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
