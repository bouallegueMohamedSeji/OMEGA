# Project Omega: independent review by Claude

**Date:** 14 December 2026
**Reviewer:** Claude (Opus 5.5) as lead, with six specialist subagents.
**Scope:** Omega Core 4.1 at `C:\Users\benzaitsue\Omega`: source code, tests, documentation, configuration, the production journal (read-only) and the workstation (read-only probes).
**What this review did not do:** change source code or configuration, install anything, run paid inference or GPU workloads, change authentication, or open protected workspaces. Probes used temporary roots under the session scratch folder, and their worker processes were mocked.

The following labels are used throughout:

| Label | Meaning |
|---|---|
| **OBS** (observation) | Checked directly: read in the code, reproduced, or measured. |
| **HYP** (hypothesis) | Plausible, but not proven. |
| **REC** (recommendation) | Proposed change. |
| **UNV** (unverified) | Assumption nobody checked. |

---

## 1. Executive summary

Omega 4.1 is a careful job runner that does very little. Its core is better engineered than most hobby agent controllers:
- A transactional SQLite journal.
- An explicit task state machine.
- A write-ahead "effect intent" recorded before each launch.
- Windows Job Object containment through a gate process.
- DPAPI-encrypted artifacts.
- Honest documentation.

That core sits behind almost no usable capability:

- **OBS: no model has ever answered a question through Omega.** The production journal holds 3 tasks. All three are deterministic `stats` runs in `offline` mode. There have been zero attempts with Claude, Codex, Gemini, Ollama or llama.cpp.
- **OBS: by default, a question cannot reach any model.** `omega run "x"` routes only to local llama.cpp with Gemma (§11). Local admission refuses whenever any Ollama model is resident (`omega/resources.py:41`). On this machine a model is resident most of the time; today it is a protected model, with 757 MiB of VRAM free. Cloud routes need `--class public --included <provider>` on every run, plus fresh confirmation on every resume.
- **OBS: "100 tests pass" is not reproducible.** My run gave 99 passed and 1 error. `test_cloud_commands` needs `codex` on PATH, and that is only true inside the Codex app. No test-run log exists for any of the documented counts (64, 81 or 100).
- **OBS: probes against temporary journals found 7 correctness bugs the suite does not catch** (§5). Three of them:
  - A correct cloud answer is discarded as "sensitive" and the task is sent to manual recovery.
  - Model text is misread as provider errors, which can block a provider for up to 1,157 days.
  - A task that crashes in `VERIFYING` is never recovered.
- **OBS: the UI is a compliance console rather than an assistant.** There is no conversation, the user's question is never shown again, there is no progress timer or streaming, and errors appear as raw reason codes. Most of this comes from the policy defaults, not from Tkinter.
- **OBS: the multi-agent, memory, routing-by-experience and skill-promotion parts of the vision are entirely unimplemented.** The configuration enforces this: `max_workers=1` and `delegation_depth=0` raise `ValueError` if changed (`omega/config.py:10`).

**Main recommendation.** Keep the journal, state machine, containment and encryption. Reverse two foundational decisions:

1. **Tools stripped from native agents.** Omega strips every tool from the native agents (`claude --tools ''`, `codex --sandbox read-only`, `agy --mode plan`) and treats each call as an opaque text oracle. That prevents Omega from doing the user's real work, which is mostly code and files. It also makes verification nearly impossible. Instead, run the native agents in their agentic modes inside disposable git worktrees, using their structured interfaces (`codex exec --json`, Claude `stream-json`, the Agent Client Protocol). Treat the resulting diff plus test output as the verifiable artifact.
2. **Friction as the safety mechanism.** Replace per-run flags and 4-digit codes with stored, revocable, per-provider consent; a waiting-task dispatcher; a coexistence allow-list for small resident models; and a plain-language UI. The safety properties stay where they are, enforced by policy and verification.

Then build the UI first, on a local web page served by the standard library. The user explicitly asked for priority on user-friendliness, and every later capability (multi-agent, memory, routing) needs a surface the owner can understand.

### Scorecard

| Category | Score /10 | Evidence (sections) |
|---|---|---|
| Core architecture (journal, state machine, containment) | **6** | Strong primitives. Rigid single-worker design, no migrations, no VCS (§2, §5). |
| Reliability and recovery | **5** | Intent-before-launch and kill-on-close are good. The VERIFYING gap, a `gone()` race and a global lease deadlock remain (§5). |
| Multi-agent intelligence | **1** | Disabled by configuration. Nothing implemented beyond a fixed fallback order (§10). |
| Model routing | **3** | Static order per mode. The default collapses to one engine and one model; measurements are unusable (§11). |
| Resource management | **4** | Never evicts and reads live telemetry. Assumes an empty GPU and blocks itself through Ollama keep-alive (§13). |
| Memory and learning | **2** | Principles only. No tables, write path or tests (§11). |
| Skills and interoperability | **4** | Safe inventory scan. Indexes an isolated security skill; no capability metadata, versioning or promotion (§6, §11). |
| Testing | **5** | 28 real-integration tests. 44 tests mock the worker, 3 depend on installed software, no classifier tests, no run logs (§4). |
| Verification | **3** | Deterministic recomputation works. Text is accepted when it is merely non-empty, and `--accept` works without the answer being opened (§12). |
| Security and privacy | **6** | DPAPI, reduced environment, safe CLI flags, no auth changes. The sensitive-data regex is wrong in both directions, and a red-team skill is exposed (§5). |
| User experience | **3** | First-round UX reviewer scored it 4. I lowered it because the default first request is blocked on this machine today (§9). |
| Engineering hygiene | **3** | No git, very dense code, documented claims without saved evidence, source "backups" kept as folder copies (§5). |
| Documentation honesty | **7** | The docs repeatedly state that production adapters were not exercised. Test counts are the exception. |
| **Delivered usefulness today** | **2** | Deterministic text tools only. |

---

## 2. Current architecture assessment

**OBS: the execution path** (`docs/ARCHITECTURE.md`, `omega/controller.py`):

```
CLI / Vessel / Desk ──► cli.execute ──► policy.validate ──► tasks.create (DPAPI blob + journal rows)
                                              │
                          windows_jobs.mutex('Global\Omega.V41.dispatch')   (one dispatcher, machine-wide)
                                              │
        recovery.reconcile ─► routing.choices (static mode order × policy.denied × health × discovery)
                                              │
        resources.admission ─► claim (lease + RUNNING + attempt + effect 'intent', one tx)
                                              │
        windows_jobs.managed: gate process ─► Job Object (kill-on-close) ─► native CLI one-shot
                                              │
        adapters.base.normalize (parse + looks_sensitive + regex error classify)
                                              │
        checkpoint (DPAPI) ─► VERIFYING ─► verification.verify (deterministic recompute | non-empty text)
                                              │
                            human `verify --accept` ─► COMPLETED
```

**What is right (preserve):**

| Decision | Evidence | Why it matters |
|---|---|---|
| No transaction spans an external call | `controller.py:1`; `claim` and the finish step are separate transactions | Correct durable-execution discipline |
| The effect intent is written before launch | `controller.py:23-24` | Write-ahead record of possibly irreversible effects |
| A gate process is assigned to the Job Object before it receives its instruction | `windows_jobs.py:8-15, 90-114` | Fixes the race between spawning a process and assigning it to the job; an orphaned gate has nothing to run |
| Kill-on-close job with a process-identity stamp (PID plus creation time) | `windows_jobs.py:23-31, 82` | Detects reused PIDs |
| Events and task revision change in one transaction, and `doctor` checks they match | `events.py`, `diagnostics.py:31` | Tamper and consistency signal |
| DPAPI current-user encryption with SHA-256 integrity | `checkpoints.py`, `redaction.py:12-23` | Prompts and results never appear in the journal in plaintext |
| Billing and authentication are separated from availability | `health.py`, quota pools in `config/providers.toml` | Correct model of subscription limits |
| Never evicts another workload | `resources.py:41`, `ollama.py:24` | Respects the isolated security environment (a protected model is resident right now) |
| Cloud CLI flags are real | I checked `claude --help` and `agy --help`; the routing agent checked all 21 `llama-cli` flags | Codex did its homework on the interfaces |

**What is wrong:**

- **Single points of failure:**
  - A single global mutex plus a single global lease (`scheduler.py:8`). One stuck lease blocks every task, including pure ones (probe D4).
  - A single migration file with a hard checksum check (`database.py:24-31`). Any edit, even whitespace, locks every database and every backup (probe E1).
- **Provider independence is only nominal.**
  - Each provider is a one-shot shell call whose output is scraped. Codex is unreachable outside its own app because its binary is in `~/.codex/.sandbox-bin`, which is not in the discovery allow-list (`discovery.py:34`).
  - There is no session continuity and no way to hand work across providers beyond resending the original prompt.
- **Event-driven execution is absent.** Events are an audit log; nothing subscribes to them. The UI polls, and nothing resumes a `WAITING_RESOURCE` task. `diagnostics.py:34` itself warns "No background dispatcher".
- **Extensibility is low.**
  - Modes, adapters, tools, CLOUD and LOCAL are hard-coded tuples (`types.py:14-15`, `adapters/deterministic.py:3`).
  - Adding a provider means editing five modules.
- **Technical debt:**
  - Code is written in a deliberately dense style: one-letter names, many statements per line, imports inside functions. An example is `controller.py:158`, a single 200-character boolean expression.
  - This hurts review, including review by agents. The style is a choice, but it costs this project, whose main maintainers are LLM agents that benefit from explicit names.
- **Unnecessary complexity:**
  - Eight "modes" whose order is ignored whenever a route is pinned.
  - A 4-digit code ritual in Vessel for accept, cancel and resume.
  - Three separate copies of user-facing reason text: `vessel.py:35-44`, `review.py:14-21` and `desk.py:354`.
- **Unnecessary caution:**
  - Every cloud failure is treated as an "opaque external effect" (`controller.py:56`), even though the adapters disable every tool. A `claude --tools ''` call that timed out cannot have changed anything except quota. The effect class should be `remote_readonly`: safe to retry once, and recorded.

### The "organism" model

