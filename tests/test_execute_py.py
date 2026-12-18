"""Unit, prompt-contract, and real-git state-machine tests for workflows/execute.py."""
from __future__ import annotations

import ast
import asyncio
import inspect
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXECUTE_PY = ROOT / "workflows" / "execute.py"
FRIDAY = ROOT / "bin" / "friday"


def _load_execute_module() -> dict[str, Any]:
    """Load workflows/execute.py with top-level await support (no agent/args in scope)."""
    src = EXECUTE_PY.read_text(encoding="utf-8")
    code = compile(src, str(EXECUTE_PY), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    ns: dict[str, Any] = {"__file__": str(EXECUTE_PY), "__name__": "execute_py"}
    coro = eval(code, ns)  # noqa: S307
    if inspect.iscoroutine(coro):
        asyncio.run(coro)
    return ns


MOD = _load_execute_module()
execute = MOD["execute"]
STEP = MOD["STEP"]
REVIEW = MOD["REVIEW"]
ALONE = MOD["ALONE"]
default_run_verify = MOD["default_run_verify"]
extract_signature = MOD["extract_signature"]
q = MOD["q"]


def _base_parse(**overrides: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": "g-02",
        "status": "approved",
        "goal": "g",
        "base": "main",
        "deliverable": "code",
        "land": "goal",
        "accept": "auto",
        "verify": "pytest -q",
        "steps": [{"n": 1, "text": "implement feature", "heavy": False}],
        "acceptance": [],
        "review": [],
        "rules": [],
        "errors": [],
        "position": 1,
        "goal_directives": [{"id": "g-02"}, {"id": "g-03"}],
    }
    d.update(overrides)
    return d


def _run_scenario(
    *,
    raw_args: Any = None,
    parse_data: dict[str, Any] | None = None,
    parse_exit: int = 0,
    parse_stdout: str | None = None,
    start_res: dict[str, Any] | None = None,
    commits_res: dict[str, Any] | None = None,
    finish_res: dict[str, Any] | None = None,
    land_res: dict[str, Any] | None = None,
    land_goal_res: dict[str, Any] | None = None,
    verify_results: list[dict[str, Any]] | None = None,
    agent_results: dict[str, Any] | None = None,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Drive execute() with scripted CLI, Verify, and agent responses."""
    raw_args = {"id": "g-02"} if raw_args is None else raw_args
    parsed_obj = _base_parse() if parse_data is None else parse_data
    cli_calls: list[list[str]] = []
    verify_calls: list[str] = []
    agent_calls: list[dict[str, Any]] = []
    logs: list[str] = []
    phases: list[str] = []

    v_queue = list(verify_results) if verify_results is not None else [
        {"ran": True, "not_run_reason": "", "passed": True, "exit_code": 0, "signature": "", "tail": ""}
    ]
    a_map: dict[str, Any] = {
        "step 1/1": {"status": "done", "summary": "ok", "commit": "c1", "question": ""},
        "step 1/1 [heavy]": {"status": "done", "summary": "ok", "commit": "c1", "question": ""},
        "fix 1/4": {"status": "done", "summary": "fixed", "commit": "c2", "question": ""},
        "fix 2/4": {"status": "done", "summary": "fixed", "commit": "c2", "question": ""},
        "fix 3/4": {"status": "done", "summary": "fixed", "commit": "c2", "question": ""},
        "fix review gaps": {"status": "done", "summary": "fixed gap", "commit": "c3", "question": ""},
        "verifier": {"gaps": [], "acceptance": [], "confidence": "high"},
        "verifier (2nd)": {"gaps": [], "acceptance": [], "confidence": "high"},
    }
    if agent_results:
        a_map.update(agent_results)

    def fake_run_cli(argv: list[str], cwd: Any = None) -> dict[str, Any]:
        cli_calls.append(list(argv))
        if argv[:2] == ["git", "rev-parse"]:
            return {"exit_code": 0, "stdout": "abcdef0123456789\n", "stderr": "", "output": "abcdef0123456789"}
        sub = argv[1] if len(argv) > 1 else ""
        if sub == "start":
            return start_res if start_res is not None else {"exit_code": 0, "stdout": "", "stderr": "", "output": ""}
        if sub == "parse":
            out = json.dumps(parsed_obj) if parse_stdout is None else parse_stdout
            return {"exit_code": parse_exit, "stdout": out, "stderr": "", "output": out}
        if sub == "commits":
            if commits_res is not None:
                return commits_res
            empty = json.dumps({"base": "main", "commits": [], "untracked": [], "plan": []})
            return {"exit_code": 3, "stdout": empty, "stderr": "", "output": empty}
        if sub == "finish":
            return finish_res if finish_res is not None else {"exit_code": 0, "stdout": "c4\n", "stderr": "", "output": "c4"}
        if sub == "land":
            if "--goal" in argv:
                return (
                    land_goal_res
                    if land_goal_res is not None
                    else {"exit_code": 0, "stdout": "https://example/pr/1\n", "stderr": "", "output": "https://example/pr/1"}
                )
            return land_res if land_res is not None else {"exit_code": 0, "stdout": "pushed\n", "stderr": "", "output": "pushed"}
        raise AssertionError(f"unexpected CLI call: {argv}")

    def fake_run_verify(cmd: str, cwd: Any = None, timeout: int = 600) -> dict[str, Any]:
        verify_calls.append(cmd)
        assert v_queue, f"unexpected verify call: {cmd}"
        return v_queue.pop(0)

    active_agents: list[dict[str, Any]] = []

    async def fake_agent(prompt: str, **kwargs: Any) -> Any:
        role = kwargs.get("role", "")
        entry = {"prompt": prompt, "max_concurrent": 1, **kwargs}
        agent_calls.append(entry)
        active_agents.append(entry)
        for item in active_agents:
            item["max_concurrent"] = max(item["max_concurrent"], len(active_agents))
        await asyncio.sleep(0)
        active_agents.remove(entry)
        if role not in a_map:
            raise AssertionError(f"unexpected agent role: {role!r}")
        val = a_map[role]
        return val.pop(0) if isinstance(val, list) else val

    result = asyncio.run(
        execute(
            raw_args,
            agent_fn=fake_agent,
            log_fn=logs.append,
            phase_fn=phases.append,
            run_cli=fake_run_cli,
            run_verify=fake_run_verify,
            cwd=cwd,
            env={} if env is None else env,
        )
    )
    return {
        "result": result,
        "cli": cli_calls,
        "verify": verify_calls,
        "agents": agent_calls,
        "logs": logs,
        "phases": phases,
    }


# ---------------------------------------------------------------- input validation
@pytest.mark.parametrize("bad_id", ["", "bad", "core-1", "../core-01", {"id": "NOPE-01"}])
def test_invalid_directive_id_raises(bad_id):
    with pytest.raises(ValueError, match="usage: /friday:execute"):
        _run_scenario(raw_args=bad_id)


def test_accepts_string_or_dict_args():
    out = _run_scenario(raw_args="g-02")
    assert out["result"].startswith("g-02 done:")


# ---------------------------------------------------------------- prepare phase
def test_start_runs_before_parse_and_failure_does_not_block():
    out = _run_scenario(
        start_res={"exit_code": 1, "stdout": "", "stderr": "dirty tree", "output": "dirty tree"},
    )
    assert out["result"] == "g-02 not started: dirty tree"
    assert out["cli"] == [["friday", "start", "g-02", "--no-gate"]]
    assert out["agents"] == []


def test_parse_errors_block_after_start():
    out = _run_scenario(
        parse_exit=1,
        parse_stdout=json.dumps({"errors": ["no Goal field", "bad Land"]}),
    )
    assert out["result"] == "g-02 is blocked and needs you: parse failed: no Goal field; bad Land"
    assert [c[1] for c in out["cli"]] == ["start", "rev-parse", "parse", "finish"]
    assert "--blocked" in out["cli"][-1]


def test_parse_invalid_json_and_wrong_status_block():
    bad_json = _run_scenario(parse_exit=1, parse_stdout="not json")
    assert "invalid JSON" in bad_json["result"]
    assert bad_json["cli"][-1][1] == "finish"

    wrong_status = _run_scenario(parse_data=_base_parse(status="proposed"))
    assert 'Status is "proposed", not approved' in wrong_status["result"]
    assert wrong_status["cli"][-1][1] == "finish"

    resumed = _run_scenario(parse_data=_base_parse(status="running@box1"))
    assert resumed["result"].startswith("g-02 done:")


def test_dispatched_from_writes_notes_and_preapproval_logged(tmp_path):
    warn = 'Allowed commands are NOT pre-approved (not published): the user runs "! friday approve --goal g"'
    out = _run_scenario(
        start_res={"exit_code": 0, "stdout": warn + "\n", "stderr": "", "output": warn},
        cwd=tmp_path,
        env={"FRIDAY_DISPATCHED_FROM": "laptop"},
    )
    assert f"g-02: {warn}" in out["logs"]
    notes = tmp_path / "runs" / "g-02" / "notes.md"
    assert notes.exists()
    text = notes.read_text()
    assert "Dispatched from laptop to " in text


# ---------------------------------------------------------------- implement phase
def test_heavy_step_uses_pro_model_and_rules_included():
    d = _base_parse(
        steps=[{"n": 1, "text": "design algorithm", "heavy": True}],
        rules=["Never touch prod"],
    )
    out = _run_scenario(parse_data=d)
    impl = out["agents"][0]
    assert impl["role"] == "step 1/1 [heavy]"
    assert impl["type_name"] == "self"
    assert impl["model"] == "pro"
    assert impl["schema"] == STEP
    assert "Never touch prod" in impl["prompt"]
    assert "runs/g-02/notes.md" in impl["prompt"]
    assert "never `#` headings" in impl["prompt"]


def test_implement_needs_user_or_failed_blocks():
    for resp, expect in [
        ({"status": "needs_user", "summary": "", "commit": "", "question": "pick A or B"}, "step 1: pick A or B"),
        ({"status": "failed", "summary": "boom", "commit": "", "question": ""}, "step 1 failed: boom"),
        (None, "step 1 agent did not return"),
    ]:
        out = _run_scenario(agent_results={"step 1/1": resp})
        assert out["result"] == f"g-02 is blocked and needs you: {expect}"
        assert out["cli"][-1][1] == "finish" and "--blocked" in out["cli"][-1]


# ---------------------------------------------------------------- verify phase
def test_external_deliverable_skips_verify():
    d = _base_parse(deliverable="external", verify="none", land="none")
    out = _run_scenario(parse_data=d, verify_results=[])
    assert out["verify"] == []
    assert any("Verify skipped: Deliverable is external" in m for m in out["logs"])
    assert out["result"] == "g-02 done: Verify n/a (external), review clean. Land none: committed only, nothing pushed."
    finish_call = next(c for c in out["cli"] if c[1] == "finish")
    assert "n/a (external)" in finish_call


def test_verify_ran_false_aborts_without_fix_rounds():
    denied = _run_scenario(verify_results=[
        {"ran": False, "not_run_reason": "denied by hook", "passed": False, "exit_code": -1, "signature": "", "tail": ""}
    ])
    assert denied["result"] == "g-02 is blocked and needs you: Verify not run: denied by hook"
    assert [a["role"] for a in denied["agents"]] == ["step 1/1"]

    timed_out = _run_scenario(verify_results=[
        {"ran": False, "not_run_reason": "timed out after 600s", "passed": False, "exit_code": -1, "signature": "", "tail": ""}
    ])
    assert "Verify not run: timed out after 600s (raise the timeout or narrow Verify)" in timed_out["result"]
    assert [a["role"] for a in timed_out["agents"]] == ["step 1/1"]

    empty_reason = _run_scenario(verify_results=[
        {"ran": False, "not_run_reason": "", "passed": False, "exit_code": -1, "signature": "", "tail": ""}
    ])
    assert "the Verify call returned no reason (check the hook output)" in empty_reason["result"]
    assert "no reason given" not in empty_reason["result"]


def test_verify_fix_loop_pass_same_failure_and_max_rounds():
    fail1 = {"ran": True, "not_run_reason": "", "passed": False, "exit_code": 1, "signature": "FAILED test_a", "tail": "t1"}
    fail2 = {"ran": True, "not_run_reason": "", "passed": False, "exit_code": 1, "signature": "FAILED test_b", "tail": "t2"}
    fail3 = {"ran": True, "not_run_reason": "", "passed": False, "exit_code": 1, "signature": "FAILED test_c", "tail": "t3"}
    fail4 = {"ran": True, "not_run_reason": "", "passed": False, "exit_code": 1, "signature": "FAILED test_d", "tail": "t4"}
    ok = {"ran": True, "not_run_reason": "", "passed": True, "exit_code": 0, "signature": "", "tail": ""}

    # Fail -> fix -> pass
    passed = _run_scenario(verify_results=[fail1, ok])
    assert passed["result"].startswith("g-02 done:")
    assert [a["role"] for a in passed["agents"]] == ["step 1/1", "fix 1/4", "verifier"]

    # Same failure twice -> MAX_SAME_FAILURE=2
    same = _run_scenario(verify_results=[fail1, fail1])
    assert same["result"] == "g-02 is blocked and needs you: Verify still fails after 2 round(s): FAILED test_a"
    assert [a["role"] for a in same["agents"]] == ["step 1/1", "fix 1/4"]

    # 4 distinct failures -> MAX_FIX_ROUNDS=4
    maxed = _run_scenario(verify_results=[fail1, fail2, fail3, fail4])
    assert maxed["result"] == "g-02 is blocked and needs you: Verify still fails after 4 round(s): FAILED test_d"
    assert [a["role"] for a in maxed["agents"]] == ["step 1/1", "fix 1/4", "fix 2/4", "fix 3/4"]


def test_default_run_verify_pass_fail_and_timeout(tmp_path):
    r_ok = default_run_verify(f"{sys.executable} -c 'print(\"ok\")'", cwd=tmp_path, timeout=10)
    assert r_ok["ran"] is True and r_ok["passed"] is True and r_ok["exit_code"] == 0

    r_fail = default_run_verify(
        f"{sys.executable} -c 'import sys; print(\"FAILED test_x\"); sys.exit(1)'",
        cwd=tmp_path,
        timeout=10,
    )
    assert r_fail["ran"] is True and r_fail["passed"] is False and r_fail["signature"] == "FAILED test_x"

    r_to = default_run_verify(
        f"{sys.executable} -c 'import time; time.sleep(5)'",
        cwd=tmp_path,
        timeout=0.1,
    )
    assert r_to["ran"] is False and "timed out" in r_to["not_run_reason"]


# ---------------------------------------------------------------- review phase
def test_review_uses_research_pro_and_handles_gap_fix_and_second_review():
    d = _base_parse(acceptance=["tests pass"], rules=["Keep API stable"])
    ok_v = {"ran": True, "not_run_reason": "", "passed": True, "exit_code": 0, "signature": "", "tail": ""}
    out = _run_scenario(
        parse_data=d,
        verify_results=[ok_v, ok_v],
        agent_results={
            "verifier": {
                "gaps": [],
                "acceptance": [{"item": "tests pass", "met": False, "evidence": "missing assertion"}],
                "confidence": "high",
            },
            "verifier (2nd)": {
                "gaps": [],
                "acceptance": [{"item": "tests pass", "met": True, "evidence": "added assertion"}],
                "confidence": "high",
            },
        },
    )
    assert out["result"].startswith("g-02 done:")
    verifiers = [a for a in out["agents"] if a["role"].startswith("verifier")]
    assert len(verifiers) == 2
    for v in verifiers:
        assert v["type_name"] == "research"
        assert v["model"] == "pro"
        assert v["schema"] == REVIEW
        assert "friday commits g-02" in v["prompt"]
        assert ALONE in v["prompt"]
        assert "A `plan` line is a plan edit made after the directive started" in v["prompt"]
        assert "Verify, Rules or Allowed commands" in v["prompt"]
        assert "A broken rule is a gap" in v["prompt"]
        assert "friday accept" not in v["prompt"]

    finish_call = next(c for c in out["cli"] if c[1] == "finish")
    assert any("gaps fixed in second review" in tok for tok in finish_call)


def test_review_persistent_gaps_block_with_verify_state():
    ok_v = {"ran": True, "not_run_reason": "", "passed": True, "exit_code": 0, "signature": "", "tail": ""}
    gap = {"where": "foo.py:10", "problem": "off by one", "evidence": "i <= n"}
    out = _run_scenario(
        verify_results=[ok_v, ok_v],
        agent_results={
            "verifier": {"gaps": [gap], "acceptance": [], "confidence": "high"},
            "verifier (2nd)": {"gaps": [gap], "acceptance": [], "confidence": "high"},
        },
    )
    assert out["result"] == "g-02 is blocked and needs you: review gaps remain: foo.py:10: off by one"
    finish_call = out["cli"][-1]
    assert "--blocked" in finish_call and "--verify" in finish_call


# ---------------------------------------------------------------- resume, --from-step, parallel reviewers (exec-04)
def _three_steps_parse(**overrides: Any) -> dict[str, Any]:
    return _base_parse(
        steps=[
            {"n": 1, "text": "first step", "heavy": False},
            {"n": 2, "text": "second step", "heavy": False},
            {"n": 3, "text": "third step", "heavy": False},
        ],
        **overrides,
    )


def _three_step_agents(**overrides: Any) -> dict[str, Any]:
    res: dict[str, Any] = {
        "step 1/3": {"status": "done", "summary": "s1", "commit": "c1", "question": ""},
        "step 2/3": {"status": "done", "summary": "s2", "commit": "c2", "question": ""},
        "step 3/3": {"status": "done", "summary": "s3", "commit": "c3", "question": ""},
    }
    res.update(overrides)
    return res


def test_resume_skips_committed_prefix_steps():
    commits = {
        "base": "main",
        "commits": [
            {"sha": "aaa11111deadbeef", "subject": "g-02 step 1: first"},
            {"sha": "bbb22222deadbeef", "subject": "g-02 step 2: second"},
        ],
        "untracked": [],
        "plan": [],
    }
    out = _run_scenario(
        parse_data=_three_steps_parse(),
        commits_res={"exit_code": 0, "stdout": json.dumps(commits), "stderr": "", "output": ""},
        agent_results=_three_step_agents(),
    )
    assert out["result"].startswith("g-02 done:")
    step_agents = [a for a in out["agents"] if a["role"].startswith("step ")]
    assert [a["role"] for a in step_agents] == ["step 3/3"]
    assert "g-02 step 3: <summary>" in step_agents[0]["prompt"]
    assert "git commit --allow-empty" in step_agents[0]["prompt"]
    assert any("skipping step 1/3" in m and "aaa11111" in m for m in out["logs"])
    assert any("skipping step 2/3" in m and "bbb22222" in m for m in out["logs"])


def test_resume_non_contiguous_runs_only_missing_step():
    commits = {
        "base": "main",
        "commits": [
            {"sha": "1111aaaa0000", "subject": "g-02 step 1: first"},
            {"sha": "3333cccc0000", "subject": "g-02 STEP 3: third"},
            {"sha": "9999ffff0000", "subject": "g-02 step 20: word boundary check"},
            {"sha": "8888eeee0000", "subject": "g-03 step 2: other directive"},
        ],
        "untracked": [],
        "plan": [],
    }
    out = _run_scenario(
        parse_data=_three_steps_parse(),
        commits_res={"exit_code": 0, "stdout": json.dumps(commits), "stderr": "", "output": ""},
        agent_results=_three_step_agents(),
    )
    assert out["result"].startswith("g-02 done:")
    step_roles = [a["role"] for a in out["agents"] if a["role"].startswith("step ")]
    assert step_roles == ["step 2/3"]
    assert any("skipping step 1/3" in m and "1111aaaa" in m for m in out["logs"])
    assert any("skipping step 3/3" in m and "3333cccc" in m for m in out["logs"])


def test_no_commits_runs_all_steps_as_before():
    for commits_res in (
        None,  # default exit 3
        {
            "exit_code": 0,
            "stdout": json.dumps({"base": "main", "commits": [], "untracked": [], "plan": []}),
            "stderr": "",
            "output": "",
        },
    ):
        out = _run_scenario(
            parse_data=_three_steps_parse(),
            commits_res=commits_res,
            agent_results=_three_step_agents(),
        )
        assert out["result"].startswith("g-02 done:")
        step_roles = [a["role"] for a in out["agents"] if a["role"].startswith("step ")]
        assert step_roles == ["step 1/3", "step 2/3", "step 3/3"]
        assert not any("skipping step" in m for m in out["logs"])


def test_from_step_runs_range_unconditionally_and_validates_bounds():
    commits = {
        "base": "main",
        "commits": [
            {"sha": "1111aaaa0000", "subject": "g-02 step 1: first"},
            {"sha": "2222bbbb0000", "subject": "g-02 step 2: second"},
            {"sha": "3333cccc0000", "subject": "g-02 step 3: third"},
        ],
        "untracked": [],
        "plan": [],
    }
    for raw_args in ("g-02 --from-step 2", "g-02 --from-step=2", {"id": "g-02", "from_step": 2}):
        out = _run_scenario(
            raw_args=raw_args,
            parse_data=_three_steps_parse(),
            commits_res={"exit_code": 0, "stdout": json.dumps(commits), "stderr": "", "output": ""},
            agent_results=_three_step_agents(),
        )
        assert out["result"].startswith("g-02 done:")
        assert all(c[1] != "commits" for c in out["cli"])
        step_roles = [a["role"] for a in out["agents"] if a["role"].startswith("step ")]
        assert step_roles == ["step 2/3", "step 3/3"]
        assert any("skipping step 1/3 (--from-step 2)" in m for m in out["logs"])

    with pytest.raises(ValueError, match="out of range"):
        _run_scenario(raw_args={"id": "g-02", "from_step": 4}, parse_data=_three_steps_parse())

    with pytest.raises(ValueError, match="invalid --from-step"):
        _run_scenario(raw_args="g-02 --from-step 0", parse_data=_three_steps_parse())


def test_parallel_reviewers_with_focus_and_combined_gaps():
    ok_v = {"ran": True, "not_run_reason": "", "passed": True, "exit_code": 0, "signature": "", "tail": ""}
    gap1 = {"where": "a.py:10", "problem": "missing null check", "evidence": "x.foo"}
    gap2 = {"where": "tests/test_a.py", "problem": "missing edge test", "evidence": "only happy path"}
    clean = {"gaps": [], "acceptance": [], "confidence": "high"}

    d = _base_parse(
        reviewer_count=2,
        reviewer_focus=["correctness and edge cases", "test coverage"],
    )
    out = _run_scenario(
        parse_data=d,
        verify_results=[ok_v, ok_v],
        agent_results={
            "verifier 1/2": {"gaps": [gap1], "acceptance": [], "confidence": "high"},
            "verifier 2/2": {"gaps": [gap2], "acceptance": [], "confidence": "high"},
            "verifier 1/2 (2nd)": clean,
            "verifier 2/2 (2nd)": clean,
        },
    )
    assert out["result"].startswith("g-02 done:")
    r1 = [a for a in out["agents"] if a["role"] in ("verifier 1/2", "verifier 2/2")]
    r2 = [a for a in out["agents"] if a["role"] in ("verifier 1/2 (2nd)", "verifier 2/2 (2nd)")]
    assert len(r1) == 2 and all(a["max_concurrent"] == 2 for a in r1)
    assert len(r2) == 2 and all(a["max_concurrent"] == 2 for a in r2)
    for v in r1 + r2:
        assert v["type_name"] == "research"
        assert v["model"] == "pro"
        assert v["schema"] == REVIEW
    assert "Focus area for your review: correctness and edge cases" in r1[0]["prompt"]
    assert "Focus area for your review: test coverage" in r1[1]["prompt"]
    assert "Focus area for your review: correctness and edge cases" in r2[0]["prompt"]
    assert "Focus area for your review: test coverage" in r2[1]["prompt"]

    fix = next(a for a in out["agents"] if a["role"] == "fix review gaps")
    assert "a.py:10: missing null check" in fix["prompt"]
    assert "tests/test_a.py: missing edge test" in fix["prompt"]
    finish_call = next(c for c in out["cli"] if c[1] == "finish")
    assert any("a.py:10: missing null check" in tok and "tests/test_a.py: missing edge test" in tok for tok in finish_call)

    # Partial focus (1 focus string for 2 reviewers) and combined remaining gaps in round 2
    rem1 = {"where": "a.py:12", "problem": "still unchecked", "evidence": "line 12"}
    rem2 = {"where": "b.py:4", "problem": "leaks handle", "evidence": "open()"}
    d_partial = _base_parse(reviewer_count=2, reviewer_focus=["correctness only"])
    blocked = _run_scenario(
        parse_data=d_partial,
        verify_results=[ok_v, ok_v],
        agent_results={
            "verifier 1/2": {"gaps": [gap1], "acceptance": [], "confidence": "high"},
            "verifier 2/2": clean,
            "verifier 1/2 (2nd)": {"gaps": [rem1], "acceptance": [], "confidence": "high"},
            "verifier 2/2 (2nd)": {"gaps": [rem2], "acceptance": [], "confidence": "high"},
        },
    )
    br1 = [a for a in blocked["agents"] if a["role"] in ("verifier 1/2", "verifier 2/2")]
    assert "Focus area for your review: correctness only" in br1[0]["prompt"]
    assert "Focus area for your review:" not in br1[1]["prompt"]
    assert blocked["result"] == (
        "g-02 is blocked and needs you: review gaps remain: "
        "a.py:12: still unchecked; b.py:4: leaks handle"
    )


# ---------------------------------------------------------------- land phase matrix
def test_land_none_and_accept_user():
    d = _base_parse(land="none", accept="user", review=["Check README", "Run demo"])
    out = _run_scenario(parse_data=d)
    assert "g-02 awaiting review:" in out["result"]
    assert "Land none: committed only, nothing pushed." in out["result"]
    assert "- Check README\n- Run demo" in out["result"]
    assert "You run: friday accept g-02" in out["result"]
    assert all(c[1] != "land" for c in out["cli"])


def test_land_pr_and_exit_codes():
    d = _base_parse(land="pr", accept="user", review=["Check diff"])
    out = _run_scenario(parse_data=d, land_res={"exit_code": 4, "stdout": "pushed\n", "stderr": "", "output": "pushed"})
    land_call = next(c for c in out["cli"] if c[1] == "land")
    assert land_call == ["friday", "land", "g-02", "--base", "main"]
    assert "g-02 awaiting review:" in out["result"]
    assert "base branch main is not on origin" in out["result"]
    assert "To retry: friday land g-02 --base main" in out["result"]
    assert "You run: friday accept g-02" in out["result"]


def test_land_goal_awaiting_review_skips_land_goal():
    d = _base_parse(
        land="goal",
        accept="user",
        review=["Check output"],
        position=2,
        goal_directives=[{"id": "g-01"}, {"id": "g-02"}],
    )
    out = _run_scenario(parse_data=d)
    land_calls = [c for c in out["cli"] if c[1] == "land"]
    assert land_calls == [["friday", "land", "g-02"]]
    assert "Pushed friday/g; the goal is not landed." in out["result"]
    assert "You run: friday accept g-02" in out["result"]
    assert "then: friday land --goal g" in out["result"]
    assert "PR-pending" in out["result"]


def test_land_goal_last_push_only_with_and_without_compare():
    d = _base_parse(land="goal", position=2, goal_directives=[{"id": "g-01"}, {"id": "g-02"}])
    out = _run_scenario(
        parse_data=d,
        land_goal_res={
            "exit_code": 0,
            "stdout": "PUSHED: friday/g\nCOMPARE: https://gitlab.example/o/r/-/compare/main...friday/g\n",
            "stderr": "",
            "output": "PUSHED: friday/g\nCOMPARE: https://gitlab.example/o/r/-/compare/main...friday/g",
        },
    )
    assert "pushed friday/g, no PR (Land: push)." in out["result"]
    assert "Open the merge/pull request from: https://gitlab.example/o/r/-/compare/main...friday/g" in out["result"]

    out2 = _run_scenario(
        parse_data=d,
        land_goal_res={"exit_code": 0, "stdout": "PUSHED: friday/g\n", "stderr": "", "output": "PUSHED: friday/g"},
    )
    assert "No compare URL for this forge." in out2["result"]


def test_land_goal_last_exit_6_and_7():
    d = _base_parse(land="goal", position=2, goal_directives=[{"id": "g-01"}, {"id": "g-02"}])
    for code, expect in [
        (6, "a directive Verify failed on the goal branch"),
        (7, "an earlier directive of the goal is awaiting review"),
    ]:
        out = _run_scenario(
            parse_data=d,
            land_goal_res={"exit_code": code, "stdout": "err\n", "stderr": "", "output": "err"},
        )
        assert expect in out["result"]
        assert "To retry: friday land --goal g" in out["result"]


def test_q_sanitizes_newlines_and_special_chars():
    assert q('line1\n`rm -rf "$x"\\`') == "line1 'rm -rf ''x'''"


# ---------------------------------------------------------------- real-git end-to-end test
def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return r.stdout.strip()


def test_execute_py_real_git_end_to_end(tmp_path, monkeypatch):
    """Run execute.py against a real temp git repo and real bin/friday (start, parse, Verify, finish)."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Tester")
    _git(repo, "config", "user.email", "tester@example.com")

    (repo / "docs" / "goals").mkdir(parents=True)
    (repo / "docs" / "directives").mkdir(parents=True)
    (repo / "docs" / "goals" / "demo.md").write_text(
        "# demo: Demo goal\n"
        "Status: approved\n"
        "Base: main\n"
        "Land: pr\n\n"
        "## Goal\nDemo.\n\n"
        "## Directives\n"
        "1. demo-01: Create hello.txt\n\n"
        "## Log\n",
        encoding="utf-8",
    )
    (repo / "docs" / "directives" / "demo-01.md").write_text(
        "# demo-01: Create hello.txt\n"
        "Status: approved\n"
        "Goal: demo\n"
        "Node: any\n"
        "Deliverable: code\n"
        "Land: none\n"
        f"Verify: {sys.executable} -c \"from pathlib import Path; assert Path('hello.txt').read_text().strip() == 'hi'\"\n"
        "Hardware: none\n\n"
        "## Goal\nCreate hello.txt with 'hi'.\n\n"
        "## Steps\n"
        "1. Write hello.txt containing 'hi' and commit it.\n\n"
        "## Acceptance\n"
        "- hello.txt exists and contains hi.\n\n"
        "## Out of scope\n"
        "- Everything else.\n\n"
        "## Log\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "--no-verify", "-qm", "init demo goal")

    seen_roles: list[str] = []

    async def stub_agent(prompt: str, **kwargs: Any) -> dict[str, Any]:
        role = kwargs["role"]
        seen_roles.append(role)
        if role.startswith("step "):
            (repo / "hello.txt").write_text("hi\n", encoding="utf-8")
            _git(repo, "add", "hello.txt")
            _git(repo, "commit", "--no-verify", "-qm", "Add hello.txt\n\nDirective: demo-01")
            sha = _git(repo, "rev-parse", "--short", "HEAD")
            return {"status": "done", "summary": "wrote hello.txt", "commit": sha, "question": ""}
        if role == "verifier":
            assert kwargs["type_name"] == "research"
            assert kwargs["model"] == "pro"
            return {
                "gaps": [],
                "acceptance": [{"item": "hello.txt exists and contains hi.", "met": True, "evidence": "checked"}],
                "confidence": "high",
            }
        raise AssertionError(f"unexpected role: {role}")

    logs: list[str] = []
    phases: list[str] = []
    outcome = asyncio.run(
        execute(
            {"id": "demo-01"},
            agent_fn=stub_agent,
            log_fn=logs.append,
            phase_fn=phases.append,
            cwd=repo,
            friday_cmd=[sys.executable, str(FRIDAY)],
            env={},
        )
    )

    assert phases == ["Prepare", "Implement", "Verify", "Review", "Land"]
    assert seen_roles == ["step 1/1", "verifier"]
    assert outcome == "demo-01 done: Verify passed, review clean. Land none: committed only, nothing pushed."
    assert _git(repo, "branch", "--show-current") == "friday/demo"
    assert (repo / "hello.txt").read_text().strip() == "hi"
    d_text = (repo / "docs" / "directives" / "demo-01.md").read_text()
    assert "Status: done" in d_text
    assert "Verify passed:" in d_text
    assert "review: no gaps" in d_text
