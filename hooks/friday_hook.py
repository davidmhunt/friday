#!/usr/bin/env python3
"""friday's hooks: one script, one subcommand per event. Standard library only.

  pretool      PreToolUse on Bash/run_command: deny list, ./run enforcement, no commits on main, hardware gate
  stop         Stop: while a directive is active in this worktree, its Verify: must pass for the owning session
  session-end  SessionEnd: release this session's hardware leases
  notification Notification: a friday session stopped on a prompt; record it for status and the dash
  waiting-clear PreToolUse/PostToolUse/UserPromptSubmit: the session moved on; drop that record
  posttool     PostToolUse on Bash/run_command: record session approval of a hardware resource and stamp
               the active marker's session on `friday start`; on
               Write|Edit|MultiEdit/write_file|edit_file: a goal/directive file's own format errors go
               back to the model (stderr+exit 2 on Claude; overwriteResult JSON+exit 0 on Antigravity);
               warnings and clean files are silent

Every decision is deterministic and explained in its reason, so the agent learns the fix from
the refusal. Malformed input fails open (no decision): a hook bug must never wedge a session.
The rules and where they came from: docs/workflow.md ("Hooks") and docs/migrating-from-v0.md.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import friday_core as fc  # noqa: E402

# ------------------------------------------------------------------ deny list
# Ported from v0.20's command_guard.py, where each line traces to an incident or a hard rule.
DENY = [
    (r"(^|[\s;&|(])(sudo|su|doas)(\s|$)", "Privilege escalation is not allowed from an agent session; ask the user to run it."),
    (r"\bchmod\s+(-R\s+)?(777|a\+rwx)\b", "chmod 777 / a+rwx is not allowed."),
    (r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\s+(?:--?\S+\s+)*([/~]|\.\.|\.\s*$|\./(?:\*|\s|$)|\*)",
     "Unscoped rm -rf (/, ~, ., .., or a bare *) is not allowed; name the exact path."),
    (r"\bgit\s+push\b.*(\s--force\b|\s--force-with-lease\b|\s-f\b)", "Force-push is not allowed."),
    (r"\bgit\s+push\b[^|;&]*\s\+[\w./*-]+", "Force-push via +refspec is not allowed."),
    (r"\bgit\s+push\b[^|;&]*\s(origin\s+)?(HEAD:)?(main|master)(\s|$)", "Pushing to main/master is not allowed; push the directive branch and open a PR."),
    (r"\bgit\s+push\b[^|;&]*[\s:](refs/heads/)?friday-plan/", "Pushing to friday-plan/* is not allowed: only the user's `friday approve` publishes a plan."),
    (r"\bgit\s+remote\s+add\b", "Adding a git remote is not allowed."),
    (r"\bgit\s+clean\b.*(\s-[a-zA-Z]*f|\s--force)", "git clean -f is not allowed."),
    (r"(?s)\b(curl|wget)\b.*(\||;|&&)\s*(bash|sh|zsh)\b", "Piping a downloaded script into a shell is not allowed."),
    (r"(?s)\beval\b.*\$\(.*\b(curl|wget)\b", "Evaluating fetched content is not allowed."),
    (r"\b(mkfs(\.\w+)?|dd\s+if=)", "Raw disk writes are not allowed."),
]

DECISION_RANK = {"deny": 4, "force_ask": 3, "ask": 2, "allow": 1}

_AGY_KEYS = ("toolCall", "hookEventName", "conversationId", "rootConversationId")
_AGY_ABORT_TOKENS = ("abort", "cancel", "error", "interrupt", "timeout", "exit", "terminate")


def _is_agy(payload: dict) -> bool:
    return any(k in payload for k in _AGY_KEYS)


def _session_id(payload: dict) -> str:
    if _is_agy(payload):
        sid = payload.get("rootConversationId") or payload.get("conversationId") or ""
        return f"agy:{sid}" if isinstance(sid, str) and sid else ""
    sid = payload.get("session_id") or ""
    return sid if isinstance(sid, str) else ""


def _cwd(payload: dict) -> Path:
    c = payload.get("cwd")
    return Path(c) if isinstance(c, str) and c else Path(".")


def _tool_name(payload: dict) -> str:
    if _is_agy(payload):
        tc = payload.get("toolCall")
        name = tc.get("name") if isinstance(tc, dict) else ""
        return name if isinstance(name, str) else ""
    name = payload.get("tool_name") or ""
    return name if isinstance(name, str) else ""


def _tool_args(payload: dict) -> dict:
    if _is_agy(payload):
        tc = payload.get("toolCall")
        raw = tc.get("args") if isinstance(tc, dict) else None
    else:
        raw = payload.get("tool_input")
    return raw if isinstance(raw, dict) else {}


def _tool_cmd(payload: dict) -> str:
    val = _tool_args(payload).get("CommandLine" if _is_agy(payload) else "command")
    return val if isinstance(val, str) else ""


def _tool_path(payload: dict) -> str:
    val = _tool_args(payload).get("Path" if _is_agy(payload) else "file_path")
    return val if isinstance(val, str) else ""


def _is_shell_tool(payload: dict) -> bool:
    return _tool_name(payload) in ("Bash", "run_command")


def _is_edit_tool(payload: dict) -> bool:
    return _tool_name(payload) in ("Write", "Edit", "MultiEdit", "write_file", "edit_file")


def _is_agy_abort(payload: dict) -> bool:
    reason = payload.get("terminationReason")
    if not isinstance(reason, str) or not reason:
        return False
    low = reason.lower()
    return any(tok in low for tok in _AGY_ABORT_TOKENS)


def _emit_pretool(decision: str, reason: str, agy: bool = False) -> None:
    if agy:
        print(json.dumps({"decision": decision, "reason": reason}))
        return
    claude_decision = "ask" if decision == "force_ask" else decision
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": claude_decision,
                                             "permissionDecisionReason": reason}}))


def check_deny(cmd: str) -> str | None:
    text = "\n".join([cmd] + [m for g in re.findall(fc._SUBST, cmd) for m in g if m])
    for pat, reason in DENY:
        if re.search(pat, text):
            return reason
    return None


_SHELLISH = {"ssh", "bash", "sh", "zsh", "dash", "eval", "xargs", "docker", "podman", "run", "watch", "env"}


def _runs_accept(cmd: str, depth: int = 0, subs=("accept", "approve")) -> bool:
    """True when some simple command in `cmd` invokes `friday accept` or `friday approve`: directly, through
    `python3 .../bin/friday`, `uv run`, or as an argument string (ssh host '...', bash -c '...')."""
    for simple in fc.split_commands(cmd):
        argv = fc.argv_of(simple)
        for i, a in enumerate(argv):
            if Path(a).name in ("friday", "friday.py"):
                nxt = [x for x in argv[i + 1:] if not x.startswith("-")]
                if nxt and nxt[0] in subs:
                    return True
            if (depth < 4 and i and re.search(r"\s", a)
                    and any(Path(x).name in _SHELLISH for x in argv[:i]) and _runs_accept(a, depth + 1, subs)):
                return True
    return False


def check_accept(cmd: str) -> str | None:
    if _runs_accept(cmd, subs=("approve",)):
        return ("`friday approve` is not allowed from an agent session: only the user publishes a plan "
                "for pre-approval. Tell the user to run `! friday approve --goal <g>`, and stop.")
    if _runs_accept(cmd, subs=("accept",)):
        return ("`friday accept` is not allowed from an agent session: only the user accepts a directive "
                "that is awaiting review. Print the review bullets and the command, and stop.")
    return None


def check_run_only(cmd: str, cfg: dict) -> str | None:
    tools = set(cfg.get("run_only") or [])
    wrapper = cfg.get("run_wrapper", "./run")
    if not tools:
        return None
    for simple in fc.split_commands(cmd, literal_quotes=True):
        argv = fc.argv_of(simple)
        if not argv:
            continue
        if argv[0] in (wrapper, Path(wrapper).name) or argv[0].endswith("/run"):
            continue
        if Path(argv[0]).name in tools:
            return (f"In this project, builds, tests and scripts run through `{wrapper}` "
                    f"(dev container or native, per machine). Use: {wrapper} {simple.strip()}")
    return None


FILE_IO_REASON = ("use Read/Grep/Glob for reading and Edit/Write for writing files; "
                  "Bash is for running programs (bash_file_io is \"deny\" in .claude/friday.json)")
_FILE_READERS = {"cat", "head", "tail", "less", "more"}
_SCRIPT_TOOLS = {"sed", "awk", "grep", "egrep", "rg"}
# flags that take a separate value, per tool (so the value is not mistaken for a file operand)
_VALUE_FLAGS = {"head": {"-n", "-c"}, "tail": {"-n", "-c"},
                "grep": {"-A", "-B", "-C", "-m", "--max-count"}, "egrep": {"-A", "-B", "-C", "-m"},
                "rg": {"-A", "-B", "-C", "-m", "-g", "--glob", "-t", "--type", "-M"}, "sed": set(), "awk": {"-F", "-v"}}
_SCRIPT_FLAGS = {"sed": {"-e", "-f"}, "awk": {"-f"}, "grep": {"-e", "-f"}, "egrep": {"-e", "-f"}, "rg": {"-e", "-f"}}


def _redirect_targets(simple: str) -> tuple[list[str], bool]:
    """Targets of > / >> outside quotes in one simple command, and whether it has a heredoc (<<)."""
    targets, heredoc, quote, i = [], False, None, 0
    while i < len(simple):
        c = simple[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "\\":
            i += 1
        elif simple.startswith("<<<", i):
            i += 2
        elif simple.startswith("<<", i):
            heredoc = True; i += 1
        elif c == ">":
            j = i + 1
            if j < len(simple) and simple[j] == ">":
                j += 1
            amp = j < len(simple) and simple[j] == "&"
            if j < len(simple) and simple[j] in "|&":
                j += 1                      # >| (clobber) and >& (fd dup, or file when not a number or -)
            while j < len(simple) and simple[j] in " \t":
                j += 1
            k = j
            while k < len(simple) and simple[k] not in " \t;&|<>":
                k += 1
            t = simple[j:k]
            targets.append("&" + t if amp and (t.isdigit() or t == "-") else t)
            i = max(k, i + 1) - 1
        i += 1
    return targets, heredoc


def _positionals(argv: list[str], tool: str) -> tuple[list[str], bool]:
    """Positional operands of argv[1:], and whether a script flag (-e/-f) supplied the script/pattern."""
    vals, sflags = _VALUE_FLAGS.get(tool, set()), _SCRIPT_FLAGS.get(tool, set())
    pos, scripted, skip = [], False, False
    for a in argv[1:]:
        if skip:
            skip = False
        elif a == "--":
            pos.append("")      # placeholder is dropped below; operands after -- are positional
        elif a.startswith("-") and a != "-":
            if a in sflags:
                scripted, skip = True, True
            elif a in vals:
                skip = True
        else:
            pos.append(a)
    return [x for x in pos if x != ""], scripted


def _is_active_verify(cmd: str, cwd: Path | None) -> bool:
    """True when cmd equals the active directive's Verify line (Verify is a gate, not agent file I/O)."""
    if cwd is None:
        return False
    marker = fc.read_marker(cwd)
    root = fc.repo_root(cwd)
    if not marker or not marker.get("id") or not root:
        return False
    d = fc.read_directive(root, marker["id"])
    verify = ((d or {}).get("verify") or "").strip()
    return bool(verify) and verify.lower() != "none" and cmd.strip() == verify


