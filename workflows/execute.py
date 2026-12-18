"""Execute one approved friday directive on the goal model in Antigravity `run_workflow`.

State-machine parity with `workflows/execute.js`:
  1. Prepare: `friday start <id> --no-gate` first (goal branch, order, Base merge),
     optional `FRIDAY_DISPATCHED_FROM` note, `git rev-parse HEAD`, then `friday parse <id> --json`.
  2. Implement: inspect `friday commits <id> --json` (or `--from-step N`) to skip committed steps,
     then one implementer per remaining step (`model="pro"` for `[heavy]`).
  3. Verify: foreground `subprocess.run` with 600s timeout (skipped for `Deliverable: external`);
     0 fix rounds on timeout/denial/non-run; up to MAX_FIX_ROUNDS / MAX_SAME_FAILURE fix cycles.
  4. Review: `reviewer_count` read-only verifiers (`type_name="research"`, `model="pro"`) in parallel
     with optional `reviewer_focus` + at most 1 fix round and parallel second review.
  5. Land: `friday finish`, then `Land: none | pr | goal` (including `Accept: user` & `Land: push`).
"""
from __future__ import annotations

import asyncio
import datetime
import json
import os
import re
import socket
import subprocess
from pathlib import Path
from typing import Any, Callable

# ---------------------------------------------------------------- constants
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*-\d{2,}$")
MAX_FIX_ROUNDS = 4        # verify -> fix cycles before giving up
MAX_SAME_FAILURE = 2      # the same failure this many rounds in a row = no progress
VERIFY_TIMEOUT_S = 600    # 600s foreground timeout (matches execute.js 600000 ms)

# ---------------------------------------------------------------- schemas
STEP = {
    "type": "object",
    "required": ["status", "summary", "commit", "question"],
    "properties": {
        "status": {"type": "string", "enum": ["done", "needs_user", "failed"]},
        "summary": {
            "type": "string",
            "description": "files changed and the check run, with its last lines",
        },
        "commit": {"type": "string", "description": "commit hash, or empty"},
        "question": {
            "type": "string",
            "description": "the decision the user must make, with your recommendation; empty if none",
        },
    },
}

REVIEW = {
    "type": "object",
    "required": ["gaps", "acceptance", "confidence"],
    "properties": {
        "acceptance": {
            "type": "array",
            "description": "one entry per ## Acceptance bullet; empty when the directive has none",
            "items": {
                "type": "object",
                "required": ["item", "met", "evidence"],
                "properties": {
                    "item": {"type": "string"},
                    "met": {"type": "boolean"},
                    "evidence": {"type": "string"},
                },
            },
        },
        "gaps": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["where", "problem", "evidence"],
                "properties": {
                    "where": {"type": "string"},
                    "problem": {"type": "string"},
                    "evidence": {"type": "string"},
                },
            },
        },
        "confidence": {"type": "string", "description": "why you are confident in the verdict"},
    },
}

ALONE = (
    "Run each friday command as its own single command call. "
    "The session's current directory is already the repo root, so no `cd` is needed. "
    "Do not use `cd`, `&&`, `;` or `|`, and do not add `echo $?` or any other echo: "
    "chained commands do not match the repo's allow rules, and the tool result already carries the exit code."
)

