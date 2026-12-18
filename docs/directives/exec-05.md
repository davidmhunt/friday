# exec-05: Spec, workflow docs, and agent instructions for step-naming, resume, and configurable reviewers
Status: approved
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
