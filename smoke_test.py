#!/usr/bin/env python3
"""One tiny request per selected NVIDIA NIM model; never runs the task or verifier."""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from solver_agent import discover_models, NVIDIA_BASE

PROMPT = "What is 2 + 2? Answer with a short, ordinary sentence."
MAX_TOKENS = 64
TIMEOUT_SECONDS = 45


def safe_error(value):
    text = str(value)
    secret = os.getenv("NVIDIA_API_KEY")
    if secret:
        text = text.replace(secret, "[REDACTED]")
    return text[:900]


def one_request(item):
    body = {
        "model": item["model"],
        "messages": [{"role": "user", "content": PROMPT}],
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
        # Disable hidden reasoning for this tiny transport check so the 64-token
        # budget is available for a visible answer rather than reasoning alone.
        "reasoning_effort": "none",
    }
    req = urllib.request.Request(
        NVIDIA_BASE + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + os.environ["NVIDIA_API_KEY"],
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
            status_code = response.status
            headers = dict(response.headers.items())
        latency = round((time.perf_counter() - started) * 1000, 1)
        choices = payload.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        content = message.get("content")
        if isinstance(content, list):
            content = "\n".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str):
            content = ""
        usage = payload.get("usage") or {}
        # This is a transport/inference smoke test, not an answer-quality test.
        # Providers use different finish_reason vocabularies; any non-empty
        # generated content proves the route returned an inference result.
        passed = bool(content.strip())
        return {
            "provider": "nvidia",
            "requested_model": item["model"],
            "served_model": payload.get("model"),
            "status": "PASS" if passed else "FAIL_RESPONSE_MISMATCH",
            "http_status": status_code,
            "latency_ms": latency,
            "finish_reason": choices[0].get("finish_reason") if choices else None,
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "actual_cost_usd": usage.get("cost"),
            "response_preview": content.strip()[:160],
            "request_id": payload.get("id"),
            "rate_limit_remaining_tokens": headers.get("X-RateLimit-Remaining-Tokens"),
            "error": None,
        }
    except urllib.error.HTTPError as exc:
        latency = round((time.perf_counter() - started) * 1000, 1)
        return {
            "provider": "nvidia", "requested_model": item["model"],
            "served_model": None, "status": "FAIL_HTTP", "http_status": exc.code,
            "latency_ms": latency, "prompt_tokens": None, "completion_tokens": None,
            "total_tokens": None, "actual_cost_usd": None, "response_preview": None,
            "request_id": None, "rate_limit_remaining_tokens": None,
            "error": safe_error(exc.read().decode(errors="replace")),
        }
    except Exception as exc:
        latency = round((time.perf_counter() - started) * 1000, 1)
        return {
            "provider": "nvidia", "requested_model": item["model"],
            "served_model": None, "status": "FAIL_REQUEST", "http_status": None,
            "latency_ms": latency, "prompt_tokens": None, "completion_tokens": None,
            "total_tokens": None, "actual_cost_usd": None, "response_preview": None,
            "request_id": None, "rate_limit_remaining_tokens": None,
            "error": safe_error(exc),
        }


def main():
    if not os.getenv("NVIDIA_API_KEY"):
        raise SystemExit("Missing required GitHub Actions secret: NVIDIA_API_KEY")
    models, catalogue = discover_models()
    results = []
    print("Starting one-call NVIDIA NIM smoke test for %s model routes." % len(models), flush=True)
    for index, item in enumerate(models, 1):
        print("[%s/%s] nvidia:%s" % (index, len(models), item["model"]), flush=True)
        row = one_request(item)
        results.append(row)
        print(
            "  %s | HTTP %s | %s ms | tokens=%s | reported cost=%s" % (
                row["status"], row["http_status"], row["latency_ms"],
                row["total_tokens"], row["actual_cost_usd"]
            ), flush=True
        )
        time.sleep(0.15)

    passed = sum(row["status"] == "PASS" for row in results)
    costs = [
        float(row["actual_cost_usd"])
        for row in results if row["actual_cost_usd"] is not None
    ]
    report = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "test_type": "one_short_prompt_per_selected_nvidia_model",
        "prompt": PROMPT,
        "max_tokens": MAX_TOKENS,
        "automatic_retries": False,
        "catalogue": catalogue,
        "summary": {
            "configured_routes": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "nvidia_reported_actual_cost_usd": round(sum(costs), 12),
            "cost_note": "Actual cost is included only when NVIDIA returns usage.cost.",
        },
        "results": results,
    }
    Path("smoke_test_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = [
        "# Project Kestrel — NVIDIA NIM Inference Smoke Test", "",
        "- Timestamp: " + report["created_at_utc"],
        "- Routes tested: %s" % len(results),
        "- Passed: %s" % passed,
        "- Failed: %s" % (len(results) - passed),
        "- Prompt: " + PROMPT,
        "- Maximum output tokens: %s" % MAX_TOKENS,
        "- NVIDIA reported actual cost: $%.8f" % report["summary"]["nvidia_reported_actual_cost_usd"],
        "",
        "| Provider | Model | Status | HTTP | Latency ms | Input tokens | Output tokens | Actual USD |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in results:
        lines.append(
            "| NVIDIA NIM | %s | %s | %s | %s | %s | %s | %s |" % (
                row["requested_model"], row["status"], row["http_status"] or "-",
                row["latency_ms"],
                row["prompt_tokens"] if row["prompt_tokens"] is not None else "-",
                row["completion_tokens"] if row["completion_tokens"] is not None else "-",
                row["actual_cost_usd"] if row["actual_cost_usd"] is not None else "not returned",
            )
        )
    lines += ["", "## Individual results", ""]
    for row in results:
        lines += [
            "### " + row["requested_model"],
            "- Status: " + row["status"],
            "- Served model: " + (row["served_model"] or "not returned"),
            "- Finish reason: " + (row.get("finish_reason") or "not returned"),
            "- Request ID: " + (row.get("request_id") or "not returned"),
            "- Response: " + (row.get("response_preview") or "none"),
        ]
        if row["error"]:
            lines.append("- Error: " + row["error"])
        lines.append("")
    Path("smoke_test_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Smoke test complete: %s/%s routes passed." % (passed, len(results)), flush=True)
    if passed != len(results):
        print(
            "Do not launch the full benchmark until failed routes are resolved "
            "or explicitly removed.", flush=True
        )
        raise SystemExit(2)


if __name__ == "__main__":
    main()
