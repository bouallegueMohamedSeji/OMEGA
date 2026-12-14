# Omega general workspace

Use the existing Omega Core CLI for eligible general tasks. The stable interface from PowerShell is `& "$HOME\Omega\omega.cmd" status --json`. Read [the local skill](.agents/skills/omega-core/SKILL.md) for the contract.

Use a task ID for continuity. Do not edit the operational database or read encrypted blobs directly. Keep raw prompts, private notes and credentials out of logs. Never import private profiles, existing sessions, or protected workspaces. Do not change PATH, existing providers, authentication, skill stores or scheduled tasks. Cloud eligibility and uncertain effects need direct user confirmation. Avoid recursive dispatch, competing GPU workloads and concurrent writers.

Use `agents` for installed interface scope and measurements, `skills --find WORDS` for discovery, and `map SYMBOL` for Omega source locations. See [Vessel](docs/VESSEL.md). Use one-shot commands for automation. The interactive editor and its consent prompts are for the user.

For development run `python -B -m unittest discover -v` from this directory. Verify the installed command using `.\omega.ps1 doctor`. No automatic commits, installs or deployments.
