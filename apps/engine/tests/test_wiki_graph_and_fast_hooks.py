"""Hermetic tests for fast pre-commit hooks, QMD MCP parity, and on-demand reverse code-to-wiki graph."""

import json
from pathlib import Path

import wiki_lint

REPO_ROOT = Path(__file__).resolve().parents[3]
PRE_COMMIT = REPO_ROOT / ".husky" / "pre-commit"
ROOT_MCP = REPO_ROOT / ".mcp.json"


def test_pre_commit_excludes_slow_llm_and_gpu_embedding():
    """Pre-commit must finish deterministically in seconds without auto-wiki LLM calls or GPU qmd embed."""
    text = PRE_COMMIT.read_text()
    assert "auto-wiki.sh" not in text, "pre-commit must not invoke blocking scripts/auto-wiki.sh"
    assert "auto_wiki.py" not in text, "pre-commit must not invoke blocking auto_wiki.py"
    assert "qmd embed" not in text, "pre-commit must not run GPU qmd embed synchronously"
    assert "secret_scanner.py" in text
    assert "wiki_lint.py" in text


def test_root_mcp_registers_qmd_and_context7_and_retires_knowledge_rag():
    """Root .mcp.json and .pi/mcp.json must expose qmd + context7, retire knowledge-rag, and wire .agents/plugins/context7."""
    data = json.loads(ROOT_MCP.read_text())
    servers = data.get("mcpServers", {})
    assert "qmd" in servers, "Root .mcp.json must register the qmd MCP server"
    assert "context7" in servers, "Root .mcp.json must register context7 MCP server"
    assert "knowledge-rag" not in servers, "knowledge-rag must be retired from .mcp.json"
    qmd_args = " ".join(servers["qmd"].get("args", []))
    assert "nvm use 24" in qmd_args and "qmd mcp" in qmd_args
    ctx7_args = " ".join(servers["context7"].get("args", []))
    assert "@upstash/context7-mcp@4.9.3" in ctx7_args

    pi_mcp = json.loads((REPO_ROOT / ".pi" / "mcp.json").read_text())
    pi_servers = pi_mcp.get("mcpServers", {})
    assert set(pi_servers) == set(servers), ".pi/mcp.json must match .mcp.json server keys"
    for name in ("qmd", "context7"):
        assert pi_servers[name]["command"] == servers[name]["command"]
        assert pi_servers[name]["args"] == servers[name]["args"]

    assert not (REPO_ROOT / "packages" / "mcp-knowledge-rag").exists(), "packages/mcp-knowledge-rag must be retired"
    assert not (REPO_ROOT / ".ai" / "mcp" / "mcp.json").exists(), ".ai/mcp/mcp.json must be removed"

    plugin_dir = REPO_ROOT / ".agents" / "plugins" / "context7"
    assert (plugin_dir / "plugin.json").is_file()
    assert (plugin_dir / "mcp_config.json").is_file()
    assert not (plugin_dir / "hooks.json").exists(), "context7 plugin must not define hooks.json"
    assert "@upstash/context7-mcp@4.9.3" in (plugin_dir / "mcp_config.json").read_text()


def test_pi_reviewer_profile_and_models_stay_in_sync():
    """Pi reviewer agent profile must be read-only, diff-scoped, 3-class decidable, and reviewer-profiles.json must use active model IDs."""
    reviewer_md = REPO_ROOT / ".pi" / "agents" / "reviewer.md"
    assert reviewer_md.exists(), ".pi/agents/reviewer.md must exist for Pi Tier 7 reviews"
    md_text = reviewer_md.read_text()
    assert "tools: read, bash" in md_text
    assert "\nmodel:" not in md_text, "Pi reviewer must inherit session model (e.g. auto) unless overridden"
    for token in ("BLOCKING", "NON-BLOCKING", "OUT-OF-SCOPE", "SIMPLER DESIGN"):
        assert token in md_text, f"reviewer.md must define {token}"
    assert "diff" in md_text.lower() and "call" in md_text.lower(), (
        "reviewer.md must scope remit to the diff and direct callers/callees"
    )

    profiles = json.loads((REPO_ROOT / ".agents" / "reviewer-profiles.json").read_text())
    pi_models = profiles["harnesses"]["pi"]["recommendedModels"]
    hermes_models = profiles["harnesses"]["hermes"]["recommendedModels"]
    assert pi_models[0] == "auto", "Pi reviewer recommendedModels must put auto first"
    for stale in (
        "auto-go",
        "opencode-go/deepseek-v4.1-flash",
        "gemini/gemini-flash-latest",
        "nous/qwen/qwen4-max:free",
        "auto-strata-go",
    ):
        assert stale not in pi_models, f"Stale model ID {stale!r} must be removed from reviewer-profiles.json"
        assert stale not in hermes_models, f"Stale model ID {stale!r} must be removed from hermes recommendedModels"


