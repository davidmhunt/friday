"""Tests for Antigravity (`agy`) config fallback, plan-only commits, fleet nodes, setup, dispatch, and status.
Run: uv run --with pytest --with pyyaml pytest -q tests/test_fleet_agy.py"""
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FRIDAY = ROOT / "bin" / "friday"
sys.path.insert(0, str(ROOT / "lib"))
import friday_core as fc  # noqa: E402
import friday_fleet as ff  # noqa: E402
import friday_status as fs  # noqa: E402
from helpers import tool_bin  # noqa: E402


# ---------------------------------------------------------------- helpers
def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
        env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"},
    )
    return r.stdout


def _make_git_repo(tmp_path: Path, name: str, files: dict[str, str]) -> Path:
    bare = tmp_path / f"{name}.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    wd = tmp_path / name
    subprocess.run(["git", "clone", "-q", str(bare), str(wd)], check=True, capture_output=True)
    _git(wd, "checkout", "-q", "-B", "main")
    for rel, text in files.items():
        p = wd / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    (wd / "README").write_text("x\n")
    _git(wd, "add", "-A")
    _git(wd, "commit", "-qm", "init")
    _git(wd, "push", "-q", "-u", "origin", "main")
    return wd


GOAL_MD = """# g1: A goal
Status: approved
Base: main
Land: pr

## Goal
Do it.

## Directives
1. g1-01: first

## Log
"""

DIRECTIVE_MD = """# g1-01: First
Status: approved
Goal: g1
Node: {node}
Deliverable: code
Land: goal
Verify: true
Hardware: none

## Goal
Do it.

## Steps
1. Do the thing.

## Out of scope
- Nothing.

## Log
"""


# ---------------------------------------------------------------- 1. friday_core: .agents/friday.json fallback & plan-only commits
def test_config_path_and_load_fallback(tmp_path):
    assert fc.config_path(tmp_path) is None
    assert fc.load_config(tmp_path) == {}

    agents_cfg = tmp_path / ".agents" / "friday.json"
    agents_cfg.parent.mkdir(parents=True)
    agents_cfg.write_text(json.dumps({
        "bash_file_io": "deny",
        "forge": "gitlab",
        "rules": ["use uv"],
        "hardware": {"board": [r"\bflash-board\b"]},
        "hardware_approval": {"board": "session"},
    }))
    assert fc.config_path(tmp_path) == agents_cfg
    cfg = fc.load_config(tmp_path)
    assert cfg["bash_file_io"] == "deny"
    assert cfg["forge"] == "gitlab"
    assert cfg["rules"] == ["use uv"]
    assert cfg["hardware_approval"] == {"board": "session"}
    assert fc.merged_rules(tmp_path, ["goal rule"]) == ["use uv", "goal rule"]

    # .claude/friday.json takes precedence when both exist
    claude_cfg = tmp_path / ".claude" / "friday.json"
    claude_cfg.parent.mkdir(parents=True)
    claude_cfg.write_text(json.dumps({"bash_file_io": "allow", "rules": ["claude wins"]}))
    assert fc.config_path(tmp_path) == claude_cfg
    assert fc.load_config(tmp_path)["rules"] == ["claude wins"]


def test_config_issues_reports_agents_friday_json_path(tmp_path):
    agents_cfg = tmp_path / ".agents" / "friday.json"
    agents_cfg.parent.mkdir(parents=True)
    agents_cfg.write_text(json.dumps({
        "bash_file_io": "maybe",
        "hardware": {"board": [r"tools/flash\.sh"]},
        "hardware_approval": {"ghost": "always"},
    }))
    issues = fc.config_issues(tmp_path)
    assert issues
    assert all(i.path == ".agents/friday.json" for i in issues)
    msgs = "\n".join(i.message for i in issues)
    assert "bash_file_io" in msgs
    assert "unknown resource `ghost`" in msgs
    assert "tools/flash.sh" in msgs


def test_hardware_verify_warnings_uses_agents_fallback(tmp_path):
    agents_cfg = tmp_path / ".agents" / "friday.json"
    agents_cfg.parent.mkdir(parents=True)
    agents_cfg.write_text(json.dumps({"hardware": {"board": [r"\bflash-board\b"]}}))
    d = fc.parse_directive_full(DIRECTIVE_MD.format(node="any").replace("Verify: true", "Verify: flash-board --test"))
    warns = fc.hardware_verify_warnings(tmp_path, "docs/directives/g1-01.md", d)
    assert len(warns) == 1 and "flash-board" in warns[0].message