def check_bash_file_io(cmd: str, cfg: dict, cwd: Path | None = None) -> str | None:
    """With bash_file_io: deny, deny Bash commands that do file I/O the file tools cover. A tool that
    only reads a pipe (no file operand) is fine. The active directive's own Verify line is exempt
    from this rule only (every other check still applies)."""
    if cfg.get("bash_file_io") != "deny":
        return None
    if _is_active_verify(cmd, cwd):
        return None
    for simple in fc.split_commands(cmd, literal_quotes=True):
        targets, heredoc = _redirect_targets(simple)
        if heredoc:
            return FILE_IO_REASON
        for t in targets:
            if t and not (t == "/dev/null" or t.startswith("/dev/fd/") or t.startswith("&")):
                return FILE_IO_REASON
        argv = fc.argv_of(simple)
        if not argv:
            continue
        tool = Path(argv[0]).name
        if tool in ("python", "python3") and len(argv) > 1 and argv[1] == "-":
            return FILE_IO_REASON
        if tool == "tee" and any(not a.startswith("-") for a in argv[1:]):
            return FILE_IO_REASON
        if tool == "sed" and any(a == "-i" or a.startswith(("-i", "--in-place")) or
                                 (a.startswith("-") and not a.startswith("--") and "i" in a[1:] and "e" not in a)
                                 for a in argv[1:]):
            return FILE_IO_REASON
        if tool in _FILE_READERS:
            if _positionals(argv, tool)[0]:
                return FILE_IO_REASON
        elif tool in _SCRIPT_TOOLS:
            pos, scripted = _positionals(argv, tool)
            if len(pos) > (0 if scripted else 1):
                return FILE_IO_REASON
    return None


