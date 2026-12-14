# Operational store

The exact DDL is [001_foundation.sql](../migrations/001_foundation.sql). Tables cover schema version and checksum, projects, tasks, attempts, checkpoints, events, effects, capability catalog, provider health, resource leases, verification, measurements and approvals.

Use local NTFS. The database requires WAL, foreign keys, full synchronization, bounded lock waits and one immediate transaction per state change. Runtime creates the database on the first execution. A migration checksum mismatch blocks opening an incompatible schema. Never copy a live main database file alone.

- A UUID identifies a task. Its policy snapshot includes the requested mode, classification, tool, selected provider, allowed subscription list and local model. No account credentials are stored.
- A dispatched attempt has a unique intent and one resource lease. The runner records the gate PID and Windows creation timestamp. Effects use an attempt key. Reconciliation, not the key, prevents replay across different attempts.
- The current task row and its event are committed together. A checkpoint contains a DPAPI file reference and ciphertext SHA-256. Completed outputs can be restored on the same Windows user profile.
- Catalog refresh replaces observed metadata. Measurement rows survive catalog refresh. Missing usage and peak values are null. A model result is accepted only after human verification.

Doctor checks database integrity, foreign keys and per-task event counts. Use [rollback](ROLLBACK.md) if integrity fails.
