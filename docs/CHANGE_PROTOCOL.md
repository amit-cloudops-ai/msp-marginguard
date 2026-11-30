# CHANGE PROTOCOL - how to stop fix-break-fix loops

The loop happens when changes are big, unplanned, and untested. Rules:

## Before building
1. State the goal in one sentence and the requirement ID(s) from `docs/requirements/requirements.md`.
2. List files to touch / files NOT to touch.
3. Run `make test`. Record baseline (all green? which fail already?).
4. If the task needs a new library/service: stop, write an ADR first.

## While building
5. One concern per change. No "while I'm here" refactors.
6. Write the test first for any financial or security logic.
7. Never edit the financial engine and the UI in the same change.
8. Never change a function signature without grepping every caller and updating them in the same change.

## After building
9. Run `make test` and `make lint`. Compare with baseline.
10. If something unrelated broke: **revert the change** (`git restore` / `git revert`), then diagnose. Do not stack patches on a broken state.
11. Update `docs/STATUS.md`. Commit with a clear message (`feat:`, `fix:`, `test:`, `docs:`).

## Bug fix rule (the 3-step)
1. **Reproduce** with a failing test (or exact steps).
2. **Find root cause** - write it in one sentence before touching code.
3. **Fix minimally**, rerun the full test suite. If the fix needs more than ~30 lines, stop and re-plan.

## Two-strike rule
If two fix attempts for the same error fail, STOP. Revert to last green commit, re-read the error and relevant files, and propose a different approach before coding again.

## Git hygiene
- `main` is always deployable. Work on branches: `feat/<short-name>`, `fix/<short-name>`.
- Commit small and often. Tag working points: `git tag green-YYYYMMDD-N`.
- Never commit with failing tests.

## Deploy rule
Deploy after every milestone, not only at the end. Never deploy untested code to the demo environment.
