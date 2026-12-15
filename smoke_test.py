#!/usr/bin/env python3
"""One-call-per-route smoke test; never runs the scientific task or verifier."""
import json, os, time, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from solver_agent import discover_models, OPENROUTER_BASE, CANTRUSTAI_BASE

PROMPT = "Reply with exactly this text and nothing else: KESTREL_ROUTE_OK"
MAX_TOKENS = 96
TIMEOUT_SECONDS = 75

def safe_error(value):
    text = str(value)
    for name in ("OPENROUTER_API_KEY", "CANTRUSTAI_API_KEY"):
        secret = os.getenv(name)
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return text[:900]

def estimate_cost_usd(item, usage):
    pricing = item.get("pricing") or {}
    inp = usage.get("prompt_tokens", usage.get("input_tokens"))
    out = usage.get("completion_tokens", usage.get("output_tokens"))
    if inp is None or out is None:
        return None, "Token usage not returned."
    try:
        if item["provider"] == "openrouter":
            cost = inp * float(pricing["prompt_per_token"]) + out * float(pricing["completion_per_token"])
        else:
            cost = (inp * float(pricing["input_per_1k_usd"]) + out * float(pricing["output_per_1k_usd"])) / 1000
        return round(cost, 12), "Estimated from catalogue list prices; excludes account-specific discounts."
    except (KeyError, TypeError, ValueError):
        return None, "Pricing metadata unavailable; check provider usage dashboard."

def one_request(item):
    if item["provider"] == "openrouter":
        base, key = OPENROUTER_BASE, os.environ["OPENROUTER_API_KEY"]
        extra = {"usage": {"include": True}}
    else:
        base, key = CANTRUSTAI_BASE, os.environ["CANTRUSTAI_API_KEY"]
        extra = {}
    body = {"model": item["model"], "messages": [{"role": "user", "content": PROMPT}],
            "temperature": 0, "max_tokens": MAX_TOKENS, **extra}
    req = urllib.request.Request(base + "/chat/completions",
        data=json.dumps(body).encode(), headers={"Authorization": "Bearer " + key,
        "Content-Type": "application/json", "Accept": "application/json"}, method="POST")
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode())
            status_code, headers = response.status, dict(response.headers.items())
        latency = round((time.perf_counter() - started) * 1000, 1)
        choices = payload.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        content = message.get("content")
        if isinstance(content, list):
            content = "\n".join(p.get("text", "") for p in content if isinstance(p, dict))
        if not isinstance(content, str):
            content = ""
        usage = payload.get("usage") or {}
        estimate, note = estimate_cost_usd(item, usage)
        return {"provider": item["provider"], "requested_model": item["model"],
            "served_model": payload.get("model"), "status": "PASS" if content.strip() else "FAIL_EMPTY_RESPONSE",
            "http_status": status_code, "latency_ms": latency,
            "finish_reason": choices[0].get("finish_reason") if choices else None,
            "prompt_tokens": usage.get("prompt_tokens", usage.get("input_tokens")),
            "completion_tokens": usage.get("completion_tokens", usage.get("output_tokens")),
            "total_tokens": usage.get("total_tokens"), "actual_cost_usd": usage.get("cost") if item["provider"] == "openrouter" else None,
            "estimated_list_cost_usd": estimate, "cost_note": note,
            "response_preview": content.strip()[:160], "request_id": payload.get("id"),
            "rate_limit_remaining_tokens": headers.get("X-RateLimit-Remaining-Tokens"), "error": None}
    except urllib.error.HTTPError as exc:
        latency = round((time.perf_counter() - started) * 1000, 1)
        return {"provider": item["provider"], "requested_model": item["model"], "served_model": None,
            "status": "FAIL_HTTP", "http_status": exc.code, "latency_ms": latency,
            "prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
            "actual_cost_usd": None, "estimated_list_cost_usd": None,
            "cost_note": "Failed HTTP requests are not estimated as billable.",
            "response_preview": None, "request_id": None, "rate_limit_remaining_tokens": None,
            "error": safe_error(exc.read().decode(errors="replace"))}
    except Exception as exc:
        latency = round((time.perf_counter() - started) * 1000, 1)
        return {"provider": item["provider"], "requested_model": item["model"], "served_model": None,
            "status": "FAIL_REQUEST", "http_status": None, "latency_ms": latency,
            "prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
            "actual_cost_usd": None, "estimated_list_cost_usd": None,
            "cost_note": "No successful response; no cost estimate.",
            "response_preview": None, "request_id": None, "rate_limit_remaining_tokens": None,
            "error": safe_error(exc)}

