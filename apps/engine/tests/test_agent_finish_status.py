"""Hermetic TDD tests for apps/engine/agent_finish_status.py and .pi/extensions/finish-gate.ts."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "apps" / "engine" / "agent_finish_status.py"
PI_EXT_PATH = REPO_ROOT / ".pi" / "extensions" / "finish-gate.ts"


def _clean_git_env() -> dict[str, str]:
    return {
        k: v for k, v in os.environ.items() if k not in {"GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }


def _init_git_repo(repo_dir: Path, *, branch: str = "feat/demo", with_worktree_marker: bool = False) -> None:
    env = _clean_git_env()
    subprocess.run(["git", "init", "-b", branch, str(repo_dir)], check=True, capture_output=True, env=env)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "test@example.com"], check=True, env=env)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test"], check=True, env=env)
    (repo_dir / "README.md").write_text("# demo\n")
    if with_worktree_marker:
        (repo_dir / "scripts").mkdir(exist_ok=True)
        (repo_dir / "scripts" / "worktree-new.sh").write_text("#!/usr/bin/env bash\n")
    subprocess.run(["git", "-C", str(repo_dir), "add", "."], check=True, env=env)
    subprocess.run(
        ["git", "-C", str(repo_dir), "commit", "-m", "chore: init"],
        check=True,
        capture_output=True,
        env=env,
    )


def _run_cli(args: list[str], *, payload: dict | str | None = None) -> subprocess.CompletedProcess[str]:
    stdin_text = json.dumps(payload) if isinstance(payload, dict) else (payload or "")
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        check=False,
        env=_clean_git_env(),
    )


def test_turn_state_enum_and_footer_parsing():
    """TurnState must expose the exact 7 closed states and parse State/Next footers strictly."""
    import agent_finish_status as afs

    assert [s.value for s in afs.TurnState] == [
        "ALIGNING",
        "PLAN_READY",
        "CODING",
        "VERIFYING",
        "BLOCKED",
        "READY_TO_SHIP",
        "SHIPPED",
    ]

    valid = afs.parse_footer("Updated router.\n\nState: CODING\nNext:  Run pytest on router tests.")
    assert valid.state is afs.TurnState.CODING
    assert valid.next_action == "Run pytest on router tests."

    missing_next = afs.parse_footer("Done.\nState: CODING")
    assert missing_next.state is afs.TurnState.CODING
    assert missing_next.next_action is None

    invalid_state = afs.parse_footer("State: ALMOST_DONE\nNext: Ship it")
    assert invalid_state.state is None

    prose_only = afs.parse_footer("All done, everything looks good!")
    assert prose_only.state is None
    assert prose_only.claims_ready_to_ship is False

    finish_gate_claim = afs.parse_footer("Ready to /ship: YES (reply /ship to land)")
    assert finish_gate_claim.claims_ready_to_ship is True


def test_hermes_pre_verify_nudges_missing_footer_and_caps_attempts(tmp_path):
    """Hermes pre_verify must nudge once when edited turn omits State/Next footer, and stop at attempt >= 1."""
    _init_git_repo(tmp_path, branch="feat/turn-gate")
    (tmp_path / "README.md").write_text("# modified\n")

    res0 = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "attempt": 0,
            "final_response": "I updated README.md and everything looks good.",
            "changed_paths": ["README.md"],
        },
    )
    assert res0.returncode == 0
    out0 = json.loads(res0.stdout)
    assert out0["action"] == "continue"
    assert "State:" in out0["message"] and "Next:" in out0["message"]
    assert "feat/turn-gate" in out0["message"]
    assert "1 dirty" in out0["message"]

    # Hard cap: attempt >= 1 never nudges again.
    res1 = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "attempt": 1,
            "final_response": "Still no footer.",
            "changed_paths": ["README.md"],
        },
    )
    assert res1.returncode == 0
    assert json.loads(res1.stdout) == {}


def test_hermes_pre_verify_reads_nested_extra_wire_payload(tmp_path):
    """Hermes shell_hooks serializes pre_verify kwargs under payload['extra']; hook must honor them."""
    _init_git_repo(tmp_path, branch="feat/hermes-wire")
    (tmp_path / "README.md").write_text("# modified\n")

    # Valid footer inside payload['extra'] at attempt=0 must pass cleanly without nudging.
    valid_res = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "tool_name": None,
            "tool_input": None,
            "session_id": "s1",
            "cwd": str(tmp_path),
            "profile": "default",
            "extra": {
                "attempt": 0,
                "final_response": "Done.\n\nState: CODING\nNext: Commit changes and run /verify.",
                "changed_paths": ["README.md"],
            },
        },
    )
    assert valid_res.returncode == 0
    assert json.loads(valid_res.stdout) == {}

    # False READY_TO_SHIP inside payload['extra'] on dirty tree must still be vetoed.
    false_ready = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "extra": {
                "attempt": 0,
                "final_response": "State: READY_TO_SHIP\nNext: Reply /ship.",
                "changed_paths": ["README.md"],
            },
        },
    )
    assert false_ready.returncode == 0
    assert json.loads(false_ready.stdout)["action"] == "continue"

    # Attempt cap inside payload['extra'] must stop nudging at attempt >= 1.
    capped_res = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "extra": {
                "attempt": 1,
                "final_response": "Still no footer.",
                "changed_paths": ["README.md"],
            },
        },
    )
    assert capped_res.returncode == 0
    assert json.loads(capped_res.stdout) == {}


def test_hermes_pre_verify_vetoes_false_ready_to_ship_and_allows_honest_states(tmp_path):
    """READY_TO_SHIP must be vetoed on a dirty tree or directly on main in a worktree repo, and allowed when clean."""
    _init_git_repo(tmp_path, branch="feat/clean-branch", with_worktree_marker=True)
    (tmp_path / "dirty.txt").write_text("uncommitted\n")

    # False READY_TO_SHIP on dirty tree -> veto.
    dirty_ready = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "attempt": 0,
            "final_response": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship",
            "changed_paths": ["dirty.txt"],
        },
    )
    assert dirty_ready.returncode == 0
    dirty_out = json.loads(dirty_ready.stdout)
    assert dirty_out["action"] == "continue"
    assert "uncommitted" in dirty_out["message"].lower()

    # Honest CODING state on dirty tree -> allowed cleanly.
    dirty_coding = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "attempt": 0,
            "final_response": "State: CODING\nNext: Commit changes and run /verify.",
            "changed_paths": ["dirty.txt"],
        },
    )
    assert dirty_coding.returncode == 0
    assert json.loads(dirty_coding.stdout) == {}

    # Clean feature branch with READY_TO_SHIP -> allowed cleanly.
    (tmp_path / "dirty.txt").unlink()
    clean_ready = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "attempt": 0,
            "final_response": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship to land.",
            "changed_paths": ["README.md"],
        },
    )
    assert clean_ready.returncode == 0
    assert json.loads(clean_ready.stdout) == {}

    # Clean main branch in a worktree-enforced repo claiming READY_TO_SHIP -> veto.
    main_repo = tmp_path / "main-repo"
    main_repo.mkdir()
    _init_git_repo(main_repo, branch="main", with_worktree_marker=True)
    main_ready = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(main_repo),
            "attempt": 0,
            "final_response": "State: READY_TO_SHIP\nNext: Reply /ship.",
            "changed_paths": ["README.md"],
        },
    )
    assert main_ready.returncode == 0
    main_out = json.loads(main_ready.stdout)
    assert main_out["action"] == "continue"
    assert "main" in main_out["message"]


def test_hermes_pre_verify_fails_open_on_non_git_dir_or_bad_json(tmp_path):
    """Non-git directories and malformed stdin must pass through without wedging turn completion."""
    non_git = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "attempt": 0,
            "final_response": "Edited a scratch note.",
            "changed_paths": ["note.txt"],
        },
    )
    assert non_git.returncode == 0
    assert json.loads(non_git.stdout) == {}

    bad_json = _run_cli(["--hermes-pre-verify"], payload="{not json")
    assert bad_json.returncode == 0
    assert json.loads(bad_json.stdout) == {}


def test_pi_check_enforces_post_edit_verification_and_allows_pure_qa(tmp_path):
    """--pi-check must catch unverified READY_TO_SHIP after edits, stay silent on pure Q&A, and return a status_line."""
    _init_git_repo(tmp_path, branch="feat/pi-check")

    # Pure Q&A without edits or READY_TO_SHIP claim -> ok=True even without footer.
    qa = _run_cli(
        ["--pi-check"],
        payload={"cwd": str(tmp_path), "text": "The default port is 3001.", "edited": False, "verify_passed": False},
    )
    assert qa.returncode == 0
    qa_out = json.loads(qa.stdout)
    assert qa_out["ok"] is True
    assert qa_out["nudge_reason"] == ""
    assert "feat/pi-check" in qa_out["status_line"]

    # Claiming READY_TO_SHIP after edits without verify_passed -> veto.
    unverified = _run_cli(
        ["--pi-check"],
        payload={
            "cwd": str(tmp_path),
            "text": "State: READY_TO_SHIP\nNext: Reply /ship.",
            "edited": True,
            "verify_passed": False,
        },
    )
    assert unverified.returncode == 0
    unv_out = json.loads(unverified.stdout)
    assert unv_out["ok"] is False
    assert "verify" in unv_out["nudge_reason"].lower()

    # Clean branch + verify_passed + valid READY_TO_SHIP -> ok=True.
    verified = _run_cli(
        ["--pi-check"],
        payload={
            "cwd": str(tmp_path),
            "text": "State: READY_TO_SHIP\nNext: Reply /ship.",
            "edited": True,
            "verify_passed": True,
        },
    )
    assert verified.returncode == 0
    ver_out = json.loads(verified.stdout)
    assert ver_out["ok"] is True
    assert "VERIFIED" in ver_out["status_line"]


def test_status_cli_prints_branch_tree_and_suggested_footer(tmp_path):
    """--status must print machine-verified branch, tree cleanliness, and suggested State/Next lines."""
    _init_git_repo(tmp_path, branch="feat/status-check")
    (tmp_path / "new.py").write_text("x = 1\n")

    res = _run_cli(["--status", "--cwd", str(tmp_path)])
    assert res.returncode == 0
    assert "Branch: feat/status-check" in res.stdout
    assert "Tree:   1 dirty" in res.stdout
    assert "State:  CODING" in res.stdout


@pytest.mark.parametrize(
    "required_token",
    [
        "__piFinishGateRegistered",
        "before_agent_start",
        "tool_execution_end",
        "agent_before_settle",
        "setStatus",
        "agent_finish_status.py",
        "READY_TO_SHIP",
    ],
)
def test_pi_finish_gate_extension_wires_lifecycle_hooks(required_token):
    """Repo .pi/extensions/finish-gate.ts must exist and wire deduplicated lifecycle hooks + status bar."""
    assert PI_EXT_PATH.is_file(), "Missing .pi/extensions/finish-gate.ts"
    text = PI_EXT_PATH.read_text()
    assert required_token in text


def test_pi_finish_gate_extension_runtime_behavior(tmp_path):
    """Execute .pi/extensions/finish-gate.ts in Node 24 to verify dedup, nudging, cap=1, and verify tracking."""
    import shutil

    node_bin = shutil.which("node")
    assert node_bin, "node binary must be available to test .pi/extensions/finish-gate.ts"

    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir, branch="feat/ext-runtime")
    harness = tmp_path / "run_ext.mjs"
    harness.write_text(
        f"""
