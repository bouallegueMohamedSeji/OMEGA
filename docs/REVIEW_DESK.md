# Omega Review Desk

Double-click [OmegaDesk.cmd](../OmegaDesk.cmd). From any PowerShell terminal use `& "$HOME\Omega\omega.cmd" desk`. The console and the Desk share the same task journal. Keep one foreground worker at a time.

## Try it in three clicks

1. Click **Try an example**. The Desk selects Word count and Offline.
2. Click **Review plan**. Read the destination and the proposed check. No task has started.
3. Click **Run locally**. The sample returns nine words in three lines. Omega repeats the calculation. It works without a GPU or internet connection and saves a regular local task.

## Work with a model

Choose **Ask a model** and use the Destination menu. Local choices use installed weights. Cloud choices require a mode such as Balanced or Deep. Offline and Local restrict the menu. Use only general text. Never paste credentials or material from a protected environment.

- **Review plan** checks the destination. Editing the text, mode or route requires a fresh preview. Ctrl+Enter also previews.
- **Queue locally** saves a local model request for later. Waiting tasks do not start automatically. Select one and choose **Resume locally** to review its saved settings.
- **Review cloud send** shows the prompt Omega will pass to one selected provider. Confirm public content, included usage and disabled overages. The checkbox starts empty. Escape, closing the dialog and Go back decline. No automatic switch from local to cloud occurs.
- **Stop** requests cancellation for the current foreground job. Let the worker exit. The controller may require reconciliation for uncertain effects. See [Operations](OPERATIONS.md) before retrying.
- **Open saved answer** reads the selected result and checks its checkpoint. Select **Accept answer** after reviewing the result, or **Cancel task** to decline an unfinished task. A cancellation retains the record. It does not undo outside actions.
- **New request** starts another draft. Control+N is the shortcut. **Refresh** or F5 updates the queue and resource snapshot. The text above the result belongs to the current draft. Selecting a task never loads its original request into that draft.

## What the evidence means

A repeated tool calculation checks consistency. Model text receives a format check. A human acceptance records a decision. Neither the format check nor the decision establishes factual accuracy. The checkpoint digest identifies stored encrypted content. The task list contains metadata only, with recovery cases and pending decisions first.

Use `/board`, `/proof ID` and `/help all` in [Vessel](VESSEL.md). Other authorized general agents can read the same metadata using the following one-shot commands.

```powershell
$omega = "$HOME\Omega\omega.cmd"
& $omega board
& $omega proof YOUR_TASK_ID
& $omega doctor
```

The Desk is a text workspace. Native agents keep their separate full editing interfaces. No new agent permissions or continuous monitoring are active. See the [source review, tests and rollback notes](REVIEW_DESK_RESEARCH.md).
