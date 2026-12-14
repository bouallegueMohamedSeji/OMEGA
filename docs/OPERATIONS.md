# Operating Omega

Use PowerShell. Replace the example ID with the ID printed by your own request. Unique lowercase prefixes work.

```powershell
cd "$HOME\Omega"
.\omega.ps1 status
.\omega.ps1 status --json
.\omega.ps1 inventory
.\omega.ps1 capabilities --type mcp
.\omega.ps1 skills --refresh
.\omega.ps1 models
.\omega.ps1 providers
.\omega.ps1 gpu
.\omega.ps1 doctor
```

Inventory refreshes the catalog. Skills, models and capabilities read the last catalog unless empty or refreshed. Status shows installed programs, last observations and memory in MiB. It does not poll subscriptions. Authentication artifact presence does not demonstrate validity.

## Interactive console and shared discovery

Use `.\omega.ps1 shell` for [Vessel](VESSEL.md), or `.\omega.ps1 shell --preview` to check the landing page. Running without arguments opens the console only when both input and output are terminals. Keep automated clients on explicit commands.

```powershell
.\omega.ps1 agents
.\omega.ps1 skills --find "claude"
.\omega.ps1 map "dispatch"
```

These commands return measurements by adapter, grouped skill metadata and Omega source locations respectively. A skill match grants no execution permission. Model availability and measured outcomes are separate.

## Run a task

```powershell
.\omega.ps1 run "one two three" --tool stats --mode offline
.\omega.ps1 run "red blue red" --tool frequencies
.\omega.ps1 run "Write a six-word story." --mode offline --model gemma --dry-run
.\omega.ps1 run "Write a six-word story." --mode offline --model gemma
.\omega.ps1 tasks
.\omega.ps1 queue
```

Tools operate on literal input. Stats gives character, word, line and byte counts. Frequencies returns the top 50 case-folded whitespace tokens. Lines sorts unique lines. JSON parses and normalizes a value. SHA256 hashes UTF-8 input. Use stdin with the Python entry point for content that should stay off the initial command line. Shell history and process arguments can be visible to other users of your Windows account. Never supply secrets.

```powershell
'{"test":true}' | python -I -B .\omega\__main__.py run - --tool json
```

One-shot responses use JSON except for human status, shell preview, help and argument errors. Exit codes are 0 for success, 1 for failure, 2 for policy or syntax rejection, 3 for a nonterminal task and 130 for a keyboard interrupt. A pending result requires assessment. Code 3 must never trigger automatic relaunch.

```powershell
$id = 'replace-with-task-id'
.\omega.ps1 inspect $id
.\omega.ps1 events $id
.\omega.ps1 result $id
.\omega.ps1 verify $id --accept
```

Use `--expect json` to require an object or array. Structural checks cannot assess correctness. Review before accepting. Cancel to discard an unfinished result. Cancellation preserves the audit record.

## Optional cloud request

Only the user can confirm that the prompt is public, the subscription is eligible and overages are disabled. An agent may not make that assertion for them. The following is a preview, with no provider calls.

```powershell
.\omega.ps1 run "Explain stable sorting" --class public --included codex claude agy --dry-run
```

Remove the dry-run flag only after confirmation. The order of providers in the confirmation is an allowlist. Modes determine preference. Use `--provider claude` to pin a single route. An explicit pin disables automatic alternate selection. Renew a subset of the original cloud authorization with `resume <id> --included codex`. Without renewed confirmation only eligible local candidates can run. After a real reset or sign-in, `providers --revalidated claude` clears the recorded block to unknown. This makes no inference request.

## Stopping or resuming

```powershell
.\omega.ps1 cancel $id
.\omega.ps1 recover
.\omega.ps1 resume $id
.\omega.ps1 backup
```

Queue entries do not run automatically. An ambiguous interruption requires inspection first. `recover <id> --resolve safe` records a human decision that another attempt is safe. `--resolve abandon` closes an unresolved task without retry. Neither operation reverses an external action. A cancelled process may still have affected a remote service. Never infer success from an empty worker list.

The shared Ollama route requires `--shared-ollama`. It is disabled by default. Avoid it whenever any other workflow could dispatch on the same server. See [resource management](RESOURCE_MANAGEMENT.md).
