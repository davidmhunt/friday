# stop-gate-session: Scope the Stop Verify gate and counter to the executing session (fixes #41)
Status: done
Base: main
Land: pr

## Goal
The Stop hook's Verify gate in `hooks/friday_hook.py` only runs for the session that started the active directive (recorded in `friday-active`), never for bystander sessions open in the same worktree; stop-block counters are isolated per session (`friday-stop-blocks-<session>`) and cleaned up on finish, and `FRIDAY_STOP_GATE=0` lets any session opt out.

## Directives
1. hook-02: Session-scoped Stop Verify gate, per-session block counter, `FRIDAY_STOP_GATE=0` opt-out, tests, and spec update

## Log
- 2026-12-18: Landed: 1 directive(s) reverified on friday/stop-gate-session; PR into main.
