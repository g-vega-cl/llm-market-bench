"""Hermetic tests for hardened PreToolUse wrapper, dotenv, destructive git, and merge/deploy rules."""

import io
import json
from pathlib import Path

from agent_pre_tool_gate import evaluate_command, main

REPO_ROOT = Path(__file__).resolve().parents[3]
PI_EXTENSION = REPO_ROOT / ".pi" / "extensions" / "bench-gate.ts"


def _run_gate_main(monkeypatch, capsys, payload_obj: dict | str) -> dict:
    raw = payload_obj if isinstance(payload_obj, str) else json.dumps(payload_obj)
    monkeypatch.setattr("sys.stdin", io.StringIO(raw))
    main()
    captured = capsys.readouterr()
    return json.loads(captured.out)


def test_blocks_destructive_git_asks_merge_deploy_and_denies_dotenv_reads(monkeypatch, capsys):
    """Destructive git commands deny, merge/deploy commands ask, and read tools deny raw .env paths."""
    for denied in (
        "git reset --hard HEAD~1",
        "git -C .worktrees/x reset --hard",
        "git checkout -- .",
        "git checkout main -- apps/engine/main.py",
        "git clean -fd",
        "git clean --force -x",
        "git restore apps/engine/main.py",
        "git stash drop",
        "git stash clear",
    ):
        decision, reason = evaluate_command(denied)
        assert decision == "deny", f"Expected deny for {denied!r}, got {decision} ({reason})"

    for asked in (
        "gh pr merge 42",
        "gh -R owner/repo pr merge 42",
        "gh --repo owner/repo pr merge 42",
        "gh pr -R owner/repo merge 42",
        "gh pr --repo=owner/repo merge 42",
        "gh api -X PUT repos/org/repo/pulls/42/merge",
        "gh -R owner/repo api -X PUT repos/owner/repo/pulls/42/merge",
        "./docker/archive/deploy_secondary.sh cv-minipc@minipc",
        "bash docker/archive/deploy_secondary.sh cv-minipc@minipc",
    ):
        decision, reason = evaluate_command(asked)
        assert decision == "ask", f"Expected ask for {asked!r}, got {decision} ({reason})"

    for allowed in (
        "git reset --soft HEAD~1",
        "git checkout -b feat/new",
        "git clean -n",
        "git clean --dry-run",
        "git stash list",
        "git stash push -m wip",
        "gh pr view 42",
        "gh --repo owner/merge-repo pr view 42",
        "gh pr view 42 --json mergeable",
        "gh api repos/org/repo/pulls/42",
        "echo deploy_secondary.sh",
        "git diff -- .env.example",
    ):
        decision, reason = evaluate_command(allowed)
        assert decision == "allow", f"Expected allow for {allowed!r}, got {decision} ({reason})"

    for payload, expected in (
        ({"toolCall": {"name": "read_file", "args": {"Path": "/repo/apps/engine/.env"}}}, "deny"),
        ({"tool_name": "read", "input": {"path": ".env.local"}}, "deny"),
        ({"tool_name": "view_file", "args": {"file_path": "/repo/.env.production"}}, "deny"),
        ({"toolCall": {"name": "read_file", "args": {"Path": "/repo/apps/engine/.env.example"}}}, "allow"),
        ({"tool_name": "read", "input": {"path": "apps/engine/main.py"}}, "allow"),
        ({"tool_name": "read_file", "args": {}}, "deny"),
    ):
        res = _run_gate_main(monkeypatch, capsys, payload)
        assert res["decision"] == expected, f"Expected {expected} for {payload!r}, got {res}"


def test_blocks_wrapper_prefixes_extra_dotenv_readers_and_python_dotenv_read():
    """sudo/nice/ionice/timeout/stdbuf/setsid/xargs wrappers, extra readers, and python -c .env reads deny."""
    for denied in (
        "sudo --user root cat .env",
        "sudo --user=root git push --force origin main",
        "sudo --group wheel --chdir /tmp cat .env",
        "sudo --command-timeout 5 git push --force origin main",
        "sudo --preserve-env=HOME cat .env",
        "sudo --preserve-env cat .env",
        "sudo cat .env",
        "sudo -u root cat apps/engine/.env",
        "nice -n 10 git push --force origin main",
        "ionice -c 2 -n 7 cat .env",
        "timeout 5 git push --force origin main",
        "timeout -k 2 10s cat .env",
        "stdbuf -o0 cat .env",
        "setsid git add -A",
        "xargs -n 1 cat .env",
        "base64 .env",
        "strings apps/engine/.env",
        "xxd .env",
        "nl .env",
        "tac .env",
        "sort .env",
        "cut -d= -f1 .env",
        "diff .env .env.example",
        "python3 -c \"print(open('.env').read())\"",
        "python3 -c \"print(open('apps/engine/.env.local').read())\"",
        "python3 -c \"from pathlib import Path; print(Path('.env').read_text())\"",
    ):
        decision, reason = evaluate_command(denied)
        assert decision == "deny", f"Expected deny for {denied!r}, got {decision} ({reason})"

    for allowed in (
        "timeout 5 git status --short",
        "base64 apps/engine/.env.example",
        "python3 -c \"print(open('.env.example').read())\"",
        "python3 -c \"print('hello')\"",
    ):
        decision, reason = evaluate_command(allowed)
        assert decision == "allow", f"Expected allow for {allowed!r}, got {decision} ({reason})"


