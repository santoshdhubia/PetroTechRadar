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

Each task gets its own input.json and task prompt. Candidate returns output.json, plus code and any requested plots or supporting artifacts. Numeric grading reads only JSON, never imports or executes submitted code. Run candidate code separately in a disposable restricted sandbox (no credentials, network off during execution, read-only input, bounded memory/CPU/time). The v0.9.1 local runner automates provider calls, tool routing, sandbox execution and numerical grading. An operator must still authorize real provider calls and review rubric evidence. CI only uses mock providers and synthetic reference fixtures. Reference outputs produced by the trusted baseline are a grader smoke check only.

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

## v0.9.1 local experiment runner

Build the sandbox image locally (Docker required), create the evaluation fixtures, and copy the sample configuration outside the repository. Fill in real endpoints, model identifiers and revision/digest identifiers. Set credentials as environment variables, never inline in the configuration.

```bash
docker build -f petrobench/Dockerfile -t petrobench:0.9.1 .
python petrobench/bench.py generate --split evaluation --output /tmp/pb-eval
cp petrobench/runner.example.json /tmp/runner.json
# Edit /tmp/runner.json with configured endpoints.
python petrobench/runner.py plan --config /tmp/runner.json
# Explicitly authorize only a small pilot first:
python petrobench/runner.py run --config /tmp/runner.json --fixtures /tmp/pb-eval --output /tmp/pb-run --allow-provider-calls --max-trials 4
```

- Model endpoint: OpenAI-compatible chat/completions API returning text, model identifier, and provider usage fields (prompt_tokens, completion_tokens). Ollama, compatible hosted endpoints and gateways can be configured; native Anthropic/Gemini APIs are not directly implemented. Provider returned model name must match configured model or revision. A reported alias does not prove the underlying immutable weights.
- Arm A: no retrieval; B/C: direct Brave web search and authenticated public GitHub code search (snippets only), or separate operator-configured HTTP gateways with POST {"query":"...","mode":"web" or "github_docs"} and response {"results":[...]}; D: Streamable HTTP MCP with allowlisted read-only engineering tools. Set BRAVE_SEARCH_API_KEY and GITHUB_TOKEN for the built-in adapters, or supply custom gateways. These services are not contacted in CI. GitHub code search requires authentication and is rate-limited; choose appropriate trial pacing. Public-search exclusions reduce but cannot guarantee prevention of benchmark contamination. Do not configure a gateway that mixes sources or retrieves benchmark answer files.
- Docker: immutable local image ID recorded; no network, no root, no capabilities, read-only root/input/code mounts, bounded temporary files, memory, CPU, process and output limits. No credentials or host repository mounted. No fallback to host execution. Run on a disposable dedicated VM for adversarial code; Docker alone is not a perfect security boundary. Docker build requires network for dependencies, not candidate execution.
- Each trial starts a fresh conversation, uses the same task prompt and input schema, collects provider token usage, retrieval evidence, generated scripts, execution logs, output JSON and up to three small PNGs. Expected answers are not mounted or supplied. Invalid trials are retained. Wall time and token ceilings are checked after provider calls; network timeouts are bounded per operation, not a guaranteed global hard cancellation or billing cap.
- Numerical results are recorded automatically. Method, API and reproducibility rubrics still require an operator review. Fill the rubric and rationale in each valid trial.json, then use the existing score command with that trial's outputs folder. Compare the scored records using the compare command. Invalid trials must not be edited into passing trials. Review output images, scientific reasoning, environment and logs before scoring.
- This is a local serial runner, not a hosted multi-agent service. No automatic publication of trial evidence. No model trials are run in CI, and no leaderboard is claimed.

