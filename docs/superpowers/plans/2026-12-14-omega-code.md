# omega code — terminal agent conductor · Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Typing `omega` in any folder opens a terminal agent like Claude Code or opencode. It reads, edits and runs things on this PC, through Claude, Codex, Gemini (agy) or a local model, behind one approval prompt, with undo for every turn, and every session journaled.

**Architecture:** Omega acts as a **conductor**: it drives the agent CLIs that are already installed through their structured protocols, and does not reimplement an agent:
- Claude: `claude -p --input-format stream-json --output-format stream-json`, which sends permission requests as `control_request can_use_tool`.
- Codex: `codex app-server` (JSON-RPC, with `item/*/requestApproval`).
- agy: `agy acp` (Agent Client Protocol, with `session/request_permission`).

Each protocol has an adapter that turns its messages into one normalized event stream. An approval broker answers permission requests from rules, or asks the user. Before each turn Omega takes a git shadow snapshot, so `/undo` works. The terminal UI is one client of the event stream; the web window can become another (copying opencode's core-plus-event-log split).

**Tech stack:** Python 3.15 stdlib, plus prompt_toolkit 3.0.53, which is already vendored in `.vessel-lib`. No new dependencies.

**Spec:** the owner's decisions on 14 December 2026:
- "Full access like Claude Code".
- "I want it to be like Claude Code / opencode / omp".
- "Be ambitious".

Supporting material:
- Research report summarized in §A below, with sources.
- `docs/CLAUDE_INDEPENDENT_REVIEW.md` §9 and §15.

## Global Constraints
- **Every engine process runs inside a Windows Job Object with kill-on-close.** No process may outlive its session (`omega/windows_jobs.py` pattern).
- **Engines are spawned as real executables with list arguments and no shell.** Resolve real `.exe` files, never `.cmd` shims. Session and resume IDs must match `^[A-Za-z0-9_-]{1,128}$`.
- **JSONL is split on `b"\n"` before decoding.** Never use `str.splitlines()`: it also splits on U+2028/2029.
- **Hard-deny paths always win, whatever the mode or rule**, including "full":
  - Omega's `state/` and `artifacts/`.
  - `~/.ssh`.
  - Credential stores.
  - Every path listed in `config/isolation.toml [paths] deny`, including the protected cybersecurity workspace.
- **"full" means the broker auto-approves; it never means the engine's own bypass flag.** Do not use `--dangerously-skip-permissions`, `bypassPermissions` or `dangerFullAccess` without approval routing. This keeps the hard-deny list enforceable.
- **The first run in a folder passes a trust gate.** It warns when the folder has hooks, `.mcp.json` or `.claude/settings*.json`. Until the folder is trusted, Claude runs with `--bare`.
- **A turn has limits:**
  - A wall-clock limit of 30 minutes by default, set in `config/omega.toml [code] turn_seconds`.
  - A tool-call limit.
  - Repeat detection: the same tool with the same input 3 times in a row interrupts the turn.
- **Journal only metadata:** event types, tool kinds, paths, exit codes and timings. Prompts and outputs go to DPAPI artifacts, as today. Raw stderr never goes into logs.
- **The live journal keeps opening.** Schema changes go only through `migrations/002_code.sql`, which `database.migrate` applies atomically.
- **Tests never spawn real engines.** They use the scripted fakes in `tests/fixtures/`. Real calls happen only in Task 0 and the final acceptance run, with the owner's consent.
- **The web-window rules still hold:**
  - Cloud sends from the web window still need review or session trust.
  - `omega code` is a separate, explicitly started interactive session in the user's own terminal. Being there counts as consent to use the chosen engine, which matches how Claude Code itself works.

## Review Focus
1. **An engine asks to edit or run something under a hard-deny path in "full" mode.** It must be denied, and the user must be told which rule denied it.
2. **The user presses Ctrl+C mid-turn.** The engine gets a protocol interrupt first and a process-tree kill after 5 s. No orphan processes remain (check the job is empty), and the turn is journaled as interrupted.
3. **`/undo` after a turn that edited files through a shell command** (not the engine's edit tool) restores them, inside a git repo. Outside git, Omega says so before the first edit.
4. **Engine quota runs out mid-session.** With `/engine auto`, the next turn moves to the next healthy engine with a handoff summary. Without auto, the user gets a one-line choice.
5. **An engine emits malformed JSON, or the stream stops without `result` or `turn/completed`.** The watchdog ends the turn cleanly. The UI never hangs.

---

## Phase 0 — Protocol spike (must pass before Phase 1)

### Task 0: Capture real protocol transcripts
**Files:**
- Create: `tests/fixtures/transcripts/{claude,codex,agy}-*.jsonl`
- Create: `docs/CODE_PROTOCOLS.md`

- [ ] For each engine, run 2 real turns in a throwaway folder `%TEMP%\omega-spike`, needing **about 6 real calls, with owner consent**:
  - (a) "create hello.txt containing hi", which must produce a write approval;
  - (b) "run `dir`", which must produce a command approval.
  Deny (b) once, then allow it. Record every frame, both inbound and outbound.
- [ ] Confirm each item marked UNVERIFIED in §A3: Claude `--permission-prompts` values and the stdio `can_use_tool` field names; `codex app-server generate-json-schema --out tests/fixtures/codex-schema`; the agy `session/request_permission` option IDs.
- [ ] Output: the transcripts above, which become the fixtures every later test replays; `CODE_PROTOCOLS.md` listing one frame example per event type. **Gate:** if an engine cannot route approvals to us, that engine is "read" or "edit-in-copy" only, and the plan records it.

## Phase 1 — Conductor core (all three cloud engines)

### Task 1: Streaming, contained processes
**Files:**
- Modify: `omega/windows_jobs.py` (add `spawn`)
- Test: `tests/test_windows_jobs.py`

**Interfaces:**
- Produces: `spawn(args, cwd, env) -> Proc`, where `Proc` has:
  - `.send(bytes)`;
  - `.lines()` (an iterator of complete `bytes` lines from stdout, split on `\n`);
  - `.interrupt_then_kill(grace=5)`;
  - `.close()`, which closes the job so the tree dies.
  Stderr goes to a bounded ring buffer (64 KiB) and is never logged.
- [ ] Tests:
  - A fixture child that spawns a grandchild is gone after `close()` (`empty(job)` returns True).
  - A line containing U+2028 comes back as one line.
  - A 50 MB stream keeps memory bounded.

### Task 2: Normalized events and three engine adapters
**Files:**
- Create: `omega/code/events.py`
- Create: `omega/code/engines/{__init__,claude,codex,acp}.py`
- Test: `tests/test_code_engines.py` (replays the Task 0 transcripts through `tests/fixtures/fake_engine.py`)

**Interfaces:**
- `events.py`: frozen dataclasses:
  - `Text(delta)`
  - `Thought(delta)`
  - `ToolCall(id, kind, title, input)`, where `kind` ∈ {read, edit, delete, move, search, execute, fetch, think, other}, using ACP's vocabulary
  - `ToolUpdate(id, status, output_tail)`
  - `Diff(path, old, new)`
  - `Approval(id, kind, title, paths, command, options)`, where `options` ⊆ {once, always, reject, reject_always}
  - `Usage(input, output, cost_usd|None)`
  - `TurnEnd(status: done|interrupted|failed|limit, reason)`
  - `Notice(code)`
- `Engine` protocol:
  - `start(cwd, mode, resume=None) -> session_id`
  - `turn(text, attachments) -> Iterator[Event]`
  - `answer(approval_id, choice)`
  - `steer(text)`
  - `interrupt()`
  - `close()`
- `claude.py`:
  - Runs `claude -p --input-format stream-json --output-format stream-json --verbose --include-partial-messages`.
  - Adds `--permission-prompts` set to the value Task 0 proves routes `can_use_tool` to stdio.
  - Adds `--resume ID` and `--max-turns` from config.
  - Maps `control_request can_use_tool` to `Approval`, and answers with `control_response`.
  - Treats `result` as `TurnEnd`, even if the process lingers (known hang: #25629).
  - Sets `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=5000`.
- `codex.py`:
  - Runs `codex app-server` over stdio JSON-RPC: `initialize`, `thread/start|resume`, then `turn/start` with `sandboxPolicy=workspaceWrite` and `approvalPolicy="untrusted"`, so every command reaches the broker.
  - Maps `item/commandExecution|fileChange/requestApproval` to `Approval`, and `item/agentMessage/delta` to `Text`.
  - Uses `turn/steer` and `turn/interrupt`.
- `acp.py`: a generic ACP client. agy runs it today; opencode, omp and hermes can later, for free.
  - Calls `initialize`, `session/new|load`, `session/prompt`.
  - Maps `session/update` to events, `session/request_permission` to `Approval`, and `session/cancel` to interrupt.
  - Declines `fs/*` and `terminal/*` capabilities in Phase 1, so the agent uses its own tools; the conductor still sees each one as a tool call.
- [ ] Tests:
  - Each transcript replays to the expected event sequence.
  - Malformed lines produce `Notice('engine_protocol_error')` and never raise.
  - A missing `result` triggers the watchdog: `TurnEnd(limit)`.
  - An approval answered "reject" is sent back in each protocol's own format.

### Task 3: Approval broker and rules
**Files:**
- Create: `omega/code/broker.py`
- Modify: `config/isolation.toml` (add a `[paths] deny = [...]`)
- Create on demand: `.omega/rules.toml` per project
- Test: `tests/test_code_broker.py`

**Interfaces:** `decide(approval, mode, rules, cwd) -> 'allow'|'deny'|'ask'` with a reason. Modes:
- `read`: every edit or execute is denied.
- `ask` (the default): read and search are allowed; everything else asks.
- `edit`: edits inside the working directory are allowed; executes ask.
- `full`: everything is allowed.

Rules are `{action, pattern, decision}`. The last match wins, deny beats allow, and hard-deny overrides everything, including `full`. Choosing "always" appends a rule to `.omega/rules.toml`.

- [ ] Tests:
  - In `full`, an edit to `~/.ssh/x` and a write under a protected cybersecurity path are both denied, with the reason.
  - In `edit`, writing `../outside.txt` asks.
  - A command containing a hard-deny path is denied (best effort: a match on the command text). The test documents that a shell can still reach paths indirectly.
  - "always" persists, and the next session honours it.

### Task 4: Checkpoints and undo
**Files:**
- Create: `omega/code/checkpoint.py`
- Test: `tests/test_code_checkpoint.py`

**Interfaces:**
- `snapshot(cwd) -> ref|None` builds a tree with a temporary `GIT_INDEX_FILE`, `git add -A`, `write-tree`, then `commit-tree`, and stores it at `refs/omega/turns/<n>`. It never touches the user's index, the stash or HEAD.
- `undo(cwd, ref)` restores the working tree to `ref` and deletes files that `ref` doesn't have, while leaving `.gitignore`d files alone.
- `diffstat(cwd, ref)` reports what the turn changed.
- Outside git, `snapshot` returns None, and the UI warns once that "undo is unavailable here".

- [ ] Tests:
  - A file changed through a shell command is restored.
  - A new untracked file is removed.
  - The user's staged changes and stash are unchanged after snapshot and undo.

### Task 5: Sessions in the journal and handoff
**Files:**
- Create: `migrations/002_code.sql`
- Create: `omega/code/session.py`
- Test: `tests/test_code_session.py`

**Interfaces:**
- Tables:
  - `code_sessions(id, cwd_hash, engine, engine_session, mode, created_at, parent_id)`
  - `code_turns(id, session_id, seq, engine, status, checkpoint_ref, started_at, ended_at, tool_calls, approvals, prompt_ref, answer_ref)`
  - `refs` point to DPAPI artifacts, as `tasks` does today.
- `handoff(session) -> str` is the text a new engine receives, built from journal data only:
  - the last 5 user turns;
  - the last answer of each turn;
  - the diffstat since the session began;
  - the open TODOs the previous engine announced.
- `/fork` makes a child session from turn N: a native fork on the same engine (Claude `--fork-session`, Codex `thread/fork`), otherwise a handoff.
- [ ] Tests:
  - The migration applies atomically to a copy of the v1 schema.
  - `handoff` stays under 8 KiB.
  - The sessions list shows the cwd basename, but not the full path.

### Task 6: The terminal UI
**Files:**
- Create: `omega/code/tui.py`
- Modify: `omega/cli.py`: `code` subcommand. Bare `omega` in an interactive terminal opens `code`; `omega shell` keeps Vessel.
- Create: `OmegaCode.cmd`
- Test: `tests/test_code_tui.py` (prompt_toolkit's `create_pipe_input` / `DummyOutput`)

- **Layout:**
  - A streaming transcript.
  - Tool calls shown as one-line cards (`▸ edit src/app.py (+12 −3)`). Ctrl+O expands the last one; output is truncated to the last 40 lines.
  - An inline diff for `Diff` events.
  - A status bar: engine · mode · cwd · turn time · tokens/cost (when the engine reports them) · quota state.
- **Approval prompt:** inline, `[y] once  [a] always  [n] deny  [N] always deny  [Esc] stop turn`. The title says what and where, e.g. "Run `npm test` in Omega".
- **Keys:**
  - Enter sends.
  - Alt+Enter adds a newline.
  - Enter during a turn steers it, through each engine's own steer support.
  - Ctrl+Q queues a message for after the turn.
  - Ctrl+C interrupts once; twice quits.
  - Ctrl+R searches history.
- **Slash commands:**
  - `/engine claude|codex|agy|auto`
  - `/mode read|ask|edit|full`
  - `/undo [n]`
  - `/diff`
  - `/sessions`
  - `/resume`
  - `/fork`
  - `/plan` (runs the next turn in read mode, then offers "Run this plan")
  - `/rules`
  - `/trust`
  - `/compact` (passed through where the engine supports it)
  - `/cost`
  - `/help`
- **`@path` completion**, including `@file#20-45` line ranges. The conductor expands it into the prompt, up to 24 KB, and tells the user when it truncates.
- [ ] Tests:
  - A scripted session with a fake engine: send, approve once, stream, undo.
  - Ctrl+C sends an interrupt.
  - The approval keys map to the right choices.
  - Mode and engine changes appear in the status bar.

### Task 7: Auto engine, fallback and limits
**Files:**
- Modify: `omega/code/session.py`
- Modify: `config/omega.toml [code]` (`order = ["claude","codex","agy"]`, `turn_seconds = 1800`, `max_tool_calls = 200`)
- Test: `tests/test_code_session.py`
- [ ] Auto picks the first healthy engine using the existing `health.blocked`. When a turn fails with quota, rate or auth, it records provider health, as `controller` does, and offers or does a handoff to the next engine.
- [ ] Tests: a quota-exhausted fake causes the next turn to run on engine 2 with handoff text; a looping fake that repeats the same tool 3 times gets `TurnEnd(limit)`.

### Task 8: Acceptance
- [ ] Real run, with the owner's consent, in a scratch git repo. For each engine:
  - create a small Python file plus a test, then run the test;
  - deny one command;
  - `/undo` the last turn and check the tree;
  - switch engines mid-session and check the handoff.
- [ ] Measure per engine: time to first token, turn time, and approvals per task. Record them in `docs/BENCHMARKS.md`.
- [ ] An independent reviewer subagent checks hard-deny, kill-on-close, undo and the protocols before the push.

## Phase 2 — Local engine (free, private)
- `omega/code/engines/local.py`: Omega's own tool loop over Ollama `/api/chat` with `tools`, using gemma4-26b-a4b-qat (tool-capable; measured at 73 tok/s), falling back to qwen3:30b.
- Tools: `read_file`, `list_dir`, `grep`, `edit` (search and replace with a uniqueness check), `write_file`, `run` (PowerShell, inside a Job Object, with a timeout).
  - Every call goes through the same broker.
  - Output is minimized before it goes back to the model: keep the head and tail, and strip ANSI codes.
- It reads `AGENTS.md` and `CLAUDE.md` from the cwd as its system context (the other engines read their own).
- It runs only when `resources.admission` passes. It never evicts the protected model, and it unloads with `keep_alive 0`.
- Tests: a scripted Ollama fake, and a tool-call JSON repair case (local models emit broken JSON).

## Phase 3 — Power features
- **Plan stage:** `/plan` shows a numbered plan card; "Run" executes it on the chosen engine.
- **Roles with fallback chains, after omp:** `default`, `plan`, `commit` and `review` each map to an engine. For example, the plan role goes to Claude and the commit role to a cheap engine.
- **`/commit`:** a commit-role turn proposes atomic commits from the diff; the user confirms each one.
- **Images:** paste or `@image.png` passes images to engines that accept them.
- **Web window as a second client:** it lists code sessions and replays their event log; later it also lets you approve from the browser.
- **`omega acp` server:** Zed and JetBrains can drive Omega as an agent, using `acp.py` in reverse.
- **More ACP engines, nearly free:** `opencode acp`, `omp acp`, `hermes acp`, once installed and approved.

## Other improvements this plan picks up (from the review backlog)
| Item | Why | Where |
|---|---|---|
| Codex `balanced` effort `high` → measure `medium` | Codex took 15.2 s for a one-line answer | `config/modes.toml`, Task 8 measurement |
| Per-resource leases instead of one global dispatch mutex | `omega code` and the web window must coexist | Task 1 / 5: code sessions take a `session` lease; only the GPU is exclusive |
| Stream events over SSE to the web window | Replaces 1.2 s polling; reuses the Task 2 event model | Phase 3 web client |
| Trust gate for unknown folders | `claude -p` without `--bare` runs project hooks and `.mcp.json` silently | Task 6 `/trust` |
| `[paths] deny` in isolation config | The name-pattern isolation does not cover file access | Task 3 |
| 150% DPI check of the web window and Desk | Still unverified | Task 8 |

## Status (14 December 2026)

The owner's decisions were default mode `ask`, a new `auto` mode, automatic engine choice on, bare `omega` opening `omega code`, and spike and acceptance calls approved. Protected folders are the isolation deny words plus `[paths] deny` (credentials folders).

The following are built and tested with fakes (18 tests):
- Phase 0, with findings in `docs/CODE_PROTOCOLS.md`.
- Tasks 1 to 7. Task 2's engines live in one module, `omega/code/engines.py`.

Real runs so far:
- agy, auto mode: write and `git status`, 7.6 s, undo verified.
- Claude spike: approval round-trip verified.
- The Codex spike hit its quota.

Changes from the plan:
- No `--bare` (it loses the login).
- agy edits cannot be gated. They are warned about and flagged, and `/undo` reverts them.
- Codex needs the full CLI to run commands.
- The trust table moved to migration 003. 002 was already applied to the live journal.
- The terminal uses Vessel's private prompt_toolkit when present, otherwise plain input. Nothing was installed.

Independent review, same day:
- Four blockers were fixed, each with a regression test:
  - auto-mode command smuggling;
  - agents rewriting `.omega`, `.git` or engine start-up files;
  - protected paths re-spelled through `~`, `%VAR%`, 8.3 names or UNC paths;
  - Ctrl+C leaving the stream out of step.
- Eleven should-fixes are also done, including rule injection, line-safe undo of only the turn's own files, the loop guard on full input, and auth versus quota health.
- 168 tests pass.
- The full Codex CLI was installed with the owner's OK.

Open:
- Task 8 acceptance on Claude and Codex once their quotas reset. Codex was still `QUOTA_EXHAUSTED` on the retry, and Omega recorded it correctly.
- Turning off the user's global MCP servers per Codex thread.

## Decisions needed from the owner before Phase 1 (answered)
1. **Which folders must agents never touch?** In particular, the exact path of the cybersecurity environment, for `[paths] deny`.
2. **Default mode for new folders:** `ask` (recommended; behaves like Claude Code's default) or `edit`.
3. **About 6 real calls for the Task 0 spike, and about 9 for Task 8 acceptance,** using included plan usage.
4. **Should bare `omega` open `omega code` instead of Vessel?** Recommended: yes; Vessel stays available as `omega shell`.

## §A Research summary (14 December 2026)
Sources: Claude headless and Agent SDK docs, `learn.chatgpt.com/docs/app-server`, `agentclientprotocol.com`, `antigravity.google/docs/cli/acp`, the opencode docs (server, permissions, acp), the can1357/oh-my-pi README, and the pi-mono `docs/rpc.md`.

1. **Every engine supports structured approvals.** Verified locally on this PC: Claude 2.1.346 has `--permission-prompts` and `--permission-mode`; Codex 0.177.4 has `app-server`; agy has `acp`.
2. **Ideas borrowed from other tools:**
   - Permission rules from opencode: allow, ask or deny per action and glob; last match wins.
   - Session trees and steer/queue from pi and omp.
   - Role-based fallback chains and atomic commits from omp.
   - Checkpoints from Claude and Gemini, but done in git by the conductor, because the engines' own checkpoints miss edits made through a shell.
   - The core-plus-event-log split from opencode.
3. **Known pitfalls, each addressed in the Global Constraints:**
   - Windows `.cmd` shims and ID quoting.
   - U+2028 line splitting.
   - stream-json hangs after `result`.
   - `claude -p` running untrusted project hooks.
   - The 10 MB stdin cap.
   - Runaway loops.
4. **Gemini CLI moved consumer users to Antigravity (`agy`) in June 2026,** so `agy acp` is the right Google path.
5. **Not adopted:** LSP in the conductor, because every engine has its own; the engines' own sandbox-bypass flags, because they would defeat hard-deny.