import assert from 'node:assert/strict';
import registerFinishGate from {json.dumps(PI_EXT_PATH.as_uri())};

const handlers = new Map();
const pi = {{
    on(event, fn) {{
        const list = handlers.get(event) ?? [];
        list.push(fn);
        handlers.set(event, list);
    }},
}};

registerFinishGate(pi);
registerFinishGate(pi);
assert.equal(handlers.get('agent_before_settle').length, 1, 'must deduplicate registration');

const statuses = [];
const ctx = {{ cwd: {json.dumps(str(repo_dir))}, ui: {{ setStatus: (_k, v) => statuses.push(v) }} }};

const [beforeStart] = handlers.get('before_agent_start');
const [toolStart] = handlers.get('tool_execution_start');
const [toolEnd] = handlers.get('tool_execution_end');
const [beforeSettle] = handlers.get('agent_before_settle');

const augmented = beforeStart({{ messageType: 'user', systemPrompt: 'Base prompt' }}, ctx);
assert.ok(augmented.systemPrompt.includes('READY_TO_SHIP'));
assert.ok(!augmented.systemPrompt.includes('communication.md'));

assert.equal(
    beforeStart({{ messageType: 'user', systemPrompt: 'Has READY_TO_SHIP already' }}, ctx),
    undefined,
);