def test_directive_commits_treats_agents_config_as_plan_only(tmp_path):
    wd = _make_git_repo(tmp_path, "repo", {
        "docs/goals/g1.md": GOAL_MD,
        "docs/directives/g1-01.md": DIRECTIVE_MD.format(node="any"),
    })
    _git(wd, "checkout", "-qb", "friday/g1")

    # Commit touching only .agents/friday.json and .agents/settings.json + docs/goals/
    (wd / ".agents").mkdir(exist_ok=True)
    (wd / ".agents" / "friday.json").write_text('{"bash_file_io": "deny"}\n')
    (wd / ".agents" / "settings.json").write_text("{}\n")
    _git(wd, "add", ".agents/friday.json", ".agents/settings.json")
    _git(wd, "commit", "--no-verify", "-qm", "init antigravity config")

    # Actual directive commit
    (wd / "code.py").write_text("print('hi')\n")
    _git(wd, "add", "code.py")
    _git(wd, "commit", "--no-verify", "-qm", "add code\n\nDirective: g1-01")

    res = fc.directive_commits(wd, "g1-01")
    assert [subj for _sha, subj in res["commits"]] == ["add code"]
    assert res["untracked"] == []


# ---------------------------------------------------------------- 2. friday_fleet: client schema, scripts, launch_line
AGY_NODES_TOML = """
report_to = "boss"
[node.laptop]
role = "master"
ssh = "me@laptop"
repos = "~/src"
plugin_dir = "~/friday"

[node.agybox]
role = "worker"
ssh = "me@agybox"
client = "agy"
tags = ["agy"]
repos = "~/Documents"
plugin_dir = "~/friday"
"""


def test_load_nodes_client_default_agy_and_validation(tmp_path):
    p = tmp_path / "nodes.toml"
    p.write_text(AGY_NODES_TOML)
    reg = ff.load_nodes(p)
    assert reg.nodes["laptop"].client == "claude"
    assert reg.nodes["agybox"].client == "agy"

    bad = tmp_path / "bad.toml"
    bad.write_text(AGY_NODES_TOML.replace('client = "agy"', 'client = "codex"'))
    with pytest.raises(ff.RegistryError, match="unknown 'client'"):
        ff.load_nodes(bad)


def test_prepare_and_clean_scripts_skip_claude_json_for_agy():
    agy_node = ff.Node("agybox", "worker", "me@agybox", "native", [], "~/Documents", "~/friday", "tmux", "", "timer", "agy")
    claude_node = ff.Node("claudebox", "worker", "me@claudebox", "native", [], "~/Documents", "~/friday", "tmux", "", "timer", "claude")

    prep_agy = ff.prepare_script(agy_node, "g1", "proj", "git@h:u/proj.git", "main", "abc123")
    prep_claude = ff.prepare_script(claude_node, "g1", "proj", "git@h:u/proj.git", "main", "abc123")
    assert ".claude.json" not in prep_agy
    assert "FRIDAY_TRUSTED" not in prep_agy
    assert 'echo "FRIDAY_WORKTREE $WT"' in prep_agy
    assert ".claude.json" in prep_claude

    items = [{"repo": "proj", "goal": "g1", "path": "/home/u/Documents/proj.friday/g1"}]
    clean_agy = ff.clean_script(agy_node, items, dry_run=False)
    clean_agy_dry = ff.clean_script(agy_node, items, dry_run=True)
    clean_claude = ff.clean_script(claude_node, items, dry_run=False)
    assert ".claude.json" not in clean_agy and "untrust" not in clean_agy
    assert ".claude.json" not in clean_agy_dry
    assert ".claude.json" in clean_claude and "untrust" in clean_claude


def test_probe_plugin_install_skips_ssh_for_agy(monkeypatch):
    agy_node = ff.Node("agybox", "worker", "me@agybox", "native", [], "~/Documents", "~/friday", "tmux", "", "timer", "agy")
    monkeypatch.setenv("FRIDAY_SSH", "/nonexistent/should-not-run")
    assert ff.probe_plugin_install(agy_node) == ""


def test_launch_line_for_agy_places_p_after_print_timeout():
    agy_node = ff.Node("agybox", "worker", "me@agybox", "container", [], "~/Documents", "~/friday", "tmux", "", "timer", "agy")
    cmd = ff.launch_line(agy_node, "g1", "/home/u/Documents/proj.friday/g1", "laptop", ["g1-01"], "boss")
    tokens = shlex.split(cmd)
    assert tokens[:6] == ["tmux", "new", "-d", "-s", "friday-g1", "-c"]
    assert "FRIDAY_RUNTIME=container" in tokens
    assert "FRIDAY_DISPATCHED_FROM=laptop" in tokens
    assert "agy" in tokens and "claude" not in tokens
    assert "--plugin-dir" not in tokens
    pt_idx = tokens.index("--print-timeout")
    p_idx = tokens.index("-p")
    assert p_idx > pt_idx + 1, f"-p must come after --print-timeout <dur>: {tokens}"
    prompt = tokens[p_idx + 1]
    assert "/friday:execute g1-01" in prompt
    assert "boss" in prompt


