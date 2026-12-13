"""Model clients. `BedrockClient` calls the Bedrock Converse API; `ScriptedClient` replays fixed
replies and is used only by the tests.

Messages use Bedrock's Converse content blocks throughout ({"text"}, {"toolUse"}, {"toolResult"}).
"""

from __future__ import annotations

import copy
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

# Seven builds share the Bedrock account; the brief allows at most 6 concurrent requests.
MAX_CONCURRENCY = 6
RETRYABLE = {
    "ThrottlingException",
    "ServiceUnavailableException",
    "ModelNotReadyException",
    "InternalServerException",
    "ModelErrorException",
    # Seen once in the pilot while the login session refreshed its credentials.
    "InvalidSignatureException",
    "ExpiredTokenException",
}


@dataclass
class Usage:
    input_tokens: int = 0  # not served from cache
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0


@dataclass
class Reply:
    content: list[dict[str, Any]]
    stop_reason: str
    usage: Usage
    latency_s: float  # duration of the successful call only
    retries: int = 0


class LLMClient(Protocol):
    def converse(
        self,
        model_id: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        cache: bool,
        temperature: float | None,
        max_tokens: int,
    ) -> Reply: ...


class BedrockClient:
    def __init__(self, region: str = "us-west-2", concurrency: int = MAX_CONCURRENCY, max_attempts: int = 10):
        import boto3
        from botocore.config import Config

        self._client = boto3.client(
            "bedrock-runtime",
            region_name=region,
            config=Config(read_timeout=180, retries={"max_attempts": 1, "mode": "standard"}),
        )
        self._sem = threading.BoundedSemaphore(concurrency)
        self.max_attempts = max_attempts
        self.throttle_events = 0
        self._lock = threading.Lock()

    def converse(
        self,
        model_id: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        cache: bool,
        temperature: float | None,
        max_tokens: int,
    ) -> Reply:
        from botocore.exceptions import ClientError

        req = build_request(model_id, system, messages, tools, cache, temperature, max_tokens)
        retries = 0
        for attempt in range(self.max_attempts):
            try:
                with self._sem:
                    t0 = time.perf_counter()
                    r = self._client.converse(**req)
                    latency = time.perf_counter() - t0
            except ClientError as e:
                code = e.response.get("Error", {}).get("Code", "")
                if code not in RETRYABLE or attempt == self.max_attempts - 1:
                    raise
                if code == "ThrottlingException":
                    with self._lock:
                        self.throttle_events += 1
                retries += 1
                time.sleep(min(60.0, 2.0 * 2**attempt) * (0.5 + random.random()))
                continue
            u = r.get("usage", {})
            return Reply(
                content=r["output"]["message"]["content"],
                stop_reason=r.get("stopReason", ""),
                usage=Usage(
                    input_tokens=u.get("inputTokens", 0),
                    output_tokens=u.get("outputTokens", 0),
                    cache_read=u.get("cacheReadInputTokens", 0),
                    cache_write=u.get("cacheWriteInputTokens", 0),
                ),
                latency_s=latency,
                retries=retries,
            )
        raise RuntimeError("unreachable")


def build_request(
    model_id: str,
    system: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    cache: bool,
    temperature: float | None,
    max_tokens: int,
) -> dict[str, Any]:
    """Converse request. With `cache`, cache points follow the system prompt, the tool list and the
    newest message, so each step re-reads the previous prefix and writes only what is new."""
    sys_blocks: list[dict[str, Any]] = [{"text": system}]
    tool_list: list[dict[str, Any]] = list(tools)
    msgs = copy.deepcopy(messages)
    if cache:
        sys_blocks.append({"cachePoint": {"type": "default"}})
        tool_list.append({"cachePoint": {"type": "default"}})
        if msgs:
            msgs[-1]["content"].append({"cachePoint": {"type": "default"}})
    inference: dict[str, Any] = {"maxTokens": max_tokens}
    if temperature is not None:
        inference["temperature"] = temperature
    return {
        "modelId": model_id,
        "system": sys_blocks,
        "messages": msgs,
        "toolConfig": {"tools": tool_list},
        "inferenceConfig": inference,
    }


@dataclass
class ScriptedClient:
    """Returns replies from a function of (model_id, messages). Tests only."""

    script: Callable[[str, list[dict[str, Any]]], list[dict[str, Any]]]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def converse(
        self,
        model_id: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        cache: bool,
        temperature: float | None,
        max_tokens: int,
    ) -> Reply:
        self.calls.append({"model_id": model_id, "system": system, "n_messages": len(messages)})
        content = self.script(model_id, messages)
        stop = "tool_use" if any("toolUse" in b for b in content) else "end_turn"
        return Reply(content=content, stop_reason=stop, usage=Usage(1000, 50), latency_s=0.01)
