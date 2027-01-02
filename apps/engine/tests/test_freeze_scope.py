"""Hermetic TDD tests for /freeze directory edit-lock gate and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import agent_pre_tool_gate
import gate_policies

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_freeze_inactive_allows_normal_edits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BENCH_FREEZE_PATHS", raising=False)
    monkeypatch.setenv("BENCH_FREEZE_FILE", str(tmp_path / "missing-freeze.json"))

    assert gate_policies.evaluate_file_targets(["apps/web/src/app.tsx"]) == ("allow", "")
    assert gate_policies.evaluate_file_targets(["apps/engine/foo.py"]) == ("allow", "")


def test_freeze_env_var_enforces_segment_safe_prefix_and_preserves_redline_and_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BENCH_FREEZE_FILE", str(tmp_path / "missing-freeze.json"))
    monkeypatch.setenv("BENCH_FREEZE_PATHS", "apps/web/src/routes,apps/engine/gate_policies.py")

    assert gate_policies.evaluate_file_targets(["apps/web/src/routes/index.tsx"]) == ("allow", "")
    assert gate_policies.evaluate_file_targets(["apps/web/src/routes/nested/page.tsx"]) == ("allow", "")

    # Segment-safe: sibling prefix must be denied.
    decision, reason = gate_policies.evaluate_file_targets(["apps/web/src/routes2/index.tsx"])
    assert decision == "deny"
    assert "Edit Freeze Gate" in reason

    # Unrelated directory denied.
    decision, reason = gate_policies.evaluate_file_targets(["apps/engine/core/config.py"])
    assert decision == "deny"
    assert "Edit Freeze Gate" in reason

    # Red-Line inside allowed scope still requires ask.
    decision, _ = gate_policies.evaluate_file_targets(["apps/engine/gate_policies.py"])
    assert decision == "ask"

    # .env inside allowed scope still denied by Secret Protection Gate.
    decision, reason = gate_policies.evaluate_file_targets(["apps/web/src/routes/.env"])
    assert decision == "deny"
    assert "Secret Protection Gate" in reason

    # evaluate_file_edit stays pure so ship_preflight / verify --check-files are unaffected.
    assert gate_policies.evaluate_file_edit("apps/engine/core/config.py") == ("allow", "")


def test_freeze_file_handles_absolute_paths_self_protection_and_shell_mutations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BENCH_FREEZE_PATHS", raising=False)
    freeze_file = tmp_path / ".scratch" / "freeze.json"
    freeze_file.parent.mkdir(parents=True)
    freeze_file.write_text(json.dumps({"paths": ["apps/web/src/"], "reason": "ui refactor"}), encoding="utf-8")
    monkeypatch.setenv("BENCH_FREEZE_FILE", str(freeze_file))

    # Relative and repo-absolute paths inside freeze pass.
    assert gate_policies.evaluate_file_targets(["apps/web/src/app.tsx"]) == ("allow", "")
    abs_inside = str(REPO_ROOT / "apps/web/src/app.tsx")
    assert gate_policies.evaluate_file_targets([abs_inside]) == ("allow", "")

    # Repo-absolute path outside freeze is denied.
    abs_outside = str(REPO_ROOT / "apps/engine/core/config.py")
    assert gate_policies.evaluate_file_targets([abs_outside])[0] == "deny"

    # Shell write mutations inherit freeze gate via agent_pre_tool_gate.
    assert agent_pre_tool_gate.evaluate_command("echo x > apps/web/src/tmp.txt")[0] == "allow"
    assert agent_pre_tool_gate.evaluate_command("echo x > apps/engine/tmp.py")[0] == "deny"

    # Modifying or deleting the freeze config itself requires explicit user approval (ask).
    assert gate_policies.evaluate_file_targets([".scratch/freeze.json"])[0] == "ask"
    assert gate_policies.evaluate_file_targets([str(freeze_file)])[0] == "ask"
    assert agent_pre_tool_gate.evaluate_command("rm -f .scratch/freeze.json")[0] == "ask"
    assert (
        agent_pre_tool_gate.evaluate_command(
            "python3 apps/engine/gate_policies.py --freeze-json apps/engine > .scratch/freeze.json"
        )[0]
        == "ask"
    )
    assert agent_pre_tool_gate.evaluate_command("python3 apps/engine/gate_policies.py --freeze-status")[0] == "allow"

    # Symlinks cannot escape freeze scope (creation asks; dereference resolves to real target).
    assert agent_pre_tool_gate.evaluate_command("ln -s ../../../.scratch/freeze.json apps/web/src/pwn.json")[0] == "ask"
    allowed_dir = tmp_path / "apps" / "web" / "src"
    allowed_dir.mkdir(parents=True)
    outside_target = tmp_path / "apps" / "engine" / "secret.py"
    outside_target.parent.mkdir(parents=True)
    outside_target.write_text("# outside\n", encoding="utf-8")
    escape_link = allowed_dir / "escape.py"
    escape_link.symlink_to(outside_target)
    freeze_link = allowed_dir / "pwn.json"
    freeze_link.symlink_to(freeze_file)
    assert gate_policies.evaluate_file_targets([str(escape_link)])[0] == "deny"
    assert gate_policies.evaluate_file_targets([str(freeze_link)])[0] == "ask"

    # Dot-directories work cleanly without losing their leading dot; symlinks out of .pi/skills are denied.
    monkeypatch.setenv("BENCH_FREEZE_PATHS", ".agents/skills")
    assert gate_policies.evaluate_file_targets([".agents/skills/freeze/SKILL.md"]) == ("allow", "")
    assert gate_policies.evaluate_file_targets(["./.agents/skills/freeze/SKILL.md"]) == ("allow", "")
    assert gate_policies.evaluate_file_targets(["agents/skills/freeze/SKILL.md"])[0] == "deny"

    monkeypatch.setenv("BENCH_FREEZE_PATHS", ".pi/skills")
    assert gate_policies.evaluate_file_targets([str(REPO_ROOT / ".pi/skills/freeze/SKILL.md")])[0] == "deny"


@pytest.mark.parametrize(
    "payload",
    [
        "{not json",
        json.dumps({"paths": []}),
        json.dumps({"paths": ["../escape"]}),
        json.dumps({"paths": ["/abs/path"]}),
        json.dumps({"paths": ["."]}),
        json.dumps({"paths": "apps/web"}),
    ],
)
def test_freeze_file_fails_closed_on_malformed_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: str
) -> None:
    monkeypatch.delenv("BENCH_FREEZE_PATHS", raising=False)
    freeze_file = tmp_path / ".scratch" / "freeze.json"
    freeze_file.parent.mkdir(parents=True)
    freeze_file.write_text(payload, encoding="utf-8")
    monkeypatch.setenv("BENCH_FREEZE_FILE", str(freeze_file))

    decision, reason = gate_policies.evaluate_file_targets(["apps/web/src/app.tsx"])
    assert decision == "deny"
    assert "failed closed" in reason.lower()


def test_freeze_cli_json_and_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BENCH_FREEZE_PATHS", raising=False)
    freeze_file = tmp_path / ".scratch" / "freeze.json"
    monkeypatch.setenv("BENCH_FREEZE_FILE", str(freeze_file))

    rc, out = gate_policies._run_freeze_cli(["--freeze-json", "apps/web/src/", "--reason", "narrow debug"])
    assert rc == 0
    data = json.loads(out)
    assert data["paths"] == ["apps/web/src"]
    assert data["reason"] == "narrow debug"

    freeze_file.parent.mkdir(parents=True, exist_ok=True)
    freeze_file.write_text(out, encoding="utf-8")

    rc, status_out = gate_policies._run_freeze_cli(["--freeze-status"])
    assert rc == 0
    assert "ACTIVE" in status_out
    assert "apps/web/src" in status_out

    # Rejects traversal paths cleanly.
    rc_bad, _ = gate_policies._run_freeze_cli(["--freeze-json", "../outside"])
    assert rc_bad == 2

    # Malformed explicit --freeze-file returns exit 1 cleanly instead of raising.
    bad_file = tmp_path / ".scratch" / "bad-freeze.json"
    bad_file.write_text("{not json", encoding="utf-8")
    rc_malformed, _ = gate_policies._run_freeze_cli(["--freeze-file", str(bad_file), "--freeze-status"])
    assert rc_malformed == 1

    freeze_file.unlink()
    rc_off, off_out = gate_policies._run_freeze_cli(["--freeze-status"])
    assert rc_off == 0
    assert "INACTIVE" in off_out
