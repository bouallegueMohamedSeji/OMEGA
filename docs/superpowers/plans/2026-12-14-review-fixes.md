# Omega review fixes (P0 + P1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the hygiene and correctness findings of `docs/CLAUDE_INDEPENDENT_REVIEW.md` (§15, items 1–12 and 22) without changing safety policy.

**Architecture:** Make small, local changes in the existing modules and keep the current layers. Add one new module, `omega/messages.py`. The migration runner moves from one file to a numbered list.

**Tech Stack:** Python 3.15 standard library, SQLite, `unittest`.

**Spec:** `docs/CLAUDE_INDEPENDENT_REVIEW.md` (§5, §12, §15–§18)

## Global Constraints
- No new dependencies. The project stays stdlib-only (`pyproject.toml: dependencies = []`).
- The live database must keep opening unchanged. The stored v1 checksum is the raw-bytes SHA-256.
- No change to who may send what where. The class gate, `included` confirmation, `automatic_spend = 0`, the never-evict rule and `max_workers = 1` stay as they are.
- No commits, installs or changes to scheduled tasks (AGENTS.md).
- Tests use temporary roots only and never touch `state/omega.db`.

## Review Focus
1. Existing DB opened after the migration change: it must open with no rewrite (Task 1 test).
2. A cloud answer containing secret-like text: it must be kept, flagged and left reviewable, and must never cause RECOVERY_REQUIRED (Task 3).
3. Model prose that mentions "429", "billing" or "timeout" with a non-zero exit: provider health must not change (Task 3).
4. A crash while VERIFYING: `recover` must finish deterministic tasks (Task 4).
5. `verify --accept` from the CLI or Vessel without the shown artifact hash: it must be refused (Task 5).

## Deferred: needs the owner's decision or a later phase
- Stored per-provider consent and follow-ups on unrated answers.
- Relaxing `max_workers` and per-resource leases.
- A web UI and a dispatcher loop.
- Token-based local context budgets and the coexistence allow-list.
- A `remote_readonly` effect class.
- Workspace (worktree) tasks.
- Memory, the eval suite and the skill store.

---

### Task 0: Rollback snapshot and VCS
- [ ] Copy `omega/ tests/ migrations/ config/ *.cmd *.ps1 pyproject.toml` to `backups/pre-fixes-<UTC>/`, the existing backup convention.
- [ ] Run `git init`. Do not commit: AGENTS.md forbids automatic commits, so the owner makes the baseline commit.

### Task 1: Versioned migrations (`omega/database.py`)
- `connect()` applies every `migrations/NNN_*.sql` in numeric order.
- An applied version is accepted if its stored checksum equals the raw SHA-256 **or** the SHA-256 of the whitespace-normalised SQL (`b' '.join(sql.split())`). Any other value raises `ValueError('schema version mismatch')`.
- A new version is executed, then recorded with the normalised checksum.
- Test file: `tests/test_migrations.py`.
  - `test_existing_db_opens`: a v1 row already stored with the raw checksum.
  - `test_whitespace_edit_opens`: copy `migrations/` into a temporary folder, add blank lines, connect.
  - `test_new_migration_applied_once`: a `002_test.sql` creating table `t` is applied and recorded, and a second connect does not re-run it.
  - `test_real_edit_rejected`.
- Reads migrations from `root/'migrations'` if that folder exists, else from `ROOT/'migrations'`, so tests can supply their own folder.

### Task 2: Test hygiene
- `tests/__init__.py`: create temporary roots with `TemporaryDirectory()` in the system temp folder instead of under `state/`.
- `tests/test_adapters.py::test_cloud_commands`: call `skipTest` with the reason for any adapter whose `executable(n)` is None.
- `tests/test_offline.py` / `test_routing.py` / `test_scheduler.py` (c03, p06, g06): patch `discovery.executable` and `discovery.weight` explicitly, so the tests no longer depend on the machine.
- Add `tests/run_and_log.py`. It runs discovery and appends `{at, python, sqlite, code_sha256, ran, failures, errors, skipped}` to `logs/test-runs.jsonl`.

