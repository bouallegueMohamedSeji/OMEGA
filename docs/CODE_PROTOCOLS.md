# omega code: engine protocols (measured 14 Dec 2026)

`omega code` drives installed agent CLIs over their structured stdio protocols. It never uses their bypass flags. Approval in every mode goes through Omega's broker (`omega/code/broker.py`). These notes record what real runs showed. The tests replay these frame shapes through fakes (`tests/test_code_session.py`).

## Claude Code 2.1.346

```
claude -p --input-format stream-json --output-format stream-json --verbose --include-partial-messages
       --permission-prompts host --permission-prompt-tool stdio --permission-mode manual --max-turns 60
       [--settings {"permissions":{"deny":[...]}}] [--resume ID]
```

- Start with `{"type":"control_request","request_id":"omega_init","request":{"subtype":"initialize","hooks":null}}`. Each turn is `{"type":"user","message":{"role":"user","content":TEXT},"parent_tool_use_id":null,"session_id":ID}`.
- Edits and non-read-only commands arrive as `control_request` with `request.subtype:"can_use_tool"`, carrying `tool_name`, `input` and `description`.
  - To allow: `{"type":"control_response","response":{"subtype":"success","request_id":ID,"response":{"behavior":"allow","updatedInput":INPUT}}}`.
  - To deny: `{"behavior":"deny","message":...}`.
- Claude decides some read-only commands for itself (a PowerShell `dir` ran without asking). For those, the broker's after-the-fact check on `tool_use` is the backstop. Protected paths also go to Claude's own `permissions.deny` rules, so Claude refuses them before they run.
- `rate_limit_event.rate_limit_info.utilization` shows how much of the 5-hour window is used. It was 0.97 during the spike, and the status line shows it.
- `result` carries `usage`, `total_cost_usd` and `terminal_reason`.
- `--bare` cannot be used. It skips the OAuth login (`no_credential`). Without it, the user's own SessionStart hooks and skills load, at about 51k cache tokens on the first turn. That is why untrusted folders are refused at the trust prompt rather than run "bare".

## Codex 0.177.4 (`codex app-server`, JSON-RPC without the `jsonrpc` field)

- The sequence is `initialize {clientInfo}`, then the notification `initialized`, then `thread/start {cwd, approvalPolicy:"untrusted", sandbox:"workspace-write"|"read-only"}`, then `turn/start {threadId, input:[{type:"text",text}]}`.
- Approvals arrive as server requests `item/commandExecution/requestApproval` and `item/fileChange/requestApproval`. The reply is `{"id":ID,"result":{"decision":"accept"|"acceptForSession"|"decline"|"cancel"}}`.
- Streaming uses `item/agentMessage/delta`, `item/started`/`item/completed` (types commandExecution, fileChange, mcpToolCall) and `turn/completed {turn:{status}}`.
- Errors come as `error.params.error.codexErrorInfo`. `usageLimitExceeded` is recorded as `QUOTA_EXHAUSTED`, and auto mode moves to the next engine.
- Findings:
  1. The only Codex on this PC is `~/.codex/.sandbox-bin/codex.exe`. It has no shell tool, so it cannot run commands, and Omega reports this. The full Codex CLI needs an install, which needs your OK.
  2. Without a shell, Codex fell back to an MCP tool from the user's global Codex config (`cua_repl`, computer use), and no approval request came first. Omega shows every `mcpToolCall` as a tool line, and its after-the-fact check flags it. Fully disabling the user's MCP servers per thread is still open (see the plan).

## Antigravity / Gemini (`agy acp`, Agent Client Protocol v1)

- The sequence is `initialize {protocolVersion:1, clientCapabilities}`, then `session/new {cwd, mcpServers:[]}` (or `session/load`), then `session/set_mode {modeId:"default"|"plan"}`, then `session/prompt`.
- The session modes are `default` (ask before edits and commands, per your agy settings), `accept-edits` and `plan`.
- `run_command` asks through `session/request_permission`, with a string id and `options[{kind, optionId}]`. Omega answers with the option whose kind matches. Declines were honoured.
- **`write_file` never asks.** It runs without a permission request even when Omega offers `fs.writeTextFile`; agy writes the file itself.
  - In ask and read modes, Omega warns once per session and flags each such edit.
  - `/undo` reverts the turn.
  - Auto engine choice tries Claude first.