def _goal_and_base(cwd: Path, did: str) -> tuple[str, str]:
    """The directive's goal id and that goal's Base branch ('' when unreadable)."""
    root = fc.repo_root(cwd)
    if not root:
        return "", ""
    try:
        m = re.search(r"(?m)^Goal:\s*(\S+)\s*$", fc.directive_path(root, did).read_text())
        goal = m.group(1) if m else ""
        base = fc.parse_goal(fc.goal_path(root, goal).read_text())["base"] if goal else ""
    except OSError:
        return "", ""
    return goal, base.strip()


def check_commit(cmd: str, cwd: Path) -> tuple[str, str] | None:
    """A commit never lands on main/master during a directive. The repository judged is the one the
    command commits in (`cd DIR && git commit`, `git -C DIR commit`), not the session's cwd. The
    `Directive:` trailer is enforced by the commit-msg git hook for every committer."""
    here = cwd
    for simple in fc.split_commands(cmd):
        argv = fc.argv_of(simple)
        if not argv:
            continue
        if argv[0] == "cd":
            if len(argv) > 1 and argv[1] != "-":
                here = here / Path(argv[1]).expanduser()
            continue
        if len(argv) < 2 or argv[0] != "git":
            continue
        rest, target = argv[1:], here
        while rest and rest[0] in ("-C", "-c") and len(rest) > 1:   # git -C dir commit ...
            if rest[0] == "-C":
                target = target / Path(rest[1]).expanduser()
            rest = rest[2:]
        if not rest or rest[0] != "commit":
            continue
        marker = fc.read_marker(target)
        branch = fc.current_branch(target)
        if marker:
            goal, base = _goal_and_base(target, marker["id"])
            if branch in ("main", "master") or (base and branch == base):
                dest = f"friday/{goal}" if goal else f"friday/{marker['id']}"
                return "deny", f"Directive {marker['id']} commits go on the goal branch, not {branch}. Create or switch to {dest}."
        if branch in ("main", "master"):
            return "ask", f"Commit directly on {branch}?"
    return None


