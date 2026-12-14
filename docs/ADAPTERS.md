# Adapter contracts

Use `omega.cmd status --json` from an authorized client. Send a literal request to run and retain the returned ID. The CLI owns the operational state. The adapter layer supplies argument vectors, stdin and strict final-output extraction. The controller performs discovery, admission, registration, cancellation, timing, error normalization and recovery.

| Worker | Execution | Result |
|---|---|---|
| Claude | Print mode, Opus, safe mode, strict MCP, empty tools and no session persistence | Successful JSON result |
| Codex | Native exec, ephemeral, read-only sandbox, ignore user config, pinned model | JSONL final agent messages ending in completed turn |
| Antigravity | Hydrogen, plan mode, sandbox, personal credits disabled for the invocation | SUCCESS response envelope |
| llama.cpp | Existing GGUF, offline, single turn, 6,144 context, bounded generation | Marked final text |
| Ollama | Explicit opt-in to existing loopback service, manifest digest preflight, no redirects | Completed chat response |
| Deterministic | Built-in pure functions | Recomputed matching JSON |
| Hermes | Optional client descriptor and launcher | No independent job queue |

Native agents receive instructions to answer without tools. Some native clients support more capabilities outside the runner. A prompt cannot enforce tool restrictions. Public cloud routes are inappropriate for confidential requests. Model-native history and session continuation are not prerequisites for task recovery.

Provider commands are constructed without shell interpolation. A Python gate launches each child below an owned Windows process group. Cancellation targets only the owned process tree. No generic shell or MCP invocation is offered. All native integrations need separate live testing before high-value use.
