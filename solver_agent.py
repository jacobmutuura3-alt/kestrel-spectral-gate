#!/usr/bin/env python3
"""Discover and independently query the configured NVIDIA NIM model pool."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

NVIDIA_BASE = "https://integrate.api.nvidia.com/v1"
DEFAULT_COUNTS = {"anthropic/": 4, "openai/": 5, "google/": 3, "x-ai/": 3}


def load_config():
    return tomllib.loads(Path("config.toml").read_text(encoding="utf-8"))


def request_json(url, key, method="GET", body=None, timeout=90, retries=4):
    headers = {"Accept": "application/json", "Authorization": "Bearer " + key}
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
            last_error = RuntimeError("HTTP %s from %s: %s" % (exc.code, url, detail))
            if exc.code == 429 or 500 <= exc.code < 600:
                retry_after = exc.headers.get("Retry-After")
                try:
                    delay = min(30, max(2, int(retry_after))) if retry_after else 2 ** attempt
                except ValueError:
                    delay = 2 ** attempt
                if attempt < max(1, int(retries)) - 1:
                    time.sleep(delay)
                    continue
            raise last_error from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = RuntimeError("Request failed for %s: %s" % (url, exc))
            if attempt < max(1, int(retries)) - 1:
                time.sleep(2 ** attempt)
                continue
    raise last_error or RuntimeError("Request failed for %s" % url)


def model_data(response):
    data = response.get("data", response.get("models", []))
    if not isinstance(data, list):
        raise RuntimeError("Unexpected OpenRouter catalogue: expected a data array.")
    return [item for item in data if isinstance(item, dict) and item.get("id")]


def select_openrouter_models(models, counts, allowlist=None):
    """Select either an explicit tested pool or newest models by family."""
    by_id = {str(item["id"]): item for item in models}
    selected = []

    if allowlist is not None:
        if not isinstance(allowlist, list) or not allowlist:
            raise RuntimeError("openrouter_model_allowlist must be a non-empty list.")
        if len(set(allowlist)) != len(allowlist):
            raise RuntimeError("openrouter_model_allowlist contains duplicate model IDs.")
        for model_id in allowlist:
            item = by_id.get(str(model_id))
            if item is None:
                raise RuntimeError(
                    "Allowlisted OpenRouter model is missing from the live catalogue: %s"
                    % model_id
                )
            architecture = item.get("architecture") or {}
            outputs = architecture.get("output_modalities")
            if outputs and "text" not in outputs:
                raise RuntimeError("Allowlisted model does not support text output: %s" % model_id)
            selected.append(item)
        for prefix, raw_count in counts.items():
            expected = int(raw_count)
            actual = sum(str(item["id"]).startswith(prefix) for item in selected)
            if actual != expected:
                raise RuntimeError(
                    "Allowlist has %s models for %s, but config requires %s."
                    % (actual, prefix.rstrip("/"), expected)
                )
    else:
        for prefix, raw_count in counts.items():
            count = int(raw_count)
            if count < 0:
                raise RuntimeError("Model count for %s cannot be negative." % prefix)
            eligible = []
            for item in models:
                model_id = str(item["id"])
                if not model_id.startswith(prefix):
                    continue
                lowered_id = model_id.lower()
                if ":batch" in lowered_id or "/batch" in lowered_id:
                    continue
                if any(term in lowered_id for term in (
                    "nano-banana", "image-gen", "image-generation"
                )):
                    continue
                architecture = item.get("architecture") or {}
                outputs = architecture.get("output_modalities")
                if outputs and "text" not in outputs:
                    continue
                eligible.append(item)
            eligible.sort(
                key=lambda item: (int(item.get("created") or 0), str(item["id"]).lower()),
                reverse=True,
            )
            if len(eligible) < count:
                raise RuntimeError(
                    "OpenRouter returned only %s eligible %s text models; %s are required."
                    % (len(eligible), prefix.rstrip("/"), count)
                )
            selected.extend(eligible[:count])

    output = []
    for item in selected:
        pricing = item.get("pricing") or {}
        output.append({
            "provider": "nvidia",
            "model": str(item["id"]),
            "display_name": str(item.get("name") or item["id"]),
            "created": item.get("created"),
            "context_length": item.get("context_length"),
            "pricing": {
                "prompt_per_token": pricing.get("prompt"),
                "completion_per_token": pricing.get("completion"),
            },
        })
    return output


def discover_models():
    config = load_config()
    api_key = os.getenv("NVIDIA_API_KEY")
    if not api_key:
        raise RuntimeError(
            "Missing NVIDIA_API_KEY GitHub Actions secret."
        )
    counts = config.get("nvidia_model_counts", DEFAULT_COUNTS)
    if not isinstance(counts, dict) or not counts or not any(int(v) > 0 for v in counts.values()):
        raise RuntimeError("Configure at least one positive [openrouter_model_counts] entry.")
    url = NVIDIA_BASE + "/models"
    catalogue = model_data(request_json(url, api_key, timeout=45, retries=3))
    selected = select_openrouter_models(catalogue, counts, config.get("nvidia_model_allowlist"))
    if not selected:
        raise RuntimeError("OpenRouter model selection produced an empty pool.")
    metadata = {
        "provider": "nvidia",
        "catalogue_count": len(catalogue),
        "selected_count": len(selected),
        "family_counts": {str(k): int(v) for k, v in counts.items()},
        "selection_policy": ("configured NVIDIA free-tier allowlist" if config.get("nvidia_model_allowlist") else "newest eligible text-output models by configured model-id family"),
        "model_pool": [item["model"] for item in selected],
    }
    return selected, metadata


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
    body = {
        "model": item["model"],
        "temperature": 0,
        "max_tokens": int(max_tokens),
        # Match the proven smoke-test request: keep hidden reasoning from
        # consuming the visible-answer budget on reasoning-capable NIM routes.
        "reasoning_effort": "none",
        "messages": [{"role": "user", "content": prompt}],
    }
    response = request_json(
        NVIDIA_BASE + "/chat/completions",
        os.environ["NVIDIA_API_KEY"],
        method="POST", body=body, timeout=120, retries=3,
    )
    choices = response.get("choices") or []
    if not choices:
        raise RuntimeError("NVIDIA chat completion returned no choices.")
    choice = choices[0] if isinstance(choices[0], dict) else {}
    message = choice.get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        content = "\\n".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str) or not content.strip():
        # Record only structural metadata. Never log hidden reasoning or raw
        # provider response bodies, which may contain private model content.
        usage = response.get("usage") or {}
        diagnostics = {
            "finish_reason": choice.get("finish_reason"),
            "message_fields": sorted(str(key) for key in message.keys()),
            "content_type": type(message.get("content")).__name__,
            "content_length": (
                len(message.get("content"))
                if isinstance(message.get("content"), (str, list)) else None
            ),
            "completion_tokens": usage.get("completion_tokens"),
            "refusal_present": bool(message.get("refusal")),
            "tool_calls_count": len(message.get("tool_calls") or []),
            "reasoning_content_present": bool(message.get("reasoning_content")),
        }
        raise RuntimeError(
            "Model returned no usable visible text; safe response diagnostics: "
            + json.dumps(diagnostics, sort_keys=True)
        )
    return content, response.get("usage") or {}, response.get("model"), response.get("id")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--list-models", action="store_true",
        help="Discover and print the selected OpenRouter pool without inference.",
    )
    args = parser.parse_args()
    models, catalogue = discover_models()
    if args.list_models:
        available = model_data(request_json(
            NVIDIA_BASE + "/models", os.environ["NVIDIA_API_KEY"],
            timeout=45, retries=3
        ))
        output = {
            "catalogue": catalogue,
            "models": models,
            "available_models": [
                {"id": str(item["id"]), "name": str(item.get("name") or item["id"]),
                 "created": item.get("created")}
                for item in available
            ],
        }
        Path("model_catalog.json").write_text(json.dumps(output, indent=2), encoding="utf-8")
        print(json.dumps(output, indent=2))
        return

    payload = dataset_payload()
    instruction = Path("instruction.md").read_text(encoding="utf-8")
    prompt = instruction + "\n\nDATA (JSON):\n" + json.dumps(
        payload, separators=(",", ":"), ensure_ascii=False
    )
    max_tokens = int(load_config().get("max_output_tokens_per_model", 1200))
    candidates, errors, usage_records = [], [], []
    for index, item in enumerate(models, start=1):
        label = "nvidia:" + item["model"]
        print("[%s/%s] Querying %s" % (index, len(models), label), flush=True)
        try:
            raw, usage, served_model, request_id = call_model(item, prompt, max_tokens)
            answer = extract_json(raw)
            answer["model"] = label
            answer["provider"] = "openrouter"
            answer["model_id"] = item["model"]
            candidates.append(answer)
            usage_records.append({
                "model": item["model"], "served_model": served_model,
                "request_id": request_id, "usage": usage,
            })
        except Exception as exc:
            errors.append({"model": label, "error": str(exc)[:600]})
            print("FAILED %s: %s" % (label, str(exc)[:300]), flush=True)

    result = {
        "candidates": candidates,
        "provider_errors": errors,
        "evaluation_mode": "nvidia_only",
        "expected_model_count": len(models),
        "successful_model_count": len(candidates),
        "catalogue": catalogue,
        "selected_models": models,
        "usage_records": usage_records,
    }
    Path("result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("Wrote %s/%s model candidates; errors=%s." % (
        len(candidates), len(models), len(errors)
    ), flush=True)
    if errors or len(candidates) != len(models):
        print(
            "Evaluation is incomplete. The gate will not score a partial model pool.",
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
