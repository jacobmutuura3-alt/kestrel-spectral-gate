#!/usr/bin/env python3
"""Independently query configured models through OpenRouter and CanTrustAI."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

OPENROUTER_BASE = "https://openrouter.ai/api/v1"
CANTRUSTAI_BASE = "https://api.cantrustai.xyz/v1"
DEFAULT_CANTRUSTAI_MODELS = [
    "cantrustai:deepseek-v4.1-flash",
    "cantrustai:glm-5.3-flash",
    "cantrustai:claude-haiku-5.5",
]
PROVIDER_COUNTS = {
    "anthropic/": 4,
    "openai/": 5,
    "google/": 3,
    "x-ai/": 3,
}


def load_config():
    return tomllib.loads(Path("config.toml").read_text(encoding="utf-8"))


def request_json(url, key, method="GET", body=None, timeout=90, retries=4):
    headers = {"Accept": "application/json"}
    # CanTrustAI uses Bearer authentication for its sk- API credentials.
    headers["Authorization"] = "Bearer " + key
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    last_error = None
    for attempt in range(max(1, int(retries))):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:600]
            last_error = RuntimeError(f"HTTP {exc.code} from {url}: {detail}")
            if exc.code == 429 or 500 <= exc.code < 600:
                wait = exc.headers.get("Retry-After")
                try:
                    delay = min(30, max(2, int(wait))) if wait else 2 ** attempt
                except ValueError:
                    delay = 2 ** attempt
                if attempt < max(1, int(retries)) - 1:
                    time.sleep(delay)
                    continue
            raise last_error from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = RuntimeError(f"Request failed for {url}: {exc}")
            if attempt < max(1, int(retries)) - 1:
                time.sleep(2 ** attempt)
                continue
    raise last_error or RuntimeError(f"Request failed for {url}")


def model_data(response):
    data = response.get("data", response.get("models", []))
    if not isinstance(data, list):
        raise RuntimeError("Unexpected model catalogue response: expected a data array.")
    return [item for item in data if isinstance(item, dict) and item.get("id")]


def select_openrouter_models(models, counts):
    selected = []
    for prefix, count in counts.items():
        eligible = []
        for item in models:
            model_id = str(item["id"])
            if not model_id.startswith(prefix):
                continue
            lowered_id = model_id.lower()
            if ":batch" in lowered_id or "/batch" in lowered_id:
                continue
            # Exclude known image-generation-only families from a text-chat evaluation.
            if "nano-banana" in lowered_id or "image-gen" in lowered_id or "image-generation" in lowered_id:
                continue
            architecture = item.get("architecture") or {}
            outputs = architecture.get("output_modalities")
            if outputs and "text" not in outputs:
                continue
            eligible.append(item)
        eligible.sort(
            key=lambda item: (
                int(item.get("created") or 0),
                str(item["id"]).lower(),
            ),
            reverse=True,
        )
        if len(eligible) < int(count):
            raise RuntimeError(
                f"OpenRouter returned only {len(eligible)} eligible {prefix.rstrip('/')} "
                f"chat models; {count} are required. Check the provider catalogue."
            )
        for item in eligible[: int(count)]:
            pricing = item.get("pricing") or {}
            selected.append({
                "provider": "openrouter",
                "model": str(item["id"]),
                "display_name": str(item.get("name") or item["id"]),
                "created": item.get("created"),
                "context_length": item.get("context_length"),
                "pricing": {
                    "prompt_per_token": pricing.get("prompt"),
                    "completion_per_token": pricing.get("completion"),
                },
            })
    return selected


def discover_models():
    config = load_config()
    openrouter_key = os.getenv("OPENROUTER_API_KEY")
    cantrustai_key = os.getenv("CANTRUSTAI_API_KEY")
    if not cantrustai_key:
        raise RuntimeError("CANTRUSTAI_API_KEY must be configured.")

    openrouter_models = []
    selected = []
    counts = config.get("openrouter_model_counts", {})
    if any(int(value) > 0 for value in counts.values()):
        if not openrouter_key:
            raise RuntimeError("OPENROUTER_API_KEY is required because OpenRouter routes are enabled.")
        openrouter_models = model_data(request_json(OPENROUTER_BASE + "/models", openrouter_key))
        selected = select_openrouter_models(openrouter_models, counts)

    cantrustai_config = config.get("cantrustai", {})
    configured_ids = cantrustai_config.get("model_ids", DEFAULT_CANTRUSTAI_MODELS)
    try:
        cantrustai_models = model_data(request_json(
            CANTRUSTAI_BASE + "/models", cantrustai_key, timeout=20, retries=2
        ))
        available_cantrustai = {str(item["id"]) for item in cantrustai_models}
        cantrustai_by_id = {str(item["id"]): item for item in cantrustai_models}
        ordered_cantrustai_ids = [model_id for model_id in configured_ids if model_id in available_cantrustai]
        missing_ids = [model_id for model_id in configured_ids if model_id not in available_cantrustai]
        if missing_ids:
            raise RuntimeError("CanTrustAI /v1/models did not advertise configured model IDs: " + ", ".join(missing_ids))
        catalogue_status = "live"
    except Exception as exc:
        raise RuntimeError("CanTrustAI model catalogue validation failed: " + str(exc)) from exc
    for model_id in ordered_cantrustai_ids:
        item = cantrustai_by_id.get(model_id, {"id": model_id})
        pricing = item.get("pricing") or {}
        selected.append({
            "provider": "cantrustai",
            "model": model_id,
            "display_name": str(item.get("name") or model_id),
            "context_length": item.get("context_window"),
            "pricing": {
                "input_per_1k_usd": pricing.get("input_per_1k"),
                "output_per_1k_usd": pricing.get("output_per_1k"),
            },
        })

    # Preserve provider/model identity; do not collapse different routes or aliases.
    seen = set()
    unique = []
    for item in selected:
        identity = (item["provider"], item["model"])
        if identity not in seen:
            seen.add(identity)
            unique.append(item)
    return unique, {
        "openrouter_catalogue_count": len(openrouter_models),
        "cantrustai_catalogue_count": len(cantrustai_models),
        "cantrustai_catalogue_status": catalogue_status,
        "selected_count": len(unique),
        "openrouter_provider_counts": counts,
        "cantrustai_configured_model_ids": list(configured_ids),
        "cantrustai_available_model_ids": list(cantrustai_by_id),
        "cantrustai_unavailable_configured_ids": [model_id for model_id in configured_ids if model_id not in available_cantrustai],
        "selection_policy": "configured_allowlist_only; unconfigured catalogue models are not queried",
    }


def extract_json(text):
    text = text.strip()
    try:
        value = json.loads(text)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try:
            value = json.loads(match.group(0))
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
    raise ValueError("Model did not return a valid JSON object.")


def dataset_payload():
    """Serialize spectra as wavelength vectors, avoiding repeated row metadata."""
    import pandas as pd
    root = Path("data")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    scans = pd.read_csv(root / "scans.csv")
    blanks = pd.read_csv(root / "blanks.csv")
    refs = pd.read_csv(root / "reference_panel.csv")

    wavelengths = sorted(float(x) for x in scans["wavelength_nm"].unique())

    def vectors(frame, group_columns, value_column="absorbance"):
        output = []
        for keys, group in frame.groupby(group_columns, sort=True):
            if not isinstance(keys, tuple):
                keys = (keys,)
            ordered = group.sort_values("wavelength_nm")
            output.append({
                "id": [str(x) for x in keys],
                "values": [round(float(x), 6) for x in ordered[value_column].tolist()],
            })
        return output

    return {
        "manifest": {
            "dataset_id": manifest["dataset_id"],
            "sample_id": manifest["sample_id"],
            "scan_replicates": manifest["scan_replicates"],
            "blank_replicates": manifest["blank_replicates"],
            "reference_species_count": manifest["reference_species_count"],
        },
        "wavelength_nm": wavelengths,
        "scans": vectors(scans, ["sample_id", "replicate_id"]),
        "blanks": vectors(blanks, ["blank_id"]),
        "reference_panel": vectors(refs, ["species", "reference_role"]),
    }

def call_model(item, prompt, max_tokens):
    if item["provider"] == "openrouter":
        key = os.environ["OPENROUTER_API_KEY"]
        base = OPENROUTER_BASE
    else:
        key = os.environ["CANTRUSTAI_API_KEY"]
        base = CANTRUSTAI_BASE

    body = {
        "model": item["model"],
        "temperature": 0,
        "max_tokens": int(max_tokens),
        "messages": [{"role": "user", "content": prompt}],
    }
    response = request_json(
        base + "/chat/completions", key, method="POST", body=body, timeout=90, retries=2
    )
    choices = response.get("choices") or []
    if not choices:
        raise RuntimeError("Chat completion response contained no choices.")
    content = (choices[0].get("message") or {}).get("content")
    if isinstance(content, list):
        content = "\n".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Model returned empty or unsupported message content.")
    return content


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--list-models", action="store_true",
                        help="Discover and print selected models without running inference.")
    args = parser.parse_args()

    models, catalogue = discover_models()
    if args.list_models:
        output = {"catalogue": catalogue, "models": models}
        Path("model_catalog.json").write_text(
            json.dumps(output, indent=2), encoding="utf-8"
        )
        print(json.dumps(output, indent=2))
        return

    payload = dataset_payload()
    instruction = Path("instruction.md").read_text(encoding="utf-8")
    prompt = (
        instruction
        + "\n\nDATA (JSON):\n"
        + json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    )
    config = load_config()
    max_tokens = int(config.get("max_output_tokens_per_model", 1000))
    candidates, errors = [], []

    for index, item in enumerate(models, start=1):
        label = item["provider"] + ":" + item["model"]
        print(f"[{index}/{len(models)}] Querying {label}", flush=True)
        try:
            answer = extract_json(call_model(item, prompt, max_tokens))
            answer["model"] = label
            answer["provider"] = item["provider"]
            answer["model_id"] = item["model"]
            candidates.append(answer)
        except Exception as exc:
            errors.append({"model": label, "error": str(exc)[:600]})
            print(f"FAILED {label}: {str(exc)[:300]}", flush=True)
        if item["provider"] == "cantrustai":
            # CanTrustAI's documented free-plan ceiling is 30 requests/minute.
            time.sleep(2.1)

    result = {
        "candidates": candidates,
        "provider_errors": errors,
        "evaluation_mode": "two-provider-independent-models",
        "expected_model_count": len(models),
        "successful_model_count": len(candidates),
        "catalogue": catalogue,
        "selected_models": models,
    }
    Path("result.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print(
        f"Wrote {len(candidates)}/{len(models)} model candidates; "
        f"errors={len(errors)}.",
        flush=True,
    )
    if errors or len(candidates) != len(models):
        print(
            "Evaluation is incomplete. The gate will not score a partial model pool.",
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