def test_reverse_code_to_wiki_map_identifies_affected_pages():
    """wiki_lint must map modified repo paths (including top-level scripts/) back to citing wiki pages."""
    affected = wiki_lint.affected_wiki_pages(["apps/free_llm_proxy/router.py", "scripts/qmd-garden.sh"])
    assert "entities/free-llm-proxy.md" in affected.get("apps/free_llm_proxy/router.py", [])
    assert "concepts/agentic-worktree-spine.md" in affected.get("scripts/qmd-garden.sh", [])


def test_on_demand_topic_map_preserves_orphan_detection():
    """Topic map must render on demand without persisting a wiki/_meta file that masks orphans."""
    assert not (REPO_ROOT / "wiki" / "_meta").exists(), "wiki/_meta must not persist duplicate state on disk"
    rendered = wiki_lint.render_topic_map()
    assert "apps/free_llm_proxy" in rendered
    assert "[[entities/free-llm-proxy]]" in rendered

    issues = wiki_lint.lint(fix=False)
    assert issues == [], f"Expected zero wiki_lint issues, got: {issues}"


def test_qmd_garden_syncs_knowledge_db_and_guards_qmd_with_flock():
    """Background qmd-garden.sh must sync knowledge-db non-fatally and serialize qmd update under flock."""
    garden_sh = (REPO_ROOT / "scripts" / "qmd-garden.sh").read_text()
    assert "sync_knowledge_db.py" in garden_sh and "--no-qmd" in garden_sh
    assert "flock" in garden_sh and "llm-market-bench-git-history.lock" in garden_sh
    assert garden_sh.index("sync_knowledge_db.py") < garden_sh.index("qmd update")


