---
name: execute
description: Execute one approved friday directive end-to-end via friday's Python workflow (prepare, implement, verify, independent review, land). Use whenever the user asks to execute, run, or work through an approved directive—never start execution unprompted during planning.
argument-hint: "<directive-id> [--from-step N]"
---

# /friday:execute

Execute one approved friday directive end-to-end using friday's Python workflow (`workflows/execute.py`).

1. Check that `<directive-id>` was provided and matches `^[a-z0-9][a-z0-9_-]*-\d{2,}$`. If it is
   missing or invalid, ask the user for a valid directive id and stop. If the user also passed
   `--from-step N`, check that `N` is an integer `>= 1`.
2. Run `friday path workflows/execute.py` to get the absolute path to the workflow script.
   (If `friday` is not on PATH, tell the user to run friday install and stop.)
3. Call `run_workflow` with `ScriptPath` set to that path and `Args` set to `{"id": "<directive-id>"}`
   (or `{"id": "<directive-id>", "from_step": N}` when `--from-step N` was given).
4. Do **not** run `friday start`, implement steps, run `Verify`, or call `friday finish`/`friday land`
   manually outside `run_workflow`.
5. Relay the workflow's final outcome verbatim (PR URL, pushed branch, `awaiting review` +
   `friday accept <id>`, or `blocked` reason).
