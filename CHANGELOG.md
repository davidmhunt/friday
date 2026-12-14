# Changelog

## Unreleased

### Added

- Native Google Antigravity (`agy`) support alongside Claude Code in the same repo and fleet (agy-01):
  - `antigravity/` plugin wrapper (`plugin.json`, `hooks.json`, `agents/{implementer,runner,verifier}.md`, `skills/execute/SKILL.md`) sharing `skills/*` with zero duplication.
  - `friday hook <event>` and `friday path [<relpath>]` subcommands, plus symmetric plugin management on `friday install` / `friday uninstall` (auto-detecting `claude` and `agy` on `PATH`, with `--claude`, `--antigravity`, and `--no-plugin` flags).
  - Antigravity camelCase hook adapter in `hooks/friday_hook.py` (`PreToolUse`, `PostToolUse` `overwriteResult`, `Stop` `continue|allow`, waiting markers on `ask`/`force_ask`) sharing `~/.local/state/friday/leases/` via `agy:<rootConversationId>` for Claude ↔ Antigravity hardware lease mutual exclusion.
  - `workflows/execute.py` porting `workflows/execute.js` to Antigravity's Python `run_workflow` runtime (direct `subprocess.run` for deterministic CLI steps; `agent()` for implement, fix, and read-only `research` review).
  - `.agents/friday.json` config fallback and plan-only commit detection in `lib/friday_core.py`, and `client = "claude" | "agy"` per node in `nodes.toml` for `friday nodes --check`, `friday nodes --setup`, and `friday dispatch`.

- On GitLab, merged-goal detection, `friday status`'s `pr` line, the merged-branch report and the dash's open-PR list use `glab`; each repo's snapshot carries its forge, the dash image installs a pinned glab, and `friday dash up` passes `GITLAB_TOKEN` from `glab auth token` in the environment (fg-04).

- On GitLab, `friday land` opens or finds a merge request with `glab` (`FRIDAY_GLAB` overrides the binary) and prints `PR: <url>`; exit codes match the GitHub path, and a missing or signed-out glab gives exit 5 with the COMPARE line (fg-03).

- A goal can say `Land: push`: `friday land --goal` reverifies, pushes `friday/<goal>`, prints `PUSHED` and `COMPARE: <url>` and opens nothing, for forges without `gh`; `friday status` shows `pushed` and the execute workflow relays the compare URL (fg-02).

- friday knows each repo's forge (github, gitlab or none) through `forge()` and the `forge` config key, and `friday check` warns once per goal when `Land: pr` cannot work (forge `none`, or gitlab without glab) (#20, fg-01).

- `friday status --push --every N` pushes every N seconds (at least 5) until SIGTERM or SIGINT and keeps going
  when a push fails. The snapshot reads the host through `FRIDAY_PROC_ROOT`, `FRIDAY_DISK_PATH`,
  `FRIDAY_TMUX_SOCKET` and `FRIDAY_LEASE_DIR`, and records `push_mode` (`FRIDAY_PUSH_MODE`, `timer` or
  `container`), shown in the dash's node card (#13, pc-01).
