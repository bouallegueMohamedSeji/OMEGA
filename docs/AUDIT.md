# Workstation audit · 14 December 2026

Windows 11 Pro 26200, i5-12400F (6C/12T), 40 GiB DDR4-3200 from 32 and 8 GiB modules, RTX 4060 Ti 16,380 MiB, NVIDIA 621.47, CUDA driver interface 13.5. Ubuntu WSL2 was stopped. C had about 55.7 GiB free before installation. An active shared model left just 1,239 MiB GPU memory free at the initial implementation check.

| Component | Observed version | Evidence |
|---|---|---|
| Python / SQLite | 3.15.2 / 3.53.4 | Runtime imports |
| Hermes | 1.0.3, 0d11464 | Windows package installation stamp |
| Claude / Codex / agy | 2.1.346 / 0.177.4 / 1.5.30 | CLI version and help |
| Ollama / llama.cpp | 0.40.21 / b12977, 1579b0254 | Local version API and binary |
| OpenCode / OMP | 2.3.2 / 19.4.8 | Installed package metadata |
| Magnitude | 0.3.25 | Launcher metadata |
| Obsidian Brain | 1.8.5 | Local Node package |

Baseline hashes in the timestamped pre-installation manifest cover 24 selected configuration, script and model manifest files. No account tokens appear in the report.

## Risks to revisit

Two existing watchdogs operate independently. One uses live quota probes and may resume a recent session. Another restarts Ollama. Two existing helpers may stop unrelated resident models. Omega avoids these paths. Earlier audit found deleted Gemma and Qwen aliases in OpenCode, OMP and Ollama integration lists, including a repeated Qwen4 selection. The registry uses actual manifests. No integration repair was applied.

Third-party credentials and available quota were not revalidated during installation. Current health is passive. Discovery records ignored and duplicate locations conservatively. See [models](MODEL_INVENTORY.md) and [skill inventory](SKILL_INVENTORY.md).
