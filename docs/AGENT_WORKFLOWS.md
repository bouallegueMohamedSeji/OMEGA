# General agent workflow

1. Classify inputs before submitting them. Confirm that the prompt is self-contained. Use the approved project interface.
2. Define acceptance criteria, preview the route and reserve enough budget. Use a pure tool where possible.
3. Submit a single job. Keep the returned task ID. Inspect state through the CLI instead of launching overlapping agents.
4. On failure, inspect the latest attempt, verify any external effects and reconcile before resumption.
5. Review the resulting artifact against the original criteria. Accept only after verification. Record unresolved issues separately.

In later releases, concurrent implementation should use distinct worktrees and fixed file ownership. No merge, commit, push or deployment occurs as part of this runner.
