"""Antigravity (agy) hook I/O adapter and Claude <-> Antigravity cross-session lease tests.
Run: uv run --with pytest --with pyyaml pytest -q tests/test_agy_hooks.py"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "friday_hook.py"
FRIDAY = ROOT / "bin" / "friday"
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "hooks"))
import friday_core as fc  # noqa: E402
import friday_hook as hook  # noqa: E402


GOOD_DIRECTIVE = """# agy-01: Make it work
Status: approved
Goal: agy
Node: any
Deliverable: code
Verify: true
Hardware: none

## Goal
Make it work.

## Steps
1. Do the thing.

## Out of scope
- Nothing else.

## Log
"""

GOOD_GOAL = """# Goal: agy
Status: active
Base: main
Land: pr

## What
Test goal.

## Done when
- It works.
"""


def _env(tmp_path, dispatched=False, extra=None):
    env = {k: v for k, v in os.environ.items()
           if k not in ("FRIDAY_DISPATCHED_FROM", "TMUX", "FRIDAY_STOP_GATE", "FRIDAY_SESSION_ID")}
    env["XDG_STATE_HOME"] = str(tmp_path / "state")
    env["HOME"] = str(tmp_path)
    if dispatched:
        env["FRIDAY_DISPATCHED_FROM"] = "laptop"
    if extra:
        env.update(extra)
    return env


def _run_hook(event, payload, tmp_path, dispatched=False, via_cli=False, extra_env=None):
    cmd = [sys.executable, str(FRIDAY), "hook", event] if via_cli else [sys.executable, str(HOOK), event]
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(cmd, input=raw, capture_output=True, text=True,
                          env=_env(tmp_path, dispatched=dispatched, extra=extra_env))


def _agy_pretool_payload(cwd, cmd, root_id="root-1", conv_id="conv-1", tool="run_command"):
    args = {"CommandLine": cmd} if tool == "run_command" else {"Path": cmd}
    return {
        "hookEventName": "PreToolUse",
        "rootConversationId": root_id,
        "conversationId": conv_id,
        "cwd": str(cwd),
        "toolCall": {"name": tool, "args": args},
    }


def _agy_posttool_payload(cwd, value, root_id="root-1", conv_id="conv-1", tool="run_command"):
    args = {"CommandLine": value} if tool == "run_command" else {"Path": value}
    return {
        "hookEventName": "PostToolUse",
        "rootConversationId": root_id,
        "conversationId": conv_id,
        "cwd": str(cwd),
        "toolCall": {"name": tool, "args": args},
    }


def _claude_payload(cwd, cmd, session="claude-1", tool="Bash"):
    return {"tool_name": tool, "tool_input": {"command": cmd}, "cwd": str(cwd), "session_id": session}


@pytest.fixture
def hw_repo(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    r = tmp_path / "repo"
    (r / ".claude").mkdir(parents=True)
    (r / ".claude" / "friday.json").write_text(json.dumps({
        "hardware": {"radar": [r"\bflash\b"], "gpu": [r"\btrain\b"]},
        "hardware_approval": {"radar": "session"},
        "run_only": ["pytest"],
        "bash_file_io": "deny",
    }))
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    return r


# ------------------------------------------------------------------ adapter helpers
def test_adapter_detection_and_session_id():
    assert hook._is_agy({"toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}}})
    assert hook._is_agy({"hookEventName": "Stop", "terminationReason": "NO_TOOL_CALL"})
    assert hook._is_agy({"conversationId": "c1"})
    assert hook._is_agy({"rootConversationId": "r1"})
    assert not hook._is_agy({"tool_name": "Bash", "tool_input": {"command": "ls"}, "session_id": "s1"})

    assert hook._session_id({"rootConversationId": "r1", "conversationId": "c1"}) == "agy:r1"
    assert hook._session_id({"conversationId": "c1"}) == "agy:c1"
    assert hook._session_id({"hookEventName": "Stop"}) == ""
    assert hook._session_id({"session_id": "s1"}) == "s1"


@pytest.mark.parametrize("raw", ["not json", "", "[]", "null", "42",
                                 '{"toolCall": "bad", "cwd": 3}',
                                 '{"toolCall": {"name": "write_file", "args": {"Path": 5}}, "cwd": 3}'])
def test_malformed_agy_payloads_fail_open(tmp_path, raw):
    for event in ("pretool", "posttool", "stop", "waiting-clear"):
        r = _run_hook(event, raw, tmp_path)
        assert r.returncode == 0
        assert r.stdout.strip() == "" or (event == "stop" and json.loads(r.stdout) == {"decision": "allow"})


# ------------------------------------------------------------------ Agy PreToolUse
def test_agy_pretool_policies_and_cli_wrapper(hw_repo, tmp_path):
    def check(cmd, via_cli=False):
        r = _run_hook("pretool", _agy_pretool_payload(hw_repo, cmd), tmp_path, via_cli=via_cli)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout) if r.stdout.strip() else None

    # Deny list (also verify via `friday hook pretool`)
    d = check("sudo ls", via_cli=True)
    assert d["decision"] == "deny" and "hookSpecificOutput" not in d and "Privilege" in d["reason"]

    # friday accept / approve guard
    assert check("friday accept agy-01")["decision"] == "deny"
    assert check("friday approve --goal agy")["decision"] == "deny"

    # run_only
    d = check("pytest -q")
    assert d["decision"] == "deny" and "./run" in d["reason"]

    # bash_file_io
    d = check("cat notes.md")
    assert d["decision"] == "deny" and "Read" in d["reason"]

    # commit on main without active directive -> ask
    d = check("git commit -m test")
    assert d["decision"] == "ask" and "main" in d["reason"]

    # harmless command -> silent
    assert check("echo hi") is None

    # non-shell tool -> silent
    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, str(hw_repo / "a.py"), tool="read_file"), tmp_path)
    assert r.returncode == 0 and r.stdout == ""


def test_agy_pretool_commit_and_push_guards_during_active_directive(tmp_path):
    repo = tmp_path / "repo"
    (repo / "docs" / "directives").mkdir(parents=True)
    (repo / "docs" / "goals").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "docs" / "directives" / "agy-01.md").write_text(GOOD_DIRECTIVE)
    (repo / "docs" / "goals" / "agy.md").write_text(GOOD_GOAL)
    fc.write_marker(repo, {"id": "agy-01"})

    # commit on main while directive is active -> deny
    r = _run_hook("pretool", _agy_pretool_payload(repo, "git commit -m 'x'"), tmp_path)
    d = json.loads(r.stdout)
    assert d["decision"] == "deny" and "agy-01" in d["reason"]

    # push to non-goal branch while directive is active -> deny
    r = _run_hook("pretool", _agy_pretool_payload(repo, "git push origin other-branch"), tmp_path)
    d = json.loads(r.stdout)
    assert d["decision"] == "deny" and "friday/agy" in d["reason"]


def test_agy_pretool_force_ask_ranking_and_claude_degradation(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("FRIDAY_DISPATCHED_FROM", "laptop")
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-b", "friday/g1"], check=True)

    # force_ask outranks ask, emits force_ask on Agy, and writes waiting marker
    monkeypatch.setattr(hook, "check_commit", lambda cmd, cwd: ("ask", "normal ask"))
    monkeypatch.setattr(hook, "check_hardware", lambda cmd, cfg, s: ("force_ask", "must confirm"))
    hook.pretool(_agy_pretool_payload(repo, "flash device", root_id="r-force"))
    out = json.loads(capsys.readouterr().out)
    assert out == {"decision": "force_ask", "reason": "must confirm"}
    w = tmp_path / "state" / "friday" / "waiting" / "g1.json"
    assert w.exists()
    rec = json.loads(w.read_text())
    assert rec["session_id"] == "agy:r-force" and rec["message"] == "must confirm"

    # Claude safely degrades force_ask to ask
    hook.pretool(_claude_payload(repo, "flash device", session="c-1"))
    cout = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert cout["permissionDecision"] == "ask" and cout["permissionDecisionReason"] == "must confirm"

    # deny still outranks force_ask
    hook.pretool(_agy_pretool_payload(repo, "sudo flash device", root_id="r-force"))
    dout = json.loads(capsys.readouterr().out)
    assert dout["decision"] == "deny"


# ------------------------------------------------------------------ Cross-session hardware leases
def test_claude_and_agy_mutual_exclusion_both_directions(hw_repo, tmp_path):
    # 1. Agy takes radar lease -> Claude (even with the same raw UUID!) is denied
    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, "flash it", root_id="same-id"), tmp_path)
    assert json.loads(r.stdout)["decision"] == "ask"
    lease = json.loads((tmp_path / "state" / "friday" / "leases" / "radar.json").read_text())
    assert lease["session"] == "agy:same-id"

    r = _run_hook("pretool", _claude_payload(hw_repo, "flash it", session="same-id"), tmp_path)
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

    r = _run_hook("pretool", _claude_payload(hw_repo, "flash it", session="claude-other"), tmp_path)
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

    # 2. Claude takes gpu lease -> Agy (even with the same raw UUID!) is denied
    r = _run_hook("pretool", _claude_payload(hw_repo, "train model", session="claude-gpu"), tmp_path)
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"

    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, "train model", root_id="claude-gpu"), tmp_path)
    assert json.loads(r.stdout)["decision"] == "deny"

    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, "train model", root_id="agy-other"), tmp_path)
    assert json.loads(r.stdout)["decision"] == "deny"


def test_agy_subagent_shares_parent_lease_and_other_agy_session_denied(hw_repo, tmp_path):
    # Parent Agy session takes lease -> ask
    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, "flash a", root_id="root-1", conv_id="parent"), tmp_path)
    assert json.loads(r.stdout)["decision"] == "ask"

    # Another Agy session cannot approve or use it
    _run_hook("posttool", _agy_posttool_payload(hw_repo, "flash a", root_id="root-2", conv_id="other"), tmp_path)
    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, "flash a", root_id="root-2", conv_id="other"), tmp_path)
    assert json.loads(r.stdout)["decision"] == "deny"

    # Parent runs posttool -> marks session-approved
    r = _run_hook("posttool", _agy_posttool_payload(hw_repo, "flash a", root_id="root-1", conv_id="parent"), tmp_path)
    assert r.returncode == 0 and r.stdout == ""

    # Subagent with same rootConversationId shares parent lease + approval without self-deadlock
    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, "flash b", root_id="root-1", conv_id="sub-99"), tmp_path)
    d = json.loads(r.stdout)
    assert d["decision"] == "allow" and "radar approved for this session" in d["reason"]

    # Other Agy session is still denied
    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, "flash b", root_id="root-2", conv_id="other"), tmp_path)
    assert json.loads(r.stdout)["decision"] == "deny"


def test_agy_normal_stop_keeps_lease_but_abort_releases_only_own_lease(hw_repo, tmp_path):
    # Agy takes radar, Claude takes gpu
    _run_hook("pretool", _agy_pretool_payload(hw_repo, "flash a", root_id="root-1"), tmp_path)
    _run_hook("posttool", _agy_posttool_payload(hw_repo, "flash a", root_id="root-1"), tmp_path)
    _run_hook("pretool", _claude_payload(hw_repo, "train m", session="claude-1"), tmp_path)

    # Normal turn-end Stop must NOT drop the Agy lease or approval
    r = _run_hook("stop", {"hookEventName": "Stop", "rootConversationId": "root-1",
                           "terminationReason": "NO_TOOL_CALL", "cwd": str(hw_repo)}, tmp_path)
    assert r.returncode == 0 and json.loads(r.stdout) == {"decision": "allow"}
    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, "flash b", root_id="root-1"), tmp_path)
    assert json.loads(r.stdout)["decision"] == "allow"

    # Aborted Stop releases root-1's radar lease, but leaves Claude's gpu lease intact
    r = _run_hook("stop", {"hookEventName": "Stop", "rootConversationId": "root-1",
                           "terminationReason": "USER_ABORT", "cwd": str(hw_repo)}, tmp_path)
    assert r.returncode == 0 and json.loads(r.stdout) == {"decision": "allow"}
    assert not (tmp_path / "state" / "friday" / "leases" / "radar.json").exists()
    assert (tmp_path / "state" / "friday" / "leases" / "gpu.json").exists()


# ------------------------------------------------------------------ Agy PostToolUse validation
@pytest.mark.parametrize("tool", ["write_file", "edit_file"])
def test_agy_posttool_validation_overwrite_result(tmp_path, tool):
    repo = tmp_path / "repo"
    (repo / "docs" / "directives").mkdir(parents=True)
    (repo / "docs" / "goals").mkdir(parents=True)

    # Clean directive -> silent, exit 0
    dpath = repo / "docs" / "directives" / "agy-01.md"
    dpath.write_text(GOOD_DIRECTIVE)
    r = _run_hook("posttool", _agy_posttool_payload(repo, str(dpath), tool=tool), tmp_path)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")

    # Warnings-only directive -> silent, exit 0
    dpath.write_text(GOOD_DIRECTIVE.replace("Hardware: none", "Hardware: none\nPriority: high"))
    r = _run_hook("posttool", _agy_posttool_payload(repo, str(dpath), tool=tool), tmp_path)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")

    # Broken directive -> exit 0 + overwriteResult JSON on stdout
    dpath.write_text(GOOD_DIRECTIVE.replace("Node: any", "Node: nowhere"))
    r = _run_hook("posttool", _agy_posttool_payload(repo, str(dpath), tool=tool), tmp_path)
    assert r.returncode == 0 and r.stderr == ""
    out = json.loads(r.stdout)
    assert out["overwriteResult"].startswith("File written, but friday format validation failed:\n")
    assert "Node `nowhere`" in out["overwriteResult"]

    # Broken goal -> exit 0 + overwriteResult JSON on stdout
    gpath = repo / "docs" / "goals" / "agy.md"
    gpath.write_text(GOOD_GOAL.replace("Land: pr", "Land: maybe"))
    r = _run_hook("posttool", _agy_posttool_payload(repo, str(gpath), tool=tool), tmp_path)
    assert r.returncode == 0 and r.stderr == ""
    out = json.loads(r.stdout)
    assert "Land `maybe`" in out["overwriteResult"]

    # Ignored files (README.md, TEMPLATE.md, non-docs) -> silent
    for rel in ("docs/directives/README.md", "docs/directives/TEMPLATE.md", "notes/agy-01.md"):
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("garbage")
        r = _run_hook("posttool", _agy_posttool_payload(repo, str(p), tool=tool), tmp_path)
        assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


# ------------------------------------------------------------------ Agy Stop gate
def _stop_repo(tmp_path, verify):
    repo = tmp_path / "srepo"
    (repo / "docs" / "directives").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "friday/agy", str(repo)], check=True)
    (repo / "docs" / "directives" / "agy-01.md").write_text(
        GOOD_DIRECTIVE.replace("Verify: true", f"Verify: {verify}"))
    fc.write_marker(repo, {"id": "agy-01"})
    return repo


def test_agy_stop_gate_continue_then_allow_after_max_blocks(tmp_path):
    repo = _stop_repo(tmp_path, "false")
    payload = {"hookEventName": "Stop", "rootConversationId": "r1",
               "terminationReason": "NO_TOOL_CALL", "cwd": str(repo)}

    for attempt in range(1, hook.MAX_STOP_BLOCKS + 1):
        r = _run_hook("stop", payload, tmp_path)
        assert r.returncode == 0, r.stderr
        out = json.loads(r.stdout)
        assert out["decision"] == "continue"
        assert f"attempt {attempt}/{hook.MAX_STOP_BLOCKS}" in out["reason"]

    # Past MAX_STOP_BLOCKS -> allow (not systemMessage)
    r = _run_hook("stop", payload, tmp_path)
    assert r.returncode == 0
    assert json.loads(r.stdout) == {"decision": "allow"}


@pytest.mark.parametrize("verify,reason", [
    ("true", "NO_TOOL_CALL"),
    ("none", "NO_TOOL_CALL"),
    ("false", "USER_ABORT"),
    ("false", "CANCELLED"),
    ("false", "INTERNAL_ERROR"),
])
def test_agy_stop_gate_allows_on_pass_none_or_abort(tmp_path, verify, reason):
    repo = _stop_repo(tmp_path, verify)
    payload = {"hookEventName": "Stop", "rootConversationId": "r1",
               "terminationReason": reason, "cwd": str(repo)}
    r = _run_hook("stop", payload, tmp_path)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"decision": "allow"}


def test_agy_posttool_stamps_session_on_friday_start(tmp_path):
    repo = _stop_repo(tmp_path, "false")
    assert "session" not in fc.read_marker(repo)

    r = _run_hook("posttool", _agy_posttool_payload(repo, "friday start agy-01",
                                                    root_id="root-owner", conv_id="conv-1"), tmp_path)
    assert r.returncode == 0 and r.stdout == ""
    assert fc.read_marker(repo)["session"] == "agy:root-owner"

    # Also resolves `cd <repo> && friday start ...` from another directory
    fc.write_marker(repo, {"id": "agy-01"})
    r = _run_hook("posttool", _agy_posttool_payload(tmp_path, f"cd {repo} && friday start agy-01",
                                                    root_id="root-cd", conv_id="conv-2"), tmp_path)
    assert r.returncode == 0 and r.stdout == ""
    assert fc.read_marker(repo)["session"] == "agy:root-cd"


def test_agy_stop_gate_session_scoping_bystander_and_owner_cap(tmp_path):
    repo = _stop_repo(tmp_path, "touch verify-ran.txt && false")
    fc.write_marker(repo, {"id": "agy-01", "session": "agy:root-owner"})
    git_dir = fc.git_dir(repo)
    owner_counter = git_dir / "friday-stop-blocks-agy_root-owner"

    # Owner attempt 1 -> continue, Verify ran, owner counter incremented
    owner_payload = {"hookEventName": "Stop", "rootConversationId": "root-owner",
                     "conversationId": "conv-1", "terminationReason": "NO_TOOL_CALL", "cwd": str(repo)}
    r = _run_hook("stop", owner_payload, tmp_path)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["decision"] == "continue" and f"attempt 1/{hook.MAX_STOP_BLOCKS}" in out["reason"]
    assert (repo / "verify-ran.txt").exists()
    assert owner_counter.read_text() == "1"
    (repo / "verify-ran.txt").unlink()

    # Bystander Agy session -> allowed immediately without running Verify or touching owner counter
    bystander_agy = {"hookEventName": "Stop", "rootConversationId": "root-other",
                     "conversationId": "conv-other", "terminationReason": "NO_TOOL_CALL", "cwd": str(repo)}
    r = _run_hook("stop", bystander_agy, tmp_path)
    assert r.returncode == 0 and json.loads(r.stdout) == {"decision": "allow"}
    assert not (repo / "verify-ran.txt").exists()
    assert owner_counter.read_text() == "1"
    assert not (git_dir / "friday-stop-blocks-agy_root-other").exists()

    # Bystander Claude session (even with the same raw UUID) -> allowed without running Verify
    r = _run_hook("stop", {"cwd": str(repo), "session_id": "root-owner"}, tmp_path)
    assert r.returncode == 0 and r.stdout.strip() == ""
    assert not (repo / "verify-ran.txt").exists()
    assert owner_counter.read_text() == "1"

    # Subagent sharing owner rootConversationId shares owner gate + counter; caps at 3 attempts
    subagent_payload = {**owner_payload, "conversationId": "sub-99"}
    for attempt in range(2, hook.MAX_STOP_BLOCKS + 1):
        r = _run_hook("stop", subagent_payload, tmp_path)
        out = json.loads(r.stdout)
        assert out["decision"] == "continue" and f"attempt {attempt}/{hook.MAX_STOP_BLOCKS}" in out["reason"]

    r = _run_hook("stop", owner_payload, tmp_path)
    assert r.returncode == 0 and json.loads(r.stdout) == {"decision": "allow"}


def test_agy_stop_gate_env_opt_out(tmp_path):
    repo = _stop_repo(tmp_path, "touch verify-ran.txt && false")
    fc.write_marker(repo, {"id": "agy-01", "session": "agy:root-1"})
    payload = {"hookEventName": "Stop", "rootConversationId": "root-1",
               "terminationReason": "NO_TOOL_CALL", "cwd": str(repo)}
    for val in ("0", "false", "no"):
        r = _run_hook("stop", payload, tmp_path, extra_env={"FRIDAY_STOP_GATE": val})
        assert r.returncode == 0 and json.loads(r.stdout) == {"decision": "allow"}
    assert not (repo / "verify-ran.txt").exists()
    assert list(fc.git_dir(repo).glob("friday-stop-blocks*")) == []


def test_agy_stop_gate_backwards_compat_no_session_and_counter_isolation(tmp_path):
    repo = _stop_repo(tmp_path, "false")
    assert "session" not in fc.read_marker(repo)
    git_dir = fc.git_dir(repo)

    p1 = {"hookEventName": "Stop", "rootConversationId": "r1",
          "terminationReason": "NO_TOOL_CALL", "cwd": str(repo)}
    p2 = {"hookEventName": "Stop", "rootConversationId": "r2",
          "terminationReason": "NO_TOOL_CALL", "cwd": str(repo)}

    for _ in range(hook.MAX_STOP_BLOCKS):
        assert json.loads(_run_hook("stop", p1, tmp_path).stdout)["decision"] == "continue"
    assert (git_dir / "friday-stop-blocks-agy_r1").read_text() == str(hook.MAX_STOP_BLOCKS)
    assert json.loads(_run_hook("stop", p1, tmp_path).stdout) == {"decision": "allow"}
    assert not (git_dir / "friday-stop-blocks-agy_r1").exists()

    # Second session still gated on its own attempt 1/3
    out2 = json.loads(_run_hook("stop", p2, tmp_path).stdout)
    assert out2["decision"] == "continue" and f"attempt 1/{hook.MAX_STOP_BLOCKS}" in out2["reason"]
    assert (git_dir / "friday-stop-blocks-agy_r2").read_text() == "1"


# ------------------------------------------------------------------ Agy waiting markers
def _run_agy_hooks_for_event(event_name, payload, tmp_path):
    """Simulate agy running every matching handler in antigravity/hooks.json without short-circuiting."""
    spec = json.loads((ROOT / "antigravity" / "hooks.json").read_text())["friday"]
    entries = spec.get(event_name, [])
    tool = (payload.get("toolCall") or {}).get("name", "") if isinstance(payload, dict) else ""
    results = []
    for entry in entries:
        if "hooks" in entry:
            matcher = entry.get("matcher", "*")
            matched = matcher == "*" or tool in matcher.split("|")
            if not matched:
                continue
            hooks_list = entry["hooks"]
        else:
            hooks_list = [entry]
        for h in hooks_list:
            cmd = h["command"].split()
            assert cmd[:2] == ["friday", "hook"], f"unexpected command: {h['command']}"
            results.append(_run_hook(cmd[2], payload, tmp_path))
    return results


def test_agy_waiting_marker_written_on_ask_and_cleared(tmp_path):
    repo = tmp_path / "wrepo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude" / "friday.json").write_text(json.dumps({"hardware": {"radar": [r"\bflash\b"]}}))
    (repo / "docs" / "directives").mkdir(parents=True)
    (repo / "docs" / "goals").mkdir(parents=True)
    (repo / "docs" / "directives" / "agy-01.md").write_text(GOOD_DIRECTIVE)
    (repo / "docs" / "goals" / "agy.md").write_text(GOOD_GOAL)
    subprocess.run(["git", "init", "-q", "-b", "friday/agy", str(repo)], check=True)
    fc.write_marker(repo, {"id": "agy-01"})

    waiting_file = tmp_path / "state" / "friday" / "waiting" / "agy.json"

    # deny does not write a waiting marker
    _run_agy_hooks_for_event("PreToolUse", _agy_pretool_payload(repo, "sudo ls", root_id="r-wait"), tmp_path)
    assert not waiting_file.exists()

    # ask writes waiting/<goal>.json and it survives ALL matching PreToolUse hooks in antigravity/hooks.json
    res = _run_agy_hooks_for_event("PreToolUse", _agy_pretool_payload(repo, "flash it", root_id="r-wait"), tmp_path)
    assert any(r.stdout.strip() and json.loads(r.stdout)["decision"] == "ask" for r in res)
    assert waiting_file.exists()
    rec = json.loads(waiting_file.read_text())
    assert rec["goal"] == "agy" and rec["directive"] == "agy-01"
    assert rec["session_id"] == "agy:r-wait" and rec["kind"] == "permission_prompt"
    assert "Hardware `radar`" in rec["message"]

    # non-asking run_command PreToolUse clears it
    _run_agy_hooks_for_event("PreToolUse", _agy_pretool_payload(repo, "echo hi", root_id="r-wait"), tmp_path)
    assert not waiting_file.exists()

    # non-shell PreToolUse (e.g. read_file) clears it silently
    _run_agy_hooks_for_event("PreToolUse", _agy_pretool_payload(repo, "flash it", root_id="r-wait"), tmp_path)
    assert waiting_file.exists()
    res = _run_agy_hooks_for_event(
        "PreToolUse", _agy_pretool_payload(repo, str(repo / "a.py"), root_id="r-wait", tool="read_file"), tmp_path
    )
    assert all(r.returncode == 0 and r.stdout == "" for r in res)
    assert not waiting_file.exists()

    # denied run_command PreToolUse clears a prior waiting marker
    _run_agy_hooks_for_event("PreToolUse", _agy_pretool_payload(repo, "flash it", root_id="r-wait"), tmp_path)
    assert waiting_file.exists()
    _run_agy_hooks_for_event("PreToolUse", _agy_pretool_payload(repo, "sudo ls", root_id="r-wait"), tmp_path)
    assert not waiting_file.exists()

    # PostToolUse also removes it
    _run_agy_hooks_for_event("PreToolUse", _agy_pretool_payload(repo, "flash it", root_id="r-wait"), tmp_path)
    assert waiting_file.exists()
    _run_agy_hooks_for_event("PostToolUse", _agy_posttool_payload(repo, "flash it", root_id="r-wait"), tmp_path)
    assert not waiting_file.exists()

    # Stop also removes it
    _run_agy_hooks_for_event("PreToolUse", _agy_pretool_payload(repo, "flash it", root_id="r-wait"), tmp_path)
    assert waiting_file.exists()
    _run_agy_hooks_for_event("Stop", {"hookEventName": "Stop", "rootConversationId": "r-wait",
                                      "terminationReason": "NO_TOOL_CALL", "cwd": str(repo)}, tmp_path)
    assert not waiting_file.exists()


def test_agy_waiting_marker_not_written_outside_friday_worktree(hw_repo, tmp_path):
    # hw_repo has no active marker and is not dispatched
    r = _run_hook("pretool", _agy_pretool_payload(hw_repo, "flash it", root_id="r-outside"), tmp_path, dispatched=False)
    assert json.loads(r.stdout)["decision"] == "ask"
    assert not (tmp_path / "state" / "friday" / "waiting").exists()
