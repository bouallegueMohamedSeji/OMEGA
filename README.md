# Omega Core 4.1

A Windows foreground task runner for one personal workstation. Run it from PowerShell without installation or a PATH change.

```powershell
cd "$HOME\Omega"
.\omega.ps1
.\omega.ps1 doctor
.\omega.ps1 run "three small words" --mode offline --tool stats
.\omega.ps1 run "Give me a short outline of a story" --mode offline --dry-run
```

From any directory or general agent with terminal access, use `& "$HOME\Omega\omega.cmd" status --json`. Both launchers use C:\Python315\python.exe in isolated mode. Agents should run a fresh command for each operation. An interactive terminal opens Vessel by default. There is no daemon.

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
- **Answers:** **Show answer**, then **Accept**, **Discard** or **Copy**. Omega can't accept an answer that wasn't shown to you first.
- **Keys:** Ctrl+N starts a new request, Ctrl+. stops the running task, and Esc closes dialogs.

The window only listens on 127.0.0.1. It needs a secret it gets at launch, refuses requests from other sites, and runs one task at a time.
