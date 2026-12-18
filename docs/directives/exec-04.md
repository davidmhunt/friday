# exec-04: Resume from committed steps, `--from-step N`, and parallel reviewers in `workflows/execute.js` and `workflows/execute.py`
Status: approved
Goal: execute-resume
Node: any
Deliverable: code
Land: goal
Verify: uv run --with pytest --with pyyaml pytest -q tests/test_friday.py tests/test_execute_py.py
Hardware: none

## Goal
Both `workflows/execute.js` (Claude Code) and `workflows/execute.py` (Antigravity) skip already-committed steps on resume (with `--from-step N` override), instruct implementers to use the `<id> step N: <summary>` commit subject convention (allowing empty commits for check-only steps), and run `reviewer_count` independent reviewers in parallel with optional `reviewer_focus` lines in both review rounds.

## Steps
1. In `workflows/execute.js`, parse optional `--from-step N` from string or object `args` (validating `1 <= N <= steps.length`). After `friday parse --json`, if `--from-step N` is given, skip steps `< N` and log why; otherwise run `friday commits <id> --json` (handling exit 3 as no commits) and skip every step `n` with a matching `<id> step n` commit (word-bounded), logging skipped steps and commit SHAs. Update the implementer prompt to require commit subjects `<id> step N: <summary>` and allow `git commit --allow-empty` for check-only steps (while still appending findings to `runs/<id>/notes.md`).
2. In `workflows/execute.js`, update the Review phase to read `d.reviewer_count` (default `1`) and `d.reviewer_focus` (default `[]`). Run all `reviewer_count` verifiers in parallel (`Promise.all`), labelled `verifier` when count is 1 and `verifier 1/N`..`verifier N/N` when `N > 1`, appending each reviewer's optional focus line when present. Merge all gaps and unmet acceptance items from every reviewer; if any exist, run the fix round, re-verify, and re-run all `N` reviewers in parallel in round 2, blocking if any gaps remain.
3. In `workflows/execute.py` and `antigravity/skills/execute/SKILL.md`, implement exact parity with `execute.js`: accept `from_step` in `Args` (and `--from-step N` in string args), inspect `friday commits <id> --json` via `run_cli` to skip committed steps (or `< from_step`), log skipped steps and reasons, update the implementer prompt for `<id> step N: <summary>` and `--allow-empty`, and run `reviewer_count` read-only verifiers in parallel (`asyncio.gather`) with optional `reviewer_focus` in both round 1 and round 2.
4. Add tests in `tests/test_friday.py` (stubbed `execute.js`) and `tests/test_execute_py.py` (`execute.py`) proving: steps `1..k` committed dispatches no implementer for `1..k`; non-contiguous committed steps (e.g. 1 and 3) run only the missing step (2); no commits behaves as before; `--from-step N` runs `N..end` unconditionally; and `reviewer_count: 2` with optional `reviewer_focus` runs two reviewers in parallel in round 1 and round 2 with combined gap reporting.

## Out of scope
- Changing `.claude/friday.json` config parsing or `friday parse --json` (done in `exec-03`).
- Spec and documentation updates (done in `exec-05`).

## Log