- Turn usage is in `usage_update._meta.antigravity.turnUsage`. Diff paths arrive as `/C:/...` and are normalised.

## Codex, full CLI (installed 14 Dec 2026 with the owner's OK)

`npm i -g @openai/codex` added the real `codex.exe` under npm's `node_modules/@openai/codex-win32-x64/vendor/.../bin/`. Omega prefers it to the limited `.codex/.sandbox-bin` copy. `fileChange` approvals may name only an `itemId`, so Omega takes the files from that item's `item/started` frame. A `grantRoot` folder is shown as a path, so writes outside the project folder ask.

## Safety model

1. Hard deny comes first, in every mode, `full` included. It covers:
   - `config/isolation.toml [paths] deny` (credential stores, browser profiles);
   - Omega's own `config/`, `state/` and `artifacts/`;
   - any path or command that contains an isolation deny word (bugtrace, red-team, recon, pentest, exploit, malware, c2, offensive) as a whole word.

   Paths are compared after expanding `~`, `%VAR%`, `$env:VAR`, `/C:/`, `\\?\` and `\\localhost\c$`, and after resolving 8.3 short names and junctions. Commands are also checked token by token, and for protected folder names such as `.ssh`. Claude refuses these paths natively for its file tools. For all engines, an attempt interrupts the turn. Command checks are best effort: a command can always hide what it touches. That is why only `full` runs unrecognised commands without asking.
2. Agents never edit `.omega/` (Omega's rules) or `.git/` directly, in any mode. Edits to `.claude/`, `.codex/`, `.gemini/`, `.vscode/` and `.mcp.json` always ask, even in `full`, because those files make an agent run code when it starts. When one of them changes after you trusted the folder, Omega asks for trust again.
3. Saved rules come next: `.omega/rules.toml`, written by "always" and "never" answers.
   - A command rule matches that exact command only.
   - A file rule covers the file's folder. It allows an action only when every file in the action is covered, and a single covered file is enough to deny.
4. Then the mode decides:

   | Mode | Reads | Edits | Commands |
   |---|---|---|---|
   | read | run | refused | refused |
   | **ask** (default) | run | ask | ask |
   | auto | run | run inside the folder; ask outside it | routine (git status/diff/log, tests, builds, listings) run; anything else asks |
   | edit | run | run inside the folder; ask outside it | ask |
   | full | run | run | run |

   A routine command is one plain program call from a short list:
   - git status/diff/log/show/rev-parse/ls-files/blame;
   - listings and file views;
   - `python -m pytest|unittest|mypy|ruff`, pytest, tsc, eslint;
   - npm/pnpm/yarn/bun `test` or `run test|build|lint|typecheck|check`;
   - cargo, go and dotnet build/test.

   It must not contain `; & | < > ( ) { } [ ] $ % ^ ! @` or a backtick, a newline, `..`, `~`, a path outside the folder, or `--output`/`--pre`/`--exec`/`--ext-diff`. Note that tests and builds run the project's own code, which the agent may have edited in this turn: auto mode trusts the project, not just the command.
5. A folder must be trusted once before any engine starts there. Project files that can run code when an agent starts are named at that prompt (`.mcp.json`, `.claude/settings*.json`, `.codex/config.toml`, `.gemini/settings.json`).
6. Limits:
   - 30 minutes per turn.
   - 5 minutes of silence ends a turn.
   - 60 Claude turns.
   - The same tool call 3 times in a row stops the turn.
   - Each engine runs in a kill-on-close job object, so closing kills the whole process tree.
   - Ctrl+C asks the engine to stop and waits up to 20 s for it to end the turn. A second Ctrl+C abandons the turn. An abandoned or timed-out engine is restarted, with its conversation resumed, before the next turn.
7. The journal keeps metadata only: sessions, turns, counts and tokens. Prompts and answers are stored encrypted as artifacts. Each turn snapshots the whole repository before and after, to `refs/omega/turns/*`, through a throwaway index. Your index, stash and HEAD are untouched.
   - `/undo` shows the files first and asks.
   - It restores only files the turn changed that nobody changed since. Restored files get your checkout's line endings and LFS filters.
   - Nested repositories and submodules are skipped.
