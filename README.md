# friday

A plugin for Claude Code and Google Antigravity (`agy`) for research repos: you plan a goal with the model, approve it once, and
friday executes it behind deterministic gates. Each unit of work is a **directive** with a
`Verify:` command; it is done only when that command passes and an independent reviewer agrees.
Hooks enforce what must never bend: a command deny list, running code through `./run`, hardware
behind a prompt and a lease, and commits that name their directive.

v1 replaces the v0.20 multi-role harness (tag `v0.20.0`), which was built for a mid-tier
orchestrator. With Fable or Opus as the session model, friday keeps only the parts that check and
constrain the work.

## Install

```bash
git clone https://github.com/davidmhunt/friday ~/src/friday
```

In Claude Code (optional if you let `friday install` below register plugins automatically):

```text
/plugin marketplace add ~/src/friday
/plugin install friday@friday
```

```bash
python3 ~/src/friday/bin/friday install      # once per machine: installs Python 3.12, writes ~/.local/bin/friday, and installs plugins for detected clients
friday --help                                # make sure ~/.local/bin is on PATH
```

`friday install` auto-detects `claude` and `agy` on `PATH` and installs/updates the friday plugin for whichever client(s) are present:

| Setup | Command |
|---|---|
| Auto-detect (`claude`, `agy`, or both) | `friday install` |
| Claude Code only | `friday install --claude` |
| Antigravity only | `friday install --antigravity` (stages a self-contained copy of `skills/*` + `antigravity/*` and runs `agy plugin install`) |
| CLI shim + Python only | `friday install --no-plugin` |

To update on any machine:

```bash
cd ~/src/friday && git pull
friday install
```

`friday uninstall` removes the shim, private Python, and installed plugins for detected clients (also accepts `--claude`, `--antigravity`, `--no-plugin`).

Requires Claude Code with workflows (v2.1.154+) and/or Google Antigravity (`agy`), plus `uv` and `git` on the host.

After that, just `friday ...`. On a node: `ssh <node> friday uninstall`. The `uv run` and
`python3 <clone>/bin/friday` forms still work.

## Use

```text
/friday:plan add range-limit checks for chirp configs     # interview, then directives in docs/directives/
(approve)                                                  # the only planned stop
/friday:execute core-03                                    # implement, verify, review, push, PR
```

Start with [docs/getting-started.md](docs/getting-started.md), then the recipes for a
[research](docs/recipes/research.md), [robot](docs/recipes/robot.md) or
[PCB](docs/recipes/pcb.md) repo. Then review the PR (one per goal). The spec: [docs/spec.md](docs/spec.md). `friday status` in a shell (or ask your agent to run it) lists directives, the one
active in this worktree, and hardware leases. See [docs/workflow.md](docs/workflow.md).

Slash commands work in both Claude Code and Antigravity (also over Remote Control):

| Slash command | CLI form |
|---|---|
| `/friday:status` | `friday status` |
| `/friday:nodes [--check]` | `friday nodes` (lists the registry; with `--check` it probes each node over ssh) |
| `/friday:dispatch <goal>` | `friday dispatch --goal <goal>` (shows `--dry-run` first, runs after you say yes) |
| `/friday:clean <node>` | `friday nodes --clean <node>` (shows `--dry-run` first, runs after you say yes) |

## What's in it

