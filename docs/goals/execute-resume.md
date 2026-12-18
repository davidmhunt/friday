# execute-resume: Resume `/friday:execute` from committed steps and support configurable parallel reviewers (fixes #39)
Status: done
Base: main
Land: pr

## Goal
`/friday:execute <id>` works identically in Claude Code (`workflows/execute.js`) and Antigravity (`workflows/execute.py`): it skips steps that already have a matching `<id> step N` commit (with a `--from-step N` override), documents the `<id> step N: <summary>` commit convention (including empty commits for check-only steps), and supports configurable parallel independent reviewers via `reviewer_count` and optional `reviewer_focus` in `.claude/friday.json` (or `.agents/friday.json`).

## Directives
1. exec-03: Config validation, `friday parse --json` fields, and step-commit matching for resume and reviewers
2. exec-04: Resume from committed steps, `--from-step N`, and parallel reviewers in `workflows/execute.js` and `workflows/execute.py`
3. exec-05: Spec, workflow docs, and agent instructions for step-naming, resume, and configurable reviewers

## Log
- 2026-12-18: Landed: 3 directive(s) reverified on friday/execute-resume; PR into main.