# ---------------------------------------------------------------- 3. bin/friday: nodes, --check, --setup, dispatch
def _run_friday(tmp_path: Path, nodes_text: str, *args: str, ssh_script: str | None = None,
                env_extra: dict | None = None, cwd: Path | None = None):
    nfile = tmp_path / "nodes.toml"
    nfile.write_text(nodes_text)
    env = dict(os.environ, FRIDAY_NODES=str(nfile))
    if ssh_script is not None:
        s = tmp_path / "fakessh"
        s.write_text(ssh_script)
        s.chmod(0o755)
        env["FRIDAY_SSH"] = str(s)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(FRIDAY), *args],
        env=env, capture_output=True, text=True, cwd=cwd or tmp_path,
    )


def test_nodes_list_shows_client_agy(tmp_path):
    r = _run_friday(tmp_path, AGY_NODES_TOML, "nodes")
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    laptop_line = next(l for l in lines if l.startswith("laptop"))
    agy_line = next(l for l in lines if l.startswith("agybox"))
    assert "client=" not in laptop_line
    assert "client=agy" in agy_line


def test_nodes_check_agy_ok_and_failures(tmp_path):
    fake_ok = """#!/bin/bash
cat >> "$0.stdin"
case "$*" in
  *me@laptop*)
    printf 'FRIDAY_PROBE reach=ok\\nFRIDAY_PROBE claude=2.1\\nFRIDAY_PROBE tmux=ok\\nFRIDAY_PROBE git=ok\\nFRIDAY_PROBE plugin=ok\\nFRIDAY_PROBE friday=ok\\nFRIDAY_PROBE trust=ok\\nFRIDAY_PROBE workflow=ok\\nFRIDAY_PROBE auto=ok\\nFRIDAY_PROBE uv=ok\\nFRIDAY_PROBE gh=ok\\nFRIDAY_PROBE claude_auth=ok\\n'
    ;;
  *me@agybox*)
    printf 'FRIDAY_PROBE reach=ok\\nFRIDAY_PROBE agy=1.5.30\\nFRIDAY_PROBE tmux=ok\\nFRIDAY_PROBE git=ok\\nFRIDAY_PROBE sessions=1\\nFRIDAY_PROBE plugin=ok\\nFRIDAY_PROBE friday=ok\\nFRIDAY_PROBE uv=ok\\nFRIDAY_PROBE gh=ok\\nFRIDAY_PROBE agy_auth=ok\\n'
    ;;
esac
"""
    r = _run_friday(tmp_path, AGY_NODES_TOML, "nodes", "--check", ssh_script=fake_ok)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "agy 1.5.30" in r.stdout and "agy auth ok" in r.stdout
    stdin = (tmp_path / "fakessh.stdin").read_text()
    assert "agy --version" in stdin and "agy login --status" in stdin

    # Now fail agy missing + agy_auth=no
    fake_bad = fake_ok.replace("FRIDAY_PROBE agy=1.5.30", "FRIDAY_PROBE agy=missing").replace(
        "FRIDAY_PROBE agy_auth=ok", "FRIDAY_PROBE agy_auth=no"
    )
    r2 = _run_friday(tmp_path, AGY_NODES_TOML, "nodes", "--check", ssh_script=fake_bad)
    assert r2.returncode == 1
    assert "install Antigravity on agybox" in r2.stdout
    assert "run `agy login` on agybox" in r2.stdout
    # Must NOT ask for Claude-only trust or workflow/auto prompts on agybox
    agy_section = r2.stdout.split("agybox", 1)[1]
    assert "trust prompt" not in agy_section
    assert "workflow prompt" not in agy_section
    assert "auto-mode prompt" not in agy_section


