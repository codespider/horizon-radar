"""Score hand-labeled HN stories with each candidate model and prompt.

Usage (from repo root, with NVIDIA_API_KEY exported):
    python3 -I apps/radar/evals/run_eval.py [--prompt PATH ...] [--model ID ...] [--set set1 --set set2]

Labels: useful = true / false / null (ambiguous, excluded from metrics).
Labels are one person's judgment from title+URL only; set2 was labeled
before any model saw it. Reports per model/prompt/set: failures, AUC,
precision/recall at score >= THRESHOLD, median latency, and the misses.
"""
import argparse
import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

HERE = Path(__file__).parent
URL = "https://integrate.api.nvidia.com/v1/chat/completions"
THRESHOLD = 50
DEFAULT_MODELS = ["nvidia/nemotron-3.5-bolt-e4b", "nvidia/nemotron-3.5-super-vl-120b-a12b"]

def call(key, model, system, story):
    user = f'{story["title"]} (url: {story["url"]}, points {story["points"]}, comments {story["comments"]})'
    body = json.dumps({"model": model, "response_format": {"type": "json_object"}, "max_tokens": 2000,
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}).encode()
    req = urllib.request.Request(URL, body, {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    t = time.time()
    try:
        d = json.load(urllib.request.urlopen(req, timeout=90))
        score = json.loads(d["choices"][0]["message"]["content"])["score"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):  # network, bad JSON, null content
        score = None
    return score, time.time() - t

def report(model, prompt, name, stories, results):
    lat = sorted(t for _, t in results)
    fails = sum(s is None for s, _ in results)
    lab = [(st, s) for st, (s, _) in zip(stories, results) if st["useful"] is not None and s is not None]
    pos = [(st, s) for st, s in lab if st["useful"]]
    neg = [(st, s) for st, s in lab if not st["useful"]]
    tp = sum(s >= THRESHOLD for _, s in pos); fp = sum(s >= THRESHOLD for _, s in neg)
    auc = sum((p > n) + 0.5 * (p == n) for _, p in pos for _, n in neg) / max(len(pos) * len(neg), 1)
    print(f"{model.split('/')[1]:38} {prompt:24} {name}: fails={fails} AUC={auc:.2f} "
          f"P={tp / max(tp + fp, 1):.2f} R={tp / max(len(pos), 1):.2f} (TP={tp} FP={fp} FN={len(pos) - tp}) "
          f"median={lat[len(lat) // 2]:.1f}s")
    for st, s in pos:
        if s < THRESHOLD: print(f"    miss  {s:3}  {st['title'][:70]}")
    for st, s in neg:
        if s >= THRESHOLD: print(f"    false {s:3}  {st['title'][:70]}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", action="append"); ap.add_argument("--model", action="append"); ap.add_argument("--set", action="append")
    a = ap.parse_args()
    key = os.environ["NVIDIA_API_KEY"]
    prompts = [Path(p) for p in a.prompt] if a.prompt else [HERE / "../config/prompt.md"]
    sets = a.set or ["set1", "set2"]
    for model in a.model or DEFAULT_MODELS:
        for pp in prompts:
            system = pp.read_text()
            for name in sets:
                stories = json.loads((HERE / "data" / f"{name}.json").read_text())
                with ThreadPoolExecutor(8) as ex:
                    results = list(ex.map(partial(call, key, model, system), stories))
                report(model, pp.name, name, stories, results)

if __name__ == "__main__":
    main()
