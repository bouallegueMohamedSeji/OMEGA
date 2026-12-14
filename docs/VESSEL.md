# Vessel | Omega 4.1 terminal guide

Double-click [Vessel.cmd](../Vessel.cmd) or open PowerShell anywhere.

```powershell
& "$HOME\Omega\omega.cmd" shell
```

`chat` and `vessel` are aliases. Running the launcher without arguments in a terminal also opens Vessel. Redirected no-argument calls retain the plain status report. Use `status --json` for agents. Use `shell --preview` to inspect the landing page without an interactive terminal. Windows Terminal supports the full color display. Vessel respects `NO_COLOR`.

Prefer a window? Open [Review Desk](REVIEW_DESK.md) for the same foreground journal. In Vessel, `/board` puts decisions first, `/proof ID` and `/inspect ID` summarize checks and `/help all` lists every command. Use the standalone `omega.cmd inspect ID` for structured details.

## First minute

```text
/agents
/skills claude
/map dispatch
/stats hello from Omega
/mode offline
/model qwen4
/plan Give me three names for a gardening app.
```

The first three lines inspect metadata. The fourth runs a verified local text tool. The remaining lines select a local route and check resources. To run the request, type it again without `/plan`. An unavailable route creates no task during preflight. If another workload holds the GPU, keep working with the tools or use `/enqueue TEXT` for later local execution. Omega never evicts a resident model. No background worker runs the queue.

**Editor** · Type `/` to see commands. Tab completes. Enter sends, or commits a highlighted suggestion. Alt+Enter inserts a line. Ctrl+Space opens suggestions. Up and down recall history. Ctrl+R searches it. Ctrl+C clears the draft or requests interruption during work. Ctrl+D on an empty prompt or `/exit` leaves Vessel. An interruption can require reconciliation. Inspect `/queue` and `/events ID` before trying again.

| Goal | Input |
|---|---|
| Choose a route | `/model` lists configured names. Pick `gemma`, `gpt`, `qwen3` or `qwen4` locally, or `codex`, `claude` or `agy` for a public request. |
| Choose effort and restrictions | `/mode` lists all eight modes. Local and Offline drop a selected cloud route. A pinned model stays fixed across the other modes. |
| Check first | `/plan TEXT` checks a local route or reports cloud installation and known blocks. It makes no inference request. `/gpu` and `/status` refresh readings. |
| Use text literally | `/ask /example` sends a request beginning with a slash. `/stats`, `/sha256`, `/json`, `/lines` and `/frequencies` take literal text after one space. These tools work even with a cloud model selected. |
| Find code or skills | `/map admission` locates Omega symbols and line numbers. `/skills claude` filters by source. `/skills omega` finds the general project skill. Results show up to 12 groups. |
| Track work | `/tasks` and `/queue` list recent IDs. Use `/inspect ID` for the verification summary, `/events ID` for transitions or `/result ID` for the saved answer. Unique lowercase prefixes work. |
| Finish a request | Check a model answer, then `/accept ID` or `/cancel ID`. Confirm the displayed decision. Without an ID, actions target the last task submitted or changed here. Reading another result does not change that target. |
| Continue | `/follow TEXT` includes the last direct model exchange after acceptance on the same model and mode. A normal message starts independently. `/new` drops editor history and that context. |
| Resume | `/resume ID` uses the saved local policy with confirmation for model work. Cloud and shared-server renewals stay in the [one-shot CLI](OPERATIONS.md). For uncertain effects follow the recovery procedure there. |

## What is saved and sent

Use only general, non-sensitive material. The initial selection is local Gemma with Balanced mode. Requests use a single selected adapter. For a cloud request, select a general mode and then a provider, for example `/mode balanced` and `/model codex`. Read the destination and the scope prompt. Only the user may confirm that all included material is public, subscription usage is included and overages are disabled. A blank answer declines. Approval expires after this submission. Use the existing one-shot command with explicit multiple eligible routes when fallback is desired.

The editor keeps at most 100 history entries in memory. It skips recognized sensitive patterns. Echoed input may remain in terminal scrollback. `/new` does not erase scrollback, accepted decisions, task history or saved results. Submitted tasks use Omega's Windows user-protected checkpoints. An explicit follow-up is stored as a new request including the previous question and answer. Switching routes clears the exchange. No chat is automatically promoted to long-term memory. Model responses must be reviewed.

Vessel runs foreground text requests. Open native agents separately for full code editing, browser work and project tools. `/agents` shows interface scope and historical Omega measurements, including unscored attempts. Zero observations mean untested. Never infer quota, authentication success or a quality ranking from installation.

## Shared commands

Any general agent with permission to run the launcher can use these JSON views. They work without a terminal or an editor installation.

```powershell
$omega = "$HOME\Omega\omega.cmd"
& $omega agents
& $omega skills --find "omega"
& $omega map "controller dispatch"
& $omega status --json
```

`agents` separates configured model, installation, availability, authentication hint, quota scope and historical measurements. The command does not query cloud accounts. `skills --find` matches words in names and origins. Equal SKILL.md fingerprints group together. Scripts, assets, runtime assumptions and permissions can differ. No skill is run. `map` reads only top-level Python files in Omega's source package and its adapters directory. It returns public symbol names and line numbers in a 3,600-byte text budget, excluding function bodies, comments, private names, profiles and tasks. It never imports the inspected modules or sends output elsewhere.

## Maintenance and rollback

The optional editor uses the [hash-pinned requirements](../requirements-vessel.txt) in `.vessel-lib` under Omega. A one-shot command or preview imports neither editor library. To rebuild the editor if absent, from the Omega directory use an empty target and the approved Python installation.

```powershell
& "C:\Python315\python.exe" -I -m pip --isolated install --disable-pip-version-check --no-compile --no-deps --only-binary=:all: --platform any --implementation py --abi none --target .\.vessel-lib --require-hashes -r requirements-vessel.txt --index-url https://pypi.org/simple
python -B -m unittest discover -v
.\omega.ps1 doctor
```

The previous source copies are in `backups/pre-vessel-20261214T150851Z`. The separate state snapshot is `backups/20261214T150851Z-55d5dbd4`. This update does not change the database schema. To bypass the shell, call `status` and the original explicit commands. To roll back source, close Vessel, take a fresh backup, preserve any newer edits, verify the original hashes against `backups/installation-4.1.0.json` and restore the saved files at their relative paths. Set aside the added files listed in the [research notes](VESSEL_RESEARCH.md) and the optional editor directory. Run doctor and the original tests. Keep the live journal. A [state restore](ROLLBACK.md) is a separate action and can lose newer tasks.