// Simulate an edit without verify, followed by reply omitting footer -> nudge once, then cap at 1.
toolEnd({{ toolName: 'edit', toolCallId: 'c1', isError: false }}, ctx);
const settle1 = beforeSettle({{
    outcome: 'completed',
    context: {{ contextMessages: [{{ role: 'assistant', content: 'Edited the file.' }}] }},
}}, ctx);
assert.equal(settle1.continue, true);
assert.equal(settle1.entries[0].display, false);
assert.ok(settle1.entries[0].content.includes('State:'));

const settle2 = beforeSettle({{
    outcome: 'completed',
    context: {{ contextMessages: [{{ role: 'assistant', content: 'Still no footer.' }}] }},
}}, ctx);
assert.equal(settle2, undefined, 'must cap nudges at 1 per user turn');

// New user turn: edit, run verify.sh --fast cleanly, report READY_TO_SHIP on clean branch -> allowed.
beforeStart({{ messageType: 'user', systemPrompt: 'Has READY_TO_SHIP' }}, ctx);
toolEnd({{ toolName: 'write', toolCallId: 'c2', isError: false }}, ctx);
toolStart({{ toolName: 'bash', toolCallId: 'c3', args: {{ command: './.agents/skills/verify/scripts/verify.sh --fast' }} }}, ctx);
toolEnd({{ toolName: 'bash', toolCallId: 'c3', isError: false }}, ctx);
const settleVerified = beforeSettle({{
    outcome: 'completed',
    context: {{ contextMessages: [{{ role: 'assistant', content: 'State: READY_TO_SHIP\\nNext: Reply /ship.' }}] }},
}}, ctx);
assert.equal(settleVerified, undefined);
assert.ok(statuses.some((s) => s.includes('VERIFIED')), `expected VERIFIED status in ${{JSON.stringify(statuses)}}`);
console.log('OK');
""",
    )

    res = subprocess.run(["node", str(harness)], capture_output=True, text=True, check=False, env=_clean_git_env())
    assert res.returncode == 0, f"Node extension test failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}"
    assert "OK" in res.stdout


def test_verified_dirty_branch_may_report_ready_to_ship():
    """Green gates plus uncommitted work IS READY_TO_SHIP; only approval is missing.

    The veto is for work nobody has verified since the last edit. Pushing that case to
    `VERIFYING` misreports it: nothing is running, and the branch is done.
    """
    sys.path.insert(0, str(REPO_ROOT / "apps" / "engine"))
    import agent_finish_status as afs

    dirty = afs.GitState(in_git_repo=True, branch="fix/demo", dirty_count=2, uses_worktree_workflow=True)
    text = "State: READY_TO_SHIP\nNext: Reply ship to commit."

    unverified = afs.evaluate_turn(dirty, text, edited=True, verify_passed=False, require_verify_on_ready=True)
    assert unverified.ok is False
    assert "uncommitted" in unverified.nudge_reason

    verified = afs.evaluate_turn(dirty, text, edited=True, verify_passed=True, require_verify_on_ready=True)
    assert verified.ok is True, verified.nudge_reason
    assert "VERIFIED" in verified.status_line


def test_hermes_pre_verify_honors_verify_passed_and_status_never_suggests_idle_verifying(tmp_path):
    """Hermes pre_verify allows dirty READY_TO_SHIP when verify_passed=True, and --status never emits idle VERIFYING."""
    _init_git_repo(tmp_path, branch="feat/verified-dirty", with_worktree_marker=True)

    # Clean feature branch --status must never suggest VERIFYING while idle.
    clean_status = _run_cli(["--status", "--cwd", str(tmp_path)])
    assert clean_status.returncode == 0
    assert "State:  VERIFYING" not in clean_status.stdout

    # Dirty branch + verify_passed=True in Hermes payload -> allowed cleanly.
    (tmp_path / "dirty.txt").write_text("verified edit\n")
    verified_res = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "extra": {
                "attempt": 0,
                "final_response": "Ready to /ship: YES\nState: READY_TO_SHIP\nNext: Reply /ship to land.",
                "changed_paths": ["dirty.txt"],
                "verify_passed": True,
            },
        },
    )
    assert verified_res.returncode == 0
    assert json.loads(verified_res.stdout) == {}


def test_hermes_pre_verify_absent_changed_paths_defaults_pure_qa(tmp_path):
    """Missing changed_paths in Hermes pre_verify payload must not force edited=True on pure Q&A."""
    _init_git_repo(tmp_path, branch="feat/qa-default", with_worktree_marker=True)
    res = _run_cli(
        ["--hermes-pre-verify"],
        payload={
            "hook_event_name": "pre_verify",
            "cwd": str(tmp_path),
            "extra": {
                "attempt": 0,
                "final_response": "The config lives in packages/config/models.json.",
            },
        },
    )
    assert res.returncode == 0
    assert json.loads(res.stdout) == {}


def test_pi_finish_gate_rejects_cat_or_hotspots_and_invalidates_after_formatter(tmp_path):
    """cat verify.sh and verify.sh --hotspots do not verify; ruff format invalidates verifyPassedThisTurn."""
    import shutil

    assert shutil.which("node")
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir, branch="feat/verify-tight")
    harness = tmp_path / "run_verify_tight.mjs"
    harness.write_text(
        f"""
