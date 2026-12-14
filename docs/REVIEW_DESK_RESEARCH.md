# Omega usability and verification review

**14 December 2026 · Windows · Foreground controller**

## Nine sources, nine decisions

| Source | What we took from it | Boundary |
|---|---|---|
| [Argona0x on team roles](https://x.com/Argona0x/status/2131361117590913330) | Separate the planner, worker and checker. Let a person see who owns a decision. | Selecting a role conveys no additional tool permissions. |
| [Orca](https://github.com/stablyai/orca) | Put the task list, results and decisions together. | Preserve one foreground execution owner. Remote access and parallel workers remain outside this release. |
| [Swarmchase fleet investigation](https://swarmcha.se/posts/chinese-agent-fleet-full-report) | Treat the authors’ reported incidents as a warning about missing oversight. Give every run a named owner and a stop path. | No replication, autonomous web interaction or shared access to external accounts. |
| [Argona0x on graph engineering](https://x.com/Argona0x/status/2080626046903157126) | Show which step is waiting, what it needs and when work must stop. | Use the existing task states. Avoid a second scheduler. |
| [0xarcos on verification](https://x.com/0xarcos/status/2123038548580245659) | Ask what a check proves. A verifier should be able to disagree with the worker. | Product claims and advertised throughput are unverified. Recompute what can be reproduced locally. |
| [ECC](https://github.com/affaan-m/ECC) | Select the smallest useful set of capabilities and check changes against regression cases. | Leave third-party hooks, global memory and mass imports disabled. |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) | Make continuity and model choice explicit across sessions. | Keep task state in Omega. Preserve the existing Hermes profile. |
| [CC Switch](https://github.com/farion1231/cc-switch) | Make route selection and availability visible together. | No edits to provider configuration, authentication or proxy settings. |
| [gstack](https://github.com/garrytan/gstack) | Reproduce the user-visible issue, test the fix, report evidence and remaining uncertainty. | An automated check cannot grant user acceptance. |

The X article bodies were available through public FxTwitter mirrors. We used their design ideas as hypotheses. No external repository code was executed or imported.

## Reproduced before implementation

A synthetic journal and a simulated occupied GPU reproduced the following without model calls.

- `/help` occupied 32 lines. The natural spelling `/models` returned an unknown command.
- `/inspect` produced 25 lines of JSON even for a single queued request.
- A 40-column landing page contained a 58-character line.
- With Balanced mode and Antigravity, the displayed model had an xhigh suffix while the adapter resolved a high suffix. A consent prompt should identify the actual selected route.
- An occupied GPU prevented inference. The command provided no way to keep the rejected draft in the queue without re-entering it.

## Two external reviews before implementation

Both reviewers received a concise summary of each public reference and a generic product brief. No private files, user history, personal prompts, authentication material or protected lab data were supplied as review content. The returned suggestions were advisory. Claude and Gemini did not directly modify the workstation. Subscription use was limited to the requested consultation. The first Claude invocation ended without retained review text. A separate critique of the proposed interface supplied the Claude findings below.

| Reviewer | Recommendation | Decision |
|---|---|---|
| Gemini 4 Hydrogen XHigh through Antigravity | A native Tk workspace with task context on the left, a plain-language decision in the center and evidence on the right. Separate planning, execution and checking. | Implemented a three-pane Desk using installed Tk 9.0. The first-run path is a built-in word count. It works without a model. |
| Claude Opus 5.5 through Claude Code | Show the destination and exact outgoing prompt. Default to declining. Move work off the UI thread and wait for the stop signal. Distinguish checked outputs from human acceptance. | Implemented a single-use confirmation, immutable draft, foreground worker, UI event queue and read-only evidence view. Review acceptance is bound to the opened task and artifact. |

**What changed after review.** Gemini's initial example assumed permission to edit a folder and restore it from a snapshot. Core 4.1 has text checkpoints. The Desk therefore accepts text and offers no filesystem management or universal undo. A Stop request is cooperative and can leave an external task in recovery. It never claims a remote operation has been reversed.

## What the controller can prove

- **Plan** validates the selected route and input. A local request gets a resource check. A cloud preview reports known blocks without promising quota or initiating inference. A plan is cleared after edits.
- **Run** creates one saved task, keeps the original ID visible and dispatches one foreground worker. Local inference can be queued explicitly. Existing workloads stay in place.
- **Check** displays recorded evidence. Explicitly opening a saved answer checks artifact integrity. Deterministic tools rerun on the original input and compare answers. This catches changed or inconsistent outputs. A bug shared by both calculations may still escape detection.
- **Decide** requires reading a model answer and confirming it. The journal records human acceptance. Neither acceptance nor a valid response structure proves a factual claim. A cloud call is a single selected destination per submission, subject to the controller's existing bounded retry policy.

## Results and follow-up

The Windows suite passed **100 tests**. Nineteen were added for this release. Tests exercised real Tk widgets on hidden windows with isolated journals. Worker calls were simulated. The public design consultation used the real reviewers separately. It is not a benchmark of the inference adapters. A visible launcher smoke test checked the layout and example.

| Failure case | Observed outcome |
|---|---|
| Occupied GPU | Local queuing kept the draft. The first test caught a disabled queue button. The corrected flow queued and resumed after simulated release. |
| User declines, dismisses approval or changes a draft | No provider call. A second cloud request requires a fresh choice. |
| Model responds after a stop | The cancelled request stays cancelled. A late answer is not presented as successful. |
| External result is uncertain | The controller requires reconciliation. The Desk does not retry it. |
| Checkpoint differs or recomputation disagrees | Open fails and the decision stays locked. |
| Gemini label and prompt review | Tests compare the displayed model and composed prompt to the actual adapter arguments across eligible modes. |
| Narrow terminal | The landing page wraps at 40 columns. Help fits in six lines. Detailed commands remain available. |
| No user code execution | The board and proof views read metadata only. Opening a result is explicit. |

### Next experiments

1. **Better task context**. Let users assign optional private local titles and acceptance criteria. Keep them encrypted and out of the inbox by default. Test corrections and removal before treating this as project memory.
2. **Independent completion checks**. Compare structured outputs to a user-approved reference or a separate fixture. Show a difference and distinguish a failed check from a reviewer preference.
3. **Portable handoffs**. Trial a separate read-only review on a public test project. Show a redacted handoff preview, pin the checker and deny unrequested tool access. Test cancellation, disconnects and stale artifacts before enabling native project edits.
4. **Measured routing**. Compare the same public fixtures across eligible tools and models. Track errors, waiting time and human corrections separately. Two useful design reviews do not establish an overall winner.

## Release inventory and rollback

Added `OmegaDesk.cmd`, `omega/desk.py`, `omega/review.py`, `tests/test_desk.py`, `docs/REVIEW_DESK.md` and this report. Updated `omega/cli.py`, `omega/vessel.py`, `omega/adapters/base.py`, `omega/adapters/antigravity.py`, `README.md` and `docs/VESSEL.md`. No schema migration, new dependencies, global hooks, credential changes or background services.

The previous source is in `backups/pre-desk-20261214T154452Z`. The state snapshot is `backups/20261214T154452Z-2fce83b5`. The prior fingerprint manifest is `backups/installation-vessel.json`. To reverse this update, close the Desk and Vessel, preserve any later edits, compare original hashes and restore only the six changed files from the source backup. Set the added files aside. Retain the live journal. Run doctor and the previous tests. Use [state restoration](ROLLBACK.md) only when separately required.
