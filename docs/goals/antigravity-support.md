# antigravity-support: Claude Code and Antigravity work side by side in friday
Status: done
Base: main
Land: pr

## Goal
Enable Google Antigravity (`agy`) to work natively alongside Claude Code inside the same friday
repo and fleet — sharing `docs/goals/`, `docs/directives/`, git branches, hardware leases, waiting
markers, dashboard state, and skills — while keeping 100% Claude Code plugin compatibility and a
symmetric `friday install` / `friday uninstall` experience for Claude-only, Antigravity-only, and
dual-client machines.

The user approved this goal and single directive on 2026-12-13.

## Directives
1. agy-01: Add native Antigravity plugin packaging, shared hooks/leases, Python execute workflow, fleet interop, symmetric install/uninstall, and unified docs

## Log
- 2026-12-14: Landed: 1 directive(s) reverified on friday/antigravity-support; PR into main.