def test_hardened_destructive_git_and_merge_deploy_rules():
    """Hardened checkout/switch/stash/branch-D deny; restore --staged and gh api --jq .mergeable allow."""
    for denied in (
        "git checkout .",
        "git checkout ./",
        "git checkout HEAD apps/engine/main.py",
        "git checkout -f main",
        "git switch -f main",
        "git switch --discard-changes main",
        "git stash -q drop",
        "git stash -q clear",
        "git branch -D feat/old",
        "git branch -Df feat/old",
        "git branch -df feat/old",
        "git branch -fd feat/old",
        "git branch -d -f feat/old",
        "git branch --delete --force feat/old",
        "git branch --force -d feat/old",
    ):
        decision, reason = evaluate_command(denied)
        assert decision == "deny", f"Expected deny for {denied!r}, got {decision} ({reason})"

    for asked in (
        "source docker/archive/deploy_secondary.sh cv-minipc@minipc",
        ". docker/archive/deploy_secondary.sh cv-minipc@minipc",
        "gh api --cache 60s repos/org/repo/pulls/42/merge",
        "gh api -p corsair repos/org/repo/pulls/42/merge",
        "gh api --preview corsair repos/org/repo/pulls/42/merge",
        "gh api --hostname github.com repos/org/repo/pulls/42/merge",
        "gh api --unknown-flag val repos/org/repo/pulls/42/merge",
    ):
        decision, reason = evaluate_command(asked)
        assert decision == "ask", f"Expected ask for {asked!r}, got {decision} ({reason})"

    for allowed in (
        "git restore --staged apps/engine/main.py",
        "git branch -d feat/merged",
        "git branch -d -- -f-branch",
        "git switch feat/new",
        "git checkout main",
        "gh api repos/org/repo/pulls/42 --jq .mergeable",
        "gh api repos/org/repo/pulls/42 --jq '{mergeable: .mergeable}'",
        "gh api --cache 60s repos/org/repo/pulls/42 --jq .mergeable",
        "gh api -p corsair repos/org/repo/pulls/42 --jq .mergeable",
    ):
        decision, reason = evaluate_command(allowed)
        assert decision == "allow", f"Expected allow for {allowed!r}, got {decision} ({reason})"

    ext_text = PI_EXTENSION.read_text()
    assert "Merge & Edge Deploy Gate" in ext_text


def test_blocks_blanket_git_add_pathspecs_and_wildcards():
    """git add pathspecs like :/, *, **, :(top), and normalized ./ variants must be denied."""
    for denied in (
        "git add :/",
        "git add :/.",
        "git add :/*",
        "git add ':(top)'",
        "git add ':(top).'",
        "git add ':(top)/'",
        "git add ':(glob)*'",
        "git add ':(glob)**'",
        "git add '*'",
        "git add '**'",
        "git add ./*",
        "git add ../*",
        "git add ././",
        "git add ../..",
        "git add /",
        "git add -- :/",
        "git add -- '*'",
        "git stage -A",
        "git stage .",
        "git stage -u",
        "git add ':!README.md'",
        "git add ':^README.md'",
        "git add ':(exclude)README.md'",
        "git add ':(top,exclude)README.md'",
    ):
        decision, reason = evaluate_command(denied)
        assert decision == "deny", f"Expected deny for {denied!r}, got {decision} ({reason})"
        assert "Targeted Git Staging" in reason

    for allowed in (
        "git add apps/engine/agent_pre_tool_gate.py",
        "git add :/apps/engine/agent_pre_tool_gate.py",
        "git add ':(top)apps/engine/secret_scanner.py'",
        "git add .agents/hooks.json",
    ):
        decision, reason = evaluate_command(allowed)
        assert decision == "allow", f"Expected allow for {allowed!r}, got {decision} ({reason})"