def test_nodes_setup_agy_skips_claude_settings_and_installs_antigravity(tmp_path):
    from test_install import fake_uv

    home = tmp_path / "home"
    home.mkdir()
    (home / "friday").symlink_to(ROOT)
    b = Path(tool_bin(tmp_path / "tools"))
    (b / "uv").unlink(missing_ok=True)
    (b / "uv").symlink_to(Path(fake_uv(tmp_path, real=True)) / "uv")

    # Fake gh, agy (records invocations), systemctl
    gh = b / "gh"
    gh.write_text("#!/bin/bash\nexit 0\n")
    gh.chmod(0o755)
    agy_log = tmp_path / "agy.log"
    agy = b / "agy"
    agy.write_text(f'#!/bin/bash\necho "$@" >> "{agy_log}"\nexit 0\n')
    agy.chmod(0o755)
    ctl = tmp_path / "fakectl"
    ctl.write_text('#!/bin/bash\necho "$@" >> "$0.argv"\n')
    ctl.chmod(0o755)

    r = _run_friday(
        tmp_path, AGY_NODES_TOML, "nodes", "--setup", "agybox", "--yes",
        ssh_script='#!/bin/bash\nexec bash -s\n',
        env_extra={"HOME": str(home), "PATH": str(b), "FRIDAY_SYSTEMCTL": str(ctl)},
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "agy signed in: ok" in r.stdout
    assert "~/.claude/settings.json" not in r.stdout
    assert not (home / ".claude" / "settings.json").exists()
    assert (home / ".config" / "friday" / "node.toml").is_file()
    assert (home / ".local" / "bin" / "friday").is_file()
    agy_calls = agy_log.read_text().splitlines()
    assert any("login --status" in c for c in agy_calls)
    assert any("plugin install " in c for c in agy_calls)


def test_dispatch_exit_27_gated_on_claude_client(tmp_path):
    # Repo intentionally has NO .claude/settings.json
    repo = _make_git_repo(tmp_path, "proj", {
        "docs/goals/g1.md": GOAL_MD,
        "docs/directives/g1-01.md": DIRECTIVE_MD.format(node="tag:agy"),
    })
    plugin = _make_git_repo(tmp_path, "plug", {})
    fake_ssh = """#!/bin/sh
cat >/dev/null
echo FRIDAY_REACH ok
echo FRIDAY_LOAD 0
"""
    env_extra = {"FRIDAY_PLUGIN_ROOT": str(plugin), "HOME": str(tmp_path / "home")}
    (tmp_path / "home").mkdir()

    # Dispatching to agy node succeeds without .claude/settings.json
    r_agy = _run_friday(
        tmp_path, AGY_NODES_TOML, "dispatch", "--goal", "g1", "--dry-run",
        ssh_script=fake_ssh, env_extra=env_extra, cwd=repo,
    )
    assert r_agy.returncode == 0, r_agy.stdout + r_agy.stderr
    assert "agy --mode auto --print-timeout 0s -p" in r_agy.stdout
    assert ".claude.json" not in r_agy.stdout

    # Dispatching the same repo (without .claude/settings.json) to a claude node still exits 27
    r_claude = _run_friday(
        tmp_path, AGY_NODES_TOML, "dispatch", "--goal", "g1", "--node", "laptop", "--dry-run",
        ssh_script=fake_ssh, env_extra=env_extra, cwd=repo,
    )
    assert r_claude.returncode == 27, r_claude.stdout + r_claude.stderr
    assert ".claude/settings.json" in r_claude.stderr


# ---------------------------------------------------------------- 4. friday_status: schema client field & agy wait patterns
def test_status_collect_includes_optional_client_and_detects_agy_waiting(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    repos = tmp_path / "repos"
    repos.mkdir()
    reg = tmp_path / "nodes.toml"
    reg.write_text(f'[node.agybox]\nrole = "worker"\nssh = "me@agybox"\nclient = "agy"\nrepos = "{repos}"\nplugin_dir = "~/friday"\n')
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "uptime").write_text("100.0 50.0\n")
    (proc / "loadavg").write_text("0.1 0.2 0.3 1/10 10\n")
    (proc / "meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 500 kB\n")

    snap = fs.collect(cwd=tmp_path, proc_root=proc, registry_path=reg, node_name="agybox")
    assert snap["client"] == "agy"
    assert fs.check_schema(snap) == []

    # Without client key, schema still passes
    snap_no_client = dict(snap)
    del snap_no_client["client"]
    assert fs.check_schema(snap_no_client) == []

    # Antigravity waiting prompt patterns
    ok1, line1 = fs.detect_waiting(["running...", "Approve this command? [y/n]"])
    assert ok1 is True and "Approve this command" in line1
    ok2, line2 = fs.detect_waiting(["status", "Waiting for user approval"])
    assert ok2 is True and "Waiting for user approval" in line2
    ok3, _ = fs.detect_waiting(["all tests passed", "> "])
    assert ok3 is False
