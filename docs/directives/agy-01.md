# agy-01: Add native Antigravity plugin packaging, shared hooks/leases, Python execute workflow, fleet interop, symmetric install/uninstall, and unified docs
Status: done
Goal: antigravity-support
Node: any
Deliverable: code
Land: goal
Verify: uv run --with pytest --with pyyaml pytest -q tests/test_docs.py tests/test_spec.py tests/test_cli_surface.py tests/test_init.py tests/test_install.py tests/test_agy_hooks.py tests/test_execute_py.py tests/test_fleet_agy.py && uv run --with pytest --with pyyaml pytest -q && claude plugin validate .
Hardware: none

## Goal
Make `friday` work natively with Google Antigravity (`agy`) alongside Claude Code in the same repo
and fleet, without breaking Claude Code plugin validation, installation, hooks, or tests:
- `antigravity/` provides the native Antigravity plugin wrapper (`plugin.json`, `hooks.json`,
  `agents/{implementer,runner,verifier}.md`, `skills/execute/SKILL.md`) while sharing all existing
  `skills/*` with zero duplication in git.
- `bin/friday` adds `friday hook <event>`, `friday path [<relpath>]`, and symmetric plugin
  management on `friday install` / `friday uninstall` (auto-detecting `claude` and `agy` by default,
  with `--claude`, `--antigravity`, and `--no-plugin` flags).
- `hooks/friday_hook.py` auto-detects Antigravity camelCase payloads (`PreToolUse`, `PostToolUse`,
  `Stop`, `waiting-clear`), shares `~/.local/state/friday/leases/` via `agy:<rootConversationId>`
  for Claude <-> Antigravity mutual exclusion, returns format errors via `PostToolUse`
  `overwriteResult`, writes waiting markers on `ask`/`force_ask`, and gates `Stop` via `continue`.
- `workflows/execute.py` ports `workflows/execute.js` to Antigravity's Python `run_workflow`
  runtime, running deterministic CLI commands (`start`, `parse`, `Verify`, `finish`, `land`) via
  `subprocess.run` and reserving `agent()` for implement/fix/review.
- `lib/friday_core.py` adds `.agents/friday.json` config fallback and plan-only commit recognition;
  `lib/friday_fleet.py` and `bin/friday` support `client = "claude" | "agy"` in `nodes.toml` for
  `nodes --check`, `nodes --setup`, and `dispatch`.
- Docs (`README.md`, `docs/getting-started.md`, `docs/workflow.md`, `docs/fleet.md`,
  `docs/runtime.md`, `docs/spec.md`, `CLAUDE.md`, `CHANGELOG.md`) present a unified, clear
  install/update and usage story for Claude-only, Antigravity-only, and dual-client setups.

## Steps
1. Add `antigravity/` plugin wrapper (`plugin.json`, `hooks.json`, `agents/{implementer,runner,verifier}.md`, `skills/execute/SKILL.md`), add `friday hook` and `friday path` subcommands plus symmetric `friday install`/`uninstall` (`--claude`, `--antigravity`, `--no-plugin`) in `bin/friday`, update `fc.FRIDAY_ALLOW` and `.claude/settings.json` for any skill-invoked commands, and update `tests/test_install.py` (isolating host PATH + testing stub `claude`/`agy` installs and staged `agy plugin validate --strict`).
2. Add the Antigravity I/O adapter in `hooks/friday_hook.py` (`_is_agy`, `_session_id` using `agy:<rootConversationId>`, `PreToolUse` `allow|deny|ask|force_ask`, `PostToolUse` `overwriteResult`, `Stop` `continue|allow`, waiting marker on `ask|force_ask`) and add comprehensive unit tests in `tests/test_agy_hooks.py` including Claude <-> Antigravity cross-session lease mutual exclusion.
3. Port `workflows/execute.js` to `workflows/execute.py` (direct Python `subprocess.run` for `start`, `parse`, `Verify`, `finish`, `land`; `agent()` with `STEP`/`REVIEW` schemas, `model="pro"` for `[heavy]`/verifier, `type_name="research"` for read-only review), make light backwards-compatible wording generalizations in `skills/plan/SKILL.md` and `skills/long-jobs/SKILL.md`, and add unit + real-git state-machine tests in `tests/test_execute_py.py`.
4. Add `.agents/friday.json` fallback & plan-only commit detection in `lib/friday_core.py`, add `client = "claude" | "agy"` support in `lib/friday_fleet.py`, `bin/friday` (`nodes --check`, `nodes --setup`, `dispatch` exit-27 gate & `agy` tmux launch), `lib/friday_status.py`, and `nodes.example.toml`, and add tests in `tests/test_fleet_agy.py`.
5. Update `docs/spec.md`, `README.md`, `docs/getting-started.md`, `docs/workflow.md`, `docs/fleet.md`, `docs/runtime.md`, `CLAUDE.md`, and `CHANGELOG.md` for unified Claude + Antigravity install, usage, and spec parity, verifying `test_spec.py`, `test_docs.py`, `test_cli_surface.py`, `test_init.py`, and `test_tutorial.py` all pass.

## Acceptance
- `claude plugin validate .` passes and existing Claude Code hooks, skills, agents, and `workflows/execute.js` remain intact.
- Staging `skills/*` + `antigravity/*` passes `agy plugin validate --strict` with zero errors and installs cleanly in an isolated `HOME`.
- `friday install` / `friday uninstall` work symmetrically for Claude-only, Antigravity-only, and both-present machines (and `--claude`, `--antigravity`, `--no-plugin` flags).
- Claude and Antigravity sessions mutually exclude each other on shared hardware leases while Antigravity subagents share their parent's `rootConversationId` lease.
- `workflows/execute.py` matches `workflows/execute.js` state-machine semantics (start-before-parse, Verify timeout/denial short-circuit, Review + 1 fix round, `Accept: user`, `Land: goal|pr|none|push`).
- `nodes.toml` supports `client = "agy"` alongside `client = "claude"` for `nodes --check`, `nodes --setup`, and `dispatch`.
- Documentation (`README.md`, `docs/getting-started.md`, `docs/workflow.md`, `docs/spec.md`, `docs/fleet.md`) is clear and consistent for Claude, Antigravity, or both, and the full pytest suite passes.

## Out of scope
- Renaming `.claude/friday.json` as the primary config path (only adding `.agents/friday.json` as a fallback).
- Modifying `workflows/execute.js` or `hooks/hooks.json` behavior for Claude Code.
- Live remote SSH dispatch to a physical fleet node (covered by unit tests with stub ssh/agy/claude).

## Log

### 2026-12-13
Commits:
- cb17e3f Add Antigravity plugin wrapper, hook/path CLI commands, and symmetric install/uninstall
- c45ac9a Add Antigravity hook I/O adapter and cross-session lease tests
- dcaba2b Port execute workflow to Python and generalize plan/long-jobs skills
- a01eab7 Add .agents/friday.json fallback and agy client fleet/dispatch support
- 14064d3 Update docs, spec, and changelog for unified Claude + Antigravity support
- 709b816 Fix Antigravity PreToolUse waiting-clear clobbering waiting markers
Verify: Verify passed: uv run --with pytest --with pyyaml pytest -q tests/test_docs.py tests/test_spec.py tests/test_cli_surface.py tests/test_init.py tests/test_install.py tests/test_agy_hooks.py tests/test_execute_py.py tests/test_fleet_agy.py && uv run --with pytest --with pyyaml pytest -q && claude plugin validate .
Independent review: gaps fixed in second review (1 gap(s) resolved)