def _session_approved(cfg: dict, resource: str) -> bool:
    return (cfg.get("hardware_approval") or {}).get(resource) == "session"


def record_session_approval(payload: dict) -> None:
    """PostToolUse on Bash/run_command: the command ran, so the user allowed it. For each `session`
    resource it matched whose lease this session holds, mark the lease approved (it ends with the lease)."""
    session = _session_id(payload)
    cmd = _tool_cmd(payload)
    if not session or not cmd:
        return
    cfg = fc.load_config(fc.repo_root(_cwd(payload)))
    for resource, patterns in (cfg.get("hardware") or {}).items():
        if not _session_approved(cfg, resource) or not any(re.search(p, cmd) for p in patterns):
            continue
        holder = fc.lease_holder(resource)
        if holder and holder.get("session") == session and not holder.get("approved"):
            fc.take_lease(resource, session, holder.get("note", ""), approved=True)


def _friday_start_id(argv: list[str]) -> tuple[bool, str]:
    """Return (True, directive_id_or_empty) when argv invokes `friday start ...`."""
    if not argv:
        return False, ""
    head = Path(argv[0]).name
    if head in ("friday", "friday.py"):
        idx = 0
    elif head.startswith("python") or head == "uv":
        idx = next((i for i, a in enumerate(argv[1:], 1) if Path(a).name in ("friday", "friday.py")), -1)
        if idx < 0:
            return False, ""
    else:
        return False, ""
    rest = argv[idx + 1:]
    sub_idx = next((i for i, a in enumerate(rest) if not a.startswith("-")), -1)
    if sub_idx < 0 or rest[sub_idx] != "start":
        return False, ""
    did = ""
    skip = False
    for a in rest[sub_idx + 1:]:
        if skip:
            skip = False
            continue
        if a == "--session":
            skip = True
            continue
        if a.startswith("-"):
            continue
        did = a
        break
    return True, did


def record_start_session(payload: dict) -> None:
    """PostToolUse on Bash/run_command: when the command ran `friday start`, stamp this session's
    id onto the target worktree's active marker so the Stop gate only gates the owning session."""
    sid = _session_id(payload)
    cmd = _tool_cmd(payload)
    if not sid or not cmd:
        return
    here = _cwd(payload)
    for simple in fc.split_commands(cmd):
        argv = fc.argv_of(simple)
        if not argv:
            continue
        if argv[0] == "cd":
            args = argv[1:]
            while args and args[0] in ("-L", "-P", "-e", "-@"):
                args = args[1:]
            if args and args[0] == "--":
                args = args[1:]
            if args and args[0] != "-":
                here = here / Path(args[0]).expanduser()
            continue
        is_start, did = _friday_start_id(argv)
        if not is_start:
            continue
        marker = fc.read_marker(here)
        if not marker or marker.get("session"):
            continue
        if did and marker.get("id") != did:
            continue
        marker["session"] = sid
        fc.write_marker(here, marker)


_GIT_NO_RUN = {"add", "diff", "log", "status", "show", "blame", "grep", "rm", "mv", "restore", "checkout", "commit"}


def _git_cannot_run(simple: str) -> bool:
    """True for a `git <subcommand>` that only reads or stages files (never runs a script)."""
    argv = fc.argv_of(simple)
    if not argv or argv[0] != "git":
        return False
    rest = argv[1:]
    while rest and rest[0] in ("-C", "-c") and len(rest) > 1:
        rest = rest[2:]
    return bool(rest) and rest[0] in _GIT_NO_RUN


_GIT_COMMIT_HEAD = r"^\s*git(?:\s+-[Cc]\s+[^\s;&|`$<>()]+)*\s+commit\b[^;&|`$<>()\n]*?"
# The only lines whose heredoc body is dropped: the line starts with `git commit`, holds nothing
# else (no `;`, `&`, `|`, substitution or redirect before the heredoc) and ends at the heredoc
# marker, so the body can only be the commit message.
_ANY_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
_COMMIT_MSG_HEREDOC = (
    re.compile(_GIT_COMMIT_HEAD + r"(?:-F|--file)(?:\s+|=)-\s*<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1\s*$"),
    re.compile(_GIT_COMMIT_HEAD + r"-m\s*\"\$\(\s*cat\s*<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1\s*$"),
)


def _drop_commit_heredocs(cmd: str) -> str:
    """Remove the heredoc body of a `git commit -F - <<EOF` or `git commit -m "$(cat <<'EOF'` line
    (the commit message, which never runs the device). Only a line of exactly that shape qualifies;
    every other heredoc is kept and matched (fail closed)."""
    lines, out, i = cmd.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        m = next((m for rx in _COMMIT_MSG_HEREDOC if (m := rx.match(line))), None)
        if m and line.count("<<") == 1:
            j = i
            while j < len(lines) and lines[j].strip() != m.group(2):
                j += 1
            if j < len(lines):                       # a terminated body: drop it, keep the terminator
                out.append(lines[j]); i = j + 1
            continue
        # any other heredoc: copy its bodies through unexamined, so a commit-shaped line inside
        # them is never treated as a real `git commit` (bodies are matched as text, fail closed)
        for w in [g[1] for g in _ANY_HEREDOC.findall(line)]:
            while i < len(lines) and lines[i].strip() != w:
                out.append(lines[i]); i += 1
            if i < len(lines):
                out.append(lines[i]); i += 1
    return "\n".join(out)


