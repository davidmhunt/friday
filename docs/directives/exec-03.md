# exec-03: Config validation, `friday parse --json` fields, and step-commit matching for resume and reviewers
Status: done
Goal: execute-resume
Node: any
Deliverable: code
Land: goal
Verify: uv run --with pytest --with pyyaml pytest -q tests/test_friday.py
Hardware: none

## Goal
`.claude/friday.json` (and `.agents/friday.json`) supports `reviewer_count` and optional `reviewer_focus` with `friday check` validation, `friday parse <id> --json` exposes them, and `lib/friday_core.py` provides canonical step-commit matching and confirms empty check-only step commits appear in `friday commits <id> --json`.

## Steps
1. In `lib/friday_core.py`, add config validation in `config_issues()` for `reviewer_count` (positive integer `>= 1`, default `1`; reject booleans, non-integers, or `< 1`) and `reviewer_focus` (list of non-empty strings, length `<= reviewer_count`), plus a helper `reviewer_config(root)` returning `{"reviewer_count": int, "reviewer_focus": list[str]}` with safe fallback defaults when invalid or absent.
2. In `lib/friday_core.py`, add a helper `committed_step_numbers(commits, directive_id)` that parses step numbers from commit subjects matching `<id> step N` (word-bounded so `step 1` does not match `step 10`, case-insensitive on `step`) and verify `directive_commits()` preserves empty commits (`git commit --allow-empty`) that carry `Directive: <id>` (not dropping them as plan-only).
3. In `bin/friday`, include `reviewer_count` and `reviewer_focus` in `cmd_parse()` JSON output for a directive.
4. Add unit tests in `tests/test_friday.py` covering `reviewer_count`/`reviewer_focus` validation and defaults, `friday parse <id> --json` output, `committed_step_numbers()` matching (including non-contiguous steps and `step 1` vs `step 10`), and an empty commit with `Directive: <id>` appearing in `friday commits <id> --json`.

## Out of scope
- Changes to `workflows/execute.js`, `workflows/execute.py`, or `antigravity/skills/execute/SKILL.md` (covered in `exec-04`).
- Documentation updates in `docs/spec.md` and `docs/workflow.md` (covered in `exec-05`).

## Log

### 2026-12-18
Commits:
- fd94fd0 exec-03 step 1: validate reviewer_count and reviewer_focus and add reviewer_config helper
- f53d817 exec-03 step 2: add committed_step_numbers helper
- 5dc6158 exec-03 step 3: include reviewer_count and reviewer_focus in friday parse JSON
- 8be4f7a exec-03 step 4: add unit tests for reviewer config, parse JSON, and step-commit matching
Verify: Verify passed: uv run --with pytest --with pyyaml pytest -q tests/test_friday.py
Independent review: no gaps
