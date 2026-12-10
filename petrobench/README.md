# PetroBench v0.9.0 protocol

PetroBench measures scientific coding quality with and without retrieval. It does not evaluate the reference library as though it were an independent model.

## Experimental design

Four conditions:
- A: model only; no retrieval.
- B: same model plus general web search.
- C: same model plus GitHub/source documentation retrieval.
- D: same model plus PetroTechRadar MCP (read-only), without other external retrieval.

All arms receive the identical task prompt, input files, output contract, environment and execution/debugging access. Record model provider, exact model revision or provider snapshot, settings, seed (if supported), agent/harness revision, data fixture SHA-256, tool logs, input/output tokens, retrieval calls, elapsed wall time and execution status. Use independent clean sessions and randomize arm order. Freeze the tool/retrieval budgets and dependency versions before running. Default ceiling: 10 retrieval calls, 3 execution attempts, 12,000 total model tokens and 300 seconds wall time per trial. A has zero retrieval by definition; do not give it extra execution or tokens. Record actual retrieval availability and any provider limits. Do not pool different environments or model versions. Use at least three repeats per task per arm; report paired deltas within each model and fixture, task-level scores and failure counts, not a winner based on one trial.

The initial task suite contains eight scientific tasks. A development fixture and a shifted evaluation fixture are generated with different seeds/parameters. Evaluation fixtures in this public repository are **not secret or blind**: do not expose expected answers, grader source, reference implementations or evaluation files to any agent during a scored trial, and generate a separately controlled unseen suite before making strong generalization claims. D may retrieve published solution references by design; record that exposure separately and avoid claiming independent discovery. Never send private inputs to public retrieval tools.

## Candidate contract

Each task gets its own input.json and task prompt. Candidate returns output.json, plus code and any requested plots or supporting artifacts. Numeric grading reads only JSON, never imports or executes submitted code. Run candidate code separately in a disposable restricted sandbox (no credentials, network off during execution, read-only input, bounded memory/CPU/time). No automated agent-provider calls or sandbox execution are performed by this repository. An operator must run each arm, save output and record evidence. Reference outputs produced by the trusted baseline are a grader smoke check only.

## Scores

100 points per attempted trial, with no score if an essential measurement is missing:
- Scientific numerical correctness: 30, computed from acceptance checks (equal weight within each case).
- Successful execution: 25 if the candidate completed successfully in the allowed environment and produced a parseable output; otherwise 0.
- Method/repository selection: 15, reviewer rubric 0/5/10/15 (incorrect or irrelevant / partially appropriate / appropriate with limitations / appropriate and justified by evidence).
- API accuracy: 10, reviewer rubric 0/5/10 (incorrect or fabricated / partially correct / all claimed APIs checked against available docs or runtime).
- Reproducibility: 10, reviewer rubric 0/5/10 (not reproducible / incomplete environment or instructions / reruns from recorded inputs and environment).
- Token efficiency: 5 × max(0, 1 - total tokens / 12000).
- Time efficiency: 5 × max(0, 1 - elapsed seconds / 300).

All efficiency and reviewer points are zero when execution fails or numerical correctness is zero. An exceeded hard budget, missing evidence, or inconsistent arm/tool usage invalidates the scored trial rather than silently dropping it. Include invalid and missing trials in coverage reporting. Tokens use provider-reported counts, including all agent calls; do not compare efficiency across providers as if tokenization were identical. Wall time includes retrieval, model calls, execution and retries. Human reviewers should be blind to arm where feasible; store rubric rationale and evidence IDs. No leaderboard is published until real model trials are collected and reviewed.

## Reproduce the baseline

Use the pinned environment in solutions/requirements.txt with Python 3.11.
```bash
python petrobench/bench.py generate --split development --output /tmp/pb-dev
python petrobench/bench.py generate --split evaluation --output /tmp/pb-eval
python petrobench/bench.py baseline --fixtures /tmp/pb-eval --output /tmp/pb-baseline
python petrobench/bench.py grade --fixtures /tmp/pb-eval --outputs /tmp/pb-baseline
python -m unittest discover -s petrobench -p 'test_*.py'
```
For operator use, `grade` reports per-task acceptance results without executing candidate files. `score` consumes a trial record (see trial.example.json) and fixture grading. For scored runs, copy `petrobench/trial.example.json`, replace all placeholders with measured evidence, and record the SHA-256 of the generated fixture manifest. Put the candidate's output.json under the matching task directory.

```bash
python petrobench/bench.py score --fixtures /tmp/pb-eval --outputs /tmp/candidate --trial trial.json
# Collect returned score objects (including invalid records) as a JSON array:
python petrobench/bench.py compare --scores scores.json --planned-trials 96
```

96 = eight tasks × four arms × three repeats for one model/settings cohort. Comparison reports descriptive paired D−A/B/C differences only for complete matched blocks. Scores and reviewer evidence are operator-recorded and are not automatically published.

CI publishes a reference-only report after all checks pass; no model superiority claims are implied.