def main():
    for name in ("CANTRUSTAI_API_KEY",):
        if not os.getenv(name):
            raise SystemExit("Missing required GitHub Actions secret: " + name)
    models, catalogue = discover_models()
    results = []
    print(f"Starting one-call smoke test for {len(models)} configured routes.", flush=True)
    for index, item in enumerate(models, 1):
        print(f"[{index}/{len(models)}] {item['provider']}:{item['model']}", flush=True)
        row = one_request(item)
        results.append(row)
        print(f"  {row['status']} | HTTP {row['http_status']} | {row['latency_ms']} ms | tokens={row['total_tokens']} | estimated USD={row['estimated_list_cost_usd']}", flush=True)
        if item["provider"] == "cantrustai":
            time.sleep(2.1)
    passed = sum(r["status"] == "PASS" for r in results)
    estimated = sum(r["estimated_list_cost_usd"] or 0 for r in results)
    actual = sum(r["actual_cost_usd"] or 0 for r in results)
    report = {"created_at_utc": datetime.now(timezone.utc).isoformat(),
        "test_type": "one_short_prompt_per_configured_model_route", "prompt": PROMPT,
        "max_tokens": MAX_TOKENS, "automatic_retries": False, "catalogue": catalogue,
        "summary": {"configured_routes": len(results), "passed": passed, "failed": len(results)-passed,
            "total_estimated_list_cost_usd": round(estimated, 12),
            "openrouter_reported_actual_cost_usd": round(actual, 12),
            "cantrustai_actual_billing_note": "Check CanTrustAI Dashboard > Usage; raw response token counts do not necessarily expose billed plan-token multipliers."},
        "results": results}
    Path("smoke_test_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = ["# Project Kestrel — Provider Inference Smoke Test", "",
        f"- Timestamp: {report['created_at_utc']}", f"- Routes tested: {len(results)}",
        f"- Passed: {passed}", f"- Failed: {len(results)-passed}", f"- Prompt: {PROMPT}",
        f"- Maximum output tokens: {MAX_TOKENS}", f"- Estimated list-price cost (where available): ${estimated:.8f}",
        f"- OpenRouter reported actual cost: ${actual:.8f}",
        "- CanTrustAI billed plan tokens: consult its Usage dashboard.", "",
        "| Provider | Model | Status | HTTP | Latency ms | Input tokens | Output tokens | Estimated USD |",
        "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in results:
        lines.append(f"| {r['provider']} | {r['requested_model']} | {r['status']} | {r['http_status'] or '-'} | {r['latency_ms']} | {r['prompt_tokens'] if r['prompt_tokens'] is not None else '-'} | {r['completion_tokens'] if r['completion_tokens'] is not None else '-'} | {r['estimated_list_cost_usd'] if r['estimated_list_cost_usd'] is not None else 'unknown'} |")
    lines += ["", "## Individual results", ""]
    for r in results:
        lines += [f"### {r['provider']} — {r['requested_model']}", f"- Status: {r['status']}",
            f"- Served model: {r['served_model'] or 'not returned'}", f"- Finish reason: {r.get('finish_reason') or 'not returned'}",
            f"- Request ID: {r.get('request_id') or 'not returned'}", f"- Response: {r.get('response_preview') or 'none'}",
            f"- Cost note: {r['cost_note']}"]
        if r["error"]: lines.append(f"- Error: {r['error']}")
        lines.append("")
    Path("smoke_test_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Smoke test complete: {passed}/{len(results)} routes passed.", flush=True)
    if passed != len(results):
        print("Do not launch the full benchmark until failed routes are resolved or explicitly removed.", flush=True)
        raise SystemExit(2)

if __name__ == "__main__":
    main()
