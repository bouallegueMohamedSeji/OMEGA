# Selection policy

Start with an explicitly selected pure tool. Otherwise use a pinned route or the ordered candidates in [modes.toml](../config/modes.toml). Exclude candidates for privacy, locality, billing, provider state, executable, model presence or insufficient headroom. Recheck resources before managed launch. Results are observations, not model training.

| Mode | First preference if eligible | Effort hint |
|---|---|---|
| Eco | Local | Low |
| Fast | Antigravity | Medium |
| Balanced | Codex | High |
| Deep | Claude | Extra high |
| Local | Standalone llama.cpp | High |
| Offline | Standalone llama.cpp only | High |
| Research | Antigravity | Extra high |
| Creative | Claude | High |

The default classification is general and cloud is excluded. Only public requests with per-provider confirmation may go to the cloud. Preferred cloud ordering has no effect on unapproved requests. Research mode is text analysis in 4.1. No autonomous web browsing. A mode is not an increase in authority.

Quota failures and billing requirements block the corresponding shared pool. Authentication and model problems block the route. A short throttle retries after the greater of the provider hint or bounded backoff. Longer waits defer. Ambiguous operations pause. Use explicit manual revalidation after a confirmed reset. Unknown usage is never treated as free or unlimited.

Limits are one worker, no delegation, up to three candidates, two transient retries per adapter, ten minutes per attempt and thirty minutes of execution budget. Time limits govern managed jobs. They cannot cancel work already accepted by a remote service.