import assert from 'node:assert/strict';
import registerFinishGate from {json.dumps(PI_EXT_PATH.as_uri())};

const handlers = new Map();
const pi = {{
    on(event, fn) {{
        const list = handlers.get(event) ?? [];
        list.push(fn);
        handlers.set(event, list);
    }},
}};
registerFinishGate(pi);
const ctx = {{ cwd: {json.dumps(str(repo_dir))}, ui: {{ setStatus: () => {{}} }} }};
const [beforeStart] = handlers.get('before_agent_start');
const [toolStart] = handlers.get('tool_execution_start');
const [toolEnd] = handlers.get('tool_execution_end');
const [beforeSettle] = handlers.get('agent_before_settle');

// cat verify.sh and verify.sh --hotspots must NOT allow READY_TO_SHIP after an edit.
beforeStart({{ messageType: 'user', systemPrompt: 'Has READY_TO_SHIP' }}, ctx);
toolEnd({{ toolName: 'edit', toolCallId: 'e1', isError: false }}, ctx);
toolStart({{ toolName: 'bash', toolCallId: 'b1', args: {{ command: 'cat .agents/skills/verify/scripts/verify.sh' }} }}, ctx);
toolEnd({{ toolName: 'bash', toolCallId: 'b1', isError: false }}, ctx);
toolStart({{ toolName: 'bash', toolCallId: 'b2', args: {{ command: './.agents/skills/verify/scripts/verify.sh --hotspots' }} }}, ctx);
toolEnd({{ toolName: 'bash', toolCallId: 'b2', isError: false }}, ctx);
const res1 = beforeSettle({{
    outcome: 'completed',
    context: {{ contextMessages: [{{ role: 'assistant', content: 'State: READY_TO_SHIP\\nNext: Reply /ship.' }}] }},
}}, ctx);
assert.equal(res1.continue, true, 'cat verify.sh and --hotspots must not pass verify');

