# P2 friendly path (no-decision subset) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Make everyday use possible from a browser window: ask, see progress, read, accept. Do this without changing any safety policy.

**Architecture:** One new module, `omega/web/`, contains a stdlib `ThreadingHTTPServer` bound to 127.0.0.1 plus one static `index.html`. It reuses `review.Draft`, `cli.execute`, `controller.dispatch` and `messages`, exactly as the Desk does. A single worker thread runs dispatch.

**Tech Stack:** Python 3.15 stdlib, vanilla HTML/CSS/JS (no build step).

**Spec:** `docs/CLAUDE_INDEPENDENT_REVIEW.md` §9, §15 (items 14, 15, 18, part of 19), §18 P2.

## Global Constraints
- No new dependencies and no new background service. The server runs only while its console window is open.
- These stay unchanged:
  - The class gate.
  - Confirmation on every cloud send. The dialog shows the exact composed payload, and the user must tick a box.
  - `automatic_spend = 0`.
  - The never-evict rule.
  - `max_workers = 1`.
- Web security:
  - Bind to loopback on a random port.
  - A per-launch token, delivered once through the launch URL and then kept in an HttpOnly SameSite=Strict cookie.
  - `Host` must be loopback:port.
  - Every POST needs `Origin` to equal the server origin.
  - Every response carries `Content-Security-Policy: default-src 'self'`; no inline script except from the served page itself.

## Review Focus
1. A request without the cookie, with a foreign Host, or a cross-origin POST is refused with 403.
2. Cloud send without `approved=true` never creates a task.
3. Two sends at once: the second gets `worker_busy` and no second dispatch.
4. Accept without first fetching the result is refused.
5. A local prompt over the model's budget is refused before any task is created, and the cap is shown.

## Deferred (owner decision)
Stored per-provider consent, follow-ups on unrated answers, per-resource leases, a background dispatcher.

### Task 1: Local resource fixes
- `config/resources.toml`:
  - Add `coexist_max_mib = 2048`.
  - Per-model `context` (gemma `16384`, already shown at 16K in `docs/BENCHMARKS.md`; others keep `6144` until measured).
- `resources.telemetry`: `resident` counts only Ollama models with `size_vram > coexist_max_mib` (qwen3guard and nomic-embed coexist). VRAM headroom is still checked.
- `adapters/ollama.py`:
  - Apply the same filter.
  - Send `keep_alive: 0`, so Omega's own call never leaves a resident model that blocks the next task.
  - Use the per-model `num_ctx`.
- `adapters/llamacpp.py`: per-model `-c`.
- `adapters/base.build`: the local cap is `(context - 2050 - 256) * 3` bytes, computed from the model. This replaces the fixed 3,800.
- Tests:
  - `test_scheduler.test_small_resident_coexists`
  - `test_adapters.test_local_budget_per_model`
  - Update the Vessel shorten test.

### Task 2: Web server (`omega/web/__init__.py`)
- `serve(root, cfg, open_browser=True, port=0) -> (server, url)`.
- `GET /?t=TOKEN` sets the cookie and redirects to `/`.
- `GET /api/status` returns gpu, providers and models.
- `GET /api/board` returns board rows with a decrypted 80-character title.
- `POST /api/plan` takes `{route, mode, text}` and returns `{blocked, message, button, destination, payload, bytes, cap}`.
- `POST /api/send` takes `{route, mode, text, approved, enqueue}` and returns `{id}`, or 409 `worker_busy`.
- `GET /api/task/ID` returns the summary, the proof, the last 20 events and `running`.
- `GET /api/task/ID/result` returns the output and records the opened hash.
- `POST /api/task/ID/{accept,cancel,resume}`.
- Every error returns `{code, message, button}` through `messages.explain`.
- `omega web` subcommand and `OmegaWeb.cmd`. The page opens in Edge `--app` if Edge is found, otherwise the default browser.

### Task 3: Page (`omega/web/index.html`)
- **Layout:** task list | conversation | activity.
- **Composer:**
  - Route picker.
  - Mode (Private/Balanced/Best, mapped to local/balanced/deep).
  - Live byte meter against the route's cap.
  - Attach `.txt`/`.md`, read as literal text.
- **GPU-busy card:** Wait (re-plans every 15 s and sends when ready), Ask cloud, Save for later.
- **Cloud dialog:** shows the exact payload and needs an explicit tick.
- **While running:** elapsed / limit timer and Stop.
- **Answers:** Accept / Reject with evidence.
- **Accessibility:**
  - `role=log aria-live=polite` and `role=status`.
  - `role=dialog aria-modal`.
  - Visible `:focus-visible` ring.
  - Keys: Ctrl+Enter, Ctrl+N, Ctrl+., Esc.
  - `prefers-reduced-motion`.

### Task 4: Tests (`tests/test_web.py`) and docs
- Security tests 1–3 above.
- Deterministic round trip.
- Mocked cloud round trip with accept-after-result.
- Required ARIA roles present.
- Add a README section.
