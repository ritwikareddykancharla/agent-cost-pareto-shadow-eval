"""The ten agent configurations: five models x two system prompts."""

from __future__ import annotations

from dataclasses import dataclass

MODELS = {
    "haiku-5.5": "us.anthropic.claude-haiku-5-5",
    "sonnet-5.5": "us.anthropic.claude-sonnet-5-5",
    "qwen3-32b": "qwen.qwen3-32b-v1:0",
    "qwen3-235b": "qwen.qwen3-235b-a22b-2507-v1:0",
    "nova-lite": "us.amazon.nova-lite-v1:0",
}
PROMPT_NAMES = ("short", "full")


@dataclass(frozen=True)
class Config:
    model_key: str
    prompt: str

    @property
    def name(self) -> str:
        return f"{self.model_key}/{self.prompt}"

    @property
    def model_id(self) -> str:
        return MODELS[self.model_key]

    @property
    def is_claude(self) -> bool:
        return "anthropic" in self.model_id

    @property
    def accepts_temperature(self) -> bool:
        # Bedrock rejects a temperature for Claude Haiku 5.5 and Sonnet 5.5.
        return not self.is_claude


ALL_CONFIGS = [Config(m, p) for m in MODELS for p in PROMPT_NAMES]


def parse(name: str) -> Config:
    model_key, prompt = name.split("/")
    if model_key not in MODELS or prompt not in PROMPT_NAMES:
        raise ValueError(f"unknown config {name}")
    return Config(model_key, prompt)
