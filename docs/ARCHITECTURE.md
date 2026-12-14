# Execution boundaries

CLI → validate request → encrypted objective → SQLite queue → dispatch mutex → policy and health filters → resource checks → claim and intent → owned attempt → encrypted checkpoint → verification.

The Python package runs in a single foreground process. The CLI, optional Hermes client and other agents can submit work through the same launcher. Clients never write the journal. The named mutex elects the dispatcher. SQLite serializes state changes and accepts status or cancellation commands concurrently. One managed job may run at a time. There is no persistent server.

## Ownership

- The controller owns transitions. The scheduler coordinates cooperative jobs. Neither can prevent external applications from starting work.
- One adapter maps one task into a bounded execution attempt. Native agents retain independent sessions outside the runner. A successful exit gives a candidate output.
- A lightweight Python gate starts before the real child. The controller configures a kill-on-close Job Object, assigns the gate and records its identity before writing the launch request to its pipe. An orphaned gate has no instruction to execute if the parent disappears before assignment.
- Windows process containment is distinct from an OS data sandbox. External resources, pre-existing daemons and remote work may outlive local execution. Abnormal outcomes need reconciliation.
- Read-only queries expose metadata by default. Result content is explicitly retrieved. No model is loaded to inspect the queue.

The first implementation deliberately accepts literal requests and deterministic text tools. Native project writes, background execution, automatic memory promotion and multiple simultaneous workers are deferred.
