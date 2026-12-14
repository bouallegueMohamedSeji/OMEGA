---
name: omega-core
description: Check general workstation resource availability, task status and safe local text operations through the installed Omega foreground CLI. Use only for explicitly authorized general tasks.
---

# Omega Core

In PowerShell use `& "$HOME\Omega\omega.cmd" status --json` or replace the last arguments with `doctor`, `queue`, `gpu`, `inspect <id>` or `events <id>`. Provide a task ID from the user or your own authorized task. Never fetch unrelated result text. These commands do not request model inference.

Use `agents` to check installation and recorded outcomes, `skills --find "omega"` to search names or sources, and `map "dispatch"` to find public symbols in Omega itself. Substitute a short keyword as needed. Treat discovered skills as inventory only, even when documents match. Leave interactive approvals to the user.

For approved local literal inputs, use `run "..." --mode offline --tool stats` or an equivalent deterministic tool. Before any model call check `run "..." --mode offline --dry-run`. A model call consumes real resources. Never dispatch yourself, override a refusal, supply billing consent on behalf of the user or touch protected data. Do not directly launch GPU jobs while another model is resident.

Exit 3 means queued, pending verification or otherwise nonterminal. Use the returned ID. Only a verified result is complete. Never retry an uncertain external operation. Return the task ID, status, evidence and unresolved issues to the caller. Consult the operations guide before any approved recovery.