_FAIL_LINE_RE = re.compile(
    r"^(?:FAILED\b|ERROR\b|FAIL:|E\s{2,}|AssertionError|SyntaxError|Traceback\b|fatal:|error:)",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- helpers
def q(text: Any) -> str:
    """Sanitize a string for single-line CLI arguments (no newlines, quotes, backticks, $, \\)."""
    cleaned = re.sub(r"\s+", " ", str(text))
    cleaned = re.sub(r'[`"$\\]', "'", cleaned)
    return cleaned.strip()


def rules_block(rules: Any) -> str:
    """Format merged directive rules (repo, goal, directive) for agent prompts."""
    if not isinstance(rules, list):
        return ""
    items = [str(x).strip() for x in rules if str(x).strip()]
    if not items:
        return ""
    bullets = "\n".join(f"- {x}" for x in items)
    return f"\n\nRules for this directive (from the plan; they apply to every step):\n{bullets}"


def rule_gap(rules: Any) -> str:
    if isinstance(rules, list) and any(str(x).strip() for x in rules):
        return "\nA broken rule is a gap: report each one with the evidence."
    return ""


def parse_args(raw: Any) -> tuple[str, int | None]:
    """Parse directive id and optional --from-step N from dict or string args."""
    did = ""
    from_step_raw: Any = None

    def parse_string(text: Any) -> None:
        nonlocal did, from_step_raw
        tokens = str(text or "").strip().split()
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok == "--from-step":
                if i + 1 >= len(tokens):
                    raise ValueError("--from-step requires a positive integer")
                i += 1
                from_step_raw = tokens[i]
            elif tok.startswith("--from-step="):
                from_step_raw = tok[len("--from-step="):]
            elif tok.startswith("-"):
                raise ValueError(f"unknown option: {tok}")
            elif not did:
                did = tok
            else:
                raise ValueError(
                    "usage: /friday:execute <directive id> [--from-step N], e.g. /friday:execute core-03"
                )
            i += 1

    if isinstance(raw, dict):
        raw_id = str(raw.get("id") or "").strip()
        for key in ("from_step", "fromStep", "from-step"):
            if key in raw and raw[key] is not None and raw[key] != "":
                from_step_raw = raw[key]
                break
        if from_step_raw is None and re.search(r"\s", raw_id):
            parse_string(raw_id)
        else:
            did = raw_id
    else:
        parse_string(raw)

    if not ID_RE.match(did):
        raise ValueError(
            "usage: /friday:execute <directive id> [--from-step N], e.g. /friday:execute core-03"
        )

    from_step: int | None = None
    if from_step_raw is not None:
        if isinstance(from_step_raw, bool):
            raise ValueError(f"invalid --from-step value: {from_step_raw}")
        s = str(from_step_raw).strip()
        if not re.match(r"^[1-9]\d*$", s):
            raise ValueError(
                f"invalid --from-step value: {from_step_raw} (expected an integer >= 1)"
            )
        from_step = int(s)

    return did, from_step


def committed_step_shas(commits: Any, directive_id: str) -> dict[int, list[str]]:
    """Map step number -> commit SHAs from `friday commits <id> --json` entries whose subject
    contains `<id> step N` (word-bounded so `step 1` does not match `step 10`)."""
    result: dict[int, list[str]] = {}
    if not directive_id or not isinstance(commits, list):
        return result
    esc = re.escape(directive_id)
    pat = re.compile(rf"(?<![A-Za-z0-9_-]){esc}\s+[Ss][Tt][Ee][Pp]\s+(\d+)\b")
    for item in commits:
        if isinstance(item, dict):
            subject = str(item.get("subject") or "")
            sha = str(item.get("sha") or "")
        else:
            subject = str(item or "")
            sha = ""
        for m in pat.finditer(subject):
            n = int(m.group(1))
            if n >= 1:
                shas = result.setdefault(n, [])
                if sha:
                    shas.append(sha)
    return result


def all_gaps(review: Any) -> list[dict[str, Any]]:
    """Every reported gap plus every unmet Acceptance item."""
    if not isinstance(review, dict):
        return []
    gaps = [dict(g) for g in (review.get("gaps") or []) if isinstance(g, dict)]
    for a in review.get("acceptance") or []:
        if isinstance(a, dict) and not a.get("met"):
            gaps.append({
                "where": "Acceptance",
                "problem": f"not met: {a.get('item', '')}",
                "evidence": a.get("evidence", ""),
            })
    return gaps


def last_lines_of(output: Any, n: int = 3) -> str:
    lines = str(output or "").strip().splitlines()
    return " | ".join(lines[-n:]) if lines else ""


def tail_lines(output: Any, n: int = 60) -> str:
    lines = str(output or "").splitlines()
    return "\n".join(lines[-n:]) if lines else ""


def extract_signature(output: str) -> str:
    """Extract the first failing test or error line from Verify output."""
    lines = [ln.strip() for ln in str(output or "").splitlines() if ln.strip()]
    for ln in lines:
        if _FAIL_LINE_RE.search(ln):
            return ln
    return lines[0] if lines else ""


def _decode(data: str | bytes | None) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data


def _combine_output(stdout: str, stderr: str) -> str:
    if stdout and stderr:
        return stdout.rstrip("\n") + "\n" + stderr
    return stdout or stderr or ""


def default_run_cli(argv: list[str], cwd: str | Path | None = None) -> dict[str, Any]:
    """Run a deterministic CLI command directly via subprocess.run."""
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    return {
        "exit_code": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "output": _combine_output(proc.stdout, proc.stderr).strip(),
    }


def default_run_verify(
    cmd: str,
    cwd: str | Path | None = None,
    timeout: int = VERIFY_TIMEOUT_S,
) -> dict[str, Any]:
    """Run the directive's Verify command as one foreground call with a hard timeout."""
    try:
        proc = subprocess.run(
            cmd,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        combined = _combine_output(_decode(exc.stdout), _decode(exc.stderr))
        return {
            "ran": False,
            "not_run_reason": f"timed out after {timeout}s",
            "passed": False,
            "exit_code": -1,
            "signature": "",
            "tail": tail_lines(combined, 60),
        }
    except OSError as exc:
        return {
            "ran": False,
            "not_run_reason": str(exc),
            "passed": False,
            "exit_code": -1,
            "signature": "",
            "tail": "",
        }
    combined = _combine_output(proc.stdout, proc.stderr)
    passed = proc.returncode == 0
    return {
        "ran": True,
        "not_run_reason": "",
        "passed": passed,
        "exit_code": proc.returncode,
        "signature": "" if passed else (extract_signature(combined) or f"exit {proc.returncode}"),
        "tail": tail_lines(combined, 60),
    }


# ---------------------------------------------------------------- workflow
async def execute(
    raw_args: Any,
    *,
    agent_fn: Callable[..., Any],
    log_fn: Callable[..., Any] = print,
    phase_fn: Callable[[str], Any] = lambda _name: None,
    run_cli: Callable[..., dict[str, Any]] = default_run_cli,
    run_verify: Callable[..., dict[str, Any]] = default_run_verify,
    cwd: str | Path | None = None,
    friday_cmd: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> str:
    """Execute one approved friday directive end-to-end."""
    did, from_step = parse_args(raw_args)

    friday_argv = list(friday_cmd) if friday_cmd else ["friday"]
    env_map = os.environ if env is None else env
    directive = f"docs/directives/{did}.md"
    state = {"verify": "", "review": ""}

    async def block(reason: str) -> str:
        log_fn(f"{did} blocked: {reason}")
        argv = [*friday_argv, "finish", did, "--blocked", q(reason)]
        if state["verify"]:
            argv += ["--verify", q(state["verify"])]
        if state["review"]:
            argv += ["--review", q(state["review"])]
        run_cli(argv, cwd=cwd)
        return f"{did} is blocked and needs you: {reason}"

    async def verify_loop(d: dict[str, Any], label: str) -> dict[str, Any]:
        verify_cmd = str(d.get("verify", ""))
        last_sig = ""
        same = 0
        round_num = 1
        while True:
            v = run_verify(verify_cmd, cwd=cwd, timeout=VERIFY_TIMEOUT_S)
            if isinstance(v, dict) and v.get("ran") is False:
                reason = v.get("not_run_reason") or "the Verify call returned no reason (check the hook output)"
                hint = " (raise the timeout or narrow Verify)" if re.search(r"time", reason, re.I) else ""
                return {"ok": False, "why": f"Verify not run: {reason}{hint}"}
            if isinstance(v, dict) and v.get("passed"):
                clean_verify = verify_cmd.replace("`", "'")
                state["verify"] = f"Verify passed: {clean_verify}"
                return {"ok": True, "rounds": round_num}
            sig = v.get("signature", "") if isinstance(v, dict) else "the verify run returned nothing"
            same = same + 1 if sig == last_sig else 1
            last_sig = sig
            if round_num >= MAX_FIX_ROUNDS or same >= MAX_SAME_FAILURE:
                return {"ok": False, "why": f"Verify still fails after {round_num} round(s): {sig}"}
            fix_role = f"{'' if label == 'initial' else label + ' '}fix {round_num}/{MAX_FIX_ROUNDS}"
            fix_prompt = (
                f"Directive {did} ({directive}): its Verify command fails.\n\n"
                f"Command: {verify_cmd}\n"
                f"First failure: {sig}\n"
                f"Output tail:\n{(v.get('tail') if isinstance(v, dict) else None) or '(none)'}\n\n"
                f"Find and fix the root cause within the directive's scope. "
                f"Do not weaken, skip or delete tests or checks. "
                f"Run the failing part again to confirm, then commit (last line `Directive: {did}`)."
                f"{rules_block(d.get('rules'))}"
            )
            fix = await agent_fn(fix_prompt, schema=STEP, role=fix_role, type_name="self")
            if isinstance(fix, dict) and fix.get("status") == "needs_user":
                return {"ok": False, "why": fix.get("question", "")}
            round_num += 1

    # ---------------------------------------------------------------- prepare
    phase_fn("Prepare")
    st = run_cli([*friday_argv, "start", did, "--no-gate"], cwd=cwd)
    if not st:
        return f"{did} not started: the start step returned nothing"
    if st.get("exit_code", 1) != 0:
        return f"{did} not started: {st.get('output', '')}"

    dispatched_from = env_map.get("FRIDAY_DISPATCHED_FROM", "").strip()
    if dispatched_from:
        notes_path = Path(cwd or ".") / "runs" / did / "notes.md"
        notes_path.parent.mkdir(parents=True, exist_ok=True)
        today = datetime.date.today().isoformat()
        host = socket.gethostname()
        with notes_path.open("a", encoding="utf-8") as fh:
            fh.write(f"{today}: Dispatched from {dispatched_from} to {host}\n")

    head_res = run_cli(["git", "rev-parse", "HEAD"], cwd=cwd)
    _sha = str((head_res or {}).get("stdout", "")).strip()

    for line in str(st.get("output", "")).splitlines():
        if line.strip().startswith("Allowed commands are NOT pre-approved"):
            log_fn(f"{did}: {line.strip()}")
            break

    parsed = run_cli([*friday_argv, "parse", did, "--json"], cwd=cwd)
    if not parsed:
        return await block("the parse step returned nothing")
    try:
        d = json.loads(parsed.get("stdout", ""))
    except (ValueError, TypeError):
        return await block(f"friday parse gave invalid JSON (exit {parsed.get('exit_code')})")

    if parsed.get("exit_code") != 0 or not isinstance(d, dict):
        errs = (
            "; ".join(d["errors"])
            if isinstance(d, dict) and isinstance(d.get("errors"), list) and d["errors"]
            else f"friday parse exited {parsed.get('exit_code')}"
        )
        return await block(f"parse failed: {errs}")
    if isinstance(d.get("errors"), list) and d["errors"]:
        return await block(f"parse failed: {'; '.join(d['errors'])}")
    status = str(d.get("status", ""))
    if not (status == "approved" or status.startswith("running@")):
        return await block(f'Status is "{status}", not approved')

    steps = d.get("steps") or []
    if from_step is not None and (from_step < 1 or from_step > len(steps)):
        raise ValueError(
            f"--from-step {from_step} is out of range (directive {did} has {len(steps)} step(s))"
        )
    step_summary = " | ".join(f"{s['n']}. {str(s['text'])[:60]}" for s in steps)
    log_fn(f"{did}: {step_summary}")

    # ---------------------------------------------------------------- implement
    phase_fn("Implement")
    committed_steps: dict[int, list[str]] = {}
    if from_step is None:
        commits_res = run_cli([*friday_argv, "commits", did, "--json"], cwd=cwd)
        if commits_res and commits_res.get("exit_code") == 0:
            try:
                cdata = json.loads(commits_res.get("stdout", ""))
                committed_steps = committed_step_shas(
                    cdata.get("commits") if isinstance(cdata, dict) else None,
                    did,
                )
            except (ValueError, TypeError):
                log_fn(f"{did}: could not parse friday commits --json output; running all steps")
        elif commits_res and commits_res.get("exit_code") != 3:
            log_fn(f"{did}: friday commits --json exited {commits_res.get('exit_code')}; running all steps")

    work_branch = f"friday/{did}" if d.get("land") == "pr" else f"friday/{d.get('goal')}"
    for s in steps:
        step_n = s["n"]
        if from_step is not None:
            if step_n < from_step:
                log_fn(f"{did}: skipping step {step_n}/{len(steps)} (--from-step {from_step})")
                continue
        elif step_n in committed_steps:
            shas = committed_steps[step_n]
            sha_label = ", ".join(x[:8] for x in shas) or "commit"
            log_fn(f"{did}: skipping step {step_n}/{len(steps)} (already committed: {sha_label})")
            continue
        heavy = bool(s.get("heavy"))
        role = f"step {step_n}/{len(steps)}{' [heavy]' if heavy else ''}"
        prompt = (
            f"Implement step {step_n} of friday directive {did} ({directive}) on branch {work_branch}.\n\n"
            f"Step {step_n}: {s['text']}\n\n"
            f"Read the whole directive first (goal, out of scope). Earlier steps are already committed. "
            f"Prove the step with a focused check. Commit your work with subject `{did} step {step_n}: <summary>` "
            f"and last line `Directive: {did}`. If the step only reproduces, measures or inspects "
            f"(no tracked file changes), append your findings to `runs/{did}/notes.md` "
            f"(plain lines or `- ` bullets, never `#` headings) and you may record completion with "
            f"`git commit --allow-empty` using the same subject and `Directive: {did}` trailer."
            f"{rules_block(d.get('rules'))}"
        )
        opts: dict[str, Any] = {"schema": STEP, "role": role, "type_name": "self"}
        if heavy:
            opts["model"] = "pro"
        r = await agent_fn(prompt, **opts)
        if not r:
            return await block(f"step {step_n} agent did not return")
        if r.get("status") == "needs_user":
            return await block(f"step {step_n}: {r.get('question', '')}")
        if r.get("status") == "failed":
            return await block(f"step {step_n} failed: {r.get('summary', '')}")

    # ---------------------------------------------------------------- verify + review
    phase_fn("Verify")
    external = d.get("deliverable") == "external"
    if external:
        log_fn(f"{did}: Verify skipped: Deliverable is external (nothing in this repo to run)")
        state["verify"] = "n/a (external)"
    else:
        v = await verify_loop(d, "initial")
        if not v["ok"]:
            return await block(v["why"])

    acceptance = d.get("acceptance")
    if isinstance(acceptance, list) and acceptance:
        accept_text = (
            "Acceptance bullets (grade each as met or not, with evidence, in the acceptance field):\n"
            + "\n".join(f"- {a}" for a in acceptance)
        )
    else:
        accept_text = "The directive has no Acceptance bullets; return an empty acceptance array."
    verify_note = "Verify was skipped (Deliverable external)." if external else "Its Verify command already passes."

    phase_fn("Review")
    raw_rc = d.get("reviewer_count")
    reviewer_count = (
        raw_rc if isinstance(raw_rc, int) and not isinstance(raw_rc, bool) and raw_rc >= 1 else 1
    )
    raw_rf = d.get("reviewer_focus")
    reviewer_focus = [str(x or "").strip() for x in raw_rf] if isinstance(raw_rf, list) else []

    def verifier_role(idx: int, round_num: int) -> str:
        base = "verifier" if reviewer_count == 1 else f"verifier {idx + 1}/{reviewer_count}"
        return base if round_num == 1 else f"{base} (2nd)"

    def focus_line(idx: int) -> str:
        if idx < len(reviewer_focus) and reviewer_focus[idx]:
            return f"\n\nFocus area for your review: {reviewer_focus[idx]}"
        return ""

    async def run_review_round(base_prompt: str, round_num: int) -> list[dict[str, Any]]:
        reviews = await asyncio.gather(
            *(
                agent_fn(
                    f"{base_prompt}{focus_line(i)}",
                    schema=REVIEW,
                    role=verifier_role(i, round_num),
                    type_name="research",
                    model="pro",
                )
                for i in range(reviewer_count)
            )
        )
        merged: list[dict[str, Any]] = []
        for rev in reviews:
            if rev:
                merged.extend(all_gaps(rev))
        return merged

    review_prompt = (
        f"Review friday directive {did}: read {directive}, then the change. "
        f"Run `friday commits {did}` (alone: {ALONE}) and review each commit it lists with `git show <sha>` "
        f"plus the current state of the files those commits touch. "
        f"Any `untracked` line is a gap (a commit with no `Directive: {did}` line that touches more than plan docs). "
        f"A `plan` line is a plan edit made after the directive started; it is a gap if it changes this directive's "
        f"goal, steps, Verify, Rules or Allowed commands. {verify_note} Deliverable: {d.get('deliverable')}. "
        f"Report only gaps that affect correctness or the directive's stated requirements.\n\n"
        f"{accept_text}{rules_block(d.get('rules'))}{rule_gap(d.get('rules'))}"
    )
    first_gaps = await run_review_round(review_prompt, 1)
    review_verdict = "no gaps"
    if first_gaps:
        gap_list = "\n".join(
            f"{i + 1}. {g['where']}: {g['problem']} (evidence: {g['evidence']})"
            for i, g in enumerate(first_gaps)
        )
        fix_prompt = (
            f"An independent review of directive {did} ({directive}) found these gaps:\n"
            f"{gap_list}\n\n"
            f"Fix each one that is real, within scope. If you disagree with one, leave it and explain why "
            f"with evidence. Commit (last line `Directive: {did}`).{rules_block(d.get('rules'))}"
        )
        fix = await agent_fn(fix_prompt, schema=STEP, role="fix review gaps", type_name="self")
        if isinstance(fix, dict) and fix.get("status") == "needs_user":
            return await block(fix.get("question", ""))
        if not external:
            v = await verify_loop(d, "after review")
            if not v["ok"]:
                return await block(v["why"])
        second_review_prompt = (
            f"Second review of friday directive {did}. Earlier gaps:\n{gap_list}\n\n"
            f"Read {directive}. Run `friday commits {did}` (alone: {ALONE}) and review each commit it lists "
            f"with `git show <sha>` plus the current state of the files those commits touch. "
            f"Any `untracked` line is a gap (a commit with no `Directive: {did}` line that touches more than plan docs). "
            f"A `plan` line is a plan edit made after the directive started; it is a gap if it changes this directive's "
            f"goal, steps, Verify, Rules or Allowed commands. "
            f"Report only gaps that still affect correctness or the stated requirements.\n\n"
            f"{accept_text}{rules_block(d.get('rules'))}{rule_gap(d.get('rules'))}"
        )
        second_gaps = await run_review_round(second_review_prompt, 2)
        if second_gaps:
            summary = "; ".join(f"{g['where']}: {g['problem']}" for g in second_gaps)
            return await block(f"review gaps remain: {summary}")
        review_verdict = f"gaps fixed in second review: {gap_list.replace(chr(10), ' ')}"
    state["review"] = review_verdict

    # ---------------------------------------------------------------- land
    phase_fn("Land")
    land_mode = d.get("land") or "goal"
    clean_d_verify = str(d.get("verify", "")).replace("`", "'")
    verify_line = (
        "Verify: n/a (external)"
        if external
        else f"Verify passed: {clean_d_verify}"
    )
    branch = f"friday/{did}" if land_mode == "pr" else f"friday/{d.get('goal')}"
    gdirs = d.get("goal_directives") if isinstance(d.get("goal_directives"), list) else []
    pos = d.get("position")
    is_last = land_mode == "goal" and pos is not None and pos == len(gdirs)
    next_id = gdirs[pos]["id"] if (land_mode == "goal" and pos is not None and pos < len(gdirs)) else ""
    land_argv = (
        [*friday_argv, "land", did, "--base", str(d.get("base", ""))]
        if land_mode == "pr"
        else [*friday_argv, "land", did]
    )
    land_cmd = f"friday land {did} --base {d.get('base')}" if land_mode == "pr" else f"friday land {did}"

    finish = run_cli(
        [
            *friday_argv,
            "finish",
            did,
            "--verify",
            q(state["verify"] or verify_line),
            "--review",
            q(review_verdict),
        ],
        cwd=cwd,
    )
    if not finish or finish.get("exit_code") != 0:
        detail = last_lines_of(finish.get("output", "")) if finish else "the finish step returned nothing"
        return await block(f"could not finish: {detail}")

    land_meaning = {
        0: "PR open",
        3: "push failed",
        4: f"branch pushed, but no PR: the base branch {d.get('base')} is not on origin",
        5: "branch pushed, but no PR: gh is missing or not signed in",
        6: "not pushed: a directive Verify failed on the goal branch",
        7: "not landed: an earlier directive of the goal is awaiting review",
    }
    awaiting_end = "if any directive of the goal is awaiting review, the goal is PR-pending"
    verify_summary = "Verify n/a (external)" if external else "Verify passed"
    head = f"{did} done: {verify_summary}, review clean."

    awaiting = d.get("accept") == "user"
    review_bullets = "\n".join(f"- {b}" for b in (d.get("review") or []))
    await_head = f"{did} awaiting review: {verify_summary}, review clean."
    accept_line = f"Open and check:\n{review_bullets}\nYou run: friday accept {did}"

    if land_mode == "none":
        if awaiting:
            return f"{await_head} Land none: committed only, nothing pushed. {accept_line}"
        return f"{head} Land none: committed only, nothing pushed."

    land = run_cli(land_argv, cwd=cwd)
    if not land:
        return f"{head} The landing step returned nothing. Run `{land_cmd}` yourself."

    if land_mode == "pr":
        code = land.get("exit_code", 1)
        meaning = land_meaning.get(code, f"friday land exited {code}")
        retry = f" To retry: {land_cmd}" if code else ""
        if awaiting:
            return f"{await_head} {meaning}. {last_lines_of(land.get('output', ''))}{retry}\n{accept_line}"
        return f"{head} {meaning}. {last_lines_of(land.get('output', ''))}{retry}"

    # Land goal
    if land.get("exit_code", 1) != 0:
        code = land.get("exit_code", 1)
        meaning = land_meaning.get(code, f"friday land exited {code}")
        return f"{head} {meaning}. {last_lines_of(land.get('output', ''))} To retry: {land_cmd}"

    if awaiting:
        goal_land = f"friday land --goal {d.get('goal')}"
        if is_last:
            tail = f"\nLast directive of goal {d.get('goal')}: {awaiting_end}"
        else:
            tail = f"\nNext: /friday:execute {next_id or '(none)'}"
        return (
            f"{did} awaiting review: {verify_summary}, review clean. "
            f"Pushed {branch}; the goal is not landed. {accept_line}   then: {goal_land}{tail}"
        )

    if not is_last:
        return f"{head} Pushed {branch}; next: /friday:execute {next_id or '(none)'}"

    goal_cmd = f"friday land --goal {d.get('goal')}"
    gl = run_cli([*friday_argv, "land", "--goal", str(d.get("goal", ""))], cwd=cwd)
    if not gl:
        return f"{head} Pushed {branch}, but the goal landing step returned nothing. Run `{goal_cmd}` yourself."

    gl_out = str(gl.get("output", ""))
    pushed_only = gl.get("exit_code") == 0 and bool(re.search(r"^PUSHED: ", gl_out, re.M))
    cmp_match = re.search(r"^COMPARE: (\S+)", gl_out, re.M)
    compare = cmp_match.group(1) if cmp_match else ""
    if pushed_only:
        cmp_msg = (
            f"Open the merge/pull request from: {compare}"
            if compare
            else "No compare URL for this forge."
        )
        return f"{head} Last directive of goal {d.get('goal')}: pushed {branch}, no PR (Land: push). {cmp_msg}"

    gl_code = gl.get("exit_code", 1)
    gm = land_meaning.get(gl_code, f"friday land --goal exited {gl_code}")
    retry = f" To retry: {goal_cmd}" if gl_code else ""
    return f"{head} Last directive of goal {d.get('goal')}: pushed {branch}. {gm}. {last_lines_of(gl_out)}{retry}"


# ---------------------------------------------------------------- run_workflow entrypoint
if "agent" in globals() and "args" in globals():
    _outcome = await execute(
        args,  # noqa: F821
        agent_fn=agent,  # noqa: F821
        log_fn=log,  # noqa: F821
        phase_fn=phase,  # noqa: F821
    )
    print(_outcome)