| Part | What it does |
|---|---|
| `skills/plan` | Interviews you, writes directives with an executable `Verify:`, asks for approval |
| `workflows/execute.js`, `workflows/execute.py` | Prepare → implement each step → Verify (fix loop) → independent review → land (`execute.js` for Claude Code, `execute.py` via `run_workflow` for Antigravity) |
| `agents/`, `antigravity/` | Claude Code agents (`implementer`, `verifier`, `runner`) and the thin `antigravity/` plugin wrapper (`plugin.json`, `hooks.json`, `agents/`, `skills/execute`) sharing `skills/*` with zero duplication |
| `hooks/` | Deny list, `./run` enforcement, hardware prompt + shared Claude ↔ Antigravity lease, commit trailer, Verify gate on Stop |
| `skills/status`, `nodes`, `dispatch`, `clean` | User-invoked slash commands that run the CLI and summarise it |
| `skills/` | `directive` (format), `hardware`, `long-jobs`, `data-artifacts` |
| `bin/friday` | `status`, `init`, `new`, `start`, `verify`, `finish`, `accept`, `approve`, `unblock`, `commits`, `land`, `release`, `result`, `check`, `parse`, `nodes`, `dispatch`, `session-end`, `install`, `uninstall`, `hook`, `path`, `dash`; flags and exit codes in [docs/spec.md](docs/spec.md#7-commands) |

## The goal model

One `/friday:plan` run is a **goal**: one approval, one branch `friday/<goal>`, one PR. A goal lists
**directives**, each with a `Verify:` command and a `Deliverable` (code, doc, slides, external); a
directive is a list of **steps**, each a commit.

```mermaid
flowchart LR
  G[goal: friday/goal] --> D1[directive 1] --> S1[step commits]
  G --> D2[directive 2] --> S2[step commits]
  D1 --> R[verify + review]
  D2 --> R
  R --> PR[friday land --goal: one PR]
```

| Unit | File | Branch | Check | Lands as |
|---|---|---|---|---|
| Goal | `docs/goals/<goal>.md` | `friday/<goal>` | all its directives verified and done | one PR into its Base (`friday land --goal`) |
| Directive | `docs/directives/<id>.md` | the goal branch (`friday/<id>` for `Land: pr`) | its `Verify:` plus verifier review against `## Acceptance` | commits on the goal branch |
| Step | numbered in the directive | the goal branch | covered by the directive's Verify | one commit |

Commands for this model: `friday check` validates the file formats; `friday parse` prints a parsed
file; `friday land --goal <g>` reverifies every directive and opens the one PR; `friday unblock <id>`
re-approves a blocked directive; `friday accept <id>` (typed by the user) finishes an
`awaiting review` directive; `friday approve --goal <g>` (typed by the user) publishes the plan's
pre-approved commands; `friday commits <id>` lists a directive's own commits; `friday result
write|check` records an expensive run once. Every command, flag and exit code is in
[docs/spec.md](docs/spec.md#7-commands); a PostToolUse hook runs the format check on every edited goal
or directive file. The walkthrough is [docs/workflow.md](docs/workflow.md).

## Per project

A project adds three things (CPSL_TI_Radar is the worked example):

- `CLAUDE.md`: facts the model can't infer from the code, under about 60 lines. For dual-client or
  Antigravity repos, symlink `AGENTS.md -> CLAUDE.md` so both clients read one source of truth.
- `.claude/friday.json`: the run wrapper, which tools must go through it, and hardware patterns
  (used by `friday` hooks and CLI regardless of client; `.agents/friday.json` works as a fallback).
- `docs/directives/`: one file per directive.

- `.claude/settings.json`: the Claude Code friday allow rules, merged in by `friday init` (the plan
  skill runs it before the plan commit). They live in the repo because a plugin cannot grant
  permissions, and without them Claude Code's auto-mode classifier can stop unattended `friday start`
  or `friday land`.

Optionally a `./run` wrapper and dev container ([docs/runtime.md](docs/runtime.md)) and project
skills under `.claude/skills/`.

## Fleet

A goal whose directives' `Node:` lines this machine doesn't satisfy runs on another machine with
`friday dispatch --goal <goal>` (over Tailscale SSH, in a tmux session on the node). Registry,
node setup and refusals: [docs/fleet.md](docs/fleet.md). `friday dash` on the master serves the
fleet's status over the tailnet only (127.0.0.1 and its tailnet address, port `[dash] port`); see [docs/dashboard.md](docs/dashboard.md).

## Status

friday 1.0 is described in full by [docs/spec.md](docs/spec.md), which tests keep in step with the
code. New here: [docs/getting-started.md](docs/getting-started.md) is the tutorial; release notes
are in [CHANGELOG.md](CHANGELOG.md). Migrating a v0.20 project: [docs/migrating-from-v0.md](docs/migrating-from-v0.md).

## Tests

```bash
uv run --with pytest --with pyyaml pytest tests/ -q
claude plugin validate .
```