**REC: keep it as a way to explain Omega, not as the module layout.** Eleven organs map onto six real subsystems. Building them as eleven components would multiply interfaces without adding capability.

| Real subsystem | Organs it covers | Exists today? |
|---|---|---|
| **Journal** (state and events) | nervous system, episodic memory | Yes, and good |
| **Executor** (agents and tools in containment) | hands, cells, neurons | Partly: one-shot text only |
| **Planner/Router/Scheduler** | brain, metabolism | Static order plus admission only |
| **Verifier** | immune system | Deterministic recomputation plus a human gate |
| **Knowledge** (memory and skills) | memory, procedural cells | Inventory only |
| **Interface** | conscious interface | Two partial UIs |

Eyes and ears are input adapters: file, image and audio attachments that become task inputs with provenance. They are not separate organs. **Missing components with material value:**
- A **workspace manager** (git worktrees).
- A **budget ledger** (time, quota and tokens per task tree).
- A **criteria store**: acceptance checks defined before a run.
- A **dispatcher loop**.
- A **message catalogue**: one plain-language table for all user-visible codes.

---

## 3. Verified implementation inventory

| Component | Files | Status | Evidence |
|---|---|---|---|
| Journal, state machine, events | `migrations/001_foundation.sql`, `tasks.py`, `events.py` | **Functional** | Tests plus the production journal (46 events, consistent revisions) |
| Deterministic tools (stats, sha256, json, lines, frequencies) | `adapters/deterministic.py` | **Functional and verified** | 3 production tasks COMPLETED, each recomputed |
| Job Object containment, mutex, gate | `windows_jobs.py` | **Functional**; a cancel-path race exists | Real tests; probe F: 1 of 4 cancels mislabelled |
| DPAPI artifacts, backups | `checkpoints.py`, `redaction.py`, `backup.py` | **Functional** | Backup manifests exist in `backups/` |
| Policy and classification gate | `policy.py` | **Functional, too strict by default** | §11 |
| Claude, Codex and agy adapters | `adapters/claude.py`, `codex.py`, `antigravity.py` | **Never exercised live.** Codex is unreachable outside the Codex app. | Production journal has 0 cloud attempts; `which codex` finds nothing |
| llama.cpp adapter | `adapters/llamacpp.py` | **Never exercised live**; flags valid | 0 attempts; `llama-cli --help` confirms the flags |
| Ollama adapter | `adapters/ollama.py` | **Never exercised live**; a refusal maps to RECOVERY_REQUIRED | §5 F4 |
| Resource admission | `resources.py`, `scheduler.py` | **Functional, miscalibrated** | §13 |
| Provider health and quota pools | `health.py` | **Functional; classifier unsafe** | Probe C |
| Verification | `verification.py`, `review.py` | **Partly functional** | Deterministic: real. Text: non-empty check only. |
| Recovery | `recovery.py` | **Partly functional** | Probe D2: VERIFYING crash never reconciled |
| Registry and skill catalogue | `discovery.py`, `registry.py`, `skill_catalog.py` | **Functional as inventory**; isolation gap | 138 skills, `red-team-recon` registered as `inventory_only` (checked in the DB) |
| Vessel (prompt_toolkit TUI) | `vessel.py`, `vessel_editor.py`, `.vessel-lib/` | **Functional**; blocks the main thread during dispatch | `vessel.py:79-82` |
| Review Desk (Tkinter) | `desk.py` | **Functional**; no focus ring, no timer | `desk.py:34-35, 582` |
| Hermes integration | `adapters/hermes.py` | **Description only** (a dictionary) | 5 lines |
| Memory | — | **Absent** | No tables |
| Multi-agent / delegation | — | **Absent; forbidden by config** | `config.py:10-15` |
| Version control | — | **Absent** | No `.git`; source copies under `backups/pre-*` |

---

## 4. Independent test results

**OBS: my own run**, `C:\Python315\python.exe -B -m unittest discover -v` from the project directory:
```
Ran 100 tests in 21.406s
FAILED (errors=1)
ERROR: test_cloud_commands (tests.test_adapters.Adapters.test_cloud_commands)
  omega/adapters/base.py:19  raise Blocked('not_installed')
```
- **Cause:** `shutil.which('codex')` returns `None` outside the Codex app. `codex.exe` lives in `~/.codex/.sandbox-bin/`, which is not on PATH and not in the allow-list at `discovery.py:34`.
- **Consequence:** the test passes only inside the Codex app. Outside it, the Codex route is never available.

**Classification of the tests** (testing agent; I spot-checked it):

| Class | Count |
|---|---|
| Pure unit | 25 |
| Real local integration (Job Objects, SQLite, DPAPI, subprocess) | 28 |
| Simulated (`win.managed` patched, or the mock agent) | 44 (11 of them also need a Tk display) |
| Depend on installed software by design | 3 |

- **Hidden environment dependence:**
  - `test_c03`, `test_p06` and `test_g06` pass only because `llama-cli.exe` and the Gemma weights are installed. On a clean machine `test_c03`'s scenario ends in `PAUSED`, where the test expects `WAITING_RESOURCE`.
  - `views.new_commands` asserts `agents == 8`, which is a property of this machine.
- **Misleading or tautological tests:**
  - `test_c06_unique_intent` proves only that SQLite enforces UNIQUE. The idempotency key is `task:attempt` built from a fresh UUID (`controller.py:23`), so it can never detect a duplicate execution.
  - `test_s01_local_only`, `test_c01` and `test_c02` patch functions that the deterministic path never calls, so they cannot fail.
  - `test_r04_cancel_while_active` mocks `managed`, so the real cancel and terminate path is never exercised.
- **Not covered at all:**
  - False positives and negatives of `looks_sensitive`.
  - `health.classify` on text that resembles success.
  - The retry-after cap.
  - Cancellation arriving during VERIFYING.
  - A crash during VERIFYING.
  - Schema evolution.
  - Two real OS processes dispatching at once.
- **Simulated versus real:** no test exercises a real provider or a real model. `docs/BENCHMARKS.md` says so honestly.
- **Evidence for the documented counts:**
  - "64 tests in 14.521 s" (`docs/BENCHMARKS.md`), "81" (master plan) and "100" (`docs/REVIEW_DESK_RESEARCH.md`) have no stored log. `logs/` is empty.
  - The `backups/installation-*.json` files are hash manifests, not test reports.

**OBS: probe results.** Probes ran in temporary roots with mocked workers. I re-ran `p_a`, `p_d` and `p_e` myself, and the results are reproduced verbatim:
```
p_a  normalize('claude',0,'{"result":"Use api_key = os.environ[\"KEY\"] ..."}') -> (None,'sensitive_output',None)
     dispatch -> RECOVERY_REQUIRED, attempts: claude/uncertain/sensitive_output, model None
p_d  D1 cancel between attempt end and verify -> dispatch raises Blocked no_result_to_verify; task CANCELLED, 1 checkpoint, 0 verifications
     D2 crash after VERIFYING committed -> reconcile report: []   (stuck forever)
     D3 'safe' after crash then resume -> second external request sent (non-idempotent by design)
     D4 unrelated deterministic dispatch blocked: outstanding_lease
p_e  E1 whitespace-only edit to 001_foundation.sql -> 'schema version mismatch'
     E2 check('I could not complete this task.','text') -> True; check('{"error":"refused"}','json') -> True
     E3 refusal accepted via verify --accept without being opened -> COMPLETED, measurements.success=1
```
Testing-agent probes that I did not re-run:

- **`p_b` (sensitive-text regex):**
  - Wrongly blocks harmless text: "Explain what password: means in a login form" and "Summarise RFC 6750 bearer tokens".
  - Wrongly passes real secrets: a GitHub token, an AWS key ID and secret, a Stripe live key, and "password is hunter2".
- **`p_c` (error classifier):**
  - "request id 7429" is classified as RATE_LIMITED, because the 429 pattern has no word boundary.
  - `Retry-After: 99999999` blocks the anthropic pool for 1,157 days.
  - An agy `ERROR` envelope whose result text contains "billing" sets BILLING_REQUIRED with no expiry.
- **`p_f` (cancel race):** across 4 real Job Object cancel runs, 1 was falsely labelled `cleanup_uncertain` and its lease was not released. The success path was clean in 12 of 12 runs and the timeout path in 10 of 10.

---

## 5. Critical findings, ranked by severity