def _hardware_segments(cmd: str) -> list[str]:
    """The texts hardware patterns are matched against: each simple command of `cmd` except a git
    subcommand that cannot run the device. Fail closed: a line that cannot be split (unbalanced
    quotes) is matched whole."""
    cmd = _drop_commit_heredocs(cmd)
    try:
        shlex.split(cmd, comments=False, posix=True)
        simples = fc.split_commands(cmd)
    except Exception:
        return [cmd]
    if not simples:
        return [cmd]
    return [s for s in simples if not _git_cannot_run(s)]


def check_hardware(cmd: str, cfg: dict, session: str) -> tuple[str, str] | None:
    hw = cfg.get("hardware") or {}
    first = {}
    segments = _hardware_segments(cmd)
    for r, pats in hw.items():
        pos = [(i, m.start()) for i, seg in enumerate(segments) for p in pats if (m := re.search(p, seg))]
        if pos:
            first[r] = min(pos)
    matched = sorted(first, key=first.get)         # resources in the order they appear in the command
    if not matched:
        return None
    holders = {r: fc.lease_holder(r) for r in matched}
    for resource in matched:                       # another session's lease wins, for every resource
        holder = holders[resource]
        if holder and holder.get("session") != session:
            age = int((time.time() - holder["time"]) / 60)
            return "deny", (f"Hardware `{resource}` is held by another session on {holder.get('host')} "
                            f"({age} min ago: {holder.get('note', '')}). Wait, or ask the user to run "
                            f"`friday release {resource}`.")
    if session and _one_simple_command(cmd) and all(
            holders[r] and holders[r].get("approved") and _session_approved(cfg, r) for r in matched):
        for resource in matched:
            fc.take_lease(resource, session, cmd, approved=True)   # refresh the TTL, keep the approval
        return "allow", f"{', '.join(matched)} approved for this session"
    for resource in matched:
        h = holders[resource]
        fc.take_lease(resource, session, cmd, approved=bool(h and h.get("approved")))
    resource = matched[0]
    reason = (f"Hardware `{resource}`: this command touches a physical device. Lease taken and "
              f"held for this session; this approval covers this command only.")
    if (cfg.get("hardware_approval") or {}).get(resource) == "session":
        reason += f" Approving it once approves `{resource}` for the rest of the session."
    return "ask", reason


def _one_simple_command(cmd: str) -> bool:
    """True when `cmd` is a single simple command: no chaining, pipes, backgrounding, newlines or
    substitutions anywhere (quoted or not; conservative)."""
    c = cmd.strip()
    if not c or any(x in c for x in ("&", ";", "|", "`", "$(", "<(", ">(", "\n", "\r")):
        return False
    return len(fc.split_commands(c)) == 1


