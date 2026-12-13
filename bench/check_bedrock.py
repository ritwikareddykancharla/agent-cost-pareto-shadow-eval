"""One tiny call per model: confirms credentials, model access and tool-calling before a run."""

from paretoshadow.configs import MODELS
from paretoshadow.llm import BedrockClient

TOOL = {
    "toolSpec": {
        "name": "noop",
        "description": "Does nothing",
        "inputSchema": {"json": {"type": "object", "properties": {}}},
    }
}

if __name__ == "__main__":
    c = BedrockClient(max_attempts=2)
    for key, mid in MODELS.items():
        try:
            r = c.converse(
                mid, "Reply with one word.", [{"role": "user", "content": [{"text": "Hello"}]}], [TOOL], False, None, 20
            )
            print(f"{key:12s} ok  {r.latency_s:.2f}s  in={r.usage.input_tokens} out={r.usage.output_tokens}")
        except Exception as e:  # noqa: BLE001
            print(f"{key:12s} FAIL {type(e).__name__}: {str(e)[:120]}")