| # | Severity | Finding | Location | Status |
|---|---|---|---|---|
| 1 | Critical (usefulness) | Default request cannot reach a model: cloud needs per-run flags, Ollama needs an opt-in, llama.cpp is blocked whenever anything is resident | `policy.py:29-31`, `resources.py:41`, `config/omega.toml:2` | OBS |
| 2 | Critical (process) | No version control; source "backups" are folder copies; no test logs | project root, `backups/pre-*`, `logs/` | OBS |
| 3 | High (correctness) | A successful cloud answer that matches the secret regex is discarded and the task goes to RECOVERY_REQUIRED; resuming repeats the paid call | `adapters/base.py:33`, `controller.py:56` | OBS (reproduced) |
| 4 | High (correctness) | Model text and stdout feed the provider-health classifier; `429` has no word boundary; retry-after is uncapped; BILLING and AUTH states never expire | `health.py:9-15,20`, `base.py:54-55` | OBS (probe C) |
| 5 | High (security) | Isolated security skill `hermes:red-team-recon` is registered and searchable; the only isolation rule is `'bugtrace' in tag`, which applies to models | `discovery.py:43-59`, `registry.py:45,47` | OBS (checked in the DB) |
| 6 | High (verification) | `verify --accept` completes a task without the answer being opened, and records success=1; any non-empty text, `[]` or `{"error":…}` passes the structure check | `verification.py:7-14,30`, `cli.py:123` | OBS (reproduced) |
| 7 | High (recovery) | A task that crashed in VERIFYING is never reconciled; cancel-before-verify raises an exception to the caller | `recovery.py:10`, `controller.py:96-99` | OBS (reproduced) |
| 8 | High (schema) | Hard checksum on a single migration file; no upgrade path; backups depend on the code version | `database.py:24-31` | OBS (reproduced) |
| 9 | High (usefulness) | Local prompts capped at 3,800 bytes with a 6,144-token context, although this hardware has run Gemma at 16K | `base.py:23`, `config/resources.toml:6` | OBS |
| 10 | Medium | `gone()` compares creation times on an exited-but-unreleased process; 1 of 4 cancels gave a false `cleanup_uncertain` and the lease was kept | `windows_jobs.py:62-65`, `controller.py:85` | OBS (probe F) |
| 11 | Medium | One global lease serialises unrelated work (a cloud call blocks a local hash); `owner_pid` is never checked | `scheduler.py:7-12` | OBS (probe D4) |
| 12 | Medium | Ollama keep-alive plus the "zero resident models" rule means Omega blocks itself after its own Ollama call; small coexisting models (qwen3guard, nomic-embed) also block it | `ollama.py:6-7,24`, `resources.py:41` | OBS (code); keep-alive value UNV |
| 13 | Medium | An Ollama pre-send refusal (exit 75) becomes `local_failure`, then uncertain, then RECOVERY_REQUIRED, instead of WAITING_RESOURCE | `base.py:37`, `controller.py:57` | OBS |
| 14 | Medium | Provenance gaps: `attempts.model` is NULL for cloud and stores an alias for local; `tokens` is always NULL; `peak_ram` is never assigned; `peak_vram` includes other processes | `controller.py:22,83`, `scheduler.py:22-32` | OBS |
| 15 | Medium | VRAM admission thresholds leave other processes only 815 to 1,880 MiB, so on a desktop GPU admission means "exclusive GPU"; `--fit-target` equals the kill threshold, so the fit has no slack | `config/resources.toml`, `llamacpp.py:7`, `resources.py:47` | OBS / HYP |
| 16 | Medium (UX) | Vessel runs dispatch on the main thread (for up to 10 minutes); Ctrl+C interrupts in the middle of the controller | `vessel.py:79-82` | OBS |
| 17 | Medium (UX) | Neither UI ever shows the user's question again; rows read "Review · Codex 1a2b3" | `desk.py:356`; only `review.py:106` decrypts | OBS |
| 18 | Medium (UX/a11y) | No focus indicator (`highlightthickness=0`), no DPI awareness, fixed pixel sizes | `desk.py:34-35,130,177,213` | OBS; impact at 150% HYP |
| 19 | Medium | Cloud failures always count as opaque effects, although the tools are disabled, which forces manual recovery for read-only calls | `controller.py:56,63,66,75` | OBS |
| 20 | Low | A 1-character task-ID prefix resolves when unique, which is risky for cancel and accept | `tasks.py:10` | OBS |
| 21 | Low | `tasks.create` writes the DPAPI blob before the transaction, leaving orphan blobs when the transaction fails | `tasks.py:21-23` | OBS |
| 22 | Low | The MCP flag regex `\bmcp\b` marks 36 skills where only 5 actually use `mcp__` tools; configured skill roots `~/.agents/skills` and `.gemini/config/skills` do not exist; the 7 Codex `.system` skills are skipped as hidden | `discovery.py:44-55` | OBS |
| 23 | Low | Test temporary roots are created under the real `state/` folder | `tests/__init__.py:13` | OBS |

---

## 6. Missing capabilities (by impact)

1. **Workspace tasks.** Today the user cannot say "change this repo, run the tests, show me the diff". Only literal text up to 24 KB is accepted (`policy.py:6`).
2. **Conversation threads and file attachments.**
3. **A dispatcher loop** that resumes WAITING_RESOURCE and RETRY_WAIT tasks.
4. **Acceptance criteria defined before execution**, plus independent (cross-model) verification.
5. **Structured agent interfaces**: JSON event streams or ACP sessions instead of scraped text.
6. **Task graph** (parent/child dependencies), roles, budgets per task tree.
7. **Memory** (all seven categories) with a promotion gate.
8. **A measured evaluation suite** and routing that learns from verified history.
9. **Skill capability metadata**, a canonical skill store, promotion states, and quarantine for protected skills.
10. **Version control, migrations, CI-style test logs.**
11. **Streaming of progress events** to the UI.
12. **Perception inputs** (screenshots, documents, audio), each with an explicit access policy.

---

## 7. GitHub research comparison matrix

Licences were checked against each repository's LICENSE file or the GitHub API. Feature claims come from READMEs and **were not tested**. Nothing was cloned or run. The three X/Twitter links returned HTTP 402 and could not be read.

| Project | Better than Omega at | Adopt | Reuse? | Licence | Maintained | Difficulty | Benefit | Avoid |
|---|---|---|---|---|---|---|---|---|
| **agentclientprotocol/agent-client-protocol** | Typed client↔agent sessions, permission requests, diffs | Omega as an ACP *client*; one adapter interface | Yes (Python SDK) | Apache-2.0 | schema v1.38.0, 2026-12-11 | M-H | **High** | Assuming every adapter supports every feature; the Claude and Codex adapters come from third parties |
| **openai/codex** | `exec --json` JSONL events; `app-server` JSON-RPC | Structured events instead of scraping text | As a subprocess | Apache-2.0 | 0.177.4, 2026-12-12 | M | High | WebSocket transport (experimental) |
| **stablyai/orca** | Coordinator splits work, one worktree per worker, attention queue, review comments routed back | Worktree per worker; "needs input" inbox | Patterns | MIT | active | M | High | Cloud VMs, Slack and mobile features |
| **can1357/oh-my-pi** | Hash-anchored edits; subagent results checked against a schema; advisor model | Reject stale edits; schema-checked worker output | Patterns | MIT | active | M | Medium-High | Breadth (60+ providers) |
| **garrytan/gstack** | Skills benchmarked against a plain prompt; cross-model diff review; destructive-command hook | Skill eval gate; pre-tool guard | Selected skills | MIT | active | L | Medium-High | Its self-reported catch rates |
| **affaan-m/ECC** | Memory treated as unreviewed context; fresh-context reviewer | "Memory never acts as policy" | Selected text | MIT | active | L | Medium | Bulk installs (300+ skills) |
| **NousResearch/hermes-agent** | FTS5 session search; per-subagent provider and limits | Session-search pattern (already installed) | Ideas | MIT (LICENSE file) | active | M | Medium | Self-written skills and memory without a gate |
| **farion1231/cc-switch** | Minimal config edits with a backup before rewriting | Config-edit discipline | Patterns | MIT | active | L | Medium | Running it alongside Omega (two writers on CLI configs; violates AGENTS.md) |
| **earendil-works/pi** | Provider, core and UI in separate packages; RPC mode | Layering | Patterns | MIT | v1.10.0 | M | Medium | Adding a Node runtime |
| **Aider-AI/aider** | Repo map; lint and test after each edit; one commit per change | Edit, test, fix loop | As an adapter target | Apache-2.0 | **slowing** (last push 2026-05-22) | L | Medium | Depending on it for new features |
| **OpenHands/software-agent-sdk** | Workspace abstraction (local, Docker, remote) | Workspace interface | Possible, heavy | MIT | active | H | Medium | Duplicating Omega's state machine |
| **promptfoo/promptfoo** | Declarative evals, model comparison, CI gating | Eval harness | External CLI (Node) | MIT | active; **now owned by OpenAI** | M | High | Vendor neutrality risk; cloud sharing |
| **UKGovernmentBEIS/inspect_ai** | Task/solver/scorer structure; sandboxed agent evals; log viewer | **Preferred eval runner** (Python) | Yes | MIT | active | M | High | Writing a home-made runner |
| **microsoft/playwright-mcp** | Accessibility-tree browser control, `--isolated` | UI verification evidence; Omega web-UI tests | Yes | Apache-2.0 | active | L | Medium | Persistent profiles (would import private sessions) |
| **mostlygeek/llama-swap** | Per-request model swapping, TTL unload, a "matrix" of models allowed together | Mechanical GPU policy for llama.cpp | Yes (Windows binary) | MIT | v282 | L | High | A second scheduler alongside Ollama for the same GPU |
| **dbos-inc/dbos-transact-py / LangGraph** | Step-level durable checkpoints, resume, human interrupt | Step table on Omega's own journal | Pattern only | MIT | active | M | High | LangChain dependency tree |
| **getzep/graphiti / mem0 / letta** | Bitemporal facts; add, update, delete or skip; core plus archival memory tiers | Validity intervals plus provenance in SQLite | Pattern | Apache-2.0 | active | M | High | Graph-DB or server dependencies; automatic writes |
| **asg017/sqlite-vec** | Vectors inside SQLite | Later, only if FTS5 recall fails | Yes | Apache-2.0 | slowing | L | Medium | Adopting it before measuring the need |
| **BerriAI/litellm** | Uniform call shape, fallback chains, budgets | Budget and fallback ideas | Optional | MIT except `enterprise/` | active | M | Medium | Proxy and DB stack; breaks stdlib-only |
| **lm-sys/RouteLLM** | Learned strong/weak model routing | Cost-threshold idea | No | Apache-2.0 | **stale (2024)** | — | Low | Its pretrained routers |
| **Textualize/textual** | Rich async TUI | Possible successor to Vessel | Yes | MIT | v8.2.8 | M | Medium | Rewriting before the backend is stable |
| **claude-code-best/claude-code** | — | **Nothing** | **No** | **None.** Describes itself as a restoration of proprietary Anthropic code with "external control points" disabled | — | — | — | **Legal risk: do not read for copying, vendor or run** |
| swarmcha.se "agent fleet" report | Threat model: blocked unattended agents escalate (relays, probing exposed keys) | Deterministic guards outside the prompt | n/a | n/a | 2026-10-14 | — | Medium | Using it as an architecture guide |

**Top patterns to adopt, in order:**
1. Structured agent interfaces (ACP, Codex JSON).
2. Step-level durable checkpoints on the existing journal.
3. One git worktree per worker, each with a single file owner.
4. Worker output checked against a schema, and hash-anchored edits.
5. A fresh-context reviewer from a different model family.
6. Bitemporal memory with provenance and a gate.
7. An eval gate for skills and routes (Inspect AI).
8. A mechanical GPU coexistence policy (llama-swap style).
9. Deterministic pre-tool guard hooks.
10. A single "needs your attention" inbox.

