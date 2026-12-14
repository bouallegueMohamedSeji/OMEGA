# Data boundaries

Omega 4.1 is a general-workspace CLI. Protected content is out of scope. No protected jobs, memory or accounts may enter the request, even if an agent has a local model. No parsing of existing session or chat histories is needed.

| Classification | V4.1 policy |
|---|---|
| Public | Eligible approved cloud or local routes |
| General | Local routes only |
| Private | Built-in literal tools only |
| Protected | Rejected |

Classification is declared by the caller. Pattern screening rejects some obvious credential strings but cannot reliably identify sensitive data. Never paste a secret. No sensitive information belongs in a task ID or metadata. Windows DPAPI protects persisted objectives and answers for the current user, with integrity checks during restore. The same Windows identity can decrypt them. Shell history, process arguments, agent-managed storage and terminal output may expose content. Current-user encryption does not isolate processes sharing that account.

Loopback telemetry and the opt-in Ollama client use fixed addresses without redirects or proxies. Offline generation selects the standalone binary and its offline flag. OS-wide network isolation has not been established. Unknown isolation excludes private model inference, MCP access and protected paths. No permissions or account settings have been changed.

Native clients may record their own history. The runner uses a reduced environment and unique working directory. It does not grant guaranteed OS sandboxing. Authorize only trusted public input with confirmed included billing. The user must verify overage settings. Omega never copies API keys, purchases credits or estimates their remaining quota.
