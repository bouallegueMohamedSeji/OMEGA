# Validation and measurement

Run `python -B -m unittest discover -v` from the installation directory. The suite uses ephemeral databases, synthetic content, fixture processes and simulated providers. It includes read-only checks of the actual installed interfaces and metadata. No cloud request or large model is required.

| Test group | Covered signals | Evidence limits |
|---|---|---|
| C01–C07 | Provider-independent operation, missing GPU, claim exclusion, rollback, uniqueness, reopen | Does not simulate power loss or disk corruption |
| P01–P07 | Quota failure, bounded throttle, auth, shared pool, billing, local routing and failure reporting | Mock provider results |
| R01–R06 | Real Windows job tree cleanup, stale owner, uncertain effects, cancellation, abandoned mutex, new prompt handoff | Native services and external actions can outlive the job |
| G01–G06 | Residency, render pressure, RAM, missing metrics, leases, non-eviction | Simulated pressure plus live read-only preflight |
| S01–S07 | Synthetic private input, network exclusion for built-ins, denial paths, encrypted artifacts and backup restoration | No system-wide network proof |

## Installation verification · 14 December 2026

The final direct run of `python -B -m unittest discover` passed 64 tests in 14.521 seconds on this workstation. Verified both launchers from outside the workspace. A real built-in job processed three synthetic words offline, reached COMPLETED and produced a retrievable encrypted checkpoint. The database passed its integrity check with zero foreign-key violations, mismatched event counts or active leases.

A real worker-tree test killed a disposable controller after a grandchild started, then checked termination. The bounded throttle test used a mocked repeated 429 response with three invocations including two retries. A live dry run denied a competing local load because one resident model occupied the shared service. No external worker was evicted.

The initial snapshot held nine hashed files. Restoring them into a separate temporary directory passed SQLite integrity and reproduced the known three-word result after decryption. All 24 pre-installation fingerprints still matched. The restore test did not overwrite operational data.

The controller's native Claude, Codex, Antigravity, Ollama and standalone model execution paths were not exercised against production providers in this release test. Results for those integrations use synthetic envelopes or mocks. The earlier model consultations used separate invocations. Manual confirmation is still required for billing eligibility, and future live validation should use a harmless public fixture.

## Logged run · 14 December 2026 (review fixes)

Run `python -B tests/run_and_log.py`. Each run appends one line to `logs/test-runs.jsonl` with the Python and SQLite versions, a SHA-256 of the code, tests and config, and counts. After the fixes in `docs/superpowers/plans/2026-12-14-review-fixes.md`: 124 ran, 0 failures, 0 errors, 0 skipped (code hash `0fd01eda…`). After P2 (web window): 135 ran (code hash `4d6b1fb9…`). After the workflow pass (Auto, trust, follow-ups, auto-run): 142 ran, 0 failures, 0 errors, 0 skipped (code hash `dff971f5…`). Earlier counts (64, 81, 100) have no saved log. An independent rerun before the fixes gave 99 passed and 1 error, because `codex` was not on PATH.

Tests that need a native CLI now skip with a reason when the CLI is missing. Local-route tests fake llama.cpp and its weight instead of using this machine's installation. Temporary test roots now live in the system temp folder instead of under `state/`.

## Earlier observations

An existing December 10 runner log recorded Gemma QAT at 16K context with 400 tokens in 5.45046 seconds, approximately 73.39 tokens/s by direct division. The runner reported 73.20. End-to-end duration was approximately 11.30 seconds. A separate Q8 cache run reported 74.05 tokens/s. Different prompts and caches prevent a causal speed claim.

The earlier council ran Qwen4 twice on this host after an external GPU workload ended. No performance winner is inferred. No live cloud or heavy inference benchmarks were run by the installation tests. Use the latest recorded test report alongside this guide.

## Next benchmark

When explicitly scheduled on idle hardware, use identical self-contained tasks, freeze model and engine fingerprints and record context, cache, cold or warm start, TTFT, load time, generation speed, queue time, success and peak memory. Start with five runs per candidate for exploratory comparisons. Report medians and worst observed values. More trials are necessary for reliable tail latency.

## Live workflow run · 14 December 2026 (web window)

These are real sends through `omega/web`, with each one reviewed and approved and a single-use approval code. They went to a temporary journal with the owner's approval, one call per provider. Prompt: "Name three primary colours. Reply in one short line." Each end-to-end time runs from plan to a saved answer awaiting review.

| Provider | Model recorded | End to end | Result |
|---|---|---|---|
| Claude | opus | 2.1 s | VERIFYING, "Red, blue, and yellow." |
| Codex (`~/.codex/.sandbox-bin`) | gpt-6.3-astra | 15.2 s | VERIFYING, "Red, yellow, and blue." |
| Gemini (agy) | gemini-4-hydrogen-high | 6.1 s | VERIFYING, "Red, blue, and yellow." |

Codex is slowest because the `balanced` mode asks it for reasoning effort `high` (`config/modes.toml`). Its effort was not tuned, because that would need more paid calls.

Local timings, from a temporary journal:

| Step | Time |
|---|---|
| Hardware telemetry | 502 ms (the window caches it for 5 s in the status bar) |
| Local preflight | 438 ms |
| Cloud preflight | 16 ms |
| Tool queue | 8 ms |
| Tool dispatch | 27 ms |

No local model ran: a protected model was resident the whole time, and Omega never evicts it.