// Real verify.sh followed by ruff format invalidates verifyPassedThisTurn.
beforeStart({{ messageType: 'user', systemPrompt: 'Has READY_TO_SHIP' }}, ctx);
toolEnd({{ toolName: 'edit', toolCallId: 'e2', isError: false }}, ctx);
toolStart({{ toolName: 'bash', toolCallId: 'b3', args: {{ command: './.agents/skills/verify/scripts/verify.sh --fast' }} }}, ctx);
toolEnd({{ toolName: 'bash', toolCallId: 'b3', isError: false }}, ctx);
toolStart({{ toolName: 'bash', toolCallId: 'b4', args: {{ command: 'ruff format apps/engine/main.py' }} }}, ctx);
toolEnd({{ toolName: 'bash', toolCallId: 'b4', isError: false }}, ctx);
const res2 = beforeSettle({{
    outcome: 'completed',
    context: {{ contextMessages: [{{ role: 'assistant', content: 'State: READY_TO_SHIP\\nNext: Reply /ship.' }}] }},
}}, ctx);
assert.equal(res2.continue, true, 'ruff format after verify must invalidate verifyPassedThisTurn');
console.log('OK');
""",
    )
    res = subprocess.run(["node", str(harness)], capture_output=True, text=True, check=False, env=_clean_git_env())
    assert res.returncode == 0, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}"


def test_pi_finish_gate_yields_when_forma_act_first_is_active(tmp_path):
    """When Forma Act-First owns turn-end receipts, finish-gate skips prompt injection and nudging."""
    import shutil

    assert shutil.which("node")
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir, branch="feat/forma-yield")
    harness = tmp_path / "run_forma_yield.mjs"
    harness.write_text(
        f"""
