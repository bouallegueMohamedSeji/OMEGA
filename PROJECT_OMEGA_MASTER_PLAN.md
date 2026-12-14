# Project Omega · independent intelligence system

**4.1 foreground foundation | 14 December 2026 | Windows**

The personal assistant should survive changes of provider and UI, retain verified project context, and leave existing confidential environments independent. The controller owns task execution and records. Native apps retain their own sessions and authentication. Hermes can be a conversational front end once a separate general profile is approved. The CLI is usable independently.

## Architecture decisions

1. The three council voters preferred a SQLite controller over per-job JSON or Hermes-owned queues. One transactional journal links claims, attempted actions, checkpoints and outcomes. Windows Job Objects give the runner control of the processes it starts. Rollback and external effect reconciliation remain separate duties.
2. A managed job has one execution owner. A conversational client may request work, inspect the journal through the CLI and deliver verified results. It may not dispatch another writer when the controller is absent. Exit stops foreground work. A queued task requires explicit resumption.
3. Each native CLI invocation is an opaque operation. A local replacement can address a portable request from its saved objective after the prior attempt is resolved. Cross-provider transfer of live sessions and arbitrary partial edits is unsupported. A database key cannot prevent an external action that has already happened.
4. Availability, quality, billing and authorization are separate properties. The local policy limits cost and exposure before a route is considered. Provider eligibility is checked again on resume. Mode selection never expands permissions.
5. Local registration preserves original model installations and skill directories. Expose a missing capability once through a tested adapter or a reviewed project skill. Record provenance, versions, portability and access limitations. Do not copy credentials or enable every integration globally.
6. No continuous recording, autonomous background work or agent-generated durable knowledge in this release. Proposed perception capabilities include user-selected screenshots, video, documents and audio. They require their own access policy and measurements before activation.

## Four releases

| Release | Responsibility | Exit gate |
|---|---|---|
| 4.1 | Foreground CLI, transaction journal, discovery, admission, adapters, recovery and verification | Local smoke tests, isolated failure tests, followed by separately identified live integration checks |
| 4.2 | Personal and project memory, traceable corrections, scoped retrieval and selected document or image input | Recall and removal verified across approved sources, zero cross-project leakage in tests |
| 4.3 | Experience-based routing, evaluated skill sharing, restricted collaboration, perception and tools | Paired task benchmarks, versioned skill approvals, independent verification |
| 4.4 | Approved proactive work, monitoring and optional voice interaction | Named owner, explicit schedule, spend and resource limits, cancellation and expiry |

## Ownership of the seven memory categories

Working state, episodic events and performance observations belong in local SQLite. Approved personal knowledge belongs in Markdown. Project decisions live in versioned project documents. Procedural knowledge remains in approved skill packages. Semantic search indexes are rebuildable derivatives. Future memory promotion needs provenance and correction history. No index has authority over the original.

## Installation status

The foreground CLI is installed side by side. Both Windows launchers, the journal, the local deterministic path, resource admission, job containment and a snapshot restore were exercised. The initial 64 tests passed. The [Vessel terminal](docs/VESSEL.md) adds a foreground editor and shared views for agents, skills and source symbols. The expanded suite passed 81 tests. See the [GitHub review and proposed trials](docs/VESSEL_RESEARCH.md). Cloud dispatch, actual LLM responses through the production adapters and active Hermes integration remain separate live validation steps. No existing profile has been linked or changed. The full user interface can be reached from any permitted terminal through the absolute launcher.

## Operating evidence

See [the audit](docs/AUDIT.md), [architecture](docs/ARCHITECTURE.md), [database](docs/DATABASE.md), [events](docs/EVENTS.md), [adapters](docs/ADAPTERS.md), [routing](docs/ROUTING_POLICY.md), [privacy](docs/PRIVACY_AND_ISOLATION.md), [resources](docs/RESOURCE_MANAGEMENT.md), [verification](docs/BENCHMARKS.md) and [roadmap](docs/ROADMAP.md). An installed capability is a candidate until it passes its own test. This document is a release plan, not evidence that every future feature is operational.