def _unsafe_batch(cmd: str) -> bool:
    """True when `cmd` holds text the pattern check cannot see: command or process substitution or a
    heredoc anywhere (quoted or not; conservative), or an unquoted `&` that backgrounds (`&&`, `>&`,
    `&>` and `2>&1` are not backgrounding)."""
    if any(x in cmd for x in ("`", "$(", "<(", ">(", "<<")):
        return True
    quote, i = None, 0
    while i < len(cmd):
        c = cmd[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "\\":
            i += 1
        elif c == "&":
            if cmd.startswith("&&", i):
                i += 1
            elif not ((i > 0 and cmd[i - 1] in "<>") or cmd.startswith("&>", i)):
                return True
        i += 1
    return False


def _git_show(root: Path, spec: str) -> str | None:
    r = subprocess.run(["git", "show", spec], cwd=str(root), capture_output=True, text=True, timeout=20)
    return r.stdout if r.returncode == 0 else None


def check_preapproved(cmd: str, cwd: Path) -> tuple[str, str] | None:
    """A command matching `## Allowed commands` of the active directive, as committed on
    origin/friday-plan/<goal>: the ref only the user's `friday approve` pushes, so neither a goal-branch
    edit nor an agent-written plan can widen it. The goal is read from the directive in the working
    tree and trusted only when the directive on that ref names the same goal. No ref, no
    pre-approval. None (no decision) on any doubt."""
    try:
        marker = fc.read_marker(cwd)
        root = fc.repo_root(cwd)
        if not marker or not root or not cmd.strip() or _unsafe_batch(cmd):
            return None
        did = marker["id"]
        if not isinstance(did, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", did):
            return None
        try:
            local = fc.parse_directive_full((root / "docs" / "directives" / f"{did}.md").read_text())
        except OSError:
            return None
        goal = (local.get("goal") or "").strip()
        if not goal or not fc.GOAL_RE.match(goal):
            return None
        text = _git_show(root, f"origin/friday-plan/{goal}:docs/directives/{did}.md")
        parsed = fc.parse_directive_full(text) if text is not None else {}
        if text is not None and (parsed.get("goal") or "").strip() != goal:
            text = None
        base = f"friday-plan/{goal}"
        simples = fc.split_commands(cmd)

        def matches(patterns: list[str]) -> list[str] | None:
            rxs = [(pat, ".*".join(re.escape(part) for part in pat.split("*"))) for pat in patterns]
            used: list[str] = []
            for simple in simples:
                hit = next((pat for pat, rx in rxs if re.fullmatch(rx, simple, re.S)), None)
                if hit is None:
                    return None
                if hit not in used:
                    used.append(hit)
            return used if simples else None

        if text is not None and (used := matches(parsed.get("allowed") or [])):
            pats = ", ".join(f"`{p}`" for p in used)
            return "allow", f"pre-approved in {did} (on origin/{base}): every command matches {pats}"
        # Not covered by the published list. When the working tree's list would cover it, the user is
        # asked, and told why and what to run. Only ever an ask, never an allow.
        state = fc.plan_publish_state(root, did)
        if state in ("not published", "stale") and (used := matches(local.get("allowed") or [])):
            pats = ", ".join(f"`{p}`" for p in used)
            return "ask", (f"{did}: this command matches {pats} in `## Allowed commands`, but it is NOT "
                           f"pre-approved (plan {state}): the user runs \"! friday approve --goal {goal}\" "
                           f"to publish the plan.")
    except (OSError, subprocess.SubprocessError, KeyError, ValueError):
        return None
    return None


_PUSH_VALUE_OPTS = {"--repo", "-o", "--push-option", "--receive-pack", "--exec", "--signed", "--recurse-submodules"}


def _push_targets(args: list[str], target: Path) -> list[str] | None:
    """Branch names (tags as `refs/tags/<name>`) a `git push` with these args (after `push`) updates;
    None when not knowable (--all, --mirror, --tags, --follow-tags, an unreadable branch or upstream)."""
    pos, i = [], 0
    while i < len(args):
        a = args[i]
        if a in ("--all", "--mirror", "--branches", "--tags", "--follow-tags"):
            return None
        if a in _PUSH_VALUE_OPTS:
            i += 2
            continue
        if a == "--":
            pos += args[i + 1:]
            break
        if not a.startswith("-"):
            pos.append(a)
        i += 1
    cur = fc.current_branch(target)
    specs = pos[1:]
    if not specs:
        if len(pos) == 1:                       # `git push origin`: the current branch
            return [cur] if cur else None
        up = fc._git(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"], target)
        if not up:
            return [cur] if cur else None
        return [up.split("/", 1)[1] if "/" in up else up]
    out = []
    if len(specs) >= 2 and specs[0] == "tag":   # the `tag NAME` form: refs/tags/NAME
        names, k = [], 0
        while k + 1 < len(specs) and specs[k] == "tag":
            names.append(f"refs/tags/{specs[k + 1]}")
            k += 2
        if k == len(specs):
            return names
    for sp in specs:
        dst = sp.lstrip("+").rsplit(":", 1)[-1]
        if dst in ("", "HEAD", "@"):
            if not cur:
                return None
            dst = cur
        out.append(dst[len("refs/heads/"):] if dst.startswith("refs/heads/") else dst)
    return out


def check_push(cmd: str, cwd: Path) -> str | None:
    """While a directive is active, `git push` may update only the goal's own branch (friday/<id>
    for `Land: pr`). Judged in the repository the command pushes from (`cd DIR &&`, `git -C DIR`).
    This keeps origin/<Base> from being edited into a trusted source by the agent."""
    here = cwd
    for simple in fc.split_commands(cmd):
        argv = fc.argv_of(simple)
        if not argv:
            continue
        if argv[0] == "cd":
            if len(argv) > 1 and argv[1] != "-":
                here = here / Path(argv[1]).expanduser()
            continue
        if len(argv) < 2 or argv[0] != "git":
            continue
        rest, target = argv[1:], here
        while rest and rest[0] in ("-C", "-c") and len(rest) > 1:
            if rest[0] == "-C":
                target = target / Path(rest[1]).expanduser()
            rest = rest[2:]
        if not rest or rest[0] != "push":
            continue
        marker = fc.read_marker(target)
        if not marker:
            continue
        did = marker["id"]
        goal, _ = _goal_and_base(target, did)
        ok = {f"friday/{goal}"} if goal else set()
        try:
            root = fc.repo_root(target)
            land = fc.parse_directive_full(fc.directive_path(root, did).read_text()).get("land", "")
        except (OSError, AttributeError):
            land = ""
        if land.strip().lower() == "pr":
            ok = {f"friday/{did}"}
        dests = _push_targets(rest[1:], target)
        if dests and all(d.startswith("refs/tags/") for d in dests):
            pre = check_preapproved(cmd, cwd)
            if pre and pre[0] == "allow":
                continue
            return (f"While {did} is active, a tag push ({', '.join(dests)}) needs a matching "
                    f"`## Allowed commands` entry in the approved plan "
                    f"(origin/friday-plan/<goal>:docs/directives/{did}.md, published by the user's `friday approve`).")
        if dests is None or not dests or any(d not in ok for d in dests):
            return (f"While {did} is active, `git push` may only update {' or '.join(sorted(ok)) or 'the goal branch'}"
                    f" (got {', '.join(dests) if dests else 'an unjudgeable target'}). Push the goal branch explicitly: "
                    f"git push origin {sorted(ok)[0] if ok else '<goal branch>'}.")
    return None


def pretool(payload: dict) -> None:
    agy = _is_agy(payload)
    if not _is_shell_tool(payload):
        if agy:
            waiting_clear(payload)
        return
    cmd = _tool_cmd(payload)
    cwd = _cwd(payload)
    root = fc.repo_root(cwd)
    cfg = fc.load_config(root)
    results: list[tuple[str, str]] = []
    if (r := check_deny(cmd)):
        results.append(("deny", r))
    if (r := check_accept(cmd)):
        results.append(("deny", r))
    if (r := check_run_only(cmd, cfg)):
        results.append(("deny", r))
    if (r := check_bash_file_io(cmd, cfg, cwd)):
        results.append(("deny", r))
    if (r := check_push(cmd, cwd)):
        results.append(("deny", r))
    if (r := check_commit(cmd, cwd)):
        results.append(r)
    pre = None if any(d == "deny" for d, _ in results) else check_preapproved(cmd, cwd)
    if not any(d == "deny" for d, _ in results) and (r := check_hardware(cmd, cfg, _session_id(payload))):
        results.append(("allow", f"{pre[1]}. {r[1]}") if pre and pre[0] == "allow" and r[0] == "ask" else r)
    # The not-pre-approved ask is only a fall-through: it never turns an allow (a session-approved
    # hardware resource) into an ask.
    if pre and not (pre[0] == "ask" and any(d == "allow" for d, _ in results)):
        results.append(pre)
    if results:
        decision = max(results, key=lambda r: DECISION_RANK[r[0]])[0]
        reason = " ".join(r for d, r in results if d == decision)
        if agy:
            if decision in ("ask", "force_ask"):
                _write_waiting(payload, reason, kind="permission_prompt")
            else:
                waiting_clear(payload)
        _emit_pretool(decision, reason, agy=agy)
    elif agy:
        waiting_clear(payload)


# ------------------------------------------------------------------ stop gate
MAX_STOP_BLOCKS = 3
_STOP_GATE_OFF = frozenset({"0", "false", "no"})


def _stop_counter_path(git_dir: Path, session_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", session_id).strip("_")
    return git_dir / (f"friday-stop-blocks-{safe}" if safe else "friday-stop-blocks")


def _emit_stop_allow(agy: bool, system_message: str | None = None) -> None:
    if agy:
        print(json.dumps({"decision": "allow"}))
    elif system_message:
        print(json.dumps({"systemMessage": system_message}))


def stop(payload: dict) -> None:
    waiting_clear(payload)
    agy = _is_agy(payload)
    if agy and _is_agy_abort(payload):
        if sid := _session_id(payload):
            fc.release_leases(session=sid)
        _emit_stop_allow(agy)
        return
    if os.environ.get("FRIDAY_STOP_GATE", "").strip().lower() in _STOP_GATE_OFF:
        _emit_stop_allow(agy)
        return
    cwd = _cwd(payload)
    marker = fc.read_marker(cwd)
    if not marker or not marker.get("gate", True):
        _emit_stop_allow(agy)
        return
    sid = _session_id(payload)
    owner = marker.get("session")
    if isinstance(owner, str) and owner and owner != sid:
        _emit_stop_allow(agy)
        return
    if payload.get("background_tasks"):        # a workflow or job is still running: not done yet
        _emit_stop_allow(agy)
        return
    root = fc.repo_root(cwd)
    d = fc.read_directive(root, marker["id"]) if root else None
    if not d or not d.get("verify"):
        _emit_stop_allow(agy)
        return
    if d["verify"].strip().lower() == "none":
        _emit_stop_allow(agy, f"friday: Verify for {marker['id']} is none, not run.")
        return
    counter = _stop_counter_path(fc.git_dir(cwd), sid)
    try:
        out = subprocess.run(d["verify"], shell=True, cwd=root, capture_output=True, text=True, timeout=1800)
        ok, tail = out.returncode == 0, (out.stdout + out.stderr)[-4000:]
    except subprocess.TimeoutExpired:
        ok, tail = False, "Verify timed out after 30 min."
    if ok:
        counter.unlink(missing_ok=True)
        _emit_stop_allow(agy)
        return
    n = int(counter.read_text()) + 1 if counter.exists() else 1
    if n > MAX_STOP_BLOCKS:
        counter.unlink(missing_ok=True)
        _emit_stop_allow(agy, f"friday: Verify for {marker['id']} still fails after "
                              f"{MAX_STOP_BLOCKS} attempts; stopping for the user.")
        return
    counter.write_text(str(n))
    reason = (f"Directive {marker['id']} is not done: its Verify command "
              f"`{d['verify']}` fails (attempt {n}/{MAX_STOP_BLOCKS}). Fix the root "
              f"cause, or run `friday finish {marker['id']} --blocked \"<why>\"` if it "
              f"needs the user. Output tail:\n{tail}")
    print(json.dumps({"decision": "continue" if agy else "block", "reason": reason}))


def session_end(payload: dict) -> None:
    fc.release_leases(session=_session_id(payload) or None)


# ------------------------------------------------------------------ waiting on a prompt
def _waiting_identity(cwd: Path) -> tuple[str, str] | None:
    """(goal, directive) when `cwd` is a friday worktree (an active marker, or a dispatched
    session), else None. The goal comes from the directive, the friday/<goal> branch, or the
    tmux session name, in that order."""
    marker = fc.read_marker(cwd)
    if not marker and not os.environ.get("FRIDAY_DISPATCHED_FROM"):
        return None
    did = str((marker or {}).get("id") or "")
    goal = _goal_and_base(cwd, did)[0] if did else ""
    if not goal:
        br = fc.current_branch(cwd) or ""
        goal = br[len("friday/"):] if br.startswith("friday/") else ""
    if not goal:
        goal = _tmux_session().removeprefix("friday-")
    return (goal, did) if goal and fc.GOAL_RE.match(goal) else None


def _tmux_session() -> str:
    if not os.environ.get("TMUX"):
        return ""
    try:
        r = subprocess.run(["tmux", "display-message", "-p", "#S"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _write_waiting(payload: dict, message: str, kind: str) -> None:
    ident = _waiting_identity(_cwd(payload))
    if not ident:
        return
    goal, did = ident
    d = fc.waiting_dir()
    d.mkdir(parents=True, exist_ok=True)
    rec = {"goal": goal, "directive": did, "message": message, "kind": kind,
           "tmux_session": _tmux_session() or f"friday-{goal}", "session_id": _session_id(payload),
           "time": time.time()}
    tmp = d / f".{goal}.json.tmp"
    tmp.write_text(json.dumps(rec))
    tmp.replace(d / f"{goal}.json")
    cmd = [sys.executable, str(Path(__file__).resolve().parent.parent / "bin" / "friday"), "status", "--push"]
    if shutil.which("timeout"):
        cmd = ["timeout", "30"] + cmd
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass


def notification(payload: dict) -> None:
    """Record that this session is waiting on the user, then push a fresh snapshot (detached,
    bounded: the session never waits on it). Idle and informational notices are not prompts."""
    kind = payload.get("notification_type") or ""
    if kind in ("idle_prompt", "auth_success", "auth_storage_failure", "elicitation_complete",
                "elicitation_response", "agent_completed", "plugin_notification") or kind.startswith("quota_"):
        return
    _write_waiting(payload, str(payload.get("message") or ""), kind)


def waiting_clear(payload: dict) -> None:
    """The session moved on (a tool call, a prompt, a stop): remove its waiting record if any."""
    d = fc.waiting_dir()
    if not d.is_dir() or not any(d.glob("*.json")):
        return                                   # the common case costs one directory listing
    sid = _session_id(payload)
    for p in d.glob("*.json"):
        try:
            rec = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if sid and rec.get("session_id") == sid:
            p.unlink(missing_ok=True)
    ident = _waiting_identity(_cwd(payload))
    if ident:
        (d / f"{ident[0]}.json").unlink(missing_ok=True)


# ------------------------------------------------------------------ posttool
def posttool(payload: dict) -> int:
    """Validate one edited goal/directive file (no cross-checks). Returns the exit code."""
    waiting_clear(payload)
    if _is_shell_tool(payload):
        record_session_approval(payload)
        record_start_session(payload)
        return 0
    fp = _tool_path(payload)
    if not _is_edit_tool(payload) or not fp:
        return 0
    path = Path(fp)
    if path.suffix != ".md" or path.name in ("README.md", "TEMPLATE.md") or not path.is_file():
        return 0
    folder = path.parent
    if folder.name == "directives" and folder.parent.name == "docs":
        validate = fc.validate_directive
    elif folder.name == "goals" and folder.parent.name == "docs":
        validate = fc.validate_goal
    else:
        return 0
    errors = [i for i in validate(path.stem, path.read_text()) if i.level == "error"]
    if not errors:
        return 0
    msg = "\n".join(str(i) for i in errors)
    if _is_agy(payload):
        print(json.dumps({"overwriteResult": "File written, but friday format validation failed:\n" + msg}))
        return 0
    print(msg, file=sys.stderr)
    return 2


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    try:
        if sys.argv[1] == "posttool":
            return posttool(payload)
        {"pretool": pretool, "stop": stop, "session-end": session_end,
         "notification": notification, "waiting-clear": waiting_clear}[sys.argv[1]](payload)
    except Exception as e:  # fail open, but say so
        print(f"friday hook error ({sys.argv[1:]}): {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