import assert from 'node:assert/strict';
import registerFinishGate from {json.dumps(PI_EXT_PATH.as_uri())};

globalThis.__formaPiActFirstMode = true;
const handlers = new Map();
const pi = {{
    on(event, fn) {{
        const list = handlers.get(event) ?? [];
        list.push(fn);
        handlers.set(event, list);
    }},
}};
registerFinishGate(pi);
const statuses = [];
const ctx = {{ cwd: {json.dumps(str(repo_dir))}, ui: {{ setStatus: (_k, v) => statuses.push(v) }} }};
const [beforeStart] = handlers.get('before_agent_start');
const [toolEnd] = handlers.get('tool_execution_end');
const [beforeSettle] = handlers.get('agent_before_settle');

assert.equal(beforeStart({{ messageType: 'user', systemPrompt: 'Base prompt' }}, ctx), undefined);
toolEnd({{ toolName: 'edit', toolCallId: 'e1', isError: false }}, ctx);
const settled = beforeSettle({{
    outcome: 'completed',
    context: {{ contextMessages: [{{ role: 'assistant', content: 'Fixed bug.\\npytest 5/5 pass' }}] }},
}}, ctx);
assert.equal(settled, undefined, 'must yield settle nudge when Forma Act-First is active');
assert.ok(statuses.length > 0, 'must still keep status bar updated');
console.log('OK');
""",
    )
    res = subprocess.run(["node", str(harness)], capture_output=True, text=True, check=False, env=_clean_git_env())
    assert res.returncode == 0, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}"
    assert "OK" in res.stdout
