"""Re-read Bedrock prices from the public AWS Price List API and compare with pricing.PRICES."""

from __future__ import annotations

import json
import sys
import urllib.request

from paretoshadow.pricing import PRICES

BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{offer}/current/us-west-2/index.json"
# (offer, product match, usagetype suffix) -> (model id, field)
ROWS = {
    ("AmazonBedrockFoundationModels", "Claude Haiku 5.5", "USW2_input_tokens_standard-Units"): (
        "us.anthropic.claude-haiku-5-5",
        "input",
    ),
    ("AmazonBedrockFoundationModels", "Claude Haiku 5.5", "USW2_output_tokens_standard-Units"): (
        "us.anthropic.claude-haiku-5-5",
        "output",
    ),
    ("AmazonBedrockFoundationModels", "Claude Haiku 5.5", "USW2_cache_write_tokens_standard-Units"): (
        "us.anthropic.claude-haiku-5-5",
        "cache_write",
    ),
    ("AmazonBedrockFoundationModels", "Claude Haiku 5.5", "USW2_cache_read_tokens_standard-Units"): (
        "us.anthropic.claude-haiku-5-5",
        "cache_read",
    ),
    ("AmazonBedrockFoundationModels", "Claude Sonnet 5.5", "USW2_input_tokens_standard-Units"): (
        "us.anthropic.claude-sonnet-5-5",
        "input",
    ),
    ("AmazonBedrockFoundationModels", "Claude Sonnet 5.5", "USW2_output_tokens_standard-Units"): (
        "us.anthropic.claude-sonnet-5-5",
        "output",
    ),
    ("AmazonBedrockFoundationModels", "Claude Sonnet 5.5", "USW2_cache_write_tokens_standard-Units"): (
        "us.anthropic.claude-sonnet-5-5",
        "cache_write",
    ),
    ("AmazonBedrockFoundationModels", "Claude Sonnet 5.5", "USW2_cache_read_tokens_standard-Units"): (
        "us.anthropic.claude-sonnet-5-5",
        "cache_read",
    ),
    ("AmazonBedrock", "Qwen3 32B", "USW2-Qwen3-32B-input-tokens"): ("qwen.qwen3-32b-v1:0", "input"),
    ("AmazonBedrock", "Qwen3 32B", "USW2-Qwen3-32B-output-tokens"): ("qwen.qwen3-32b-v1:0", "output"),
    ("AmazonBedrock", "Qwen3 235B A22B 2507", "USW2-Qwen3-235B-A22B-input-tokens"): (
        "qwen.qwen3-235b-a22b-2507-v1:0",
        "input",
    ),
    ("AmazonBedrock", "Qwen3 235B A22B 2507", "USW2-Qwen3-235B-A22B-output-tokens"): (
        "qwen.qwen3-235b-a22b-2507-v1:0",
        "output",
    ),
    ("AmazonBedrock", "Nova Lite", "USW2-NovaLite-input-tokens"): ("us.amazon.nova-lite-v1:0", "input"),
    ("AmazonBedrock", "Nova Lite", "USW2-NovaLite-output-tokens"): ("us.amazon.nova-lite-v1:0", "output"),
    ("AmazonBedrock", "Nova Lite", "USW2-NovaLite-cache-read-input-token-count"): (
        "us.amazon.nova-lite-v1:0",
        "cache_read",
    ),
}


def main() -> None:
    offers = {}
    bad = 0
    for (offer, product, usage), (model, fld) in ROWS.items():
        if offer not in offers:
            with urllib.request.urlopen(BASE.format(offer=offer)) as r:  # noqa: S310
                offers[offer] = json.load(r)
        d = offers[offer]
        found = None
        for sku, p in d["products"].items():
            a = p["attributes"]
            name = a.get("model") or a.get("servicename") or ""
            if product in name and a.get("usagetype", "").endswith(usage):
                for term in d["terms"]["OnDemand"].get(sku, {}).values():
                    for dim in term["priceDimensions"].values():
                        per = float(dim["pricePerUnit"]["USD"])
                        found = per * (1000 if dim["unit"] == "1K tokens" else 1)
        recorded = getattr(PRICES[model], fld)
        ok = found is not None and abs(found - recorded) < 1e-9
        bad += not ok
        print(f"{model:34s} {fld:12s} recorded {recorded:<8} api {found}  {'ok' if ok else 'DIFFERENT'}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
