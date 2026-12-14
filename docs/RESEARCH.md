# Evidence and verification

Reviewed on 14 December 2026. Program-specific behavior may change. The inventory stores the audited versions separately from live presence.

| Decision | Primary reference | Limitation and local check |
|---|---|---|
| Atomic task and event claims | [SQLite transactions](https://www.sqlite.org/lang_transaction.html) | A contending writer can fail. SQLite 3.53.4 transaction and duplicate tests exercise conflict paths. |
| Consistent snapshots | [SQLite backup API](https://www.sqlite.org/backup.html) | External blobs require a separate copy and checksum. Restore a known result. |
| One foreground dispatcher | [Windows mutexes](https://learn.microsoft.com/en-us/windows/win32/sync/mutex-objects) | Abandonment requires reconciliation. Test a deliberately interrupted holder. |
| Child lifetime control | [Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) | External services remain independent. Verify descendant exit after abrupt controller termination. |
| Claude Code 2.1.346 | [Programmatic use](https://code.claude.com/docs/en/headless) | Use supported native login and no bare mode for subscription access. Validate result envelope. |
| Codex 0.177.4 | [Noninteractive execution](https://developers.openai.com/codex/noninteractive/) | Require the completed turn in JSONL. Check output after CLI upgrades. |
| Antigravity 1.5.30 | [Headless mode](https://antigravity.google/docs/cli/headless/) and [credit settings](https://antigravity.google/docs/cli/credits/) | Validate selected model and credit restriction before live use. |
| Hermes 1.0.3 | [Release](https://github.com/NousResearch/hermes-agent/releases/tag/v1.0.3) | Conversational client only. Compare local install stamp to 0d11464. |
| Existing local engines | [Ollama FAQ](https://docs.ollama.com/faq) and [llama.cpp CLI](https://github.com/ggml-org/llama.cpp/blob/master/tools/cli/README.md) | Availability of a flag is weaker evidence than observed behavior. Test idle inference separately, with no model download. |
| Portable skill folders | [Agent Skills specification](https://agentskills.io/specification) | Test loading, scripts, paths, tool names, network and manual invocation requirements before enabling a new client. |

Research demonstrates supported integration points. It cannot establish entitlement, correct behavior in a particular account or the outcome of a future remote task.
