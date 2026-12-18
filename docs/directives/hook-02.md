# hook-02: Session-scoped Stop Verify gate, per-session block counter, `FRIDAY_STOP_GATE=0` opt-out, tests, and spec update
Status: done
Goal: stop-gate-session
Node: any
Deliverable: code
Land: goal
Verify: uv run --with pytest --with pyyaml pytest -q tests/test_docs.py tests/test_spec.py && uv run --with pytest --with pyyaml pytest -q && claude plugin validate .
Hardware: none

## Goal
When a directive is active in a worktree with the stop gate on, only the session that started the directive runs `Verify` and gets blocked on `Stop`; bystander sessions in the same checkout are allowed immediately without running `Verify` or consuming stop-block attempts.

## Steps
1. In `bin/friday` (`cmd_start`) and `lib/friday_core.py` (`clear_marker`), add optional `--session <id>` (and `FRIDAY_SESSION_ID` env fallback) to `friday start` so `friday-active` records `"session"` when provided, and update `clear_marker` to remove any `friday-stop-blocks*` counter files in `<git dir>`.
2. In `hooks/friday_hook.py`, update `posttool` on shell commands (`Bash`/`run_command`) to detect `friday start` invocations (resolving any `cd <dir>` target directory) and stamp `marker["session"] = _session_id(payload)` onto the worktree's active marker when `_session_id(payload)` is non-empty. Update `stop()` to: (a) allow immediately when `FRIDAY_STOP_GATE` is `0`/`false`/`no`; (b) allow immediately without running `Verify` or touching counters when `marker.get("session")` is set and differs from `_session_id(payload)`; (c) store the stop-block counter per session at `<git dir>/friday-stop-blocks-<sanitized_session_id>` (falling back to `friday-stop-blocks` when session id is empty); and (d) preserve existing behavior when `marker.get("session")` is absent.
3. Add unit tests (in `tests/test_friday.py` and `tests/test_agy_hooks.py`) covering: `posttool` stamping `session` on `friday start` (Claude Code and Antigravity), bystander session allowed without running `Verify` or touching the owner's counter, owner session still gated and capped at 3 attempts, per-session counter isolation and cleanup on `friday finish`, `FRIDAY_STOP_GATE=0` opt-out, and backwards-compatible gating when `marker` has no `session`.
4. Update `docs/spec.md` (active marker fields, `friday start --session`, PostToolUse `Bash`, and Stop hook session scoping, per-session counter, and `FRIDAY_STOP_GATE=0`) so `tests/test_spec.py` and `tests/test_docs.py` pass alongside the full test suite and `claude plugin validate .`.

## Out of scope
- Changing `/friday:execute`'s `--no-gate` behavior or other PreToolUse/PostToolUse guards.
- Changing how hardware leases or waiting records track sessions.

## Log

### 2026-12-18
Commits:
- c142fc4 hook-02 step 1: add --session to friday start and clean up stop-block counters in clear_marker
- c3400e3 hook-02 step 2: stamp session on friday start and scope stop gate per session
- d98101e hook-02 step 3: add unit tests for session-scoped stop gate and counter isolation
- f0db2cb hook-02 step 4: document session-scoped stop gate, --session, and counter cleanup in spec
Verify: Verify passed: uv run --with pytest --with pyyaml pytest -q tests/test_docs.py tests/test_spec.py && uv run --with pytest --with pyyaml pytest -q && claude plugin validate .
Independent review: no gaps