---

## 8. Recommended architecture

```
┌──────────────────────────── Interface ────────────────────────────┐
│ Web UI (stdlib http.server + SSE, Edge --app)  │ Vessel TUI │ CLI JSON │ ACP-server (later) │
└───────────────┬───────────────────────────────────────────────────┘
                │ one API: plan / submit / resume / cancel / rate / events?since=
┌───────────────▼──────────────── Core (single Python process, foreground or tray) ──────────┐
│  Dispatcher loop (owns Global mutex) ── Scheduler (per-resource leases: gpu.exclusive,      │
│     │                                    gpu.shared_mib, pool:anthropic|openai|google|local,│
│     │                                    cpu.heavy)                                         │
│  Planner ─► Task graph (tasks + task_edges + roles + budgets) ─► Router (filters ► scores)   │
│     │                                                               │                       │
│  Executor: Workspace manager (git worktrees, file ownership) + Adapters                     │
│     ├─ structured: codex exec --json │ claude -p stream-json │ agy json │ ACP sessions      │
│     ├─ local: llama.cpp (llama-swap optional) │ Ollama (coexist allow-list, keep_alive:0)   │
│     └─ deterministic tools                                                                  │
│  Verifier ladder L0 structure ► L1 criteria ► L2 reproduce/tests ► L3 cross-family ► L4 human│
│  Knowledge: memory_items (+FTS5, evidence, audit) │ skills store (manifests, promotion)     │
│  Journal (SQLite WAL, versioned migrations) + DPAPI artifacts + git for code/docs           │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
        Messages catalogue (plain language) used by every UI · Budget ledger · Event bus = journal tail
```

Principles:
- **Still a single core process.** The dispatcher becomes a loop, not a daemon: a tray or foreground process that exits when the UI closes. That keeps the "no background work without consent" rule.
- **Concurrency comes from leases, not workers.** A cloud task and a GPU task can run in parallel. Two GPU-exclusive tasks cannot.
- **Native agents run in agentic mode inside a worktree.** The artifact is a diff plus test output, which can be verified. Text-only "oracle" calls remain for questions.

---

## 9. Proposed UI and user-friendliness (priority area)

**Findings in brief.** Two independent UX passes were run; the second challenged the first.
- **No conversation.** Vessel's `/follow` carries one prior exchange, only after `/accept`; the Desk has no follow-up at all (`vessel.py:183-189`).
- **The question is never shown again** (finding 17).
- **No timer or streaming.** The Desk only says "Working in the foreground…" (`desk.py:582`).
- **Raw codes everywhere.** Only 8 of 117 user-visible codes have friendly text (`vessel.py:35-44`). The rest are rendered with underscores replaced by spaces, e.g. "private inference isolation unverified".
- **Approval rituals train users to click through.** A fresh 4-digit code is required for accept, cancel and resume (`vessel_editor.py:131-140, 249-259`).
- **Too many steps.** A cloud answer takes about 10 clicks in the Desk and 6 actions in Vessel.
- **Keyboard and screen readers are poorly served:** no focus ring, no DPI awareness.
- **The resource panel is hard-coded** to `'gemma'` (`desk.py:636`).

**Preserve:**
- The Desk's cloud dialog. It shows the exact composed payload, defaults to "Go back" and is single-use (`desk.py:81-116`, tested).
- Accept is bound to the hash of the artifact that was actually opened (`review.py`).
- The honest label "Accepted by a person. Factual accuracy was not tested."
- Dispatch runs off the Tk thread.
- The offline "Try an example" path.

### The root cause is policy, not widgets (both UX passes agree)

A friendly UI needs a friendly path through the policy:

1. **Default mode.** The default `balanced` mode advertises cloud first, but class `general` silently forbids it. **REC:** make the default `local`, honestly labelled. Show three choices: Private (this PC), Balanced and Best.
2. **Per-provider consent.** Replace `--class public --included X` on every run with **stored, revocable consent per provider** in the existing `approvals` table, with a 30-day expiry. Add a **per-thread "Shareable with cloud" toggle**, off by default.
   - **Safety kept:** the class gate, sensitive-input screening, the provider allow-list, `automatic_spend = 0`, and never paying.
   - **Safety lost:** a human looking at the payload before every single send. Mitigations: a destination chip on every message, and a payload preview on the first send of each thread. **This needs the owner's explicit decision.**
3. **Coexistence allow-list.** Let known small models (qwen3guard, nomic-embed) stay resident without blocking. Send `keep_alive: 0` on Omega's own Ollama calls.
4. **GPU busy is a choice, not a dead end.** Offer Wait (the dispatcher re-checks), Ask *Provider* (names the bytes and destination), or Save for later.
5. **Ratings instead of a gate for follow-ups.** The answer is visible at `structure_passed` and follow-ups are allowed on answers that have not been rated. A thumbs-up gives L4 acceptance; a thumbs-down marks the answer failed and offers another provider. COMPLETED still requires the verification ladder (§12). **This needs the owner's decision.**

### UI technology comparison

