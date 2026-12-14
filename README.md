# Omega Core 4.1

A Windows foreground task runner for one personal workstation. Run it from PowerShell without installation or a PATH change.

```powershell
cd "$HOME\Omega"
.\omega.ps1
.\omega.ps1 doctor
.\omega.ps1 run "three small words" --mode offline --tool stats
.\omega.ps1 run "Give me a short outline of a story" --mode offline --dry-run
```

From any directory or general agent with terminal access, use `& "$HOME\Omega\omega.cmd" status --json`. Both launchers use C:\Python315\python.exe in isolated mode. Agents should run a fresh command for each operation. An interactive terminal opens `omega code` by default; Vessel is `omega shell`. There is no daemon.

## omega code: an agent for the folder you are in

```powershell
cd C:\path\to\your\project
& "$HOME\Omega\omega.cmd"                      # or: omega.cmd code "fix the failing test" --mode auto
```

Omega drives the agent you already have: Claude Code, Codex, or Gemini (agy). You get one terminal, one set of permissions and one undo, whichever agent does the work. On first use in a folder it asks whether to trust that folder. Answers stream in, and every edit or command the agent wants appears as a one-key question: **y** yes, **a** always here, **n** no, **N** never here.

- `/mode`: **ask** (the default) asks before every edit and command. **auto** lets edits inside the folder and routine commands (tests, builds, git status/diff) run, and still asks about anything risky. Other modes are read, edit and full.
- `/undo` puts every file back as it was before the last turn, including edits made by shell commands. This needs a git repository.
- `/engine`: **auto** (the default) uses the first agent that is signed in and has quota. When one runs out mid-session, the next message goes to the next agent, with a handoff of what happened so far.
- Protected folders (`config/isolation.toml`, which includes anything named like the cybersecurity environments) are refused in every mode, including full.
- Every question shows the actual change, as a coloured diff, before you answer. After each turn a footer shows the time, the files changed (+/−), tokens and cost.
- **Shift+Tab** switches mode (ask → auto → edit → read). Tab completes commands, and the bottom bar shows the agent, the mode and how much of its quota window is used.
- `!command` runs a command yourself, and the agent sees its output on your next message. `omega code -c` continues the latest session in the folder.
- Agents run without the MCP tools from your global Claude and Codex configs, so only their own built-in tools are used.
- `/diff`, `/sessions`, `/resume [ID]`, `/new`. Ctrl+C stops a turn.

`OmegaCode.cmd` opens it in a window. The protocol details and safety model are in [docs/CODE_PROTOCOLS.md](docs/CODE_PROTOCOLS.md).

## Review Desk

Double-click [OmegaDesk.cmd](OmegaDesk.cmd) or run `& "$HOME\Omega\omega.cmd" desk`. Choose **Try an example**, **Review plan**, then **Run locally** for a command-free introduction. See the [user guide](docs/REVIEW_DESK.md) and [Claude and Gemini review](docs/REVIEW_DESK_RESEARCH.md).

## Vessel

Double-click [Vessel.cmd](Vessel.cmd), or run `& "$HOME\Omega\omega.cmd" shell` from PowerShell. Try `/agents`, `/skills claude`, `/map dispatch` and `/stats hello`. Use `/plan TEXT` to check local admission before inference. `/help` lists controls. Read the [Vessel guide](docs/VESSEL.md) and [GitHub research and experiment plan](docs/VESSEL_RESEARCH.md).

## Working with real tasks

- Use `run --help` for options. Omit the tool for model inference. General requests default to local llama.cpp using Gemma QAT. Use `--model gpt`, `qwen3` or `qwen4` for another eligible local model. A dry run gives admission reasons without generating.
- `WAITING_RESOURCE` keeps your task in the queue. When resources are free, run `resume <id>`. Omega leaves other users of the GPU alone.
- Deterministic tools return verified results. A model response enters `VERIFYING`. Read it with `result <id>`, then use `verify <id> --accept` only after checking the answer. Cancel an unwanted result with `cancel <id>`.
- Use `recover` after a crash. Resolve uncertain effects only after independent reconciliation. Read [Operations](docs/OPERATIONS.md) before resolving a task.
- Cloud execution requires explicit public classification and independent confirmation of included usage with overages disabled. No paid keys, purchases or profile modifications are part of installation. A login is insufficient evidence.
- Treat this as a foreground foundation for self-contained requests. Existing agents keep their full native interfaces outside Omega. Never submit protected content here.

[Master plan](PROJECT_OMEGA_MASTER_PLAN.md) · [Inventory](docs/AUDIT.md) · [Operations](docs/OPERATIONS.md) · [Validation](docs/BENCHMARKS.md) · [Recovery](docs/ROLLBACK.md)

## Omega in a browser window

Double-click `OmegaWeb.cmd`. Omega then opens as its own window (Edge app mode, or your default browser) and keeps a small console open. Close that console to stop Omega.

- **Ask:** pick where to run it (a model on this PC, an exact tool, or the cloud) and an effort level (Private / Balanced / Best), then press Send or Ctrl+Enter. The meter shows how much text the chosen model accepts.
- **Graphics card busy:** if another model is loaded, Omega never unloads it. You choose: **Wait, then run** (checks every 15 s), **Ask a cloud model instead**, or **Save for later**.
- **Cloud:** every send shows the exact text that will leave your PC. Nothing is sent until you tick the box and press **Send once**. The server also needs a one-time code issued with that review, for that exact text, within 5 minutes.
- **Auto (the default):** runs on a model on this PC when the graphics card is free. Otherwise it uses a cloud provider you already trusted this session. It never asks for new cloud consent by itself, and with **Private** it never leaves your PC.
- **Trust for this session:** in the cloud dialog, tick "Trust Claude until I close Omega" to skip the dialog for later sends to that provider. The × on the provider's chip at the top undoes it. Texts that look like passwords or keys are still blocked.
- **Answers:** a finished answer opens on its own, shown as formatted text, with **Accept**, **Discard** or **Copy**. Omega can't accept an answer that wasn't shown to you first. Once you accept an answer, **Ask a follow-up** sends your next question together with the previous question and answer.
- **Run saved tasks when this PC is free:** a switch in the top bar, off by default. While the window is open, it starts saved local tasks one at a time when the graphics card frees up, checking every 15 s. It never starts cloud tasks.
- **Keys:** Ctrl+N starts a new request, Ctrl+. stops the running task, and Esc closes dialogs.

The window only listens on 127.0.0.1. It needs a secret it gets at launch, refuses requests from other sites, and runs one task at a time.