def test_qmd_garden_executes_under_minimal_systemd_path_and_tolerates_sync_or_lock_failures(tmp_path):
    """Execute qmd-garden.sh with stubbed binaries to verify systemd PATH discovery and non-fatal fallbacks."""
    import os
    import shutil
    import subprocess

    fake_repo = tmp_path / "repo"
    (fake_repo / "scripts").mkdir(parents=True)
    (fake_repo / "apps" / "engine" / ".venv" / "bin").mkdir(parents=True)
    (fake_repo / "knowledge-db").mkdir()
    shutil.copy2(REPO_ROOT / "scripts" / "qmd-garden.sh", fake_repo / "scripts" / "qmd-garden.sh")
    (fake_repo / "apps" / "engine" / "sync_knowledge_db.py").write_text("# stub\n")
    (fake_repo / "apps" / "engine" / "wiki_lint.py").write_text("# stub\n")

    log_file = tmp_path / "calls.log"
    fake_home = tmp_path / "home"
    (fake_home / ".npm-global" / "bin").mkdir(parents=True)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for tool in ("awk", "git", "dirname"):
        src = shutil.which(tool)
        if src:
            os.symlink(src, fake_bin / tool)

    py_stub = fake_repo / "apps" / "engine" / ".venv" / "bin" / "python3"
    py_stub.write_text(
        f'#!/usr/bin/env bash\necho "py:$*" >> "{log_file}"\n'
        'if [[ "$*" == *"sync_knowledge_db.py"* ]]; then exit "${SYNC_EXIT:-0}"; fi\n'
    )
    py_stub.chmod(0o755)

    qmd_stub = fake_home / ".npm-global" / "bin" / "qmd"
    qmd_stub.write_text(
        f'#!/usr/bin/env bash\necho "qmd:$*" >> "{log_file}"\n'
        'if [ "$1" = "collection" ] && [ "$2" = "list" ]; then echo "wiki"; fi\n'
    )
    qmd_stub.chmod(0o755)

    flock_stub = fake_bin / "flock"
    flock_stub.write_text(f'#!/usr/bin/env bash\necho "flock:$*" >> "{log_file}"\nexit "${{FLOCK_EXIT:-0}}"\n')
    flock_stub.chmod(0o755)

    base_env = {
        "HOME": str(fake_home),
        "PATH": f"{fake_bin}:/usr/bin:/bin",
        "QMD_LOCK_FILE": str(tmp_path / "qmd.lock"),
        "SYNC_EXIT": "1",
    }
    res_ok = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "qmd-garden.sh")],
        env=base_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_ok.returncode == 0, res_ok.stderr
    calls = log_file.read_text()
    assert "sync_knowledge_db.py --no-qmd" in calls
    assert "qmd:collection add" in calls
    assert "qmd:update" in calls
    assert "qmd:embed" in calls
    assert "wiki_lint.py --quiet" in calls

    log_file.write_text("")
    res_lock_busy = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "qmd-garden.sh")],
        env={**base_env, "FLOCK_EXIT": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_lock_busy.returncode == 0, res_lock_busy.stderr
    busy_calls = log_file.read_text()
    assert "qmd:update" not in busy_calls
    assert "wiki_lint.py --quiet" in busy_calls


def test_ci_enforces_coverage_floors_mcp_rag_and_redline_guard():
    """CI workflow must enforce 70% engine / 40% web coverage, mcp-knowledge-rag tests, and Red-Line PR checks."""
    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "--cov=. --cov-config=.coveragerc" in ci_text
    assert "--cov-fail-under=70" in ci_text
    assert "--coverage" in ci_text
    assert "mcp-knowledge-rag" not in ci_text
    assert "gate_policies.py --check-files" in ci_text
    assert 'git diff --name-only "$BASE_SHA...' in ci_text
    assert "|| true" not in ci_text.split("Guard Red-Line")[1].split("Set up Python")[0]


def test_pre_commit_escalates_root_conftest_and_janitor_reports_worktrees(tmp_path):
    """Root apps/engine/conftest.py edits trigger full engine tests, and janitor warns on >2 or >3d stale worktrees."""
    import os
    import shutil
    import subprocess
    import time

    pre_commit = (REPO_ROOT / ".husky" / "pre-commit").read_text()
    assert "conftest.py|" in pre_commit or "conftest.py)" in pre_commit

    janitor = (REPO_ROOT / "scripts" / "worktree-janitor.sh").read_text()
    assert ".worktrees" in janitor and "warning" in janitor.lower()

    fake_repo = tmp_path / "repo"
    (fake_repo / "scripts").mkdir(parents=True)
    for wt in ("wt-1", "wt-2", "wt-3"):
        dirty = fake_repo / ".worktrees" / wt
        dirty.mkdir(parents=True)
        (dirty / "uncommitted.txt").write_text("keep me\n")
    shutil.copy2(REPO_ROOT / "scripts" / "worktree-janitor.sh", fake_repo / "scripts" / "worktree-janitor.sh")

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for tool in ("dirname", "find", "grep", "readlink", "tr", "wc"):
        src = shutil.which(tool)
        if src:
            os.symlink(src, fake_bin / tool)
    git_stub = fake_bin / "git"
    git_stub.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "worktree" ] && [ "$2" = "list" ]; then\n'
        f'  printf "worktree {fake_repo}/.worktrees/wt-1\\nworktree {fake_repo}/.worktrees/wt-2\\nworktree {fake_repo}/.worktrees/wt-3\\n"\n'
        "fi\n"
    )
    git_stub.chmod(0o755)

    res = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "worktree-janitor.sh")],
        env={"PATH": f"{fake_bin}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert "WARNING: 3 active .worktrees/ checkouts" in res.stdout
    for wt in ("wt-1", "wt-2", "wt-3"):
        assert (fake_repo / ".worktrees" / wt / "uncommitted.txt").read_text() == "keep me\n"

    # With 1 fresh worktree whose nested subdir has old mtime, stale dir count must be 0 (not inflated by subdirs).
    shutil.rmtree(fake_repo / ".worktrees" / "wt-2")
    shutil.rmtree(fake_repo / ".worktrees" / "wt-3")
    old_nested = fake_repo / ".worktrees" / "wt-1" / "apps"
    old_nested.mkdir()
    five_days_ago = time.time() - 5 * 86400
    os.utime(old_nested, (five_days_ago, five_days_ago))
    git_stub.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "worktree" ] && [ "$2" = "list" ]; then\n'
        f'  printf "worktree {fake_repo}/.worktrees/wt-1\\n"\n'
        "fi\n"
    )
    res_fresh = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "worktree-janitor.sh")],
        env={"PATH": f"{fake_bin}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_fresh.returncode == 0
    assert "WARNING:" not in res_fresh.stdout

    # When the top-level worktree dir itself is >3d old, janitor must warn with 1 stale dir.
    os.utime(fake_repo / ".worktrees" / "wt-1", (five_days_ago, five_days_ago))
    res_stale = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "worktree-janitor.sh")],
        env={"PATH": f"{fake_bin}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_stale.returncode == 0
    assert "1 dirs >3d old" in res_stale.stdout


def test_wiki_index_and_spine_reflect_eight_tier_verify_and_compact_planning():
    """wiki/index.md and agentic-worktree-spine.md must stay aligned with 8-tier /verify and current AGENTS.md."""
    index_text = (REPO_ROOT / "wiki" / "index.md").read_text()
    assert "six-tier post-coding verification" not in index_text
    assert "[[entities/verify-skill]] — eight-tier" in index_text

    spine_text = (REPO_ROOT / "wiki" / "concepts" / "agentic-worktree-spine.md").read_text()
    assert "visual terminal plan" not in spine_text
    assert "sync_knowledge_db.py --no-qmd" in spine_text


def test_pre_commit_auto_sequential_no_basedpyright_and_auto_wiki_header(tmp_path):
    """Pre-commit must auto-switch to sequential mode under Hermes or ancestor low-memory cgroup, zero basedpyright bloat must remain, and auto-wiki header must reflect manual invocation."""
    import subprocess

    pre_commit = PRE_COMMIT.read_text()
    assert "HERMES_HOME" in pre_commit and "HERMES_SESSION_ID" in pre_commit
    assert "basedpyright" not in pre_commit
    assert "pyrightconfig.json" not in pre_commit
    assert not (REPO_ROOT / "apps" / "engine" / "pyrightconfig.json").exists()

    req_txt = (REPO_ROOT / "apps" / "engine" / "requirements.txt").read_text()
    req_lock = (REPO_ROOT / "apps" / "engine" / "requirements.lock").read_text()
    assert "basedpyright" not in req_txt and "basedpyright" not in req_lock
    assert "nodejs-wheel-binaries" not in req_lock

    low_mem_script = REPO_ROOT / ".husky" / "check-low-cgroup.sh"
    assert low_mem_script.is_file()

    # Leaf is "max" while ancestor user.slice has MemoryMax=4GiB -> must detect low cgroup memory.
    cgroup_root = tmp_path / "cgroup"
    leaf_dir = cgroup_root / "user.slice" / "worker.service"
    leaf_dir.mkdir(parents=True)
    (cgroup_root / "user.slice" / "memory.max").write_text("4294967296\n")
    (leaf_dir / "memory.max").write_text("max\n")
    proc_cgroup = tmp_path / "proc_cgroup"
    proc_cgroup.write_text("0::/user.slice/worker.service\n")

    res_ancestor_cap = subprocess.run(
        ["bash", str(low_mem_script)],
        env={"PATH": "/usr/bin:/bin", "CGROUP_ROOT": str(cgroup_root), "CGROUP_SELF_FILE": str(proc_cgroup)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_ancestor_cap.returncode == 0

    # Both leaf and ancestor "max" -> must not force sequential mode.
    (cgroup_root / "user.slice" / "memory.max").write_text("max\n")
    res_uncapped = subprocess.run(
        ["bash", str(low_mem_script)],
        env={"PATH": "/usr/bin:/bin", "CGROUP_ROOT": str(cgroup_root), "CGROUP_SELF_FILE": str(proc_cgroup)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_uncapped.returncode == 1

    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "basedpyright" not in ci_text
    verify_sh = (REPO_ROOT / ".agents" / "skills" / "verify" / "scripts" / "verify.sh").read_text()
    assert "basedpyright" not in verify_sh
    verify_skill = (REPO_ROOT / ".agents" / "skills" / "verify" / "SKILL.md").read_text()
    assert "basedpyright" not in verify_skill

    auto_wiki_text = (REPO_ROOT / "scripts" / "auto-wiki.sh").read_text()
    assert "Called from .husky/pre-commit" not in auto_wiki_text
    assert "Blocking pre-commit gate" not in auto_wiki_text


def test_verify_sh_pre_commit_ci_redline_and_spec_lifecycle_parity():
    """verify.sh, pre-commit, CI, and skills must enforce deleted-file safety, QMD flock, mcp-knowledge-rag tests, ruff format, Red-Line parity, and spec commits."""
    verify_sh = (REPO_ROOT / ".agents" / "skills" / "verify" / "scripts" / "verify.sh").read_text()
    assert "--diff-filter=ACMR" in verify_sh, "verify.sh MODIFIED_PY must skip deleted files via --diff-filter=ACMR"
    assert "nvm.sh" in verify_sh and ".npm-global/bin" in verify_sh, "verify.sh must resolve qmd via NVM/npm-global"
    assert "flock" in verify_sh and "llm-market-bench-git-history.lock" in verify_sh, (
        "verify.sh must serialize qmd under flock"
    )
    assert "mcp-knowledge-rag" not in verify_sh, "verify.sh must not reference retired mcp-knowledge-rag"

    assert "gate_policies.py --check-files" in verify_sh, "verify.sh Red-Line guard must delegate to gate_policies.py"

    pre_commit = PRE_COMMIT.read_text()
    assert "format --check" in pre_commit, "pre-commit must run ruff format --check on staged engine files"
    assert "gate_policies.py" in pre_commit and "--check-files" in pre_commit, "pre-commit must enforce Red-Line guard"
    assert "test_migration_grants.py" in pre_commit, "pre-commit must run migration grants test on staged migrations"
    assert "test_agentic_context_layout.py" in pre_commit, "pre-commit must run fast agentic contract tests"

    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "gate_policies.py --check-files" in ci_text, "CI Red-Line guard must delegate to gate_policies.py"
    assert ci_text.index("actions/setup-python@v6") < ci_text.index("gate_policies.py --check-files"), (
        "CI Red-Line guard must run after actions/setup-python@v6"
    )

    implement_skill = (REPO_ROOT / ".agents" / "skills" / "implement" / "SKILL.md").read_text()
    ship_skill = (REPO_ROOT / ".agents" / "skills" / "ship" / "SKILL.md").read_text()
    assert "specs/<slug>/SPEC.md" in implement_skill and "commit" in implement_skill.lower()
    assert "specs/<slug>/SPEC.md" in ship_skill and "commit" in ship_skill.lower()
    assert "worktree-new.sh" in implement_skill
    assert "Pre-Plan Alignment Gate" in implement_skill
    assert "Simplest Acceptable Version" in implement_skill
    assert "BLOCKING" in implement_skill and "Round 2" in implement_skill
    assert "READY_TO_SHIP" in implement_skill
    assert "wiki/entities/triage-inbox.md" in ship_skill
    assert "BLOCKING" in ship_skill
    assert (REPO_ROOT / "wiki" / "entities" / "triage-inbox.md").is_file()


def test_ci_concurrency_ruff_safety_rules_and_worktree_new(tmp_path):
    """Verify CI concurrency cancellation, Ruff DTZ/S enforcement, and hermetic worktree-new.sh behavior."""
    import os
    import shutil
    import subprocess

    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "concurrency:" in ci_text
    assert "cancel-in-progress:" in ci_text
    assert "refs/heads/main" in ci_text
    import gate_policies

    for redline_path in (
        "apps/engine/autoresearch/evaluator.py",
        "apps/engine/local_autoresearch/single_prompt_ratchet.py",
        "apps/engine/shell_scanner.py",
        ".agents/hooks.json",
        ".agents/skills/verify/scripts/verify.sh",
        ".husky/pre-commit",
        ".pi/extensions/bench-gate.ts",
    ):
        assert redline_path in gate_policies.REDLINE_EXACT_SUFFIXES, f"Red-Line SSOT must include {redline_path}"

    verify_sh = (REPO_ROOT / ".agents" / "skills" / "verify" / "scripts" / "verify.sh").read_text()
    assert "gate_policies.py --check-files" in ci_text
    assert "gate_policies.py --check-files" in verify_sh

    ruff_text = (REPO_ROOT / "apps" / "engine" / "ruff.toml").read_text()
    for rule in ('"DTZ"', '"S110"', '"S112"', '"S307"', '"S602"', '"S605"'):
        assert rule in ruff_text, f"ruff.toml must enable {rule}"

    script = REPO_ROOT / "scripts" / "worktree-new.sh"
    assert script.is_file(), "scripts/worktree-new.sh must exist"

    fake_repo = tmp_path / "repo"
    (fake_repo / "scripts").mkdir(parents=True)
    (fake_repo / "apps" / "engine" / ".venv" / "bin").mkdir(parents=True)
    (fake_repo / ".husky" / "_").mkdir(parents=True)
    shutil.copy2(script, fake_repo / "scripts" / "worktree-new.sh")

    log_file = tmp_path / "calls.log"
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for tool in ("dirname", "ln", "mkdir"):
        src = shutil.which(tool)
        if src:
            os.symlink(src, fake_bin / tool)

    git_stub = fake_bin / "git"
    git_stub.write_text(
        f'#!/usr/bin/env bash\necho "git:$*" >> "{log_file}"\n'
        'if [ "$1" = "-C" ] && [ "$3" = "worktree" ] && [ "$4" = "list" ]; then\n'
        f'  printf "worktree {fake_repo}\\n"\n'
        'elif [ "$1" = "-C" ] && [ "$3" = "worktree" ] && [ "$4" = "add" ]; then\n'
        '  mkdir -p "$7/apps/engine" "$7/.husky"\n'
        "fi\n"
    )
    git_stub.chmod(0o755)

    pnpm_stub = fake_bin / "pnpm"
    pnpm_stub.write_text(f'#!/usr/bin/env bash\necho "pnpm:$*" >> "{log_file}"\nexit "${{PNPM_EXIT:-0}}"\n')
    pnpm_stub.chmod(0o755)

    help_res = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "worktree-new.sh"), "--help"],
        env={"PATH": f"{fake_bin}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_res.returncode == 0
    assert "Usage:" in help_res.stderr

    for bad_slug in ("../escape", ".", "nested/slug", "-flag"):
        bad_res = subprocess.run(
            ["bash", str(fake_repo / "scripts" / "worktree-new.sh"), bad_slug],
            env={"PATH": f"{fake_bin}:/usr/bin:/bin"},
            capture_output=True,
            text=True,
            check=False,
        )
        assert bad_res.returncode != 0, f"worktree-new.sh must reject invalid slug: {bad_slug}"

    ok_res = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "worktree-new.sh"), "my-task"],
        env={"PATH": f"{fake_bin}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok_res.returncode == 0, ok_res.stderr
    calls = log_file.read_text()
    assert "worktree add -b feat/my-task" in calls
    assert "pnpm:--dir" in calls and "--frozen-lockfile --prefer-offline" in calls
    venv_link = fake_repo / ".worktrees" / "my-task" / "apps" / "engine" / ".venv"
    assert venv_link.is_symlink()
    assert venv_link.resolve() == (fake_repo / "apps" / "engine" / ".venv").resolve()
    husky_link = fake_repo / ".worktrees" / "my-task" / ".husky" / "_"
    assert husky_link.is_symlink()
    assert husky_link.resolve() == (fake_repo / ".husky" / "_").resolve()

    # Duplicate slug fails fast.
    dup_res = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "worktree-new.sh"), "my-task"],
        env={"PATH": f"{fake_bin}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert dup_res.returncode != 0

    # Custom --branch/--base/--skip-pnpm path.
    log_file.write_text("")
    skip_res = subprocess.run(
        [
            "bash",
            str(fake_repo / "scripts" / "worktree-new.sh"),
            "docs-task",
            "--branch",
            "chore/docs-task",
            "--base",
            "origin/main",
            "--skip-pnpm",
        ],
        env={"PATH": f"{fake_bin}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert skip_res.returncode == 0, skip_res.stderr
    skip_calls = log_file.read_text()
    assert "worktree add -b chore/docs-task" in skip_calls
    assert "origin/main" in skip_calls
    assert "pnpm:" not in skip_calls

    # Failed pnpm install triggers rollback (worktree remove + branch -D).
    log_file.write_text("")
    fail_pnpm = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "worktree-new.sh"), "rollback-task"],
        env={"PATH": f"{fake_bin}:/usr/bin:/bin", "PNPM_EXIT": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert fail_pnpm.returncode != 0
    rb_calls = log_file.read_text()
    assert "worktree remove --force" in rb_calls
    assert "branch -D feat/rollback-task" in rb_calls

    # Missing pnpm fails fast before creating any worktree or branch.
    log_file.write_text("")
    no_pnpm_bin = tmp_path / "no-pnpm-bin"
    no_pnpm_bin.mkdir()
    for tool in ("awk", "bash", "dirname", "git", "ln", "mkdir"):
        src = fake_bin / tool if (fake_bin / tool).exists() else shutil.which(tool)
        if src:
            os.symlink(src, no_pnpm_bin / tool)
    missing_pnpm = subprocess.run(
        ["bash", str(fake_repo / "scripts" / "worktree-new.sh"), "no-pnpm-task"],
        env={"PATH": str(no_pnpm_bin), "HOME": str(tmp_path / "empty-home")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing_pnpm.returncode != 0
    assert "pnpm not found" in missing_pnpm.stderr
    assert "worktree add" not in log_file.read_text()


def test_redline_ssot_agents_reset_verify_testo_and_pins():
    """Verify gate_policies --check-files CLI, AGENTS.md RPI/reset, verify SKILL.md probe, and pinned context7-mcp."""
    import subprocess
    import sys

    gate_res = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "apps" / "engine" / "gate_policies.py"),
            "--check-files",
        ],
        input="apps/engine/main.py\n.husky/pre-commit\n.agents/skills/verify/scripts/verify.sh\ndb/migrations/001.sql\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert gate_res.returncode == 0, gate_res.stderr
    matched = gate_res.stdout.strip().splitlines()
    assert matched == [
        ".husky/pre-commit",
        ".agents/skills/verify/scripts/verify.sh",
        "db/migrations/001.sql",
    ]

    implement_skill = (REPO_ROOT / ".agents" / "skills" / "implement" / "SKILL.md").read_text()
    assert "RESEARCH.md" in implement_skill
    assert "PROGRESS.md" in implement_skill

    verify_skill = (REPO_ROOT / ".agents" / "skills" / "verify" / "SKILL.md").read_text()
    assert "adversarial" in verify_skill.lower() and ".scratch/" in verify_skill

    for mcp_path in (REPO_ROOT / ".mcp.json", REPO_ROOT / ".pi" / "mcp.json"):
        assert "@upstash/context7-mcp@4.9.3" in mcp_path.read_text(), f"Unpinned context7-mcp in {mcp_path}"


def test_specs_qmd_collection_compound_ship_and_researcher_profile():
    """specs/ must be registered in qmd-garden.sh, empty specs/retirement-sim removed, ship/SKILL.md has Compound, and researcher.md exists."""
    garden_sh = (REPO_ROOT / "scripts" / "qmd-garden.sh").read_text()
    assert '"$REPO_ROOT/specs" --name specs' in garden_sh or "specs --name specs" in garden_sh
    assert not (REPO_ROOT / "specs" / "retirement-sim").exists(), "Empty specs/retirement-sim must be removed"

    ship_skill = (REPO_ROOT / ".agents" / "skills" / "ship" / "SKILL.md").read_text()
    assert "compound" in ship_skill.lower() and "wiki/" in ship_skill

    researcher_md = REPO_ROOT / ".pi" / "agents" / "researcher.md"
    assert researcher_md.is_file() and "tools: read, bash" in researcher_md.read_text()

    implement_skill = (REPO_ROOT / ".agents" / "skills" / "implement" / "SKILL.md").read_text()
    assert "RESEARCH.md" in implement_skill and "subagent" in implement_skill.lower()


def test_wiki_lint_validate_agent_context_catches_broken_refs_and_symlinks(tmp_path):
    """validate_agent_context must catch broken paths, wikilinks, Principle-N, and .pi/skills parity."""
    (tmp_path / "wiki" / "concepts").mkdir(parents=True)
    (tmp_path / "wiki" / "concepts" / "ok.md").write_text("# OK\n")
    (tmp_path / ".agents" / "skills" / "demo").mkdir(parents=True)
    (tmp_path / ".agents" / "skills" / "demo" / "SKILL.md").write_text(
        "[[concepts/ok]] [[concepts/missing]] `apps/missing.py` Principle 11\n"
    )
    (tmp_path / ".pi" / "skills").mkdir(parents=True)
    (tmp_path / ".pi" / "skills" / "stale").mkdir()

    errs = wiki_lint.validate_agent_context(tmp_path)
    joined = "\n".join(errs)
    assert "broken [[concepts/missing]] wikilink" in joined
    assert "Broken code reference: `apps/missing.py`" in joined
    assert "cites retired 'Principle N'" in joined
    assert ".pi/skills/demo: missing or broken symlink" in joined
    assert ".pi/skills/stale: stale or unexpected entry" in joined

    # Clean CI checkouts lack gitignored .husky/_ and node_modules; referencing them must not fail.
    (tmp_path / ".agents" / "skills" / "demo" / "references").mkdir(parents=True)
    (tmp_path / ".agents" / "skills" / "demo" / "SKILL.md").write_text("See `.husky/_` hooks.\n")
    (tmp_path / ".agents" / "skills" / "demo" / "references" / "env.md").write_text(
        "Install `apps/web/node_modules` first.\n"
    )
    (tmp_path / ".pi" / "skills" / "stale").rmdir()
    (tmp_path / ".pi" / "skills" / "demo").symlink_to(tmp_path / ".agents" / "skills" / "demo")
    ci_errs = wiki_lint.validate_agent_context(tmp_path)
    assert ci_errs == []


def test_harness_parity_verify_precommit_ci_telegram_and_skill_rules():
    """Verify PROD_PY backtest guard, anchoring/marketing import check, free_llm_proxy ruff, grill_me Telegram cmd, and skill consistency."""
    verify_sh = (REPO_ROOT / ".agents" / "skills" / "verify" / "scripts" / "verify.sh").read_text()
    assert "apps/engine/anchoring/" in verify_sh
    assert "apps/engine/marketing/" in verify_sh
    assert "format --check apps/free_llm_proxy/" in verify_sh
    assert "(^|/)test_[^/]*\\.py$" in verify_sh
    assert "ls-files --others --exclude-standard" in verify_sh

    pre_commit = PRE_COMMIT.read_text()
    assert "apps/free_llm_proxy" in pre_commit and "format --check" in pre_commit

    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "working-directory: ." in ci_text
    assert "ruff check apps/free_llm_proxy" in ci_text
    assert "ruff format --check apps/free_llm_proxy" in ci_text

    tg_cmd = (REPO_ROOT / ".pi" / "extensions" / "telegram-workflow-commands.ts").read_text()
    assert "name: 'grill_me'" in tg_cmd and "skill: 'grill-me'" in tg_cmd

    verify_skill = (REPO_ROOT / ".agents" / "skills" / "verify" / "SKILL.md").read_text()
    assert "NON-BLOCKING:   <count; max 5" in verify_skill

    implement_skill = (REPO_ROOT / ".agents" / "skills" / "implement" / "SKILL.md").read_text()
    assert "Goal:" in implement_skill and "Done when:" in implement_skill and "Not doing:" in implement_skill
    assert "git checkout --" not in implement_skill
    assert (
        "do not commit before `/ship`" in implement_skill.lower()
        or "never commit before `/ship`" in implement_skill.lower()
    )

    ship_skill_path = REPO_ROOT / ".agents" / "skills" / "ship" / "SKILL.md"
    ship_skill = ship_skill_path.read_text()
    assert "git restore <path>" not in ship_skill
    assert ship_skill_path.stat().st_size <= 16000