| Option | Dev effort | Accessibility | Async/stream | Packaging | Deps | Fit with stdlib core | Verdict |
|---|---|---|---|---|---|---|---|
| Tkinter (current Desk) | exists | poor–fair | threads + `after` polling | none | 0 | excellent | **Freeze** after 3 fixes |
| WinUI 3 / WPF | high (C#) | best (UIA) | excellent | MSIX/.NET | .NET | CLI JSON only | Only if a native installer is required |
| Tauri | med-high | good | good | small; Rust toolchain | Rust+npm | sidecar | Too many stacks |
| Electron | medium | good | good | 150 MB+ | Node | sidecar | Heavy |
| **stdlib `http.server` + SSE in Edge `--app`** (or WebView2) | medium | good (browser UIA) | good (SSE) | nothing new on Win11 | **0** | excellent (same process) | **Recommended primary UI** |
| prompt_toolkit (Vessel) | exists | weak for screen readers, strong keyboard | possible (asyncio), unused | vendored | 2 wheels | good | **Keep** for power users; move dispatch off the main thread |
| Textual | medium | weak for screen readers | native async | pip | several | good | Later, if Vessel outgrows prompt_toolkit |

**Recommendation:** **improve the core, then progressively replace the Desk.**
- Make three Tk fixes now and freeze it: use the shared message catalogue, restore the focus ring at `desk.py:35,42`, and add a DPI-awareness call.
- Build the web UI as the primary surface.
- Keep Vessel and the CLI.

Required web security:
- Bind to `127.0.0.1` on a random port.
- A per-launch token in a cookie.
- Reject any `Host` header that is not loopback (DNS rebinding) and any foreign `Origin`.
- Allow-list the endpoints.

**Streaming:** stream *events and phase* first. Raw tokens should not be streamed until per-chunk secret screening exists, because otherwise text would be shown before the secret check runs (`windows_jobs.py:101-128` buffers until exit).

### Wireframes

```
FIRST RUN ─────────────────────────────────────────────────────────── Step 2 of 3
  Where may your questions go?
  [x] This PC (Gemma · private · free)                         always on
  [ ] Gemini  sends text to Google · your included plan        [What is sent?]
  [ ] Codex   sends text to OpenAI · your included plan        [What is sent?]
  [ ] Claude  sends text to Anthropic · your included plan     [What is sent?]
  Omega never pays for usage. Change any time in Settings.  [ Back ] [ Continue ▸ ]
```
```
MAIN ─────────────────────────────────────────────────────────────────────────────────────
┌ Threads ─────────┐┌ Trip budget ──────────────── [Shareable: off] ┐┌ Activity ───────────┐
│ + New     Ctrl+N ││ You: how much does…                            ││ GPU ▓▓▓▓░ 0.7/16 GiB│
│ ! Needs you (1)  ││ Omega · This PC · Gemma · 0:41 · UNRATED       ││ Loaded: other model │
│ ● Trip budget    ││   The total is…                                ││   (not Omega) [why] │
│   Email draft    ││   [👍 Good] [👎 Ask another] [Evidence ▾]      ││ RAM 18.5 GiB free   │
│   Repo refactor ⏳││ You: and in euros?                             ││ Routes              │
│                  ││ Omega · Queued · rechecking in 9 s  [Cancel]   ││  gemma  waiting GPU │
│ Search… Ctrl+K   │├────────────────────────────────────────────────┤│  codex  allowed     │
│                  ││ Ask anything…              1,204 / 16,000 B    ││  claude not allowed │
│                  ││ (•)Private ( )Balanced ( )Best  📎Attach [Send⏎]││ 14:02 queued (GPU)  │
└──────────────────┘└────────────────────────────────────────────────┘└─────────────────────┘
```
```
GPU BUSY CARD ─────────────────────────────────────────────────────────────
  ⚠ Another AI model is loaded on your graphics card. Omega won't unload it.
  [ Wait and send automatically ]  rechecks every 15 s · stays on this PC
  [ Ask Gemini instead ]           sends 1,204 bytes to Google · included plan
  [ Save for later ]               appears in Queue
  Details ▾ (code: existing_residency)                     Esc = Save for later
```
```
APPROVAL (first cloud send in a thread) ─────────────────────────────
  Send to Codex (OpenAI) — 1,204 bytes leave this PC
  Includes: this message + 2 earlier turns            [view all ▾]
  ┌───────────────────────────────────────────────────────────────┐
  │ <exact composed prompt, read-only, scrollable>                │
  └───────────────────────────────────────────────────────────────┘
  Quota / overage state: UNKNOWN — Omega cannot check this.
                                         [Cancel (Esc)]  [Send once]
```
```
TASK TIMELINE (multi-agent) ───────────────────────────────────────────────────────
  Task 3f2a91c4 · "Refactor notes"          Elapsed 6:12 / budget 30:00  [Stop]
  Planner  ██ plan v1 (claude) ✓ criteria: 4 tests, no API change
  Builder        ████████████ codex · worktree wt/3f2a · diff +84 −12
  Reviewer                   ██████ gemini (different family) · 2 comments → builder
  Verifier                          ███ tests 4/4 ✓ · lint ✓ · criteria 4/4 ✓
  You                                   ▸ Review diff  [Accept] [Request changes]
  ▸ 14:05:31 attempt.finished codex RATE_LIMITED "Too many requests — retried in 8 s"
```
```
EVIDENCE ─────────────────────────────────────────────────────────
  Asked     "Give me three names…"   [show full]
  Route     Codex / gpt-6.3-astra · effort high · 41 s · 1 retry
  L0 ✓ structure  L1 ✓ criteria (3/3)  L2 – n/a  L3 ✓ claude agreed  L4 ☐ you
  Artifact  sha256 9f3e…  Timeline ▸   Decision [Accept] [Reject + note]
```
```
SETTINGS · CONSENT ──────────────────────────────────────────────────
  Service   Status       Allowed until  Last used
  Gemini    ● available  2027-01-13     today      [Revoke]
  Codex     ○ not found outside Codex app —         [Fix path]
  Claude    ● available  not allowed    —          [Allow…]
  Ollama (shared)  Off — lets Omega use models loaded elsewhere   [Enable]
  Advanced ▸ all modes · effort · models · time limits · coexist list
```
**Keyboard shortcuts:**

| Key | Action |
|---|---|
| Enter | Send |
| Shift+Enter | New line |
| Ctrl+N | New thread |
| Ctrl+K | Search |
| Ctrl+. | Stop |
| Alt+↑ / Alt+↓ | Previous / next thread |
| Ctrl+D | Details |
| F6 | Cycle regions |
| Esc | Close card |

### Plain-language message catalogue

There are 117 user-visible codes. The second UX agent drafted a full drop-in table at `C:\Users\benzaitsue\AppData\Local\Temp\claude\s\846426597032\scratchpad\ux2\messages.py`; its self-check passes. **That location is temporary**: copy it into `omega/messages.py` in Phase 1. Sample:

| Code | What happened | Button |
|---|---|---|
| existing_residency | Another AI model is loaded on your graphics card. | See options |
| public_only | Cloud services need text you marked as shareable. | Mark shareable |
| included_usage_unconfirmed | You have not allowed this cloud service yet. | Allow service |
| private_inference_isolation_unverified | Private text can only use built-in tools, not AI. | Mark as general |
| local_context_budget | Too long for the local model. | Shorten or use cloud |
| sensitive_output | Answer looked like it held a secret; it is hidden. | Review safely |
| QUOTA_EXHAUSTED | Your plan limit for this service is used up. | Use another service |
| RECOVERY_REQUIRED | Interrupted; Omega cannot tell whether it finished. | Check and fix |
| worker_busy | Another Omega window is already running a request. | Show it |

### Accessibility acceptance

| Requirement | How it is tested |
|---|---|
| Every action reachable by keyboard; F6 region cycle | Automated tab-walk |
| Visible focus ring, at least 3:1 contrast | Automated |
| Chat log `role=log aria-live=polite`; status `role=status`; cards `role=alertdialog` | Automated check that these attributes are present |
| Button labels name the destination | Automated check of labels |
| Usable at 200% zoom and 320 px reflow | Automated |
| `prefers-reduced-motion` respected | Automated |
| Every error rendered through the catalogue | Unit test that greps for `Blocked(` literals |
| Narrator reads the queued → running → answered sequence | **Manual** |

Playwright and axe-core would be new installs, which require the owner's approval. The stdlib fallback is `http.client` plus `html.parser` checks for the required attributes.

---

## 10. Multi-agent orchestration design

**When multiple agents help:**
- When the output can be checked against something objective: tests, schemas, diffs.
- When work splits into **disjoint file ownership**.
- When an **independent reviewer from a different model family** examines an artifact.
- For research fan-out with a single synthesiser.

**When they waste resources:**
- Small tasks: the delegation round-trip costs more than the work.
- Tightly sequential reasoning.
- "Voting" among copies of the same model.
- Agents debating without evidence.
- Two writers on the same files.

**Roles.** A role is a contract (inputs, outputs, allowed tools), not a persona.

| Role | Output (schema-checked) | Typical route |
|---|---|---|
| Planner | `plan.json`: steps, owners, file sets, **acceptance criteria**, budget | Strong reasoning model |
| Researcher | `findings.md` plus a source list | Web-capable cloud route (agy) |
| Builder | diff in its own worktree, plus a test log | Codex or Claude agentic mode; local Gemma for small edits |
| Reviewer | comments as `{file, line, severity, claim, evidence}` | **Different family** from the builder |
| Verifier | L0–L3 results against the stored criteria | Deterministic first; LLM judge only for rubric criteria |

**Data model** (migration 003):
- `tasks` gains `parent_id`, `role` and `budget_json`.
- `task_edges(from_id, to_id, kind)` holds dependencies.
- `worktrees(task_id, path, base_commit, owner, files_glob)` records ownership.
- A `steps` table gives step-level durable checkpoints, so finished steps are never re-run.

**Rules:**
1. **Bounded delegation.** Depth at most 2, fan-out at most 3. Each child takes a slice of its parent's budget (time, quota units, tokens). The ledger refuses to overspend.
2. **Controlled ownership.** A builder may only write inside its worktree and its declared file globs. The merge is one deterministic step, run by the coordinator after verification. A conflict sends the task back to the planner.
3. **Cross-provider handoff** carries `{objective, criteria, plan step, diff so far, reviewer comments}`, never raw sessions. The receiving agent starts fresh from that package (the "portable request" idea in master plan §3, made richer).
4. **Disagreement resolution:**
   1. Evidence beats votes. Ask whether the test passes and whether the claim is reproducible.
   2. If the dispute is factual, the verifier runs a check.
   3. If it is a judgement call, both positions with their evidence go to the human, shown side by side in the UI.
   4. Majority voting is used only as a tie-breaker among *different* model families, and is recorded as such.
5. **Context preservation:** the plan and criteria are stored artifacts. Each agent gets the smallest slice it needs, not the whole thread.

**Wiring through native agents.**
- **Codex:** `codex exec --json` now. Fix the PATH issue by discovering `~/.codex/.sandbox-bin/codex.exe` *read-only*, or by asking the owner where it is.
- **Claude:** `claude -p --output-format stream-json`, with a worktree `--add-dir` and a permission allow-list instead of `--tools ''`.
- **agy:** JSON output.
- **Later:** ACP for all three.

---

## 11. Memory, learning, routing and skills

### Memory strategy

| Category | Authority | Writer | Gate | Retrieval |
|---|---|---|---|---|
| Working | `memory_items` kind=working, scoped to one task, deleted at the end | controller | none | direct |
| Episodic | existing `events`, `attempts` and `verifications` tables | controller only | none (facts about runs) | FTS over derived summaries |
| Semantic / facts | `memory_items`, exported to Markdown once approved | anyone may *propose* | proposed → evidence-linked → human-approved | FTS5 |
| Procedural | skill store (below) | human-approved | skill promotion | registry |
| Project knowledge | Markdown in the project's git repository | proposal plus human commit | same gate; `project_id` required | FTS5 with a project filter |
| Preferences | Obsidian vault (**put it under git**) mirrored to rows | human only | approval required | FTS5 |
| Lessons | `memory_items` kind=lesson, generated from failed or verified tasks | controller *proposes* | at least one verification row as evidence, plus a human; expires after 30 days | FTS5 |

**Rules:**
- **Proposed items are never returned by default.** They are labelled "unverified" when explicitly requested.
- **Contradictions:** only one approved fact is allowed per `(scope, subject_key)`, enforced by a unique index. A new fact must supersede the old one in the same transaction.
- **Deletion** is a tombstone. The text, the FTS row and any embedding are purged; the audit row keeps only the hash.
- **Scope** is set by the controller from the task's project, never by the model, so knowledge cannot leak across projects.
- **Retrieval:** FTS5 BM25 first. Add embeddings only if a fixed 30-question recall test falls below 0.9 recall@5. If so, reuse the obsidian-brain `nomic-embed-text` model already present.

**Existing infrastructure to reuse:**
- The Obsidian vault at `Documents\ObsidianVault`: 7 notes, indexed, not under git.
- Claude auto-memory: 29 files across 5 projects.
- The Hermes `state.db`, which has FTS5.
- SQLite 3.53.4 with FTS5 working.

The proposed DDL (`migrations/002_memory.sql`) is below. A trigger refuses approval unless an evidence row exists.
```sql
CREATE TABLE memory_items(id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN('working','semantic','project','preference','lesson')),
 scope TEXT NOT NULL, subject_key TEXT NOT NULL, body TEXT NOT NULL, body_hash TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN('proposed','evidence_linked','approved','superseded','rejected','deleted')),
 data_class TEXT NOT NULL DEFAULT 'general' CHECK(data_class IN('general','private')),
 proposed_by TEXT NOT NULL, approval_id TEXT REFERENCES approvals(id), superseded_by TEXT REFERENCES memory_items(id),
 valid_from TEXT, valid_to TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT,
 CHECK(state<>'approved' OR approval_id IS NOT NULL));
CREATE UNIQUE INDEX one_live_fact ON memory_items(scope,subject_key) WHERE state='approved';
CREATE TABLE memory_evidence(memory_id TEXT NOT NULL REFERENCES memory_items(id), evidence_type TEXT NOT NULL,
 evidence_ref TEXT NOT NULL, PRIMARY KEY(memory_id,evidence_type,evidence_ref));
CREATE TABLE memory_audit(id INTEGER PRIMARY KEY, memory_id TEXT NOT NULL, action TEXT NOT NULL, actor TEXT NOT NULL, prior_hash TEXT, at TEXT NOT NULL);
CREATE VIRTUAL TABLE memory_fts USING fts5(body, subject_key, content='memory_items', content_rowid='rowid');
-- + insert/update/delete sync triggers, + BEFORE UPDATE trigger: approved requires memory_evidence row
```
`valid_from` and `valid_to` add Graphiti-style bitemporal validity (a fact's validity period is recorded separately from when it was stored), without a graph database. Because memory content is personal, store `body` as a DPAPI artifact reference if the master plan's privacy rule ("content out of metadata") is to hold. **That is a decision Codex should make explicitly.**

### Skills

**OBS: inventory.**
- 138 entries, 134 distinct documents.
- About 31 look portable; about 55 depend on a specific agent harness; about 65 need extra software (Blender 25, node 23). These are text-pattern estimates, not tests.
- 2 identical triples (doomscroll and treg in three places) and 3 same-name pairs with different content (humanizer, pdf, computer-use).
- 145 plugin skills under `~/.claude/plugins` are invisible to Omega.
- 1 isolated skill (`red-team-recon`) is exposed (finding 5).

**REC: one canonical store** at `~/Omega/skills/<name>/<semver>/`, kept in git.
- **Manifest** `omega-skill.toml` with these fields:
  - `requires.executables`, `requires.mcp` (exact `mcp__` names) and `requires.harness_features`.
  - `portability`, `side_effects`, `data_class`.
  - `content_hash`, a hash of the whole folder rather than SKILL.md alone.
- **Exposure:** each harness gets a junction or a generated stub, never a copy. Whether each loader follows junctions is **UNV** and must be tested per harness.
- **Promotion:** `discovered → quarantined | candidate → evaluated(harness) → approved(harness, version) → exposed → deprecated`. Any change to the content hash sends the skill back to `candidate`.
- **Eval gate:**
  1. Static checks.
  2. 3–5 golden prompts with deterministic checkers.
  3. A paired run against the same prompts without the skill, in the gstack style.
  4. A human approval row.

### Model routing and benchmarks

**OBS: the default path is llama.cpp + Gemma only.**
- `omega run "x"` uses mode balanced and class general.
- codex, claude and agy are refused as `public_only` (`policy.py:29`); ollama is refused as `shared_service_not_selected` (`policy.py:31`).
- The mode's effort reaches llama.cpp only when the model is qwen4 (`llamacpp.py:11`). All eight modes therefore produce the same command by default.

**REC: router design.**

1. **Classify the task deterministically first.** Classes: `code_edit`, `code_review`, `summarize_long`, `extract_structured`, `plan`, `research_web`, `win_ops`, `chat_short`. Signals: length, code fences or diffs, JSON-schema expectations, URLs, recency words. Record the class in the measurements table, not the mode.
2. **Apply hard filters (kept from today):** privacy class and consent, offline mode, pool health, model presence, **context fit** (the task's estimated tokens must not exceed the tested context), and `research_web` is cloud-only.
3. **Score** each remaining candidate:
   ```
   score = P(accept | class, route) − λ_lat·E[latency] − λ_quota·cost(pool) − λ_queue·wait
   ```
   P(accept) is a Beta posterior seeded weakly (prior counts capped at 10) from the eval suite and updated only by **verified** outcomes. Explore by Thompson sampling, only among candidates close to the best.
4. **Quota pools:** `remaining_estimate`, `reset_at`, `concurrency`, and `reserved_for_interactive`, which reserves for example 20% of the Claude pool for the owner's own sessions. Never fall back to a candidate in the same failed pool.
5. **Store the fallback chain per task**, for auditability.

**REC: evaluation framework.**

- **Suite:** 48 tasks, 6 per class, frozen in `tests/eval/` and hashed. Each task has a short (about 2K tokens) and a long (about 24K tokens) variant. Content is public or synthetic.
- **Graders, in order:**
  1. Deterministic checks: tests pass, JSON schema, field F1, sandboxed PowerShell end state, required-fact checklists.
  2. A rubric judge from **a third model family**, with outputs anonymised and both A/B orders run. Count a result only when both orders agree.
  3. A human spot-check of at least 10%, plus every case where the judge and the deterministic checks disagree.
- **Recorded per run:** model and engine fingerprint, context, KV type, cold or warm start, time to first token, total time, tokens, retries, queue wait, per-PID VRAM (`nvidia-smi --query-compute-apps`) and quota units.
- **Statistics:** detecting a 15-point difference in pass rate needs about 85 or more paired items, so per-class results are **exploratory**. Report medians, worst cases and Wilson intervals.
- **Runner:** Inspect AI, which is pure Python and MIT-licensed (a new dependency that needs approval). Fallback: a small runner that uses Omega's own adapters.
- **No benchmark results are claimed in this review.**

**Local context budgets.** These are **estimates to measure**, not facts:

| Model | Suggested context |
|---|---|
| gpt-oss:20b | 16–32K fits in VRAM (about 0.75 GiB KV at 32K) |
| qwen3:30b | 16–32K with `-ctk/-ctv q8_0 -fa on` |
| Gemma QAT | 16K proven (73 tok/s log); 32K to measure |
| qwen4 | measure first |

Replace the byte cap with a token budget: `ctx − n_predict − margin`.

---

## 12. Verification engineering strategy

**Problem:** an agent that says "done" is not evidence. Today Omega can recompute deterministic results, but a refusal can still be marked COMPLETED (probe E3).

**The verification ladder:**

| Level | Name | What proves it | Example |
|---|---|---|---|
| L0 | Structurally valid | Parser or schema accepts the output | JSON parses |
| L1 | Meets criteria | Checks stored **at creation** (`criteria_json`, hashed into the policy snapshot) | Required keys, regex, length, "no refusal" detector |
| L2 | Reproducible | Deterministic recomputation, or the tests in the worktree pass when re-run by the verifier, not by the builder | `pytest` exit 0 in a clean checkout of the diff |
| L3 | Independently verified | A different adapter **and model family** checks against the criteria without seeing the builder's reasoning | Gemini reviews a Codex diff |
| L4 | Human-approved | The owner *opened* the exact `artifact_hash` and approved it | Thumbs-up in the UI |

**Telling the four kinds of answer apart.** Each kind of answer has a fixed label:

| Kind of answer | Highest level reached | UI label |
|---|---|---|
| Structurally valid | L0 | "format ok" |
| Reproducible calculation | L2 | "recomputed ✓" |
| Independently verified | L3 | "checked by X" |
| Human-approved opinion | L4 only | "your call" |

Each task gets a `required_level`, set by the planner and capped by the task class. A trigger refuses `status='COMPLETED'` unless a `verifications` row exists with `level ≥ required_level` and an `artifact_hash` equal to the latest checkpoint's.

**Schema changes:**
- `verifications` gains `level`, `criteria_hash`, `artifact_hash`, `verifier_adapter`, `verifier_model` and `detail_ref`.
- `tasks` gains `criteria_json`, `criteria_hash` and `required_level`.
- New table `regression_cases(id, tool, input_hash, expected_hash)`, run by `doctor`.
- New table `test_runs(at, python, sqlite, code_manifest_hash, passed, failed, errors, skipped)`, written to `logs/`.

**When verification fails:**
1. Record the failure.
2. Propose a *lesson* (memory, in the proposed state).
3. Send the task back to the builder with the verifier's evidence, once, within budget.
4. If it fails again, escalate to the human with a side-by-side comparison.

Never retry silently, and never downgrade `required_level`.

**Preventing false completion claims:**
- `verify --accept` from the CLI must require an `--opened <artifact_hash>` argument that matches the checkpoint, as the Desk already does.
- A refusal detector at L1.
- Measurements count success only at the task's required level.

---

## 13. Resource scheduling recommendations

**OBS: today.** `ollama ps` shows a protected 18 GB model resident (23% CPU / 77% GPU). The GPU has 16,380 MiB, of which 757 MiB are free. Omega correctly refuses to compete.

**REC: lease model.**

| Lease | Capacity | Holders |
|---|---|---|
| `gpu.exclusive` | 1 | Local LLM of 8 GB or more, renders, Open-Jev; an **external** user of 2 GB or more (a render or a foreign Ollama model) counts as an implicit holder |
| `gpu.shared_mib` | free VRAM minus 1 GiB reserve | Allow-listed small models (qwen3guard, embeddings) |
| `pool:anthropic` / `pool:openai` / `pool:google` / `pool:local` | 1 / 1 / 2 / 1 (initial) | Adapters |
| `cpu.heavy` | 1 | CPU inference, ffmpeg |

**Rules:**
- **Deadlock avoidance:** acquire leases in a fixed order (gpu, then pool, then cpu), all or none.
- **Lease lifetime:** each lease has a heartbeat and an owner process stamp, and expires after `attempt_seconds` plus a grace period.
- **Cloud tasks** take only a pool lease, so they run alongside local GPU work.
- **Never evict.** Wait with backoff. Mark Omega's own local leases *preemptible*: a render starting, or the owner's foreground activity, cancels the task and requeues it, and that does **not** count as uncertain.
- **Process priority:** local inference runs at below-normal priority with `-t` at most physical cores minus 2. The i5-12400F has 6 cores, so `-t 4`, which is the current value.
- **Fit headroom:** set `--fit-target` above the kill threshold, for example fit at 1,800 MiB and kill below 600, so normal VRAM drift does not abort runs.
- **Quota exhaustion** sets the pool's capacity to 0 until `reset_at`; queued tasks re-route along their stored fallback chain.
- **Offline:** if a network probe fails, enter a degraded mode. Route local-eligible classes locally and queue `research_web`.
- **Config:** relax `config.py:10` (`max_workers == 1`) to "one per lease capacity". This is a deliberate change that needs the owner's approval.
- **Optional:** llama-swap enforces the matrix of models allowed together for the llama.cpp path mechanically. Never let it and Ollama share GPU ownership without one of them being given the `gpu.exclusive` lease.

---

## 14. Specialist subagent findings and disagreements

**Method.** Five specialists worked independently and in parallel, each given only the brief and the code. Their areas were UX, testing and verification, open-source research, skills and memory, and routing and resources. I did the architecture and orchestration review myself.

**Second round.** This was partial, and the reason should be stated plainly.
- A **second UX agent challenged the first UX report**. The owner asked during the review for extra focus on UI.
- I **cross-examined every load-bearing claim** against the code or by re-running probes. I confirmed: the red-team skill row in the DB; F4 and F8 from the routing review; `vessel.py:79-82` and `desk.py:34-35`; and probes p_a, p_d and p_e.
- A full all-against-all challenge between specialists was **not** run. An independent cross-*provider* review (Codex, Gemini or local GPT-OSS) was not run either, because the brief forbids paid inference and substantial GPU load. Codex's counter-review of this document is that cross-provider check.

**Disagreements and how they were resolved:**

| Topic | Position A | Position B | Resolution and evidence |
|---|---|---|---|
| Tk Desk | UX-1: polish Tk in Phase 1, replace later | UX-2: polishing is mostly wasted work; make 3 portable fixes and freeze | **B.** Only the message catalogue, focus ring and DPI call carry over to a web UI. |
| Acceptance gate | Testing: harden the gate (require the answer to be opened, plus a ladder) | UX-2: replace the gate with thumbs; allow follow-ups on unrated answers | **Both.** Follow-ups on answers that were not rejected, but COMPLETED still needs `required_level`. Thumbs = L4. **Owner decides.** |
| Streaming | UX-1: stream output | UX-2: raw tokens would show text before the secret screen runs | **B.** Stream events now; stream tokens only after per-chunk screening exists. |
| Per-send cloud confirmation | Codex's design: confirm every send | UX-2: stored, revocable consent | **Stored consent plus a first-send-per-thread preview.** This loses a per-send human check, so the **owner decides.** |
| Effect model for cloud | Codex: all cloud failures are opaque, so RECOVERY_REQUIRED | Lead: tools are disabled, so calls are read-only remotely and safe to retry once | **Lead**, for tool-less calls only. Agentic worktree calls stay opaque until the diff is reconciled. |
| Local VRAM gate | Codex: fixed MiB thresholds | Routing: reality is "exclusive GPU"; check for other compute processes plus a coexistence allow-list | **Routing.** The MiB thresholds encode exclusivity indirectly and block on small resident models. |
| Embeddings | — | Memory agent: FTS5 first; embeddings only if recall falls below 0.9 | **Agreed.** At 7 notes and 29 memory files, embeddings are not justified yet. |
| Web UI vs Tk security | — | A localhost server adds an attack surface (DNS rebinding, CSRF) | **Accept the web UI** with a token, Host and Origin checks, a random port and loopback binding, all tested (Phase 2 acceptance). |

---

## 15. Top 30 improvements

Impact (I), effort (E) and risk (R) are rated H, M or L.

| # | Improvement | I | E | R |
|---|---|---|---|---|
| 1 | `git init` the project; drop source "backups"; commit test-run logs | H | L | L |
| 2 | Versioned migrations (`schema_versions` with one row per file, never rewrite an applied one) | H | L | M |
| 3 | Keep sensitive-output answers in the encrypted store and flag them; never make them uncertain | H | L | L |
| 4 | Classify only structured error fields and stderr; `\b429\b`; cap retry-after at 3,600 s; expire BILLING and AUTH states | H | L | L |
| 5 | Quarantine protected skills (configurable deny patterns) and hide them from `skills --find` | H | L | L |
| 6 | Reconcile tasks stuck in VERIFYING; never raise on cancel-before-verify | H | L | L |
| 7 | `verify --accept` requires the opened artifact hash; add a refusal detector | H | L | L |
| 8 | Fix the `gone()` race (`GetExitCodeProcess` or a wait, then an empty-job check) | M | L | L |
| 9 | Ollama exit 75 maps to `existing_residency` | M | L | L |
| 10 | Record the model tag, digest, engine build and tokens on every attempt | M | L | L |
| 11 | Make environment-dependent tests skip with a reason; add classifier and secret-regex tables | M | L | L |
| 12 | Shared `omega/messages.py` catalogue (117 codes) used by every UI | H | L | L |
| 13 | Friendly defaults: mode `local`; three user-facing modes | H | L | L |
| 14 | Coexistence allow-list for small models; `keep_alive: 0` | H | L | L |
| 15 | Token-based local context budgets (16K, measured) instead of the 3,800-byte cap | H | M | M |
| 16 | Per-resource leases; cloud tasks run beside GPU tasks | H | M | M |
| 17 | Dispatcher loop that resumes waiting tasks | H | M | M |
| 18 | Web UI v1 (stdlib server, SSE events, Edge `--app`) | H | M | M |
| 19 | Threads plus attachments (`.txt`/`.md` as literal input, with a preview) | H | M | L |
| 20 | Stored, revocable per-provider consent plus a per-thread shareable toggle | H | M | M (owner decision) |
| 21 | Acceptance criteria at creation, plus the L0–L4 ladder and the COMPLETED trigger | H | M | L |
| 22 | Fix Codex discovery (read-only lookup of `.codex/.sandbox-bin`, or an owner-set path) | M | L | L |
| 23 | Structured adapters (`codex exec --json`, Claude `stream-json`, agy JSON) | H | M | M |
| 24 | Workspace tasks: agentic runs in git worktrees; the diff plus tests is the artifact | **H** | H | M |
| 25 | Task graph, roles, budget ledger, step checkpoints | H | H | M |
| 26 | Cross-family reviewer and verifier (L3) | H | M | L |
| 27 | Memory 4.2 tables, evidence gate, FTS5, deletion tests | H | M | L |
| 28 | 48-task eval suite plus measured Beta-prior routing | H | H | L |
| 29 | Canonical skill store, manifests, promotion states, eval gate | M | M | M |
| 30 | ACP client adapter (replaces the per-CLI adapters over time) | M | H | M |

---

## 16. Recommended implementation sequence

| Phase | Theme | Items | Why this order |
|---|---|---|---|
| **P0** | Hygiene | 1, 2, 11 | Every later change needs diffs, migrations and trustworthy tests |
| **P1** | Correctness, plus UI groundwork | 3–10, 12, 22 | Cheap, high-confidence fixes; the message catalogue unblocks every UI |
| **P2** | **Friendly path** (UI first) | 13–19 | Makes Omega usable every day; per the owner's request, ahead of new intelligence |
| **P3** | Consent and verification | 20, 21 | Needs owner decisions; makes completion trustworthy |
| **P4** | Real work | 23, 24, 26 | The architectural reversal: agentic worktrees with cross-family review |
| **P5** | Orchestration | 25 | Only once P4's artifacts can be verified |
| **P6** | Memory | 27 | Needs verified outcomes as evidence |
| **P7** | Measured routing and skills | 28, 29, 30 | Needs P4–P6 data |

---

## 17. Files expected to change in each phase

| Phase | Change | Add |
|---|---|---|
| P0 | `omega/database.py` (migration runner), `tests/__init__.py` (temp roots outside `state/`), `tests/test_adapters.py`, `tests/test_views.py` (skip-if-absent), `docs/BENCHMARKS.md` | `.git/`, `.gitignore` review, `migrations/` runner contract, `tests/test_migrations.py`, `tests/run_and_log.py` → `logs/test-runs.jsonl` |
| P1 | `omega/adapters/base.py`, `omega/health.py`, `omega/controller.py` (sensitive path, Ollama 75, model provenance, effect classes), `omega/recovery.py`, `omega/verification.py`, `omega/cli.py` (verify `--opened`), `omega/windows_jobs.py` (`gone`), `omega/tasks.py` (minimum prefix 8, orphan blobs), `omega/discovery.py` (Codex path, deny patterns, MCP regex), `omega/registry.py`, `omega/skill_catalog.py`, `omega/redaction.py`, `omega/vessel.py`, `omega/review.py`, `omega/desk.py:35,42,354` | `omega/messages.py`, `config/isolation.toml`, `tests/test_messages.py`, `tests/test_classify.py`, `tests/test_secrets.py`, `tests/test_recovery_verifying.py` |
| P2 | `config/omega.toml`, `config/modes.toml`, `config/resources.toml` (token budgets, coexist list, fit target), `omega/resources.py`, `omega/scheduler.py`, `omega/adapters/ollama.py`, `omega/adapters/llamacpp.py`, `omega/adapters/base.py`, `omega/config.py:10`, `omega/vessel.py` (dispatch off the main thread) | `omega/dispatcher.py`, `omega/web/server.py`, `omega/web/static/{index.html,app.js,app.css}`, `OmegaWeb.cmd`, `migrations/002_threads.sql`, `tests/test_web_security.py`, `tests/test_leases.py`, `tests/test_dispatcher.py`, `tests/test_threads.py` |
| P3 | `omega/policy.py`, `omega/controller.py:122`, `omega/verification.py`, `omega/tasks.py` | `migrations/003_verification.sql` (criteria, levels, trigger, regression cases, test_runs), `tests/test_consent.py`, `tests/test_ladder.py` |
| P4 | `omega/adapters/{claude,codex,antigravity}.py` (structured modes), `omega/policy.py` (workspace class), `omega/controller.py` | `omega/workspace.py` (worktrees, ownership), `omega/adapters/events.py` (JSONL/stream parsers), `tests/fixtures/*.jsonl` (recorded envelopes), `tests/test_workspace.py` |
| P5 | `omega/controller.py`, `omega/tasks.py` | `migrations/004_graph.sql` (parent, role, edges, steps, budget), `omega/planner.py`, `omega/ledger.py`, `tests/test_graph.py` |
| P6 | `omega/cli.py`, `omega/web/*` | `migrations/005_memory.sql`, `omega/memory.py`, `tests/test_memory.py` |
| P7 | `omega/routing.py`, `omega/registry.py`, `omega/discovery.py` | `tests/eval/` suite, `omega/evaluate.py`, `omega/skills_store.py`, `migrations/006_skills.sql`, `omega/adapters/acp.py` |

---

## 18. Acceptance tests for every phase

**P0 (hygiene):**
1. The full suite passes on a machine without `codex`, `llama-cli` or the Gemma weights. Environment-dependent tests are reported as *skipped* with a reason.
2. Every run appends a line to `logs/test-runs.jsonl` with the code-manifest hash.
3. A whitespace edit to `001` combined with a new `002` migration: the database opens and upgrades, and an old backup restores and upgrades.
4. `git log` shows the baseline commit.

**P1 (correctness and catalogue):**
1. A cloud answer containing `api_key = os.environ[...]` ends in VERIFYING and is flagged for review; it is never RECOVERY_REQUIRED.
2. A labelled secret table: 0 false negatives on GitHub, AWS, Stripe, JWT and PEM shapes, and at most 2% false positives on 100 harmless phrases.
3. A classify corpus of model-like text with a non-zero exit: no change to provider health. A retry-after of 99,999,999 is capped at 3,600. BILLING expires.
4. Crash after VERIFYING, then `recover`: deterministic tasks complete and the rest are flagged. Cancel at each of 4 boundaries: a defined state is reached and no exception propagates.
5. 50 real cancel cycles: 0 spurious `cleanup_uncertain`.
6. `skills --find recon` returns nothing; protected rows are stored as `protected`.
7. `verify --accept` without `--opened <hash>` is refused.
8. Every attempt row has a model or tag plus a digest or CLI version.
9. A grep test fails if any `Blocked('x')` literal is missing from `messages.py`.

**P2 (friendly path):**
1. With qwen3guard resident (simulated `ps`) and enough VRAM, a local task is admitted. With a foreign model of 2 GB or more resident, it waits.
2. A 12 KB prompt runs locally under a 16K-token budget. Over budget, the UI offers Shorten or Use cloud *before* sending.
3. A cloud task and a local GPU task run concurrently. Two GPU-exclusive tasks never do.
4. A waiting task resumes automatically within 2 poll intervals of admission becoming possible, without ever evicting anything.
5. Web: requests without the token get 403; a foreign Origin or non-loopback Host gets 403. The GPU-busy card appears for every resource code. The timer advances during a 60-second mock attempt. Every interactive element is reachable by Tab. Required ARIA roles are present. A reload restores threads and running state.
6. A nontechnical script: one action to an answer when the local route is admissible.

**P3 (consent and verification):**
1. A revoked or expired consent blocks the next send.
2. A non-shareable thread is never sent to cloud, even with consent.
3. The first send in a thread shows the exact payload.
4. COMPLETED is impossible below `required_level` (enforced by the trigger).
5. A refusal fails L1.
6. Deterministic tasks reach L2 automatically.

**P4 (workspace tasks):**
1. A builder writing outside its worktree or file globs is refused and logged.
2. A diff whose tests fail cannot reach COMPLETED.
3. The cross-family reviewer is never from the same family as the builder.
4. Recorded JSONL fixtures for each CLI parse to identical normalised events.
5. Killing the controller mid-run leaves the worktree intact and the task reconcilable.

**P5 (orchestration):**
1. Depth 3 and fan-out 4 are refused.
2. A child cannot overspend its parent's budget.
3. Finished steps are never re-executed after a crash.
4. Two builders with overlapping file globs are refused at planning time.

**P6 (memory):**
1. Proposed items are never returned by default.
2. Approval without evidence fails.
3. Zero cross-project leakage: a property test over 1,000 random scopes.
4. Deletion purges FTS, exports and embeddings.
5. Rebuilding from the authority gives identical results.
6. A recall@5 of 0.9 or better on the 30 fixed questions before embeddings are considered.

**P7 (routing and skills):**
1. The eval suite hash is frozen. Every result row has its fingerprints.
2. The router never picks a candidate in a failed pool.
3. Priors are capped at 10 pseudo-counts.
4. A changed skill hash is demoted to `candidate`.
5. A skill that loses to the no-skill baseline is not promoted.

---

## 19. Unverified assumptions and limits of this review

- **No live provider envelopes were captured.** The parsers and classifiers were judged against synthetic output only.
- **Not measured:** baseline VRAM on an idle GPU; the Ollama keep-alive value (`OLLAMA_KEEP_ALIVE`); Tk DPI behaviour at 150%; Narrator support.
- **Estimated, not measured:** the KV-cache sizes, which come from public architecture configs. The Gemma 4 and Qwen4 architectures are unknown.
- **Not tested per harness:** whether the agent loaders follow junctions.
- **Partly read:** the swarmcha.se report (100k of 143k characters). The three X posts could not be retrieved.
- **Text-pattern estimates:** skill portability counts.
- **Rerun by the reviewer:** probes p_a, p_d and p_e. Probes p_b, p_c, p_f, p_g and p_h are as reported by the testing agent.

---

## 20. Questions and challenges for Codex

1. Why were native agents stripped of all tools (`--tools ''`, read-only, plan mode)? Which of the owner's real tasks does a text-only oracle serve that a contained worktree run could not serve better and verify more strongly?
2. How was "100 tests pass" established, given that `test_cloud_commands` requires `codex` on PATH and `logs/` is empty? Please provide the run log.
3. Why does a successful answer flagged `sensitive_output` become an *uncertain external effect*, when the answer could be kept in the existing DPAPI store?
4. Why does `health.classify` see stdout at all on non-zero exits (`base.py:54`)? What prevents model text from changing provider state?
5. Why is there no migration path? How will 4.2 add tables without invalidating every database and backup?
6. Why does `recovery.reconcile` exclude `VERIFYING`?
7. `test_c06_unique_intent`: what duplicate execution can a key built from a fresh UUID prevent?
8. Is the `resource` column in `resource_leases` intended to be read? Why must a cloud task block local deterministic tools?
9. What concrete threat does the 3,800-byte local cap mitigate that a token budget would not?
10. How does the `existing_residency` rule work with the owner's documented always-resident `qwen3guard`?
11. Why does the 4-digit code apply to accept and cancel, which have no external effect? What data showed that per-send confirmation is needed rather than stored consent?
12. Why is the protected-skill rule limited to `'bugtrace' in tag` for models? What is the full isolation list?
13. Why is the code written in a dense, single-letter style, given that future maintainers are mainly LLM agents and human reviewers?
14. Is there a reason not to put the workspace under git? The backup folders contain source copies, which makes them a version-control substitute with no diffs.
15. Which decisions in this review do you dispute? Please cite the evidence: a test, a log or a measurement, not a principle.

---

## 21. Fixes applied (14 December 2026, same day)

The owner asked for the fixes to be applied. The plan is `docs/superpowers/plans/2026-12-14-review-fixes.md`, covering phases P0 and P1 (no policy changes).

**Starting point and evidence:**
- **Rollback snapshot:** `backups/pre-fixes-20261214T162205Z/`.
- **Git:** `git init` was run with **no commit**, because AGENTS.md forbids automatic commits. The owner should make the baseline commit.
- **Tests:** logged run `logs/test-runs.jsonl`: **124 ran, 0 failures, 0 errors, 0 skipped** (code hash `0fd01eda…`).
- **Live installation:** `omega doctor` exits 0 against the production journal.

| Finding (§5) | Fix | Proof |
|---|---|---|
| 2 No VCS or test logs | `git init`; `tests/run_and_log.py` | `logs/test-runs.jsonl` |
| 3 Secret-like answer discarded and sent to recovery | The answer is kept (DPAPI) and the `output.flagged_sensitive` event is shown in Vessel, CLI and proof | `test_recovery.test_cloud_model_recorded_and_secret_flagged`; probe p_a now ends in VERIFYING |
| 4 Model text drives provider health | Only stderr and structured error envelopes are classified; status codes need word boundaries; retry-after is capped at 3,600 s; every rejection expires after at most 1 h | `tests/test_classify.py` (7 tests) |
| 5 Red-team skill exposed | `config/isolation.toml` whole-word deny list; protected skills are stored as hashed ids with no name and are excluded from search; the live registry was refreshed | `test_registry.Isolation`; `skills --find recon` returns no matches |
| 6 Accept without opening | CLI `verify --accept` needs `--opened <hash>`; Vessel sends the hash of the answer it actually displayed; IDs need at least 4 characters | `test_cli.test_whole_approved_workflow` |
| 7 VERIFYING crash and cancel-before-verify | `recovery.finish_verifying` (errors are reported per task, never blocking); the controller catches `no_result_to_verify` | 3 new tests in `test_recovery` |
| 8 Migration hard-fail | Numbered migrations; each body and its version row commit in one transaction, with a re-check under the lock; the raw v1 checksum is still accepted; whitespace edits are tolerated | `tests/test_migrations.py` (6 tests) |
| 10 `gone()` race | `exited()` uses SYNCHRONIZE plus `WaitForSingleObject`; a job settle loop runs outside the write lock only | Probe p_f: 6 of 6 cancels released the lease |
| 13 Ollama refusal sent to recovery | Exit 75 maps to `existing_residency`, i.e. WAITING_RESOURCE | `test_classify` |
| 14 Provenance | `attempts.model` holds the provider model or local tag | `test_recovery` |
| 18 Desk focus and DPI | 2 px focus ring; DPI awareness | Existing Desk tests pass; **visual check at 150% not done** |
| 20 One-character IDs | `task_id_too_short` | Probe p_e |
| 22 MCP flag; Codex unreachable | `mcp__\w+` only; fallback to `~/.codex/.sandbox-bin/codex.exe` | `test_registry` |
| UX: raw reason codes | `omega/messages.py` (118 codes); Vessel and Desk fall back to it | `tests/test_messages.py` checks every `Blocked()` literal |
| Tests depend on this machine | Local-route tests fake llama.cpp; CLI tests skip with a reason per provider; temp roots moved out of `state/` | 0 skipped on this machine |

**Second review.** A fresh reviewer checked the first version of these fixes and found 1 blocker and 6 should-fix items. All were fixed before the final run:
- **Blocker:** migration atomicity.
- The secret screen had become weaker than the original. The test table now includes the reviewer's examples.
- The settle loop ran inside the write lock.
- One bad artifact could block recovery.
- Codex errors after `turn.started` were classified UNKNOWN.
- The sensitive flag was not shown to the user.
- Plus several nits.

**Known limits after this pass:**
- **Codex fallback:** `~/.codex/.sandbox-bin/codex.exe` is now the **live** Codex worker. It still needs per-run confirmation, but it is a copy the Codex app manages, and no live run through Omega has been made.
- **Secret screen:** it errs toward blocking. "Explain what password: means" is blocked again, as it was before. Secrets written as prose are still missed.
- **`--opened`:** this is a speed bump for agents, not a control, because `run` and `result` also return the hash.
- **Codex and agy error formats:** these are based on documentation and synthetic envelopes, not on captured real output.
- **Still open, by design:** global lease (D4), cloud failures treated as opaque (D3), the 3,800-byte local cap, the residency rule, per-run consent and the UI phases. They need either the owner's decisions (§9, §14) or later phases (P2+).
