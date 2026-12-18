# radar evals

Hand-labeled HN stories plus a runner to compare models and prompts. See
`_docs/vision.md` ("Scoring quality & automated evals") for the why.

- `data/set1.json`, `data/set2.json` — stories with `useful` true/false/null
  (null = ambiguous, excluded). Labeled by one person from title + URL.
  `set2` was labeled before any model scored it, so it is the fair holdout
  for prompts tuned on `set1`. Don't tune prompts on `set2`; add a new set.
- `prompts/` — prompt variants tried (`v1-anchored` is the current prompt).
- `run_eval.py` — `NVIDIA_API_KEY=... python3 -I apps/radar/evals/run_eval.py
  --prompt apps/radar/evals/prompts/v0-original.md --prompt apps/radar/config/prompt.md`

Results 2026-12-18, `score >= 50` (P/R = precision/recall):

| Prompt | bolt-e4b set1 | bolt-e4b set2 | 120b-vl set1 | 120b-vl set2 |
|---|---|---|---|---|
| v0-original | P1.00 R0.88 | P1.00 R0.80 | P1.00 R0.56 | P1.00 R0.50 |
| v1-anchored | P1.00 R1.00 | P0.90 R0.90 | P0.93 R0.88 | P1.00 R0.90 |

Small sets (~10-16 positives); one story moves recall 6-10 points, and
models vary run to run. Planned: automate in CI/on prompt, threshold or
model-list change, per `_docs/vision.md`.
