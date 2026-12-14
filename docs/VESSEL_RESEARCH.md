# Project Omega | What to adapt from other agents

**GitHub review and implementation record · 14 December 2026 · Vessel for Core 4.1**

The first improvement is a smaller amount of better evidence for each decision. A person can see the selected destination before sending. An agent can find a skill, locate the right function or check which adapters have actually produced accepted work. The controller retains a single journal and execution owner.

[Start Vessel](VESSEL.md) · [Architecture](ARCHITECTURE.md) · [Existing adapter contracts](ADAPTERS.md) · [Release plan](../PROJECT_OMEGA_MASTER_PLAN.md)

## Adapted in this build

| Reference | Useful idea | Omega implementation and limit |
|---|---|---|
| [Claude Code Best input](https://github.com/claude-code-best/claude-code/blob/cbb835937ade900da164eaf3df1d3bc18a2b74ec/src/components/PromptInput/PromptInput.tsx) and [footer](https://github.com/claude-code-best/claude-code/blob/cbb835937ade900da164eaf3df1d3bc18a2b74ec/src/components/PromptInput/PromptInputFooter.tsx) | Put model selection, task state, suggestions and short help near the draft. | Original Python console, responsive toolbar, command and model suggestions, task IDs, progress and a separate approval prompt. No fork runtime, provider setup or session imports. |
| [OpenAI Codex composer](https://github.com/openai/codex/blob/main/codex-rs/tui/src/bottom_pane/chat_composer.rs) | Editing, paste handling and submission deserve separate controls. | Multiline editing, in-memory recall, literal slash input and explicit submission. No bang-command execution or attachment staging. |
| [python-prompt-toolkit](https://github.com/prompt-toolkit/python-prompt-toolkit) | Reuse an editor supporting Windows consoles, history, completion and bracketed paste. | The only imported third-party packages added are prompt-toolkit 3.0.53 and wcwidth 0.9.6. Their wheels are hash-pinned and local to Omega. |
| [Aider](https://github.com/Aider-AI/aider) and its [repository map](https://aider.chat/docs/repomap.html) | Budget code context and start with the relevant definitions. | `map` gives module names, public symbols and line numbers using Python AST inspection. The map covers only Omega's own package. It uses keyword matching and a byte ceiling. Aider's reference graph and token ranking remain future experiments. |
| [Agent Skills](https://github.com/agentskills/agentskills) | Discover metadata first, load procedures only when needed. | `skills --find` filters existing registry names and origins, groups identical instruction files and shows manual, script and MCP indicators. It never invokes skills. |
| [OpenHands SDK state](https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-sdk/openhands/sdk/conversation/state.py) | Keep resumable state and events independent of the terminal. | The pre-existing SQLite journal powers `/queue`, `/events`, `/resume` and `/accept`. No second job database. |
| [Pi sessions](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md) | Context should have an identifiable parent. | Explicit `/follow` selects one accepted exchange in this session. Changing the model or mode drops it. Durable branch navigation is deferred. |

The suggested fork is a research reference. Its [README](https://github.com/claude-code-best/claude-code/blob/main/README_EN.md#license) states a research and education purpose and attributes Claude Code rights to Anthropic. The upstream [Claude Code](https://github.com/anthropics/claude-code) remains an independent native application. No fork source was copied into Omega, built, run or connected to credentials.

## What to prototype next, in order

These are proposed experiments. The work in this update stops at the foreground foundation. Existing agent profiles, external skill stores, shared inference settings and network policies remain separate.

| Priority | Upstream project | Experiment and acceptance criterion |
|---|---|---|
| 1 · Native agent handoff | [Agent Client Protocol](https://github.com/agentclientprotocol/agent-client-protocol), [initialization contract](https://agentclientprotocol.com/protocol/initialization) and [Python SDK](https://github.com/agentclientprotocol/python-sdk) | Probe the installed client's advertised protocol and capabilities in a disposable project. Start with a fake agent. Require initialization, permission denial, cancellation, event capture and disconnect handling. A missing feature keeps the existing launcher. An unknown side effect pauses the task. |
| 2 · Skill portability | [Agent Skills](https://github.com/agentskills/agentskills), [Anthropic examples](https://github.com/anthropics/skills) and [Goose recipes](https://goose-docs.ai/docs/guides/recipes/) | Trial one general text-only workflow. Record origin, version, allowed tools, required assets and a fixture. Have two authorized clients produce the same checked output. Fail closed when a dependency is missing. Promote by explicit approval only. |
| 3 · Verified routing | [Promptfoo](https://github.com/promptfoo/promptfoo), [Inspect](https://github.com/UKGovernmentBEIS/inspect_ai) and [SWE-bench](https://github.com/SWE-bench/SWE-bench) | Reuse their comparison and executable-check ideas in the existing tests. Compare eligible candidates on identical held-out tasks. Keep service availability and missing quotas separate from answer quality. No additional evaluation stack is required for the pilot. |
| 4 · Project memory | [Hermes Agent](https://github.com/NousResearch/hermes-agent) and [Pi session trees](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md) | Give a proposed memory a source task, evidence, owner, scope and approval state. Test correction, removal, reindexing and cross-project exclusion against a synthetic vault. Existing Obsidian notes remain authoritative. |
| 5 · Specialization | [OpenCode agent roles](https://opencode.ai/docs/agents/), [Oh My Pi](https://github.com/can1357/oh-my-pi) and [mini-SWE-agent](https://github.com/SWE-agent/mini-swe-agent) | Compare one focused editor with an editor plus a read-only reviewer. Use a disposable fixture, separate roles, one writer, a fixed deadline and failing tests. Keep the reviewer only if it catches more seeded mistakes within budget. |
| 6 · Visual context | [Playwright MCP](https://github.com/microsoft/playwright-mcp) and [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | Start with a user-selected local sample page. Compare a scoped accessibility snapshot to a selected screenshot. Verify field extraction, reject unrelated windows, keep an explicit origin and expire captured material. No continuous capture or automatic remote sharing. |

ACP concerns the client and the agent. MCP concerns connections to tools and context. Neither connection is permission to use every server, open another profile, spend credits or delegate. Preserve native skills, LSP diagnostics and application-specific interactions behind the owning client. No ACP bridge or new MCP server is active.

## How to choose the right agent

The workstation exposes six native agents and two inference engines. Omega has zero scored model attempts to date. These assignments are trial proposals. The [audit](AUDIT.md) records installed versions. A configured model name does not establish live entitlement.

| Candidate | First trial | Why try it | Evidence that earns the role |
|---|---|---|---|
| Codex | Repair a failing parser and run tests in a disposable project. | Its native coding workflow can be assessed with a diff and tests. | Hidden cases pass with minimal review and no unrelated changes. |
| Claude Code | Review the same change against project rules, then reverse the roles. | There are 88 existing Claude instructions to draw on. | Count seeded defects found and false positives with and without a matching skill. |
| Antigravity / agy | Give an independent plan based on the same reference pack. | A second implementation proposal can reveal conflicting requirements before editing. | Score coverage, unsupported claims and references that actually support each decision. |
| Gemma, GPT-OSS, Qwen3, Qwen4 | Extract fields, explain small diffs and summarize synthetic notes offline. | They can keep suitable tasks moving during outages. Test one at a time after admission. | Measure exact fields, omissions, first valid answer time, peak memory and resource rejections. |
| Hermes Desktop | Reconnect to a task by ID in an isolated general profile when available. | It is the preferred conversational interface. | Reopening the task never launches a duplicate worker. |
| OpenCode and OMP | Study read-only exploration and diagnostics in isolated fixtures. | Separate review may reduce edit mistakes. Existing profiles stay excluded. | A reviewer finds a known bug without modifying the workspace. |
| Built-in tools | Normalize JSON, count, sort and hash. | These operations have exact answers. | Recompute and compare locally. |

### Proposed first comparison

1. Use a parser with empty and Unicode inputs, a review with two planted regressions, a requirements document with one conflict and a table with one missing value. Add two unseen variations of each. Keep expected answers out of prompts.
2. Rotate candidate order. Use identical public input, deadlines, edit scope and tests. Compare native editing separately from text-only tasks. Vessel model adapters currently handle text only.
3. Record task class, provider, observed model and version where available, client version, input digest, allowed tools, time, outcome, test evidence and human corrections. Billing and resource denials affect availability. A failed assertion on a delivered answer affects quality.
4. Hide provider names from reviewers. Rank verified success first, correction time second and latency third. Three examples per class only provide exploratory evidence. Repeat on fresh fixtures before changing defaults. Privacy and authorization violations disqualify the route.
5. Confirm included usage and disabled overages per cloud submission. Applications may share a quota. An uncertain external outcome requires reconciliation.

### Skill migration decision

Keep all 138 catalog entries in place. The refresh found 134 distinct instruction-file hashes. Two documents each appeared under three origins. Scripts, assets and permissions may differ. Filter with `/skills claude` or `omega.cmd skills --find "claude"`. Review simple instructions for portability, package approved general workflows once under Omega and keep client-specific hooks with their owner. Reevaluate changed fingerprints before promotion.

## Validation and change inventory

The Windows suite passed 81 tests, including 17 new tests. Controlled cases cover pasted input, multiline submission, history, simulated approvals and declines, interrupted cloud calls, context resets, local admission, result review, CLI compatibility, map scope and metadata grouping. A live terminal exercised completion, model selection, discovery and resource preflight. The occupied GPU was left untouched. Production inference, account entitlements, real client cancellation and cross-client handoffs remain unverified.

| Change | Paths relative to Omega |
|---|---|
| New terminal | `Vessel.cmd`, `omega/vessel.py`, `omega/vessel_editor.py`, `requirements-vessel.txt`, `.vessel-lib/` |
| New shared views | `omega/skill_catalog.py`, `omega/views.py` |
| New tests and documentation | `tests/test_vessel.py`, `docs/VESSEL.md`, `docs/VESSEL_RESEARCH.md` |
| Updated source and metadata | `omega/cli.py`, `omega/adapters/hermes.py`, `.gitignore` |
| Updated instructions | `AGENTS.md`, `.agents/skills/omega-core/SKILL.md`, `README.md`, `docs/OPERATIONS.md`, `PROJECT_OMEGA_MASTER_PLAN.md` |
| Operational changes | Refreshed Omega's capability metadata and registry events. Source backup, state snapshot and `backups/installation-vessel.json` fingerprint manifest. No schema migration. |

See [maintenance and rollback](VESSEL.md#maintenance-and-rollback). Existing provider profiles, scheduled tasks, shared Ollama settings, global packages and PATH entries were left unchanged.