- `push = "timer" | "container"` per node in `nodes.toml`. `friday nodes --setup` for a `container` node builds
  `friday-dash:local` if missing, runs `deploy/push.compose.yaml` (GPU overlay only with an nvidia runtime) and removes
  the timer; switching back stops the container and installs the timer. `nodes --check` reports the mode and whether
  the container runs. The Dockerfile gains `tmux` and `git` (#13, pc-02).

### Fixed

- With `"bash_file_io": "deny"`, the active directive's own `Verify:` line is no longer denied by the bash_file_io rule (#33); the deny list, run_only, push and hardware checks still apply. A Verify that did not run now blocks with the denial text verbatim, or `Verify not run: the Verify call returned no reason (check the hook output)`.

- Hardware patterns no longer match a command that cannot run the device (#32). The hook matches each simple command on its own and skips `git add`, `diff`, `log`, `status`, `show`, `blame`, `grep`, `rm`, `mv`, `restore`, `checkout` and `commit`, so a script-path resource is not leased by `git add tools/x.sh` or a commit message naming it. `friday check` warns on a pattern that also matches `git add <x>` or `echo <x>`, `friday status` shows when each lease expires, and the hardware skill and spec show an execution-only pattern.

- A goal whose `## Allowed commands` plan is not published no longer runs with nothing pre-approved and no word (#31). `friday start` prints `Allowed commands are NOT pre-approved (not published|stale)` with the command to run, `friday status` (and `--json`) shows `plan:` per running goal, the execute workflow relays the line before Implement, and the hook's ask for a command the working tree lists names the reason and the publish command. Migration: for a goal approved under the old flow whose `friday/<goal>` branch does not exist yet, the publish command now explains how to create the branch from Base first.

## 1.2.0 - 2026-11-19

A uv-managed Python private to friday, rules, thin targets, plan on the goal branch and #30. On upgrade: uv is now required, run `friday install` again on each machine, and goals with Allowed commands need the user's one-time plan publish.

### Fixed

- `friday install` puts its uv-managed Python 3.12 in a friday-private directory (`~/.local/share/friday/python`, `--no-bin`) instead of uv's default, so `~/.local/bin/python3.12` is no longer created and other projects' `uv run` no longer picks it; `friday uninstall` removes it. Test commands use `--with pyyaml`. Undo steps for a pre-release install are in docs/getting-started.md (py-01).

- `friday commits` no longer reports as `untracked` a commit that was already on the goal branch when the directive started, or that came in through a merge trailed with another directive (#30).

### Added

- `friday start` records the starting HEAD in `runs/<id>/start`; `friday commits` lists plan-only commits made
  after it as `plan` lines (`plan` in `--json`) and the review prompts treat them as gaps when they change the
  directive's goal, steps, Verify, Rules or Allowed commands (tt-10).

- friday runs on a uv-managed Python 3.12 everywhere (#29). `friday install` runs `uv python install 3.12`,
  records the interpreter in `~/.local/state/friday/python` and writes `~/.local/bin/friday` as a shim
  (an old symlink is replaced). Hooks and remote snippets run through the new `bin/friday-python`
  launcher (recorded path, else `uv python find 3.12`, else `python3` with a warning), so nodes with an
  old system Python (Ubuntu 22.04, 3.10) work. `friday nodes --check` reports uv and the recorded Python
  per node with fix lines; `friday status` warns when hooks would fall back to `python3`. `tomli` is the
  fallback when `tomllib` is missing. uv is now a requirement.

- `"bash_file_io": "deny"` in `.claude/friday.json` makes the PreToolUse hook deny Bash file reads and
  writes the file tools cover (`cat`, `sed`, `grep`, heredocs, `>` redirects, `python3 -`), naming
  Read/Grep/Glob and Edit/Write; tools reading a pipe stay allowed. `friday init` prints it as an
  option. `run_only` and other `split_commands` rules no longer match words inside quoted arguments
  (#27).

- A `## Rules` section on directives and goals and `"rules": [...]` in `.claude/friday.json` hold
  constraints for the whole directive. `friday parse --json` returns them merged (repo, goal, directive,
  deduplicated); the execute workflow puts them into every implementer, verify-fix, runner and reviewer prompt, and
  the reviewer treats a broken rule as a gap. `friday check` errors on an empty `## Rules` or a non-list
  `rules`. The directive and plan skills describe it (#27).

- `friday start <id>` finds a directive that exists only on Base or the goal branch, merges Base first, and
  resolves a Base-merge conflict confined to `Status:` lines in favour of the goal branch; a `done` goal
  with a new undone directive is set back to `running` (#25).

- Plans live on the goal branch `friday/<goal>`, never on Base, so main stays protected. `friday approve
  --goal <g>` (user-only; the hook denies it for agents) runs `friday check` and pushes the plan to
  `friday-plan/<g>` on origin; pre-approval of `## Allowed commands` reads only that ref, and the hook
  denies agent pushes to `friday-plan/*`. Goals already planned on Base keep working without
  pre-approval. The plan skill and docs describe the new flow.

- `friday check` warns on `## Allowed commands` patterns that pre-approve any remote command
  (`ssh <host> *`, a remote `bash -c *`) or a remote build or install (#23). The plan skill keeps target
  directives thin and routes iterative robot work to a worker goal; docs/fleet.md has a "Targets and
  workers" section and a read-only probe recipe.

- `friday nodes --check` probes `uv`, `gh auth status` and `claude` sign-in with fix lines. `friday nodes
  --setup <node>` prints these prerequisites first; on a target it prints the `nodes.toml` edit that
  promotes it to a worker, changes nothing and exits 1 (#23).

### Fixed

- The execute workflow runs Verify as one plain foreground Bash call (600000 ms timeout, never
  detached) and no longer hints that it takes minutes. A Verify that was denied, timed out or never
  ran blocks at once as `Verify not run: <reason>` instead of burning fix rounds (#28).

- An explicit tag push (`refs/tags/<name>` or `tag <name>`) listed under `## Allowed commands` now runs while
  a directive is active (#24). `friday check` errors on a listed `git push` the guard always denies (a branch
  other than the goal branch, or a bare `*`).

## 1.1.0 - 2026-11-18

Attention release: sessions waiting on a prompt are visible in status, the dash and `friday nodes --waiting`; accepting a directive refuses uncommitted work; merged branches are reported.

### Added

- A session stopped on a permission prompt, dialog or question is recorded by a `Notification` hook and
  cleared when it moves on. `friday status` and the dash show it as needing the user, with the prompt
  text and the attach command. Nothing answers the prompt.
- `friday nodes --waiting`: one line per session waiting on a prompt across the registry (node, goal,
  directive, age, message); exit 0 none, 10 some, 2 a node unreachable. Allowed without a prompt.

- `friday init` reports whether the GitHub repo deletes head branches on merge and prints the command to turn
  it on; `friday status` lists `origin/friday/*` branches whose PR is merged with the `git push origin --delete`
  command for each. Neither changes anything; both skip quietly without `gh`.

- A goal is one user-visible capability (typically 3 to 10 directives, one PR) and related work extends the
  open goal as a Base amendment instead of opening a new PR. The plan skill starts by finding open goals;
  `friday status` (and `--json`, and the dash) reports each goal's PR as `none|open|merged` with its URL,
  skipped quietly without `gh`; `friday land --goal` on an open PR updates it and says so (scope-01).

### Fixed

- `friday commits` (and the review and `friday finish`) no longer lists a teammate's upstream commits, merged in by
  `friday start`, as untracked; commits reachable from Base or `origin/<Base>`, or through a Base merge, are
  excluded, while untagged code commits on the goal branch and commits of an unrelated merged branch still show (#21).

- `friday dispatch` and `--resume` launch without `--plugin-dir` when the node has `friday@` installed and enabled
  from its `plugin_dir`, so hooks and skills load once; otherwise `--plugin-dir` is kept, and `friday nodes --check`
  warns when the plugin is installed from a different directory (two copies). `nodes --check` also reports whether
  the node prompts for reads outside the working directories and the plugin install state (disp-01).

- A Bash call of several commands (newlines, `&&`, `||`, `;`, `|`) is pre-approved when every command in it
  matches a pattern in the directive's `## Allowed commands`; command or process substitution, a heredoc or
  `&` backgrounding anywhere refuses it. Leases are taken for every hardware resource any part touches, and
  one held by another session denies (#17).

- Hardware prompts say the lease lasts the session but the approval covers this command only; a resource set to
  `"session"` under `hardware_approval` in `.claude/friday.json` is approved once per session (#15). Agents are told
  to write one simple command per hardware query so pre-approval applies.

- `/friday:execute` runs `friday start` (which merges Base) before `friday parse`, so a directive added or
  amended on Base runs from its current text (#18). The parse prompt carries the post-merge HEAD sha, so a
  resumed run reuses a cached parse only when the goal branch has not moved; a parse failure runs
  `friday finish --blocked` with the errors.
- `friday finish` demotes `#` heading lines in `runs/<id>/notes.md` to `####` (fenced blocks untouched), so notes can no
  longer break the directive's Log for `friday check` and `friday parse` (#14).

### Changed

- Heredoc bodies stay fully scanned by the PreToolUse checks (fail closed). Long text that names a guarded
  command goes in a file passed with `--body-file`/`-F`, not a heredoc; the spec says so.
- `friday accept <id>` and `--reject` exit 8 and change nothing while tracked files are modified or staged
  (untracked files do not count); they list the files and print the `git commit -am` command that commits
  them as the directive's work, then the accept command to rerun.

## 1.0.0 - 2026-11-18

First stable release of friday as a Claude Code plugin: plan with the user, then execute approved
directives behind deterministic gates (Verify commands, deny list, `./run`, hardware leases).
Since 1.0.0-alpha.1 it adds allowed-command lists, `friday result`, user-accepted directives,
`friday commits`, a complete `--help`, and many fixes.

- A directive may list `## Allowed commands` (bullets of one backticked pattern, `*` matches any text). While that
  directive is active the PreToolUse hook allows a single simple Bash command matching a pattern, so dispatched
  and overnight runs need no prompt for `friday dispatch`, `nodes --clean`, `release` or hardware commands. The
  list is read from the directive as committed on `origin/<Base>` (`git show`), and Base is trusted only when the
  goal file on `origin/<Base>` names it (never the goal branch or a `friday/*` branch), so edits on the goal
  branch, including its `Base:` line, cannot widen it; while a directive is active the hook also denies
  `git push` to anything but the goal's own branch (`friday/<id>` for `Land: pr`);
  deny rules, `friday accept`, the commit guard and hardware leases still win (a pre-approved hardware command
  still takes the lease). `friday check` rejects `*` alone, chained or substituted patterns, `friday accept` and
  deny-list matches; `friday parse --json` reports `allowed`. The plan, directive and hardware skills describe it.
- `friday result write <id> [--metric K=V]... [--file PATH]... [--cmd TEXT] [--note TEXT]` records an expensive
  run once in the tracked `results/<id>.json` (metrics, file sha256 and size, command, HEAD, dirty flag, node,
  time); `friday result check <id> [--require 'K OP V']... [--files]` is the cheap Verify, failing with one line
  per unmet condition (no record, commit not an ancestor of HEAD, requirement, changed file). `friday check`
  warns when a Verify matches a `hardware` pattern. Allow rule `friday result *`; the long-jobs,
  data-artifacts and plan skills describe the run-once, record, cheap-check pattern (advice, no hook enforces it).
- `Accept: user` directives (default `auto`) need a `## Review` section and end `awaiting review` at
  `friday finish`; the goal branch is pushed and later directives continue. Only the user's
  `friday accept <id> [--note TEXT | --reject REASON]` makes one `done` (a hook denies it to agents);
  `friday land --goal` exits 7 naming directives still awaiting review. `external` directives should use
  `Accept: user` (a warning). `awaiting review` is its own state in `friday status`, the snapshot and the
  dash, counted as needing the user; the fleet session reports `review <goal> <ids> PR-pending`.
- `friday --help` lists every subcommand and flag (`init`, `session-end`, `unblock`, `dispatch --resume/--unblock`,
  `status --node`) and names `friday install`; `tests/test_cli_surface.py` compares the parser with the help text
  and checks that every `friday` command in skills and `workflows/execute.js` matches an allow rule.
- Allow rules gain `friday init` and `friday session-end` (never `friday accept`); the status, nodes, dispatch and
  clean skills call plain `friday ...` and say to run `friday install` when it is not on PATH.
- Allow rules also cover `friday nodes`, `nodes --check` and the dry-runs of `nodes --clean` and `dispatch --goal`;
  `dispatch --goal <g>`, `nodes --clean <node>` and `release <resource>` stay prompted on purpose (amended by the
  user 2026-11-18); the surface test names them in its `prompted()` list and exempts only those.
- `friday nodes --check` reports the number of `friday-*` tmux sessions per node.
- `tailnet` is in `nodes.example.toml` and the docs/fleet.md key table; `friday dash up` mounts the registry file
  the CLI resolved and fails clearly when there is none.
- `friday status --node NAME` (with `--json`/`--push`) names the snapshot's node, ahead of the registry,
  `node.toml` and the hostname.
- `friday land --goal` refuses (exit 7, naming the ids) unless every directive is `done`, and
  re-runs Verify for every directive whose Verify is not `none`.
- `Verify: none` is accepted by `friday check` only for `Deliverable: external`; `friday verify` and the
  Stop gate skip it and say so. An empty `Hardware:` value is an error; the unread `verify` config key
  is gone.
- The commit guard also refuses commits on the goal's `Base`, and names `friday/<goal>`.

- `friday unblock <id>`: a blocked directive goes back to `approved` with a Log line, in one commit on
  the goal branch; `friday finish --blocked` sets the goal to `blocked: <id>` and `unblock` sets it back to
  `running`. `dispatch --resume --unblock` now runs it on the node (one commit, not an uncommitted edit).

Goal model: one planning run is a goal with one branch `friday/<goal>` and one PR.

- Plan amendments are commits on the goal's Base; `friday start` merges Base into the goal branch
  before each directive (conflict: abort, non-zero exit). A `commit-msg` git hook installed by
  `friday init`/`start` refuses commits without `Directive: <id>` while a directive is active; the
  PreToolUse commit guard judges the repo the command commits in. Skills, docs/workflow.md and
  docs/fleet.md describe it.
- Goals in `docs/goals/<goal>.md`; directives gain `Goal`, `Deliverable` (code, doc, slides,
  external), `Land` and `## Acceptance`.
- `friday check`, `friday parse`, `friday land --goal` (exit code 6: a Verify failed, nothing
  pushed); `start` works on the goal branch and enforces order.
- PostToolUse hook returns format errors of an edited goal or directive file to the model.
- `/friday:execute` is driven by the parsed directive and reviews against Acceptance.
- Skills `plan` and `directive` document the formats and the deliverable table.
- Lean bookkeeping: `friday start` commits nothing and prints `base <sha>`; `friday finish`
  writes the record in one commit. `/friday:execute` steps commit only tracked-file changes
  (measure-only steps write `runs/<id>/notes.md`), pass Verify and review results to one
  `friday finish`, and label progress `step n/total`, `fix n/max`.
- Fleet: `friday nodes [--check]` and `friday dispatch --goal <g>` run a goal on another machine
  over Tailscale SSH; `/friday:plan` offers it when this machine doesn't satisfy `Node:`;
  docs/fleet.md.
- Slash commands `/friday:status`, `/friday:nodes`, `/friday:dispatch <goal>` and `/friday:clean <node>`
  run the CLI and summarise it; dispatch and clean show `--dry-run` and ask before the real run;
  README, docs/fleet.md.
- `friday install` / `friday uninstall` link `friday` into `~/.local/bin` (or `--bin-dir`);
  `friday nodes --setup` does it on the node and `--check` reports `friday on PATH`.
- `friday init` merges the friday allow rules into the repo's `.claude/settings.json`;
  `friday dispatch` refuses (exit 27) a source ref without them; the plan skill runs `friday init`
  and commits the settings file with the plan. The rules live in the repo because a plugin cannot
  grant permissions.
- Fleet: `friday nodes --check` reports the workflow and auto-mode prompts per node;
  `friday nodes --setup <node>` sets their skip keys after confirmation; docs/fleet.md covers both
  and the master's ssh setup.
- `friday dash` on the master collects node status pushed over the tailnet (`friday status --push`,
  `friday-push.timer` installed by `friday nodes --setup`), read-only `/api/state` and `/api/health`;
  docs/dashboard.md.
- Fleet: a dispatched session that lands its goal runs `friday session-end --goal <g>` and its tmux
  session closes ten seconds later; a blocked session stays open; docs/fleet.md.
- Fleet: `friday nodes --clean <node> [--dry-run]` removes finished goals' worktrees, branches, trust
  entries and idle sessions on a node and keeps unmerged, dirty or busy ones with a reason;
  `friday dispatch` runs it first (a failure does not block); stray clones are reported, remove them
  by hand; docs/fleet.md.
- Fleet: `friday dispatch --goal <g> --resume [--unblock <id>]` restarts a stopped goal in its existing
  worktree on the same node: replaces an idle session, keeps uncommitted work, runs the remaining
  directives, records a `resume`; refuses a busy session, missing worktree, done goal or blocked
  directive; `--dry-run` changes nothing; docs/fleet.md.
- Docs: commit rules; recommendation to make squash-merge the default on GitHub
  (`gh repo edit --enable-squash-merge --enable-merge-commit=false --enable-rebase-merge=false`).

### Fixed

- Review range: v1-final's fix-02 blocked twice, once because its restart after `friday unblock`
  moved the review base past all of fix-02's work, and once because a plan amendment committed
  mid-run (other directives' files only) failed the "every commit carries `Directive: fix-02`"
  check. `friday commits <id> [--json]` now lists the directive's own commits since it left its
  Base (merge-base), surviving restarts, unblock and merging Base into the goal branch; plan-only
  commits are ignored and untagged code commits are reported as `untracked`. `friday finish`'s
  Log and both review prompts use it.
- `/friday:execute`: a dispatched `friday land` was refused by the auto-mode classifier despite the
  `Bash(friday ...)` allow rules, because the agent chained it (`cd ... && friday land ...; echo $?`)
  and a chained command matches no rule. Workflow prompts now tell the agent to run each friday
  command alone from the current directory, with no `cd`, `&&`, `;`, `|` or `echo $?`.

## v1.0.0-alpha.1 (2026-11-17)

friday becomes a Claude Code plugin built for Fable/Opus-level orchestrators. The v0.20 harness
(nine roles, tier table, symlink installer, gitignored state, Antigravity adapter) is retired;
tag `v0.20.0` keeps it.

- `/friday:plan` skill and `/friday:execute` workflow; directives in tracked `docs/directives/`
  with an executable `Verify:` line.
- Agents: `implementer`, `verifier`, `runner`.
- Hooks: deny list (ported from `command_guard.py`, now active in Claude Code), `./run`
  enforcement, hardware prompt + lease, commit trailer, Verify gate on Stop, lease release on
  SessionEnd. 45 tests in `tests/`.
- Skills: `directive`, `hardware`, `long-jobs`, `data-artifacts` (v0.20 rules 1, 5-7, 9, 11, 15, 18).
- `bin/friday`: status, new, start, verify, finish, release.
- Docs: workflow, runtime (`./run` + dev container), migrating from v0.

## v0.20.0

**Planner and Reviewer default to high tier (`opus`).** Plan and review
quality gate every directive, so the two roles now run on the strongest model
by default instead of escalating only for `[heavy]`. Re-render `harness.md`
and `roles/reviewer.md` with `--force-materialize` (`roles/planner.md` and the
`.claude/agents/` adapters are symlinks and update on submodule bump).

- `adapters/claude/agents/{planner,reviewer}.md`: `model: opus`.
- Tier table (`harness.md`) and role docs: Planner/Reviewer = High / `opus`;
  escalation column becomes a downgrade path (small/routine goal, trivial
  `quick` review → `sonnet`, passed explicitly). The Reviewer's `[heavy]`
  method check no longer needs a separate high-tier spawn.
- `check_agent_spawn.py` advisory tier table updated to match.
- `USER_GUIDE.md` Tiers paragraph documents the new defaults and their effect
  on the concurrency cap (high-tier spawns count toward the "2 at once" limit).
- Antigravity adapters unchanged (`planner-heavy` / `reviewer-heavy` remain).

## v0.19.0

**Token efficiency.** An overnight two-loop run spent ~94% of its tokens
re-reading context (cache reads + writes), not producing output. Fixes target
the causes. Re-render `harness.md`, `roles/reviewer.md`, `roles/researcher.md`,
`roles/author.md` with `--force-materialize`; port the new AGENTS.md trigger
row by hand.

- **Rule 17, context hygiene** (`rules/context_hygiene.md`, new): grep then
  read ranges, filter build/test output, `git diff --stat` before per-file
  diffs, never Read images/transcripts/tool-result dumps. The Controller
  dispatches one fresh worker per directive Step, with the handoff in the
  directive Log, instead of one worker per directive. It also restarts or
  `/compact`s between directives.
- **Rule 18, long runs go to a Runner** (`rules/monitoring.md` §Long runs):
  builds, full suites, benches and hardware runs expected to take more than
  ~4 min are logged as a `Run request` and handed to a light-tier Runner. A
  big-context worker no longer waits past the ~5-min prompt-cache lifetime.
  The Planner writes runs as Runner Steps, and the Reviewer cites the
  Runner's logged run instead of re-running it.
- **`[heavy]` is scarce.** It needs a `Heavy because:` line, prefers tagging
  one Step, and has a soft budget of about 1 in 4 directives per goal, which
  the Controller flags at approval. Reviews of heavy work stay mid tier, with
  one focused high-tier check on the named risk.
- **Role spawns.** The Controller's session start now checks that the role
  agent types are loaded. A Controller launched outside the project root
  silently got only `general-purpose`, with no role models, tool allowlists
  or spawn hook. `check_agent_spawn.py` now denies a role-titled spawn whose
  `subagent_type` is not that role (4 new tests, 67 total).
- **Claude model aliases.** Agent frontmatter and the tier table use
  `sonnet` / `opus` / `haiku` instead of pinned IDs.

## v0.18.1

**Docs audit and spawn-hook fix.** No layout or manifest changes; re-running
`init_harness.py` just refreshes generated docs and adapters.

- **`check_agent_spawn.py` now actually blocks on Claude Code.** Verified live:
  Claude Code ignores a JSON `{"decision": "deny"}` from this hook, so
  malformed role-spawn titles were never blocked. On a Claude payload a
  violation now exits 2 with the reason on stderr; Antigravity keeps the JSON
  deny. Three new tests cover both paths (63 hook tests total).
- **`USER_GUIDE.md` split.** It is now a ~230-line operator guide; the deep
  material moved to `.friday/reference/` (`docker.md`, `hooks.md`,
  `inputs.md`, `updating.md`, `state_files.md`, `rules.md`,
  `troubleshooting.md`), read in place in the submodule. Old `USER_GUIDE.md`
  `§N` citations in earlier entries below refer to the pre-split numbering.
- **Rule fixes.** The cold-read check (rule 16) is spawned by the Controller,
  not the Reviewer, which has no spawn tool. Role namespaces (Researcher,
  Author, Editor, Architect) now match the write permissions their rules
  assume. Leftover `[DONE]`/`NOT NOMINAL` wording replaced with v0.18 terms.
- **Antigravity adapters.** `planner`/`planner-heavy` lose their spawn tools
  (only the Controller spawns); heavy/quick/judgment variants now state that
  steering tags and "questions go up" apply as in the base adapter.
- **Setup and docs accuracy.** README/SETUP symlink and materialize tables
  match `MANIFEST.json`; the false claim that the `.gitignore` fragment
  ignores directive files is gone; Docker template paths and doc references
  fixed; `--help` documents `--reconfigure`, `--dry-run`,
  `--force-materialize`; `harness_sync.sh` bump commits start with
  `Harness:` so they pass the commit-msg check; `conventions.md` points at
  `HIGH_TIER_MODEL_KEYWORDS` in `harness.config.env`.

## v0.18.0

**Lead mode.** The harness becomes a lead-and-delegate team with one point
of contact. Prototyped in place in a consumer project and upstreamed here
after its first test drive. In that project the previous shape worked but was
heavy on planning — four planning layers, an Architect interview in front of
every sprint, ~1,600 lines of status history — and the operator ended up as
the router between the Planner and the executing roles, while work done
outside the harness with a single agent went faster.

- **The Controller is the team lead and the user's single point of
  contact.** It runs as the top-level session (`claude --agent controller`),
  asks as many questions as it needs (the Claude adapter gains
  `AskUserQuestion`, `Edit`, `Write`; the Antigravity one gains the
  file-write tools), and relays every question a subagent can't answer.
  "Controller never executes" is amended: it still never does specialist
  work, but may write **coordination records** — its loops' `status.md`
  rows, a directive's `Status:` line, a trivial one-step directive, tracker
  issues, `plans/history.md` rulings.
- **The Planner is a subagent** that turns a goal into directive files
  (`plans/directives/<ID>.md`, `Status: proposed`) with Steps (one role
  each), a `Verify:` line, tier tag and review level, and returns questions
  for the user with a recommendation each.
- **No directive runs before the user approves it.** Inside an approved
  directive the Controller iterates freely (re-dispatch, review bounces,
  unblocking research); goal/scope/`Verify:` changes are amendments that go
  back for approval.
- **"Questions go up."** A subagent that hits a user-only decision stops and
  reports it; it never guesses or asks a sibling. Added to every adapter.
- **Loops.** Several named workstreams can run at once, one owning
  Controller session each (`status.md` Loops table); directive IDs are
  `<loop>-<NN>`; single-user resources are claimed in a Claims table.
  Concurrency cap 3 role subagents per Controller (2 if any is high tier),
  up from 2.
- **Planning is two layers:** `plans/goals.md` (objectives + standing
  context, a reference not a gate) and the directive itself. **Retired:**
  `plans/next_steps.md`, `plans/suggestions.md`, `plans/long_term.md`,
  `coding/{tasks_working,tasks_finished,history}.md` — removed from
  `MANIFEST.json` and listed under a new `retired_dests` key, which
  `init_harness.py` reports (never deletes) on every sync. The directive
  file's `## Log` replaces `tasks_finished.md` as the place a commit hash is
  pasted next to its task.
- **The Architect is optional**; specs are capped at 2 pages (requirements
  table with verification + threshold per row) and written only when scope
  must outlive the harness or be handed to a person.
- **Review scales with risk.** `quick` (default: re-run `Verify:`, check the
  scoped commits) or `full` (`[heavy]`/`[doc]`: independent method check,
  rule 16 in full, a `review/` note). Close-out moves the row to
  `status_history.md`, closes the tracker issue and moves the file to
  `plans/directives/closed/` in one pass.
- **Rule 13 is opt-in** and the issue opens at **approval** (Controller),
  not at proposal. The `github-issues` section of `task_tracking.md` is now
  self-contained (it used to say "same as the GitLab section above", which
  is dropped from a GitHub project's render).
- **Rule 16** now applies to `[doc]` directives and specs only; short
  working notes are exempt.
- **Hygiene (rule 8):** caps are `status.md` 150, `plans/goals.md` 120, and
  each open directive file 200 (`check_md_hygiene.py` `DIRECTIVE_GLOB`);
  closed directives and `TEMPLATE.md` are exempt. The retired per-entry
  cap on `tasks_working.md` is gone.

**Project-specific specialist roles.** A project can add its own specialist
(e.g. a board-design role) without forking friday. It tracks
`.friday-project/roles/<role>.md` in its own repo — file presence is the
registration — plus its adapter files (`.claude/agents/<role>.md`,
`.agents/agents/<role>{,-heavy}.md`). `init_harness.py` links the role doc
into `.friday/active/harness/roles/` (new `sync_project_roles()`; removes
stale links; refuses core-role names; warns on a missing or git-ignored
adapter) and never renders, overwrites or git-excludes any of it.
`check_agent_spawn.py` and `check_commit_msg.py` discover the same directory
at run time (title check, `<role>-heavy` variant, `<Role>:` prefix with
body check), so there is no role list to keep in sync. Core docs describe
"project specialists" generically; `AGENTS.md.tmpl` gains a Project
specialists row. A project-agnostic worked example (KiCad board role, both
adapters, a facts README) ships in `templates/examples/project_roles/`.

**Also released here:** `290d45a` (previously unversioned) — the
branch-per-sprint commit policy (`command_guard.py` auto-allows `git commit`
off `main`/`master`, fails closed on detached HEAD and on directory/repo
hops; `rules/version_control.md` §Branching) and the agent `model:`
frontmatter fix (comment on its own line). §Branching is reworded for lead
mode: loops share one branch, roles never create/switch/merge branches,
the user picks the branch. `test_command_guard.py` now pins the branch to
`main` (two tests failed whenever the suite ran from a feature branch) and
adds branch-exemption tests. The `lfs_policy` section gains a bullet on
what LFS does not do (every committed version is kept; commit generated
binaries at milestones).

Tests: 60 (was 50), all passing.

### Migrating an existing project

Symlinked files (core role docs, generic rules, `TEMPLATE.md`,
`spec_template.md`, Claude adapters, hooks, this guide) switch on the pull.
Then:

1. `python3 .friday/setup/init_harness.py --dry-run` and read the
   `REFUSE`, `SKIP` and `RETIRED` lines.
2. **Re-render the materialized docs that changed shape** (save hand-edits
   first): `--force-materialize=` each of
   `.friday/active/harness/harness.md`, `roles/{reviewer,researcher,author}.md`,
   `rules/{task_tracking,version_control}.md`,
   `templates/research_memo_template.md`, and — with Antigravity —
   every `.agents/agents/*.md`. Also `plans/history.md`,
   `rules/environment.md` and (with the biblio tools)
   `docs/references/needs_pdf.md`: their old copies still name retired
   files (`suggestions.md`) or the old Reviewer-only wording. Then re-apply
   real project facts (e.g. a filled-in LFS bullet in `version_control.md`,
   project notes in `environment.md`).
3. **Restructure live state by hand**, don't force-render it: `status.md`
   to the Loops / Directives / Claims / jobs skeleton, `plans/goals.md` to
   Objectives / Standing context / Specs. Carry anything open in
   `next_steps.md`/`suggestions.md`/`coding/` into directives, archive the
   retired files, delete them. `status_history.md` too: keep its entries
   but replace the header, which still names `coding/tasks_finished.md`
   and the old `D<NN>` format (or `--force-materialize` it if it is
   empty).
4. **`AGENTS.md` is project-owned:** port the new Multi-Agent Workflow
   section, the "Who records work", "Queue mirror" and "Project specialists"
   Project-facts rows, the `.friday-project/` layout row, and the "Drive the
   harness" index row by hand.
5. **Local overrides** (a `REFUSE` line = a real file where a symlink
   belongs): diff against the new template; if the only differences are
   project facts, delete the file and re-run so the symlink comes back. A
   project-specific *role* moves to `.friday-project/roles/<role>.md` (and
   its adapters stay where they are but must be tracked — delete any
   `.git/info/exclude` lines for them outside the managed block).

## v0.17.0

Closes three ways a rule-16 budget could pass while the discipline it exists
to enforce did not. All three were found in one phase of real use, and each
was surfaced by a role volunteering something rather than by a gate.

**Layout lengths are frozen.** Float spacing, caption skips and
list/bibliography item separation now live in the shared preamble at fixed
values and may not be adjusted to make a document fit. A style exemplar met
its 3 pp budget twice by pulling the same three spacing levers while its
body prose grew ~10%; the page count stayed mechanical and truthful, but it
had stopped measuring length. A document that does not fit at the frozen
lengths is over budget — cut it, or amend the budget through the Architect.

**"Core body" has one definition, emitted by a tool.** Markdown: first `##`
through the last content section, excluding front and back matter. LaTeX:
`pdfinfo`. Two roles previously spent a full review cycle disputing whether
a five-line header counted, with both readings defensible from what was
written — a budget whose measurement is arguable is not a budget.

**Quoted source text is immutable under trimming.** No trimming pass may
shorten, elide, paraphrase or re-punctuate a quotation — not the Editor, not
an author trimming their own draft, not a fix pass after a bounce. A memo
whose whole evidentiary warrant was "every claim carries a verbatim quote"
was found to contain one with two terms silently dropped; the fix pass for
that defect nearly produced a second altered quote under budget pressure.
Mechanical checks cannot see this — the page and equation number still
resolve — so the rule removes the pressure instead of adding a detector.

The Reviewer gains two checks, both about not trusting a handed-over report:
**diff every post-draft edit** (a role's claim that its pass was subtractive
is not evidence; the diff is), and **any edit after a verdict re-opens that
verdict in full** rather than only the findings raised. The edit had the run
of the document, so the re-check must too.

## v0.16.1

Fixes an incomplete role registration from v0.15.0. `Editor` and `Architect`
were added to `check_agent_spawn.py`'s `HARNESS_ROLES` but not to
`check_commit_msg.py`'s `ROLE_PREFIX_RE`, so those two roles could be spawned
but could not land a correctly-prefixed commit — every `Editor:` or
`Architect:` commit drew a rule-12 `WARN` for a first line that in fact
conformed. Found when the first real `Architect:` commit warned.

`Architect` is deliberately **not** in `BODY_REQUIRED_ROLES`: a spec is
written before the directives that implement it exist, so requiring a
directive + tracker reference would make every spec commit unlandable.
`Editor` **is** required to carry one — a subtractive pass is work on a
directive's deliverable like any other role's.

Three regression tests added (50 total, all passing). The two hooks keep
independent role lists by design, so adding a role means touching both;
noted here because the same omission is easy to repeat.

## v0.16.0

Restructures the planning namespace into **four layers separated by rate of
change**, replacing an overlap in which `plans/goals.md` and a sprint spec
both claimed to hold "objectives and success criteria" — one versioned, one
not. In the project this originated in, the unversioned copy won and then
drifted: `goals.md` accumulated three dated amendments correcting its own
objective, including one that reversed the project's authorship model. Every
one of those was sprint-scoped content living in the project-objectives file.

| Layer | File | Agile analogue | Owner | Changes |
|---|---|---|---|---|
| 1 | `plans/goals.md` | product objectives (3-5) | Planner (user-approved) | project lifetime |
| 2 | `plans/long_term.md` | epics | Planner | as work lands |
| 3 | `docs/specs/<slug>.md` | **sprint** | Architect | once, then **frozen** |
| 4 | `plans/next_steps.md` | sprint backlog | Planner | constantly |

**`plans/goals.md` is now 3-5 stable project objectives** plus a Sprints
index pointing at each spec. It is explicitly the user's file: objectives are
written or approved by them, not inferred by the Planner. A goal that has
grown a threshold or a deliverable list is a spec in the wrong file.

**`plans/long_term.md` becomes epics**, each with a status
(`unscoped`/`scoped`/`delivered`) and the objectives it serves. It holds only
what is **not** yet scoped: when an epic gets a spec, its entry collapses to
a pointer and its scoping detail moves into the spec. Two live copies means
the unversioned one drifts.

**`plans/next_steps.md` becomes the sprint backlog**, opened only from a
signed-off spec — a spec still marked `draft` is not dispatchable.

**Traceability is now explicit.** Every directive carries a `Serves: G<n>`
line naming its spec goal, so work traces directive → spec goal → epic →
project objective, and a closeout can state which objectives actually moved.
A directive serving no spec goal is scope creep or a missing spec amendment;
the Planner names which and routes it to the Architect rather than absorbing
it.

**No `plans/` file restates spec content — it cites it.** Scope, thresholds,
budgets and success criteria live in the spec (versioned) and are referenced
from `plans/` (not). This is harness rule 2's single-source-of-truth shape
applied to specs rather than to result numbers.

**A signed-off spec is frozen — fixed scope, not fixed duration.** There is
deliberately no timebox: the sprint analogy is borrowed for the boundary, not
for the clock. New scope goes to the next sprint or becomes a dated entry
under the spec's Amendments with its reason.

New `## Planning layers` section in `harness/harness.md.tmpl`; constraints
added to `harness/roles/planner.md` and `harness/roles/architect.md`;
`Serves:` header in `harness/templates/spec_template.md`; all three
`harness/plans/*.md.tmpl` files rewritten. No new rule number — this is the
structure of the planning namespace, not a constraint with a trigger, and
minting rules for everything dilutes the ones that matter.

## v0.15.0

Adds two roles — **Editor** and **Architect** — and the shared rule and spec
template they exist to serve. The through-line: every quality gate this
harness carried measured correctness, none measured length or clarity, and
review was structurally additive, so documents grew monotonically until they
stopped being readable. The counterweights below are mechanical rather than
exhortative, because "write concisely" is an instruction with no gate.

**New shared rule 16, "Document budgets & concision."** A prose deliverable's
page budget is now a `Verify:` criterion with the same force as a citation
check: over budget is a defect with a standard remedy (move to an appendix or
a supplemental, or cut), not a stylistic note. Full text in
`harness/rules/document_budgets.md`, summarised as rule 16 in
`harness/harness.md.tmpl`. The Planner states `Budget: <N> pp core body` and
`Appendix budget: <M> pp` on every directive with a prose deliverable — one
without a budget line is malformed and the Reviewer rejects it back rather
than inventing one. Budgets come from the phase spec in `docs/specs/` where
one exists. Assumption tables cap at 8 rows; every core concept gets a figure.
Rule slot 14 is untouched — it remains the reserved per-project placeholder,
so rule numbers stay stable across projects.

**New Editor role** (`harness/roles/editor.md`, mid tier, `editor-heavy` for
documents tagged `[heavy]`). The subtractive counterweight: its **only**
output is deletions, consolidations, and moves-to-appendix, reported as
`cut X lines / Y pages, math unchanged`, and it is scored on what it removed.
It may not add explanatory prose, may not change the math, and does not
adjudicate correctness — a passage it believes is wrong is a finding for the
Reviewer. No prose deliverable closes without an Editor pass; a pass that
finds nothing to cut on an at-budget document is a valid result.

**New Architect role** (`harness/roles/architect.md`, mid tier,
`architect-heavy` for phase-level specs, which are `[heavy]` by definition).
It sits *upstream* of the loop and is the harness's only user-facing,
interactive role — it interviews the user and writes a durable spec to
`docs/specs/<slug>.md`, which is versioned in the project repo unlike
everything under `.friday/active/`. The Planner then derives its directives
from the spec: implementation goals become directives, spec budgets become
`Verify:` budget lines, spec thresholds become tests. An Architect that
writes a spec without talking to the user has failed at the job. Amending a
signed-off spec is an Architect job, dated and appended, never a silent
rewrite.

**New spec template** (`harness/templates/spec_template.md`). Nine sections
plus an Origin appendix: the objective (see below) plus a restated closing
condition, scope (with an explicit out-of-scope list), specification, ordered
implementation goals, test plan with acceptance thresholds set *before*
implementation, must/stretch success criteria, open questions converted to
dated resolutions, an explicit schedule-or-drop ruling on every
carried-forward debt item, and process constraints.

**Reviewer `[DONE]` gains four blocking checks for prose deliverables**
(`harness/roles/reviewer.md.tmpl`): the mechanical budget check
(`pdfinfo`/line count), the Editor pass having run with its cut report cited,
a **cold-reader check** having run with its report attached, and the
assumption table being ≤ 8 rows with a figure per core concept. The
cold-reader check is deliberately a plain utility subagent, not a harness
role, spawned with no prior conversation context — which is exactly why the
Reviewer cannot perform it itself after having just verified the document.
Its report is advisory input to the user, never an automatic edit.

**Hook and adapter registrations.** `check_agent_spawn.py` registers `editor`
and `architect` in `HARNESS_ROLES`, their `-heavy` variants in
`VARIANT_TO_BASE` / `HEAVY_VARIANTS`, and both roles in `TIER_TABLE`. Claude
adapters ship for both roles; Antigravity ships all four files
(`editor`/`editor-heavy`, `architect`/`architect-heavy`), since Antigravity
binds `model` to the agent file rather than accepting a per-invocation
override. Ten new `MANIFEST.json` entries cover the lot.

**The spec's objective is a translation, not a transcript.** The user's raw
framing is input; §1 carries that intent rewritten into the register the
downstream roles actually consume — a concrete noun for every deliverable, a
named and located anchor for every external source, and no vague qualifier
left as an adjective ("clean", "simple", "similar to X" get pushed into a
test-plan threshold or a success criterion, and the conversion is stated so
the user can check it). Interview step 2a covers the method. Two conditions
keep this honest: the rewrite is performed **with** the user and confirmed
before the spec leaves draft — an unconfirmed translation is a guess wearing
a spec's formatting — and the original framing is preserved verbatim in the
new **Origin appendix**, so the translation stays auditable and drift is
detectable rather than requiring trust.

**Planner constraint on signed-off specs.** `harness/roles/planner.md` now
states that a signed-off spec in `docs/specs/` governs directive derivation.

**`mainAgent` convention applied to the new Antigravity adapters.** `true` is
for user-facing roles (planner, controller, reviewer), `false` for
dispatched-only ones (author, coder, researcher, runner). `architect` is
`true` — being user-facing is the role's defining property. `editor` is
`false`: it is dispatched by the Reviewer before a close, never invoked
directly.

## v0.14.3

Gates the Claude adapter's files symmetrically with Antigravity's, grants the
dispatching roles the Antigravity tool they need to operate, gates the
bibliography workflow's own files the same way, and fixes two guard-hook
tests that asserted against whatever project they happened to run in.

**`.claude/**` is now adapter-gated.** Every `.claude/` entry in
`MANIFEST.json` — seven agent definitions, six hooks plus their README, and
`settings.json` — carried no `adapter` key, while each `.agents/` twin carried
`"adapter": "antigravity"`. Since `install_symlinks()` and
`materialize_files()` skip an entry only when it names a disabled adapter, an
ungated entry installed unconditionally: answering "no" to *"Enable the Claude
Code adapter?"* still wrote the whole `.claude/` tree. It also made the
postflight self-check that compares `.claude/agents` presence against
`ADAPTERS_ENABLED` incapable of ever failing. All 15 entries now carry
`"adapter": "claude"`.

**`define_subagent` added to the Antigravity dispatching roles.** `controller`,
`planner`, and `planner-heavy` — the three agents that hold `invoke_subagent` —
now also hold `define_subagent`, which Antigravity requires for subagent
dispatch to work at all. Note the interaction with `check_agent_spawn.py`: that
hook exempts any `TypeName` outside `ALL_HARNESS_ROLE_TYPES` as a utility
spawn, so an agent defined at runtime under a name outside the 13 known roles
is not subject to the `role(model): task` title check or the `[heavy]`
escalation warning. The tier discipline stays a property of the committed
`.agents/agents/*.md` files.

**`docs/references/needs_pdf.md` dropped from the hygiene caps.**
`check_md_hygiene.py`'s `FILE_CAPS` and the caps table in
`rules/md_hygiene.md` no longer cap that file. `test_check_md_hygiene.py`'s
missing-path case named it literally and broke the moment the cap was retired;
it now picks its victim out of `FILE_CAPS` instead, so retiring any single cap
can't break it again.

**`TEST_CMD` with a leading env-var prefix no longer loses its bare-runner
allow.** `build_dynamic_patterns()` derives an allow for the bare test runner
(`pytest`) by asking whether `TEST_CMD` is `PACKAGE_MANAGER_RUN_CMD` plus a
runner. A perfectly ordinary `TEST_CMD=PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run
pytest` failed that `startswith` test, so a bare `pytest` silently started
force-asking — the exact regression the derivation was written to prevent — and
only the configured literal, env prefix and all, was auto-allowed. A new
`strip_env_assignments()` drops leading `VAR=value` tokens before the
comparison, and both spellings of the configured command are now allowed.

**Guard-hook policy tests no longer depend on the ambient project.**
`test_auto_allow_commands` and `test_force_ask_commands` read `command_guard`'s
module-level pattern lists, which are built at import time from whichever
`harness.config.env` sits above the checkout — so the suite asserted one
project's policy while running under another's. Both now pin a fixed config
through `_PatchedPatterns`. This had already broken (`pytest` force-asking) and
was hiding a second failure behind it (`latexmk`, under
`LATEX_DRAFTING_ENABLED=false`), since the assertion loop aborts on the first
case. `_PatchedPatterns` also stops carrying hand-copied duplicates of
`command_guard`'s base pattern lists, deriving them by trimming the
import-time extras instead.

**`docs/references/needs_pdf.md` and its bibliography-workflow siblings are
now gated on `biblio`.** `needs_pdf.md`, `docs/references/inbox/README.md`,
and the `intake_references.py` / `find_open_access_pdf.py` /
`check_unavailable_sources.py` tools installed unconditionally regardless of
whether a project uses the reference-PDF workflow at all — the one thing
`.gitignore`'s `GATE:biblio` fragment already assumed wasn't universal.
`_active_gitfile_gates()`'s proxy for "is the workflow in play" (either
`BIBLIO_CONTACT_EMAIL` or `BIBLIO_USER_AGENT_TOKEN` filled in at interview)
is now a shared `biblio_enabled()` helper, and a `"biblio": true` key on
those five `MANIFEST.json` entries wires `sync_symlinks()`,
`materialize_files()`, and `compute_excluded_paths()` to the same gate —
mirroring how `"latex"` and `"accelerators"` already work. `verify_references.py`
and `lint_research_memo.py` stay ungated: they check citation format/existence
against `references.bib`, which every research-memo-writing project needs
regardless of whether it also fetches PDFs.

## v0.14.2

Materializes Antigravity subagent definition files as concrete files instead of symlinks and adds robust symlink handling to file materialization.

**Materialize Antigravity subagent definition files.** Antigravity CLI's subagent loader scans `.agents/agents/*.md` at session startup but ignores symbolic links, which resulted in `invoke_subagent` failing with `subagent "<name>" not found or not allowed to be invoked`. Moved all 13 Antigravity agent adapter definitions in `MANIFEST.json` from `symlinks` to `materialize` so they are created as concrete regular markdown files.

**Symlink cleanup in `init_harness.py`.** Updated `materialize_files()` in `setup/init_harness.py` to detect if an existing destination is a symbolic link and safely unlink it before materializing the concrete file, preventing writes through symlinks into source templates and cleanly upgrading existing workspaces.

## v0.14.1

Fixes Google Antigravity adapter compatibility for lifecycle hooks and enables top-level interactive agent selection for key roles.

**Antigravity `hooks.json` schema and execution path fixes.** Antigravity's Go
parser (`jsonhook.JSONHookSpec`) expects `hooks.json` to be a map of named hook
specifications (`map[string]JSONHookSpec`). The previous flat `{"PreToolUse": [...]}`
caused fatal JSON unmarshaling errors on startup and tool calls, disabling
`command_guard.py` and `check_agent_spawn.py`. Wrapped the hooks under `"friday-guard": { ... }`
and updated execution paths (`python3 hooks/*.py`) to match Antigravity's `.agents/`
working directory context. Added `test_antigravity_hooks_json_structure()` regression
tests.

**Enable `mainAgent: true` for interactive roles.** Updated Antigravity role
adapters for `planner`, `planner-heavy`, `controller`, `reviewer`, and `reviewer-heavy`
to set `mainAgent: true` alongside `subagent: true`, allowing them to appear in the
`/agents` interactive selector while retaining full support for `invoke_subagent` delegation.

## v0.14.0

Closes out the restructure: the tier system that v0.13.0 made redundant is
deleted, the Reviewer's close-out contract is restated for a world where
harness state and code live in different repos, and the one configuration that
would silently lose a project's record of finished work is now refused.

**The Reviewer commits project content only.** Until v0.13.0 a close-out was
one commit carrying both the code and the harness state explaining it, so the
project's history was self-describing. Now the state sits in gitignored
`.friday/active/` and the commit carries only code. `version_control.md`'s
first invariant — "the record is a git commit, referenced by its hash" —
becomes "a commit hash **or**, when the pass produced no project-repo diff,
the literal `no code changes`". A new section pins down what gets staged:
source, tests and `docs/`, via `git commit -- . ':!.friday'` so a submodule
pointer bump never rides inside a `Reviewer:` commit — that is a legitimate
change but belongs in its own `Harness:` commit.

The commit message carries the durable record instead. `check_commit_msg.py`
now requires a `Reviewer:` commit to name a directive and a tracker reference
(or the literal `no tracker`). It reads the whole message rather than the
first line, and strips git's trailing `#` comment block first — without that,
refs appearing only in the commented-out diff summary would count as a pass.
It stays warn-only and reads no config: `commit-msg` is symlinked into
`.git/hooks`, and a blocking hook that misfires mid-migration would strand the
Reviewer with no escape hatch.

**Four tiers collapse to one field.** `HARNESS_TRACKING` (`full`/`tooling`/
`state`/`none`) existed to decide how much harness output a consumer repo
should track. With almost nothing generated into that repo, the only question
left for a repo-rooted entry is who owns the file, so `tier` becomes
`owner` (`harness` or `project`), and `TRACKING_TIERS`,
`DEFAULT_HARNESS_TRACKING`, `NO_TRACKER_HARNESS_TRACKING`, `resolve_tracking`,
`default_tracking_for`, `_has_task_tracker` and the interview question all go.
`compute_excluded_paths()` becomes "repo-rooted and harness-owned".

`_drop_shadowed_negations()` goes too, but only after removing the last
negation it existed to handle. `!docs/references/inbox/README.md` had been
kept to keep that README tracked — but it is a symlink into `.friday`, so it
would dangle in a clone made without `--recurse-submodules`. It should never
have been tracked. `_warn_shadowing_negations()` stays: it still guards
negations a project writes by hand in its own `.gitignore`.

**The tracker-less unversioned configuration is now refused.** With a tracker,
issues are an external durable record and harness state can be disposable.
With `TRACKER_KIND=none` and `status_history.md` in gitignored `active/`, a
project's finished work would have no record surviving a fresh clone — exactly
what the just-deleted `NO_TRACKER_HARNESS_TRACKING = "full"` prevented.

Refusing `TRACKER_KIND=none` outright was the wrong fix: it is the interview's
default, so it would lock out every fresh solo project. The unsafe
*configuration* is refused instead. A new `tracker` manifest gate gives
`status_history.md` two entries — with a tracker it materializes to
`.friday/active/harness/`, without one to `docs/status_history.md`, tracked in
the project repo. A new `STATUS_HISTORY_PATH` token keeps the role docs
pointing at whichever applies, and `init_harness.py` exits with an explanation
if the two ever disagree. The invariant that finished work always has a record
surviving a fresh clone now holds for every project, rather than depending on
a config default nobody reads.

`STATUS_HISTORY_PATH` is derived whenever it is missing, not only during the
interview: an existing project skips the interview entirely, and `render()`
leaves unknown tokens verbatim, so without that fallback an upgrading project
would have shipped role docs containing a literal `[SET AT SETUP: ...]`
string.

The durability note in `version_control.md` is gated per tracker for the same
reason — "tracked by neither repo" is true with a tracker and false without
one, where the file is deliberately project-tracked and IS the source of truth.

## v0.13.0

The harness no longer installs itself into the project it serves. Everything
it generates now lives inside `.friday/`, and a consumer project root keeps
only what agent tooling genuinely requires to be there: `.claude/`, `.agents/`,
`docker/`, `.dockerignore`, `AGENTS.md`, `README.md`, `harness.config.env`, and
`docs/`.

v0.12.0 attacked the same clutter by *hiding* generated files from git — the
`HARNESS_TRACKING` tiers, a managed `.git/info/exclude` block, and
`--untrack-harness`. That worked, but it committed the harness to permanently
managing a boundary between two repos, and the tier machinery was the price.
This release moves the boundary instead, so most of that machinery stops
having anything to do.

**`.friday/` splits into `templates/` and `active/`.** All template sources
(`harness/`, `adapters/`, `docker/`, `docs/`, `AGENTS.md.tmpl`,
`README.md.tmpl`) moved under `templates/`, tracked as before. The per-project
live tree is materialized into `active/`, which `.friday/.gitignore` excludes —
so harness state is invisible to both repos and never rides along on a
`harness.sh sync push`. `MANIFEST.json` gains `MANIFEST_VERSION: 2` plus two
per-entry keys: `dest_root` (`repo` or `active`) and `src_root` (`templates` or
`submodule`). Neither the `src` nor the `dest` strings changed — only the roots
they resolve against, which keeps the manifest diff small and reviewable.

`src_root` exists because exactly one entry, `USER_GUIDE.md`, names a file that
deliberately stayed at the submodule root. That was first handled with a
try-templates-then-fall-back probe, which worked but would silently resolve a
typo'd `src` at the wrong root; an explicit key is the version that fails
loudly.

**Every symlink now points inside the submodule.** `active/harness/roles/coder.md`
→ `../../../templates/harness/roles/coder.md`: both ends in the same repo, so
it cannot dangle. Combined with `.claude/` and `.agents/` being git-excluded,
a clone made without `--recurse-submodules` now has **zero** dangling symlinks,
where before it had roughly 55 — including the ones that silently broke the
git hooks and the Docker build.

**`docs/` deliberately did not move.** The LaTeX documents must keep compiling
with the harness deleted, so `docs/RESULTS.md`, `docs/ARCHITECTURE.md`,
`docs/theory/`, `docs/report/` and `docs/references/` stay in the project repo,
tracked, with git-LFS unchanged. Research memos moved *to* `docs/research/` for
the same reason and in the same direction: they are project content that feeds
`docs/theory/`, and leaving them in gitignored harness state would have made
the LaTeX depend on files that vanish with the harness. `harness/research/`
no longer exists anywhere — the biblio tools scan `docs/research/` instead,
crossing the repo boundary deliberately.

**Two latent bugs surfaced by the move, both fixed.**

`harness/tools/_config.py`'s `find_repo_root()` returned the first ancestor
holding `harness.config.env` *or* `.git`. Inside a submodule `.git` is a FILE,
and `Path.exists()` is true for files — so with a cwd anywhere under
`.friday/`, it stopped there and every bibliography tool computed
`REFS_DIR = .friday/docs/references`: no error, no exception, just silently
wrong paths and empty results. Dormant while nothing gave you a reason to `cd
.friday`; load-bearing now that the whole harness lives there. It now walks the
full ancestor chain for `harness.config.env` first and only falls back to
`.git`. `command_guard.py` had already hit and documented this exact trap.

`install_git_hooks()` anchored at `.claude/hooks`, so a project with
`ADAPTERS_ENABLED=antigravity` got `.git/hooks/pre-commit ->
../../.claude/hooks/pre-commit` pointing at a file that never existed. The
anchor is now `.friday/templates/adapters/hooks`, which is adapter-independent.

**`compute_excluded_paths()` only considers repo-rooted entries.** An
active-rooted dest is not a consumer-repo path, so emitting it into
`.git/info/exclude` would write entries that can never match anything. The
generated block drops from 68 paths to 41.

The `HARNESS_TRACKING` tier system still exists and still works; it is deleted
in v0.14.0, once a real project has completed the migration and no longer needs
the old `--untrack-harness` as a cross-check alongside `--untrack-legacy`.

**Consumers migrating from v0.12.x** should run `--untrack-legacy` (added in
v0.12.1) to drop the relocated `harness/**` files from their index. Note it is
manifest-derived and so cannot reach files the manifest never generated —
`harness/research/*.md` move to `docs/research/` with `git mv` to preserve
history, and `harness/running/logs/.gitkeep` needs an explicit
`git rm --cached`.

## v0.12.1

Groundwork for the v0.13.0 restructure, which moves every harness-generated
file out of the consumer project and into `.friday/` itself. None of that
happens here. What lands here is the safety net that makes the move
verifiable, deliberately shipped *before* the move rather than alongside it —
a rewrite that touches several hundred path references should not be the same
release as the checks that prove it was done completely.

**`check_md_hygiene.py` no longer fails silently.** A `FILE_CAPS` path that
doesn't exist was skipped with a bare `continue`, so a relocated or mistyped
path quietly stopped being enforced — and since `pre-commit` always exits 0,
that was invisible in every channel. It now prints `WARN | hygiene |
configured path not found: <path>`, for `PER_ENTRY_FILE` as well. The exit
code is deliberately untouched: the hook is advisory by design, and a project
midway through a migration must not have its commits blocked by it. The test
fixture now stubs out every configured path (otherwise the new WARN would
pollute the existing tests' output assertions) and imports `FILE_CAPS` from
the hook, so it stays in sync if the table changes.

**Setup fails loudly when a hardcoded path table drifts from the manifest.**
Two modules carry path tables that must agree with `MANIFEST.json` and that
fail silently when they don't: `check_md_hygiene.py`'s `FILE_CAPS` /
`PER_ENTRY_FILE`, and `check_unavailable_sources.py`'s `SCAN_GLOBS`.
`preflight()` now parses both and exits with an error naming the offending
constant and path if an entry is neither a manifest dest nor under a directory
the harness always generates. The constants are read with `ast.parse` +
`literal_eval` rather than by importing the modules, since both execute
repo-root resolution at import time. This turns "a path table drifted" from a
silent runtime no-op into a setup-time failure.

**`--untrack-legacy`, because `--untrack-harness` is about to stop working.**
`untrack_harness()` intersects `git ls-files` with `compute_excluded_paths()`.
After v0.13.0 no manifest entry has a `harness/…` dest at all, so that
intersection goes empty and the command reports "Nothing to untrack" for
precisely the migration it exists to perform. `MANIFEST.json` gains a
top-level `legacy_dests` listing the 40 pre-v0.13.0 `harness/**` dests, and
`--untrack-legacy` intersects `git ls-files` with that instead. The two
commands are complementary and both are needed during migration:
`--untrack-legacy` handles what *moves out* of the project, `--untrack-harness`
handles what *stays* at the root but should stop being tracked (`.claude/`,
`.agents/`, the harness-only Docker files). The shared "intersect, then
`git rm --cached` an explicit file list" logic is factored into one helper,
preserving every safety property: an explicit list, never `-r`, never a glob,
never a commit, idempotent.

Note that `legacy_dests` is manifest-derived and therefore structurally cannot
reach files the manifest never generated — `harness/research/*.md` and
`harness/running/logs/.gitkeep` among them. Those are handled by hand during
migration, which is the correct tradeoff: the same property that makes this
command safe to run unattended is what limits its reach.

**`seed_once` on `README.md`.** The project's own README is now materialized
only when absent, and left alone thereafter with no output — a diverging
README is the expected steady state, not drift, so the `SKIP (already
materialized, differs from fresh render…)` line was noise.

**`.friday/active/` is gitignored ahead of existing, and `harness_sync.sh`
asserts it.** `cmd_push()` runs `git -C .friday add -A` and pushes to the
shared harness remote; once v0.13.0 puts per-project live state at
`.friday/active/`, that ignore rule is the only thing standing between a
routine `sync push` and leaking one project's state to every other consumer.
That is too much weight for a single unremarked line, so the rule lands now
and `cmd_push()` refuses to proceed unless `git check-ignore` confirms it is
in effect. The probe path is `active/` with a trailing slash, matching the
dir-only pattern: bare `active` returns "not ignored" while the directory
doesn't exist and "ignored" once it does, which would have made the guard
silently vacuous until the very release it exists to protect. The check runs
as a precondition, before the commit-message prompt.

`git clean -xfd` inside `.friday/` now destroys all harness state, since
gitignored files are exactly what `-x` sweeps up. Documented in the
`harness_sync.sh` header.

**`VERSION` was stale at 0.10.0** — it was last bumped in the v0.10.0 commit
and drifted through v0.10.1, v0.11.0 and v0.12.0. Set to 0.12.1, with a
maintainer reminder at the top of this file to bump it in the same commit as
the entry it documents.

## v0.12.0

Two related changes toward a harness that can be dropped into a project
without committing itself to that project's repo.

**HARNESS_TRACKING: the harness can exclude its own files from git.**
Tracking harness output as symlinks into an optional submodule was already
a latent bug: anyone cloning a consumer repo without `--recurse-submodules`
got dangling symlinks — silently broken git hooks, and a broken Docker
build via `.dockerignore`. Every `MANIFEST.json` materialize entry now
carries a `tier` (`tooling` / `state` / `durable` / `project`); symlink
entries are implicitly `tooling`. A new `HARNESS_TRACKING` config key picks
how much to exclude, written to `.git/info/exclude` rather than
`.gitignore` so the harness leaves nothing in the repo's history.

The default is `tooling`: generated role/rule docs, hooks, adapter configs
and every symlink are excluded, while `status.md`, `log.md`, `plans/*` and
`tasks_*` stay tracked. Excluding derived tooling is pure upside; excluding
harness *state* trades away cross-machine continuity, so that's opt-in
(`state`) rather than default. A project with no task tracker configured
falls back to `full` instead — with no external durable record, excluding
state would leave in-flight work with no copy surviving a fresh clone. An
explicit value is always honoured; the interview warns when you choose
`state`/`none` without a tracker.

`--untrack-harness` runs `git rm --cached` over exactly the files that are
both in the manifest-derived exclude set and currently tracked. It never
touches anything outside that set, never commits, and is idempotent.

One sharp edge worth knowing: `.gitignore` beats `.git/info/exclude`, so a
`!path` negation defeats the exclusion for that path. `init_harness.py`
drops such negations from its own managed block automatically, but it will
not rewrite content a project wrote by hand outside that block — deleting
someone's line silently is worse than leaving it. It prints a WARN naming
the file and line instead.

**Docker splits into a `dev` stage and a `harness` stage.** `Dockerfile` is
now `FROM ubuntu AS dev` (base packages, the `agent` user, LaTeX, the
package manager, herdr, `CMD bash`, no ENTRYPOINT) and `FROM dev AS
harness` (Claude Code, Antigravity, `entrypoint.sh`). `docker-compose.yml`
is project-owned and tracked, builds `target: dev`, and carries only the
volumes a plain dev container needs; `docker-compose.harness.yml` is a
gitignored Compose override adding `target: harness`, the agent config
volumes and the Antigravity env vars. A teammate without the submodule runs
`docker compose -f docker/docker-compose.yml up -d` and gets a working
container with no agent tooling on it.

`init_harness.py` writes `COMPOSE_FILE` into the gitignored root `.env`, so
harness users get plain `docker compose up -d` back — the explicit
`-f docker/docker-compose.yml` that v0.11.0 required is no longer needed.

Node needed splitting to make this work: it was one section pulled in by
either a Node package manager or Claude Code. It's now two mutually
exclusive gates, `docker_node_runtime_dev` and `docker_node_runtime_harness`,
so exactly one ever emits and a non-Node project's clean image doesn't
carry a Node runtime it will never use. `.dockerignore` is now materialized
rather than symlinked, since as a symlink it dangled without the submodule
and broke the build itself.

The documentation debt this release originally left open (USER_GUIDE's
Docker section, README's tables, SETUP.md) was folded into v0.14.0's
documentation pass against the final `.friday/templates/` + `active/`
layout, rather than written twice against a layout v0.13.0 was already
about to replace.

## v0.11.0

Container layout change: all Docker inputs now live in `docker/`, and the
repo is mounted at a path named for the project rather than `/workspace`.

**`Dockerfile` and `docker-compose.yml` moved into `docker/`.** The
templates already sat together in `.friday/docker/`, but the materializer
scattered two of them to the repo root while leaving the other two in
`docker/`. `MANIFEST.json` now materializes all four to `docker/`, so the
generated layout mirrors the template layout and the whole container
surface is one directory. Compose commands become
`docker compose -f docker/docker-compose.yml ...`.

Two consequences are handled in the compose file itself. Relative paths now
resolve against `docker/`, so the build context is `..` (it must stay the
repo root — the Dockerfile does `COPY docker/entrypoint.sh`) and the bind
mount is `..:/<project>`. `.dockerignore` stays at the repo root, because
Docker reads it from the context root.

**New `docker/.env` symlink.** Compose resolves `.env` against the compose
file's own directory, which is now `docker/` rather than the repo root — so
a root-only `.env` would have been silently ignored, `${USER_UID}` would
have fallen back to `1000`, and bind-mounted files would come out owned by
the wrong UID on any host where the user isn't 1000. `init_harness.py` now
symlinks `docker/.env -> ../.env`, which makes the root `.env` reachable
whether you run Compose from the repo root or from inside `docker/`. The
symlink is safe to leave dangling: Compose treats a missing `.env` as "no
overrides".

**The workspace path is derived from `PROJECT_NAME_LOWER`.** `/workspace`
was a hardcoded literal in all three templates; it is now the same
`[SET AT SETUP: PROJECT_NAME_LOWER]` token that already pinned the Compose
project name and image tag, so the repo mounts at `/<project name>` and the
in-container path matches the project it holds. `entrypoint.sh`'s two
hardcoded settings-sync paths move in lockstep — had they not, the
Antigravity settings re-sync added in v0.10.1 would have silently no-opped
on every container start.

Note that agent CLIs key conversation history on the current working
directory, so this change starts a fresh history bucket. Existing
container-side conversations remain on disk in the volume under the old
bucket name; migrating them means renaming the bucket directory *and*
rewriting the `cwd` field recorded inside each session file, since the CLI
filters sessions by that field rather than by directory name.

**`docker compose down -v` guidance removed.** It was both obsolete and
dangerous: obsolete because v0.10.1's entrypoint re-sync means a plain
restart picks up `antigravity_settings.json` changes, and dangerous because
`-v` destroys the named volumes — which hold every stored login *and* all
Claude Code and Antigravity conversation history. The remaining legitimate
use (discarding volumes left root-owned by a pre-ownership-fix setup) now
carries an explicit warning.

`USER_GUIDE.md` and `README.md` updated throughout; the `/workspace`
references in `command_guard.py`'s comments were prose-only and its
deny-list regexes are path-agnostic, so guard behaviour is unchanged.

## v0.10.1

Four persistence/permission bugs found running the v0.10.0 dev container
in practice, all fixed.

**Antigravity settings re-sync on every start.** `Dockerfile`'s `COPY
docker/antigravity_settings.json ...` only seeds the `gemini-config` volume
the *first* time it's created — Docker never re-copies into an existing
named volume, so a rebuilt image alone never updated a running project's
settings. `entrypoint.sh` now re-syncs that one file from the bind-mounted
repo on every container start, so a plain restart is enough.

**Claude Code installs into a per-user npm prefix.** `npm install -g` at
build time landed the CLI under the root-owned default location
(`/usr/lib/node_modules`), so its self-updater failed at runtime as the
non-root `agent` user with "npm global folder isn't writable." Now
installed as `agent` into `~/.npm-global`, on `PATH` via `ENV`.

**Herdr is no longer the container's default foreground process.**
Reverted the v0.10.0 change: with herdr as the container's own PID-2
process, detaching from `docker compose attach` (rather than backgrounding
herdr from inside it) killed herdr, and with it the whole container — no
plain-shell fallback to land back in. `CMD` is `bash` again; run `herdr` by
hand when you want it.

**`~/.claude.json` now persists.** Claude Code's main config file is a
*sibling* of the `.claude/` directory the `claude-config` volume mounts,
not a member of it, so it lived on the container's throwaway layer and was
lost on every recreate — while `~/.claude/.credentials.json` (inside the
volume) survived. That split made a recreated container look logged-out:
the OAuth token was still there, but Claude fell back to a stale backup or
a fresh default for everything else `.claude.json` tracks. `~/.claude.json`
is now a symlink into the volume-backed directory.

`USER_GUIDE.md` §12.3, §12.5, and §12.6 updated to match.

## v0.10.0

The dev container now installs and launches
[herdr](https://herdr.dev), a terminal workspace manager for AI coding
agents.

**Herdr installs unconditionally.** Unlike the `claude`/`antigravity`
adapter CLIs, herdr isn't gated on any `harness.config.env` key — it wraps
whichever agent CLI(s) happen to be on `PATH` rather than being tied to
one, so every project with `DOCKER_ENABLED=true` gets it. It gets its own
`herdr-config` volume (`/home/agent/.config/herdr`), pre-created and
owned by the `agent` user the same way `claude-config`/`gemini-config` are,
so session and settings state survives `docker compose down`/`up`.

**Herdr is the container's default foreground process.** `Dockerfile`'s
`CMD` changed from `bash` to `herdr`; the day-to-day workflow is now
`docker compose up -d && docker compose attach harness`. A plain shell (to
launch `claude`/`agy` directly without herdr managing them, or just to poke
around) is still one `docker compose exec harness bash` away.
`USER_GUIDE.md` §12 and the project `README.md.tmpl` Docker quickstart are
updated accordingly.

## v0.9.0

Adapters are now gated symmetrically in the dev container, the Antigravity
CLI gets a real permission policy, and `command_guard.py`'s container mode
is documented and considerably harder to walk around.

**Symmetric adapter gating.** `claude` previously contributed to
`docker-compose.yml` unconditionally: an `ADAPTERS_ENABLED=antigravity`
project still got a `claude-config` volume it could never use, while
`gemini-config` was correctly gated. Both adapters now sit behind matching
gates — `docker_agent_claude_compose` and `docker_agent_antigravity_compose`
(renamed from `docker_agent_antigravity_volumes`, since it now covers
environment variables too) — each controlling that adapter's config volume,
its `~/.claude` or `~/.gemini` mount point in `Dockerfile`, and for
antigravity the `ANTIGRAVITY_CONTAINER`/`CONTAINER_AUTO_ALLOW` variables.
The Dockerfile's config-directory pre-creation moved into the per-adapter
blocks alongside each CLI install.

**`claude-cache` is now `agent-cache`.** It mounts `/home/agent/.cache`,
which uv, pip and npm all write — the name was misleading, and it is
deliberately ungated, which also guarantees the top-level `volumes:` map is
never empty on a project with no adapters enabled.

**The compose project name is pinned.** `docker-compose.yml` now sets
`name:` from `PROJECT_NAME_LOWER`. Compose otherwise derives it from the
directory basename, so two checkouts in same-named directories would share
one set of auth/cache volumes and one container name. This also makes the
volume prefix agree with the `image:` tag, which already used that key.

**`command_guard.py` container mode: same posture, fewer holes.** Container
mode (introduced alongside the container work) reduces the policy to its
deny list, skipping force-ask so an agent can run unattended. That is
intentional and unchanged — but the deny list was carrying more weight than
it was built for, and several commands were silently allowed inside a
container whose `/workspace` is a bind mount of the host repo and whose
`ssh-agent` socket is the host's. Now denied, in both modes:

- `rm -rf` aimed at `..`, a bare `*`, `.`, `./`, `~`, or an absolute path,
  including with interposed flags such as `--no-preserve-root`. `rm -rf ..`
  from a subdirectory of `/workspace` deletes host files.
- `git push origin +main` — a force-push in refspec notation, matching
  neither `--force` nor `-f`.
- `git remote add`, which combined with an ordinary `git push` exfiltrates
  the repo under the host's forwarded git identity.
- `curl … && sh …` and `eval "$(curl …)"`. Only the literal `curl … | bash`
  pipe was caught before; `split_compound_commands` evaluates the halves of
  a chained form separately, and neither half is suspicious alone, so these
  are checked against the raw command line before splitting.

Also fixed a long-standing false positive: `rm -rf ./build` was denied by an
over-broad `./` alternative. `./` and `./*` are still denied.

**Container detection no longer keys on `/.dockerenv`.** That file exists in
*any* container — a VS Code devcontainer, a Docker-based CI job, a nested
`docker run` — each of which would have silently dropped the guard to
deny-list-only somewhere the operator never opted in. Detection is now the
two environment variables `docker-compose.yml` sets deliberately.

**The test suite is hermetic against its own feature.** Host-mode
assertions relied on ambient detection, so `ANTIGRAVITY_CONTAINER=1 pytest`
— i.e. running the suite inside the very container this targets, or in any
Docker-based CI — failed 7 pre-existing regression tests. Every host-mode
call now pins `in_container=False`, and the subprocess-based helper scrubs
both variables from the child environment. 24 tests pass identically with
neither variable set, with `ANTIGRAVITY_CONTAINER=1`, and with
`CONTAINER_AUTO_ALLOW=1`.

**`docker/antigravity_settings.json` is a new materialized file** (gated on
`DOCKER_ENABLED` **and** the `antigravity` adapter), copied into the image
at `~/.gemini/antigravity-cli/settings.json`. It carries the CLI's own
permission policy: flat `permissions.allow`/`.ask`/`.deny` arrays of
`command(...)`, `read_file(...)`, `write_file(...)`, `read_url(...)` and
`mcp(...)` rules. This is a **second, independent layer** from
`command_guard.py`, covering what the hook cannot see — reads of
`~/.ssh/**`, `~/.aws/**`, `**/.env*` and `**/*.pem`, writes to `.git/**` and
shell rc files, and URL fetches. Build/test commands render from
`TEST_CMD`/`PACKAGE_MANAGER_*_CMD` rather than being hardcoded.

### Upgrading

Re-render, then rebuild:

```bash
python3 .friday/setup/init_harness.py \
  --force-materialize=docker-compose.yml \
  --force-materialize=Dockerfile
docker compose down -v && docker compose build && docker compose up -d
```

`down -v` is required, not optional, for two reasons: `claude-cache` is
renamed (the old volume is orphaned, not migrated — no data loss, just a
cold cache), and a named volume is initialized from image content **only on
first creation**, so a pre-existing `gemini-config` volume will shadow the
new `settings.json` no matter how many times you rebuild. It also discards
stored logins, so expect to re-authenticate once.

If your project directory basename differs from `PROJECT_NAME_LOWER`, the
new `name:` pin changes your volume prefix; the old volumes are left in
place, orphaned, and can be removed with `docker volume rm` once you're
satisfied the new ones work.

## v0.8.1

Antigravity is now a fully wired adapter inside the dev container: its
credentials persist, and `AUTO_LAUNCH_AGENT` can actually launch it.

**Antigravity config persistence.** A `gemini-config` named volume is
mounted at `/home/agent/.gemini`, gated on a new
`docker_agent_antigravity_volumes` section so it appears in both the
service mount list and the top-level `volumes:` key only when
`ADAPTERS_ENABLED` includes `antigravity`. (A mount naming an undeclared
top-level volume is a hard `docker compose config` error, so the two must
be gated together.) `Dockerfile.tmpl` pre-creates `/home/agent/.gemini`
owned by `agent` for the same reason it already pre-creates `.claude` and
`.cache`: a named volume mounted onto a path the image doesn't own is
created root-owned by Docker and the non-root `agent` user can never
write it. `~/.gemini` is confirmed as the CLI's config root — the `agy`
binary carries hardcoded `/.gemini/antigravity-cli/settings.json` paths.

**Fixed: `AUTO_LAUNCH_AGENT=1` could never launch Antigravity.**
`docker/entrypoint.sh.tmpl` probed `PATH` for a binary named
`antigravity`, but the official installer creates exactly one binary and
names it **`agy`** (at `/home/agent/.local/bin/agy`); nothing named
`antigravity` is ever installed. On an antigravity-only project the probe
therefore always fell through to "no agent CLI found on PATH" and dropped
to a plain shell, with a working `agy` sitting on `PATH`. The probe list
is now `claude agy`, with a comment noting these are binary names rather
than adapter names. Projects with both adapters never saw this — `claude`
matches first and masks it.

`README.md`'s materialized-files table carried the same wrong binary
name and has been corrected.

**`--force-materialize` now accepts a repo-root-relative path**, not only
an absolute one, and **warns when an entry matches nothing**. Previously a
relative path — the form used in `USER_GUIDE.md` §12 and the v0.8.0 upgrade
note — was compared against an absolute `dest` and so never matched, and
the mismatch was reported in total silence: the run looked exactly like a
successful re-render while the file was left untouched. A typo behaved the
same way.

**Existing Docker-enabled projects** need `docker compose down` and a
re-render (`python3 .friday/setup/init_harness.py`) to pick up the new
entrypoint and volume; add `--force-materialize=docker/entrypoint.sh` if
a copy already exists, since materialized files are never overwritten in
place. No rebuild is required for the entrypoint alone, but adding the
`.gemini` pre-creation does need `docker compose build`.

## v0.8.0

Docker setup is now config-driven instead of one-size-fits-all, plus a
`USER_GUIDE.md` expansion landing in the same release.

**`Dockerfile` and `docker/entrypoint.sh` move from `symlinks` to
`materialize` in `MANIFEST.json`** — they're now rendered per-project
from `docker/Dockerfile.tmpl`/`docker/entrypoint.sh.tmpl`, not shared
byte-identical files. No new interview questions were added; the image
is driven entirely by existing `harness.config.env` keys:

- `PACKAGE_MANAGER` selects one package-manager install branch: `uv`,
  `poetry` (via pipx), `pip` (apt `python3-pip`+venv), or
  `npm`/`pnpm`/`yarn` (NodeSource + corepack). Anything else falls
  through to a "none" branch carrying a comment on where to hand-add
  conda/Miniforge.
- `ADAPTERS_ENABLED` selects agent CLI installs: `claude` pulls in
  NodeSource Node + `npm install -g @anthropic-ai/claude-code`;
  `antigravity` pulls in its official install script. Both, either, or
  neither.
- `LATEX_DRAFTING_ENABLED` now gates the TeX Live install, which used to
  default on via a host env var — several GB nobody outside the LaTeX
  suite wanted.
- `ACCELERATORS_ENABLED` gates the compose NVIDIA GPU device
  reservation.
- `docker-compose.yml`'s `.env` is now an optional `env_file`
  (`required: false`) and `SSH_AUTH_SOCK` tolerates being unset, so
  `docker compose config` succeeds on a fresh project with neither
  present.

Two real bugs were caught during verification and fixed:

- **Ubuntu 24.04 ships a default `ubuntu` user/group already at
  UID/GID 1000** — the default `USER_UID`/`USER_GID` here, and the UID/
  GID of most Linux desktop users. The old bare `groupadd -g 1000`
  build step collided with it and failed with exit 4. The Dockerfile
  now renames the incumbent user/group onto `agent` when the slot is
  taken, and only creates a fresh one when it's free.
- **The entrypoint's agent-CLI launch was render-time gated on
  `ADAPTERS_ENABLED`**, which produced an empty `if ...; then fi` — a
  bash syntax error that broke the container's entrypoint outright —
  whenever no adapter was enabled. It now probes `PATH` at runtime
  instead (`AUTO_LAUNCH_AGENT=1` tries `claude` then `antigravity`),
  which also means a CLI installed later is picked up without
  re-rendering.

- **Named volumes mounted root-owned.** `claude-config` and
  `claude-cache` mount at `/home/agent/.claude` and `/home/agent/.cache`,
  but neither path existed in the image — so Docker created both volumes
  owned by `root`, and the non-root `agent` user could never write them.
  `claude login` persistence, the documented reason the volume exists,
  had never actually worked. The image now pre-creates both directories
  owned by `agent` so the volume inherits that ownership on first mount.
  A project with pre-existing root-owned volumes needs one
  `docker compose down -v` to discard them.

**Existing Docker-enabled projects**: because `Dockerfile` and
`docker/entrypoint.sh` move from symlinked to materialized, pulling
this release alone does not update them in a project that already has
Docker enabled — `init_harness.py` never overwrites a materialized file
that already exists. Run `--force-materialize=Dockerfile
--force-materialize=docker/entrypoint.sh` (or reconfigure) to pick up
the new, parameterized versions, then `docker compose build` again.

`README.md`, `README.md.tmpl`, and `AGENTS.md.tmpl` updated to describe
the new materialized Docker files and their gating; `harness/
USER_GUIDE.md` gained a corresponding operator-facing expansion in this
same release, covering day-to-day use of the now-configurable image.

## v0.7.0

Alignment pass closing the gap between a freshly generated friday harness
and heimdall's own, live one.

**The three missing harness state files now exist.** `harness/status.md`,
`harness/status_history.md`, and `harness/log.md` were referenced 52 times
across `harness.md.tmpl`, all seven role contracts, five rules docs,
`README.md.tmpl`, `AGENTS.md.tmpl`, `check_md_hygiene.py`'s `FILE_CAPS`, and
`init_harness.py`'s own closing checklist — but were absent from
`MANIFEST.json` entirely, so a fresh project's central rule-3 invariant
pointed at a file that did not exist. All three are now `materialize`
entries seeded from heimdall's live files, with project bodies emptied to
`_(none)_`/`(none yet)` and tracker/accelerator wording gated the same way
as everywhere else.

**Fixed `check_md_hygiene.py` silently no-op'ing in every consumer
project.** Its `REPO_ROOT` was computed as
`Path(__file__).resolve().parents[2]`; reached through the `.claude/hooks/`
symlink, `.resolve()` followed the link into `.friday/adapters/hooks/`,
landing `REPO_ROOT` on `.friday/` itself instead of the consumer repo. Every
capped path then missed `path.exists()` and was silently skipped — the
pre-commit hook and the Planner/Reviewer pass-start hygiene check both
looked healthy while checking nothing. Confirmed live in heimdall before
the fix. Replaced with an upward search for the consumer repo root (a
directory containing `harness.config.env`, or failing that `.gitmodules` +
`.friday/`), matching the convention `harness/tools/_config.py` already
documents. **This is a behavioral change for every existing consumer
project**: the checker was silently passing before and will now actually
report files over their line cap. Added
`adapters/hooks/test_check_md_hygiene.py` as a regression guard for the
exact symlink-resolution failure that shipped silently.

**`command_guard.py` is no longer hardcoded to `uv`/`latexmk`.** Its
allow-list and force-ask patterns now derive from `harness.config.env`
(`PACKAGE_MANAGER_SYNC_CMD`, `PACKAGE_MANAGER_RUN_CMD`, `TEST_CMD`,
`PACKAGE_MANAGER_ADD_CMD`, and LaTeX patterns only when
`LATEX_DRAFTING_ENABLED=true`) instead of literal `uv`/`latexmk` strings, so
a poetry/npm project gets a real allow-list instead of everything degrading
to `force_ask`. Falls back to today's `uv`+LaTeX literals if
`harness.config.env` is missing or unparseable, so behavior never regresses
before setup writes a config.

Two follow-on defects in that derivation were caught in review and fixed:

- The upward search stopped at the first directory containing a `.git`
  entry. In a submodule `.friday/.git` is a *file*, so any invocation whose
  cwd sat inside `.friday/` hit that boundary, found no config, and fell
  through to the `uv`+LaTeX fallback — auto-allowing `uv sync` and `latexmk`
  on a project that uses neither, while pushing that project's own commands
  to `force_ask`. A guardrail silently enforcing a *different* project's
  policy is worse than one that is merely absent. The boundary break is
  gone, and the search now tries cwd first and then the *unresolved*
  `Path(__file__).parent` (the symlink's own directory), matching
  `check_md_hygiene.py`'s `find_repo_root()`. Regression test added.
- Deriving purely from config was narrower than the hardcoded list it
  replaced: `uv lock` and a bare `pytest` (the old pattern matched
  `^(uv\s+run\s+)?pytest`) both silently lost their auto-allow. Safe
  lockfile/refresh verbs are now derived per package manager, and when
  `TEST_CMD` is `RUN_CMD` plus a runner, the bare runner is allowed too.
  This gap was invisible to the original test suite because the `.git`
  boundary above meant those tests never found a config and only ever
  exercised the fallback path.

**`init_harness.py`/`MANIFEST.json`**: `docker_quickstart` and
`lfs_policy` SECTION axes are now gated (`DOCKER_ENABLED`,
`LATEX_DRAFTING_ENABLED`) instead of shipping into every project
regardless of whether Docker or the LaTeX suite are in use;
`harness/running/logs/` is now created at sync (the directory
`environment.md.tmpl` already documents launches redirecting into);
`closing_checklist()`'s marker scan now covers `docs/**/*.md`, not just
`harness/**/*.md` + `AGENTS.md` + `README.md`; ships
`setup/gitignore.fragment` and `setup/gitattributes.fragment`, applied by
appending missing lines idempotently — never rewriting a consumer's
existing file — covering secrets, gitignoring
`harness/plans/directives/*.md` (with `!TEMPLATE.md` kept tracked), and
LaTeX/reference artifacts when those axes are enabled.

**Template prose**: `README.md.tmpl` gained the LaTeX build section
(`latexmk` commands under `docs/{theory,report}/<content-slug>/`) that
every other doc already gated on the LaTeX axis but this one had lost;
`environment.md.tmpl` no longer leaves a blank gap when the non-matching
launch-method section is dropped, and keeps a two-line cross-reference to
the other launch patterns so a systemd project doesn't lose the
`setsid`/`nohup` fallback knowledge entirely; `AGENTS.md.tmpl`'s
command-guard bullets now render the real `PACKAGE_MANAGER_*` tokens
instead of `[SET AT SETUP: ...]` placeholders, matching what B2's
config-driven `command_guard.py` actually does; `docs/ARCHITECTURE.md.tmpl`'s
source-dir marker is now a single clean `[SET AT SETUP: ...]` the closing
checklist's `docs/**/*.md` scan will surface; removed heimdall-specific
text (`JAX`, "David") from `USER_GUIDE.md` and the bibliography tool
docstrings, which are symlinked unmodified into every project.

**`setup/SETUP.md`**: fixed heading numbering after the "Detached
background jobs" topic moved later in the interview order; replaced the
`.gitignore`-correctness hand-wave with a description of the new
fragment-based mechanical behavior; the closing description of what setup
produces now accounts for the three new state files, `harness/running/
logs/`, and the `.gitignore`/`.gitattributes` step.

**Also caught in review**: the `docker_quickstart` block in
`README.md.tmpl` carried a comment claiming `init_harness.py` fills in the
compose commands, which it never did — gating it on `DOCKER_ENABLED` fixed
the non-Docker case but left the false claim shipping to every *Docker*
project, so the block now holds the real `docker compose`
build/up/exec/down commands. Two more blank-gap bugs of the same shape as
`environment.md.tmpl`'s were fixed in `task_tracking.md.tmpl` (between the
gated tracker sections) and `author.md.tmpl` (between the gated LaTeX
sections). Remaining heimdall-specific text was genericized in
`harness/roles/researcher.md.tmpl` ("David" → "the operator", three
places) and `version_control.md.tmpl`'s commit-message examples, both of
which are shared across every consumer project.

## v0.6.0

Consumer projects now get a templated `docs/` and `harness/{coding,plans}/`
scaffold instead of inventing that shape from scratch on first use — the
same "make it a real template axis, not implicit convention" move already
applied to the LaTeX suite (v0.5.0) and GPU support (v0.3.0).

New materialized starters (each rendered once at setup, never re-synced —
hand-edit freely afterward): `docs/RESULTS.md`, `docs/ARCHITECTURE.md`,
`docs/references/needs_pdf.md` (its "do not cite" wording is `latex_on`/
`latex_off`-gated, same mechanism as the role files), and blank-skeleton
`harness/coding/{tasks_working,tasks_finished,history}.md` +
`harness/plans/{next_steps,suggestions,goals,long_term,history}.md`. New
symlinked (pure generic, zero project content) namespace READMEs:
`harness/{research,review,running}/README.md` and `docs/references/
inbox/README.md`. New `LATEX_DRAFTING_ENABLED`-gated materialized files:
`docs/theory/README.md` and `docs/report/README.md`, documenting the
self-contained-latexmk-project convention on disk instead of only in role
prose. `materialize_files()` gained a `"latex"` manifest-entry gate
(mirrors the existing `"accelerators"`/`"docker"` gates); `AGENTS.md.tmpl`
gained a `latex_on`-gated "LaTeX/Beamer drafting suite" project-facts row;
`closing_checklist()`'s LaTeX reminder is now a real presence check instead
of an unconditional TODO line.

`docs/AGENTS.md.tmpl` and `docs/README.md.tmpl` move to this repo's root
(`AGENTS.md.tmpl`, `README.md.tmpl`) — `docs/` was only ever holding those
two unrelated files, and freeing it up lets it literally mirror a consumer
project's real `docs/` tree instead of colliding with it.

## v0.5.0

Makes the LaTeX/Beamer drafting suite (`docs/theory/` for the Researcher,
`docs/report/` for the Author, self-contained `latexmk` projects citing the
shared `docs/references/references.bib`) an optional, config-gated axis
instead of content hardcoded into files that were supposed to be
byte-identical across every project — the same bug class already fixed
once for GPU support. New `LATEX_DRAFTING_ENABLED` key (SETUP.md §9,
alongside the bibliography-tooling questions, which stay unconditional —
the references/inbox/`.bib` workflow was already generic and needed no
change).

`harness/roles/researcher.md`, `author.md`, and `reviewer.md` move from
plain `symlinks` entries to `materialize`/`.tmpl` entries in
`MANIFEST.json`, each gaining `<!-- SECTION:latex_on/latex_off:start/end
-->` variants (mirrors `harness.md`'s `accel_none`/`accel_present` split).
With the suite off, Researcher and Author keep every other duty (memos,
citations, `docs/RESULTS.md`) — their "formal writeup" output is just a
Markdown doc instead of a separate LaTeX project. `init_harness.py` gained
`LATEX_SECTIONS` + a `sections_to_drop()` branch, an interview question,
and a closing-checklist reminder (LFS/`docs/theory,report` setup) when
enabled. The Claude/Antigravity adapter `description:` frontmatter for
these two roles was reworded to be true either way, rather than templated
— those files stay symlink-source.

## v0.4.1

Documentation only. Replaced README's terse "see MANIFEST.json" pointer
with an actual inline breakdown of every symlinked and materialized path,
grouped by directory, generated from and cross-checked against
`MANIFEST.json` — plus a "real project data" section listing what friday
never touches. Points back to `sync_symlinks()`/`materialize_files()` in
`setup/init_harness.py` as the code that implements it.

## v0.4.0

`USER_GUIDE.md` is now a generic, non-templated file living at this repo's
root — symlinked into every consumer project as `harness/USER_GUIDE.md`
instead of being materialized from a per-project `.tmpl`. It's readable
natively on GitHub, updates automatically the moment a project's `.friday/`
checkout advances (no re-materialize step), and never drifts per project.
Project-specific operational content that used to live in it (results doc
path, tracker specifics, project layout) moved to `AGENTS.md`, which already
carries per-project facts — added a `Docker dev container` row there too.
Expanded the guide's Docker section into a full lifecycle walkthrough:
installing Docker, building the image, entering the container, day-to-day
workflow, and adding volumes later. Removed `init_harness.py`'s
`write_user_guide_docker_section()` (the per-project auto-refreshed Docker
blurb it maintained no longer applies to a shared, symlinked file).

`README.md` expanded with a full getting-started walkthrough and a new
"Updating the harness" section documenting both the plain git-submodule
update sequence and the `harness_sync.sh` convenience wrapper, including
the exact one-liner to add the project-owned `harness.sh` entry point that
was previously only mentioned, never actually explained.

Fixed a false positive in `closing_checklist()`: it was scanning symlinked
(shared, generic) `.md` files for leftover `[SET AT SETUP: ...]` markers,
which would flag `USER_GUIDE.md` forever since its Docker section
legitimately mentions that placeholder syntax in prose. Symlinked files are
now skipped — only materialized per-project files can have a genuine
unfilled placeholder.

## v0.3.0

Restores functionality dropped during the original `SETUP.md` migration
(caught by diffing against the pre-migration interview):

- GPU/accelerator support as a real template axis again: `harness/rules/gpu.md.tmpl`
  (device table + allocation policy), `harness/harness.md` now templated
  (`harness.md.tmpl`) with `accel_none`/`accel_present` section variants for
  rules 10/14, and `environment.md.tmpl`'s accelerator note now
  auto-drops/keeps with the same `ACCELERATORS_ENABLED` key. New SETUP.md §4.
- `check_agent_spawn.py`'s `HIGH_TIER_KEYWORDS` now reads
  `HIGH_TIER_MODEL_KEYWORDS` from `harness.config.env` at hook run time
  instead of a hardcoded tuple the interview's answer never reached.
- SETUP.md §2 (repository layout) restored — writes into `AGENTS.md`
  §Repository Layout and reviews `.gitignore`.
- `closing_checklist()` restored to parity with the original: fixed a bug
  where the leftover-marker scan only matched ALL-CAPS token placeholders
  and silently missed free-text `[SET AT SETUP: ...]` prose markers; added
  reminders for the md-hygiene hook, `status.md` accuracy, opening a first
  directive, and recording surprises in `harness/log.md`.

## v0.2.0

Restores `setup/SETUP.md` as the full agent-led conversational interview
(judgment, adaptive questioning, real setup actions) that writes
`harness.config.env` and hands off to `init_harness.py` for the mechanical
work — this was referenced in docs from v0.1.0 but never actually written.

## v0.1.1

Fixes a `REPO_ROOT` symlink-resolution bug: `Path(__file__).resolve()`-based
root-finding in the bibliography tools followed symlinks into `.friday/`
instead of resolving to the consumer project. Replaced with an
upward-search-from-`cwd()` `find_repo_root()` in `harness/tools/_config.py`.

## v0.1.0

Initial extraction from the Heimdall project's harness. Portable core
(`harness.md`, role contracts, generic rules, both adapters' hooks/agent
definitions), templated project-specific docs (`environment.md`,
`task_tracking.md`, `version_control.md`, `USER_GUIDE.md`, `AGENTS.md`,
`README.md`, bibliography-tool template), config-driven bibliography
tooling, consolidated hook implementations (fixes the `.claude/` vs.
`.agents/` hook drift), `init_harness.py` setup/sync script, and a Docker
dev-container setup (Ubuntu base, Claude Code CLI inside the container).