### Task 3: Adapters and health (`adapters/base.py`, `health.py`, `controller.py`, `redaction.py`)
- **`normalize` no longer rejects sensitive output.** The text is returned. In `controller.attempt`, `looks_sensitive(result)` emits the event `output.flagged_sensitive` after the checkpoint and leaves the task in VERIFYING.
- **Non-zero exit:** classify `stderr` plus the structured JSON error fields only. Raw stdout is no longer appended.
- **`health.classify` patterns:** use `\b429\b`, `\b503\b`, and `\btimed out\b|\btimeout\b` only in stderr context, which is guaranteed by the bullet above.
- **Delays:** retry-after is capped at 3600 seconds. For rejections without retry-after (QUOTA, BILLING, AUTH, MODEL_UNAVAILABLE), `controller` passes `delay=3600`, so the block expires and the next attempt re-checks.
- **Ollama:** exit code 75 maps to `existing_residency` (in RESOURCE), i.e. WAITING_RESOURCE rather than uncertain.
- **`redaction.looks_sensitive`:**
  - Add token shapes: `ghp_|gho_|github_pat_`, `AKIA[0-9A-Z]{16}`, `sk_(live|test)_`, `xox[bp]-`, JWT `eyJ…\.eyJ…\.`, PEM.
  - Key/value pairs need a value of 8 or more characters that is not `os.environ`/`getenv`/`<…>`/`your…`.
  - Bearer needs a token of 16 or more characters.
- Tests:
  - `tests/test_classify.py`: a model-text corpus produces no health change; the cap is respected; agy billing-text with ERROR status expires.
  - `tests/test_secrets.py`: a labelled table with 0 false negatives on the token shapes and 0 false positives on 8 benign phrases.
  - Update `test_adapters.test_sensitive` to expect a returned answer.

### Task 4: Recovery and controller
- **`recovery.reconcile`:** for VERIFYING tasks whose latest attempt is gone and that have a checkpoint, call `verification.verify`. Deterministic tasks complete; text tasks stay VERIFYING, waiting for a human, and are reported as `awaiting_review`.
- **`controller.attempt`:** wrap the final `verification.verify` call. `Blocked('no_result_to_verify')` means the task was cancelled meanwhile; return the current status.
- **Model provenance:** `attempts.model` = provider model (`review.provider_model`) for cloud and the model tag for local.
- **`windows_jobs.gone`:** if `OpenProcess` succeeds and `GetExitCodeProcess` is not 259 (STILL_ACTIVE), treat the process as exited and fall through to the job-empty check. Poll the job-empty check for up to 2 seconds.
- Tests: `tests/test_recovery.py` adds `test_verifying_crash_reconciled` and `test_cancel_before_verify_no_raise`; `test_model_recorded`.

### Task 5: Acceptance requires the shown artifact
- **CLI:**
  - `verify --accept` requires `--opened SHA256` (at least 12 hex characters, a prefix of the latest checkpoint hash), otherwise `Blocked('open_this_answer_before_accepting')`.
  - The `result` and `run` outputs include `artifact_sha256`.
- **Vessel:** record `(id, hash)` whenever an answer is displayed (`run`/`resume` output, `/result`). `/accept` calls `review.accept_opened` with the stored pair.
- **`tasks.get`:** a minimum prefix of 4 characters (`task_id_too_short`).
- Tests: update `test_cli` lifecycle; `test_cli.test_accept_requires_opened`; the existing Vessel tests keep passing.

### Task 6: Registry isolation and discovery
- Add `config/isolation.toml` with `deny = ["bugtrace", "red-team", "redteam", "recon", "pentest", "exploit", "malware", "c2"]`.
- **`registry.collect`:**
  - A skill or model whose id matches a deny pattern gets eligibility `protected`.
  - A protected skill's name is replaced with `protected`.
  - `skill_catalog.lookup` excludes protected rows.
- **`discovery.skills`:** the MCP flag uses `mcp__` only.
- **`discovery.executable('codex')`:** fall back to `HOME/.codex/.sandbox-bin/codex.exe` if `which` fails. This is discovery only; live use stays unverified.
- Tests: `tests/test_registry.py::test_protected_skill_hidden` (synthetic rows); `test_codex_fallback` (patched paths).

### Task 7: Message catalogue and Desk accessibility
- Add `omega/messages.py` with `M` and `explain(code) -> (text, button, action)`, copied from the reviewed draft.
- `vessel.reason(code)` returns `messages.explain(code)[0]` for known codes. The Desk imports `reason`, so it is covered too.
- **Desk:**
  - Remove `highlightthickness=0` from the buttons and give them a 2 px focus highlight.
  - Call `ctypes.windll.shcore.SetProcessDpiAwareness(1)` inside `try`, before creating `Tk()`.
- Test `tests/test_messages.py`: every `Blocked('x')` literal and every reason literal in `controller.RESOURCE|REJECTED` exists in `M`, and every message is 12 words or fewer.

### Task 8: Verify and document
- [ ] Run `python -B tests/run_and_log.py`. Expected: 0 failures and 0 errors; skips listed with reasons.
- [ ] Re-run probes `p_a`, `p_c`, `p_d`, `p_e`. Expected: the fixed behaviour.
- [ ] Update `docs/BENCHMARKS.md` with the logged run and append a "Fixes applied" section to the review.
- [ ] A fresh reviewer subagent reviews the whole change.
