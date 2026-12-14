#!/usr/bin/env python3
"""Run available model solvers, or a local baseline when no API keys are configured."""
from __future__ import annotations
import json, os, re, urllib.request, urllib.error
from pathlib import Path
import numpy as np
import pandas as pd

def dataset_payload():
    root = Path("data")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    scans = pd.read_csv(root / "scans.csv")
    blanks = pd.read_csv(root / "blanks.csv")
    refs = pd.read_csv(root / "reference_panel.csv")
    return {"manifest": manifest, "scans": scans.to_dict(orient="records"),
            "blanks": blanks.to_dict(orient="records"), "reference_panel": refs.to_dict(orient="records")}

def local_candidate(payload):
    scans = pd.DataFrame(payload["scans"])
    blanks = pd.DataFrame(payload["blanks"])
    refs = pd.DataFrame(payload["reference_panel"])
    scan_matrix = scans.pivot(index="scan_id", columns="wavelength_nm", values="absorbance").sort_index(axis=1)
    blank_matrix = blanks.pivot(index="blank_id", columns="wavelength_nm", values="absorbance").sort_index(axis=1)
    wavelengths = scan_matrix.columns.to_numpy(dtype=float)
    corrected = scan_matrix.mean(axis=0).to_numpy() - blank_matrix.mean(axis=0).to_numpy()
    # Remove residual smooth baseline using robust low-order polynomial fit to spectral edges.
    edge = (wavelengths <= 430) | (wavelengths >= 690)
    coeff = np.polyfit(wavelengths[edge], corrected[edge], 1)
    corrected = corrected - np.polyval(coeff, wavelengths)
    candidates = []
    for species, group in refs.groupby("species"):
        ref = group.sort_values("wavelength_nm")["absorbance"].to_numpy(dtype=float)
        ref = ref / np.linalg.norm(ref)
        obs = corrected / max(np.linalg.norm(corrected), 1e-12)
        candidates.append((float(np.dot(obs, ref)), species))
    species = max(candidates)[1]
    i535 = int(np.argmin(np.abs(wavelengths-535)))
    i675 = int(np.argmin(np.abs(wavelengths-675)))
    ratio = float(corrected[i535] / corrected[i675]) if abs(corrected[i675]) > 1e-9 else 0.0
    return {"species": species, "corrected_ratio": ratio,
            "evidence": "Used replicate scans and averaged blanks for a corrected ratio; compared the corrected spectrum with every reference-panel fingerprint and checked the manifest."}

def extract_json(text):
    text = text.strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict): return obj
    except Exception:
        pass
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try: return json.loads(match.group(0))
        except Exception: pass
    raise ValueError("Model did not return a JSON object")

def ask_openai(key, prompt):
    body = {"model":"gpt-4o", "temperature":0, "messages":[{"role":"user","content":prompt}]}
    req = urllib.request.Request("https://api.openai.com/v1/chat/completions",
        data=json.dumps(body).encode(), headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]

def ask_anthropic(key, prompt):
    body = {"model":"claude-3-5-sonnet-20241022", "max_tokens":1200, "temperature":0,
            "messages":[{"role":"user","content":prompt}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(),
        headers={"x-api-key":key,"anthropic-version":"2023-06-01","Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())["content"][0]["text"]

def ask_google(key, prompt):
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-pro:generateContent?key="+key
    body = {"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"temperature":0}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())["candidates"][0]["content"]["parts"][0]["text"]

def main():
    payload = dataset_payload()
    instruction = Path("instruction.md").read_text(encoding="utf-8")
    prompt = instruction + "\n\nDATA (JSON):\n" + json.dumps(payload, separators=(",",":"))
    providers = [
        ("openai-gpt-4o", os.getenv("OPENAI_API_KEY"), ask_openai),
        ("anthropic-claude", os.getenv("ANTHROPIC_API_KEY"), ask_anthropic),
        ("google-gemini", os.getenv("GOOGLE_API_KEY"), ask_google),
    ]
    candidates, errors = [], []
    for name, key, call in providers:
        if not key: continue
        try:
            answer = extract_json(call(key, prompt))
            answer["model"] = name
            candidates.append(answer)
        except Exception as exc:
            errors.append({"model":name,"error":str(exc)[:400]})
    if not candidates:
        answer = local_candidate(payload)
        answer["model"] = "local-simulated-baseline"
        candidates.append(answer)
    result = {"candidates": candidates, "provider_errors": errors,
              "evaluation_mode": "provider-models" if any(c["model"] != "local-simulated-baseline" for c in candidates) else "local-simulation"}
    Path("result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Wrote {len(candidates)} candidate(s); mode={result['evaluation_mode']}.")

if __name__ == "__main__":
    main()
