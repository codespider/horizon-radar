# Tasks

## 1. Data

- [ ] 1.1 Add `examples_used`, its migration and the ratings SELECT grant; verify on local Postgres and that the dry run catches a missing grant
- [ ] 1.2 Add the recent-ratings query with level mixing; verify with tests for skew, fewer than the limit and none

## 2. Scoring

- [ ] 2.1 Add the setting and append the delimited examples and instructions in `run_scan`; verify tests for zero, read failure, unchanged prompt version and stored count

## 3. Gate and rollout

- [ ] 3.1 Extend `run_eval.py` to replay held-out rated stories with and without examples; verify it prints both comparisons
- [ ] 3.2 With at least 50 ratings, run the gate, set the count accordingly and record results in `evals/README.md`
- [ ] 3.3 Update README, migrate, deploy and verify a scan records the example count
