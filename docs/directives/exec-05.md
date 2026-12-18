# exec-05: Spec, workflow docs, and agent instructions for step-naming, resume, and configurable reviewers
Status: done
Goal: execute-resume
Node: any
Deliverable: doc
Land: goal
Verify: uv run --with pytest --with pyyaml pytest -q tests/test_docs.py tests/test_spec.py && uv run --with pytest --with pyyaml pytest -q && claude plugin validate .
Hardware: none

## Goal
`docs/spec.md`, `docs/workflow.md`, agent prompts, and skills accurately document the `<id> step N: <summary>` commit convention (including empty commits for check-only steps), auto-resume and `--from-step N`, and `reviewer_count`/`reviewer_focus` in `.claude/friday.json`, with the full test suite and plugin validation green.

## Steps
1. Update `docs/spec.md` Section 8 (The execute workflow) to document `<id> step N: <summary>` commit subjects, `--allow-empty` for check-only steps, auto-resume from `friday commits <id> --json`, `--from-step N`, and parallel reviewers (`reviewer_count` and `reviewer_focus`), and add `reviewer_count` and `reviewer_focus` to Section 11 (Project config).
2. Update `docs/workflow.md`, `agents/implementer.md`, `antigravity/agents/implementer.md`, and `skills/directive/SKILL.md` so they match the spec (linking to `docs/spec.md` rather than duplicating it).
3. Run `tests/test_docs.py`, `tests/test_spec.py`, the full `pytest` suite, and `claude plugin validate .` to confirm docs, spec, tests, and manifests agree.

## Acceptance
- `docs/spec.md` documents `reviewer_count`, `reviewer_focus`, `<id> step N: <summary>`, empty commits for check-only steps, auto-resume, and `--from-step N`.
- `agents/implementer.md` and `antigravity/agents/implementer.md` match the step commit subject convention and empty-commit rule.
- `tests/test_docs.py`, `tests/test_spec.py`, the full pytest suite, and `claude plugin validate .` all pass.

## Out of scope
- New CLI commands or runtime behavior changes beyond what `exec-03` and `exec-04` implement.

## Log

### 2026-12-18
Commits:
- a3a5b35 exec-05 step 1: document step naming, resume, --from-step, and reviewer config in spec
- cf56f6e exec-05 step 2: align workflow docs, implementer prompts, and directive skill with spec
- b99c062 exec-05 fix: align spec sections 1 and 2.3 with empty-commit rule
Notes:
- Step 3 verification passed on `friday/execute-resume` at `cf56f6e`:
- `uv run --with pytest --with pyyaml pytest -q tests/test_docs.py tests/test_spec.py`: 10 passed in 0.05s.
- `uv run --with pytest --with pyyaml pytest -q`: 1007 passed, 1 warning in 106.84s.
- `claude plugin validate .`: exited 0 (`Validation passed with warnings`).
Verify: Verify passed: uv run --with pytest --with pyyaml pytest -q tests/test_docs.py tests/test_spec.py && uv run --with pytest --with pyyaml pytest -q && claude plugin validate .
Independent review: gaps fixed in second review: 1. docs/spec.md:28,41-43,189: docs/spec.md contradicts itself on the empty-commit rule: Section 1 still states steps commit 'only if tracked files changed' and check-only work 'commits nothing', and Section 2.3 describes notes.md as findings 'when it commits nothing', contradicting Section 8's rule that check-only steps append to notes.md and may make an empty commit with 'git commit --allow-empty'. (evidence: docs/spec.md:28 says '| Step | ... | one commit, only if tracked files changed |'; docs/spec.md:41-43 says 'A directive that only reproduces, measures or inspects commits nothing: it appends to the untracked runs/<id>/notes.md...'; docs/spec.md:189 says 'runs/<id>/notes.md, untracked: a step's findings when it commits nothing.' Compare docs/spec.md:422-426 (added in a3a5b35), which states a check-only step 'appends its findings to 'runs/<id>/notes.md' ... and may record completion with 'git commit --allow-empty' using the same '<id> step N: <summary>' subject and 'Directive: <id>' trailer.')
