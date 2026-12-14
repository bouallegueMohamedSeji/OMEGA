# Journal and state machine

Each event has a UUID, nullable task ID and sequence, UTC timestamp, actor, event type, version and small JSON payload. A task increments its revision with each event. Global registry, health and backup events use null task IDs. The CLI displays up to the last 100 entries in reverse insertion order. No asynchronous event bus runs.

1. CREATED → VALIDATED → QUEUED. The request is validated before storage.
2. QUEUED → RUNNING after a serialized claim, with an effect intent written before the worker starts.
3. RUNNING → VERIFYING → COMPLETED when checks and required acceptance succeed. Failed output structure ends the attempt as FAILED.
4. Resource contention, policy limits or transient errors may leave WAITING_RESOURCE, WAITING_APPROVAL, PAUSED or RETRY_WAIT. Resume explicitly.
5. CANCEL_REQUESTED triggers cooperative observation followed by termination of owned work after the grace interval. A remote operation of uncertain status requires RECOVERY_REQUIRED.
6. A crashed worker is reconciled at recovery or dispatch. A prior process that might remain alive blocks dispatch. Pure operations can return to PAUSED. Human reconciliation controls opaque effects. Completed, cancelled and failed tasks are terminal.

Events cover task states, provider observations, resource allocation/release/contention, worker attempts, checkpoints, approvals, recovery, verification, skill discovery, registry refresh and backups. The schema intentionally excludes raw prompts. Memory changes and skill promotions are reserved for later releases.
