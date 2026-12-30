"""Tests verifying that the verify skill and its runner script actively update the wiki.

Checks that verify.sh executes auto-indexing, hotspots wiki refresh, and QMD embeddings,
and that SKILL.md and wiki/entities/verify-skill.md mandate wiki synchronization.
"""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
VERIFY_SCRIPT = REPO_ROOT / ".agents" / "skills" / "verify" / "scripts" / "verify.sh"
VERIFY_SKILL_MD = REPO_ROOT / ".agents" / "skills" / "verify" / "SKILL.md"
VERIFY_TIERS_MD = REPO_ROOT / ".agents" / "skills" / "verify" / "references" / "tiers-checklist.md"
VERIFY_ENTITY_MD = REPO_ROOT / "wiki" / "entities" / "verify-skill.md"


def _verify_skill_bundle() -> str:
    """Return SKILL.md plus progressive-disclosure references/tiers-checklist.md."""
    parts = [VERIFY_SKILL_MD.read_text()]
    if VERIFY_TIERS_MD.is_file():
        parts.append(VERIFY_TIERS_MD.read_text())
    return "\n".join(parts)


def test_verify_script_updates_wiki():
    assert VERIFY_SCRIPT.exists(), "verify.sh must exist"
    content = VERIFY_SCRIPT.read_text()

    # verify.sh is read-only since the guardrail commit: it lints the wiki and reports
    # on affected pages, but must NOT rewrite pages as a side effect of a check.
    assert "wiki_lint.py" in content, "verify.sh must lint the wiki"
    assert "--affected-by" in content, "verify.sh must report affected wiki pages"
    assert "wiki_lint.py --fix" not in content, "verify.sh must stay read-only (no --fix)"

    # Must refresh hotspots wiki page
    assert "--write-wiki" in content, "verify.sh must run hotspots.py with --write-wiki"

    # Must refresh QMD vector embeddings if qmd is available
    assert "qmd update" in content, "verify.sh must run qmd update"
    assert "qmd embed" in content, "verify.sh must run qmd embed"


def test_verify_skill_md_mandates_wiki_updates():
    assert VERIFY_SKILL_MD.exists(), "SKILL.md must exist"
    content = _verify_skill_bundle()

    # Must mandate updating wiki when code/calculations change
    assert "Wiki and documentation synchronization" in content or "Wiki and documentation integrity" in content
    assert "hotspots.py" in content and "--write-wiki" in content
    assert "qmd update && qmd embed" in content or "qmd embed" in content


def test_verify_entity_md_documents_wiki_update():
    assert VERIFY_ENTITY_MD.exists(), "wiki/entities/verify-skill.md must exist"
    content = VERIFY_ENTITY_MD.read_text()

    assert "--write-wiki" in content or "hotspots" in content
    assert "qmd" in content or "auto-index" in content


def test_verify_skill_mandates_typecheck_and_db_parity():
    """Verify that SKILL.md and wiki entity explicitly mandate TypeScript typecheck and self-hosted DB schema parity."""
    assert VERIFY_SKILL_MD.exists(), "SKILL.md must exist"
    skill_content = VERIFY_SKILL_MD.read_text()
    assert "typecheck" in skill_content, "SKILL.md must mandate pnpm run typecheck"
    assert "PostgreSQL" in skill_content or "PostgREST" in skill_content or "schema parity" in skill_content, (
        "SKILL.md must mandate self-hosted DB schema parity"
    )
    assert "db db push" not in skill_content, "SKILL.md must not contain stale db db push reference"

    assert VERIFY_ENTITY_MD.exists(), "wiki/entities/verify-skill.md must exist"
    entity_content = VERIFY_ENTITY_MD.read_text()
    assert "typecheck" in entity_content, "wiki/entities/verify-skill.md must document typecheck mandate"
    assert "PostgreSQL" in entity_content or "PostgREST" in entity_content or "schema parity" in entity_content, (
        "wiki/entities/verify-skill.md must document self-hosted DB schema parity"
    )
    assert "db db push" not in entity_content, (
        "wiki/entities/verify-skill.md must not contain stale db db push reference"
    )


def test_verify_script_checks_migration_integrity():
    """Verify that verify.sh executes an automated migration integrity test."""
    assert VERIFY_SCRIPT.exists(), "verify.sh must exist"
    content = VERIFY_SCRIPT.read_text()
    assert "test_migration_grants.py" in content, "verify.sh must inspect migrations using test_migration_grants.py"
    assert "db migration list" not in content, "verify.sh must not call obsolete db migration list"


def test_verify_skill_mandates_tier_8_wiki_docs():
    """Verify SKILL.md + tiers-checklist.md and wiki entity mandate 8 tiers (Tier 7 Principal/Distinguished/Fellow, Tier 8 Wiki)."""
    assert VERIFY_SKILL_MD.exists(), "SKILL.md must exist"
    skill_content = _verify_skill_bundle()
    assert "Tier 7" in skill_content, "SKILL.md must have a dedicated Tier 7"
    assert "Tier 8" in skill_content, "SKILL.md must have a dedicated Tier 8"
    assert "eight tiers" in skill_content.lower() or "8 tiers" in skill_content.lower()
    assert "principal / distinguished engineer / technical fellow" in skill_content.lower()
    assert "mccabe" in skill_content.lower() or "c901" in skill_content.lower()
    assert "ready to /ship" in skill_content.lower()

    assert VERIFY_ENTITY_MD.exists(), "wiki/entities/verify-skill.md must exist"
    entity_content = VERIFY_ENTITY_MD.read_text()
    assert "Tier 7" in entity_content
    assert "Tier 8" in entity_content
    assert "eight tiers" in entity_content.lower() or "8 tiers" in entity_content.lower()
    assert "principal / distinguished engineer / technical fellow" in entity_content.lower()
    assert "[[concepts/staff-engineer-verification]]" in entity_content


def test_verify_script_checks_mccabe_complexity():
    """Verify that verify.sh and ruff.toml enforce McCabe cyclomatic complexity (C901 <= 15) across the entire engine."""
    import subprocess
    import sys

    assert VERIFY_SCRIPT.exists(), "verify.sh must exist"
    content = VERIFY_SCRIPT.read_text()
    assert "C901" in content or "max-complexity" in content

    ruff_toml = REPO_ROOT / "apps" / "engine" / "ruff.toml"
    assert ruff_toml.exists(), "apps/engine/ruff.toml must exist"
    ruff_content = ruff_toml.read_text()
    assert '"C901"' in ruff_content, "ruff.toml must include C901 in lint.select"
    assert "max-complexity = 15" in ruff_content, "ruff.toml must configure max-complexity = 15"

    res = subprocess.run(
        [sys.executable, "-m", "ruff", "check", str(REPO_ROOT / "apps" / "engine"), "--select", "C901"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"Engine has C901 McCabe complexity violations:\n{res.stdout}\n{res.stderr}"


def test_verify_script_checks_strict_wiki_lint():
    """Verify that verify.sh executes strict wiki_lint (ensuring config-parity and integrity)."""
    assert VERIFY_SCRIPT.exists(), "verify.sh must exist"
    content = VERIFY_SCRIPT.read_text()
    # Must run wiki_lint.py as a strict check (in addition to --fix)
    lines = [line.strip() for line in content.splitlines()]
    has_strict_lint = any("apps/engine/wiki_lint.py" in line and "--fix" not in line for line in lines)
    assert has_strict_lint, "verify.sh must execute strict wiki_lint.py to enforce config parity"


def test_verify_skill_mandates_config_parity_and_preservation():
    """Verify that SKILL.md + references and wiki entity explicitly mandate config-parity and tool preservation."""
    assert VERIFY_SKILL_MD.exists(), "SKILL.md must exist"
    skill_content = _verify_skill_bundle()
    assert "config parity" in skill_content.lower()
    assert "tools.json" in skill_content
    assert "auto_wiki" in skill_content or "preservation" in skill_content.lower()

    assert VERIFY_ENTITY_MD.exists(), "wiki/entities/verify-skill.md must exist"
    entity_content = VERIFY_ENTITY_MD.read_text()
    assert "config parity" in entity_content.lower() or "tools.json" in entity_content


def test_verify_script_caps_workers_and_supports_sequential():
    """Verify that verify.sh defaults to the 4-worker cap and keeps --sequential as a 1-worker opt-in."""
    assert VERIFY_SCRIPT.exists(), "verify.sh must exist"
    content = VERIFY_SCRIPT.read_text()

    # Default path must cap workers at 4 (parity with .husky/pre-commit), never unbounded -n auto
    assert "-n auto" not in content, "verify.sh must not use unbounded pytest -n auto"
    assert "-n 4" in content, "verify.sh must cap parallel engine workers at 4"
    assert "--maxWorkers=4" in content, "verify.sh must cap web Vitest workers at 4"

    # 1-worker escape hatch stays available for low-memory hosts
    assert "--sequential" in content
    assert "pytest --cov=. --cov-config=.coveragerc" in content
    assert "--maxWorkers=1" in content

    skill_content = VERIFY_SKILL_MD.read_text()
    assert "--sequential" in skill_content
    assert "-n 4" in skill_content
    assert "--maxWorkers=4" in skill_content

    entity_content = VERIFY_ENTITY_MD.read_text()
    assert "--sequential" in entity_content


def test_verify_skill_mandates_adversarial_subagent_and_critique_format():
    """Verify that SKILL.md + references and wiki entity mandate an isolated subagent and 3-class Finish Gate format."""
    assert VERIFY_SKILL_MD.exists(), "SKILL.md must exist"
    skill_content = _verify_skill_bundle()

    # Must mandate spawning an isolated research subagent for cold Tier 7 review
    assert "invoke_subagent" in skill_content or "subagent" in skill_content.lower()
    assert "adversarial" in skill_content.lower()
    assert "Principal / Distinguished Engineer / Technical Fellow" in skill_content
    assert "Staff Engineer Reviewer" not in skill_content
    assert "Staff Software Engineer" not in skill_content

    # Must enforce the 3-class decidable review and compact Finish Gate
    for token in ("BLOCKING", "NON-BLOCKING", "OUT-OF-SCOPE", "SIMPLER DESIGN", "Ready to /ship"):
        assert token in skill_content, f"verify/SKILL.md must include {token}"
    assert "wiki/entities/triage-inbox.md" in skill_content
    assert "Round 2" in skill_content

    assert VERIFY_ENTITY_MD.exists(), "wiki/entities/verify-skill.md must exist"
    entity_content = VERIFY_ENTITY_MD.read_text()
    assert "subagent" in entity_content.lower()
    assert "adversarial" in entity_content.lower()
    assert "Principal / Distinguished Engineer / Technical Fellow" in entity_content
    assert "Staff Engineer Reviewer" not in entity_content

    concept_path = REPO_ROOT / "wiki" / "concepts" / "staff-engineer-verification.md"
    assert concept_path.exists(), "wiki/concepts/staff-engineer-verification.md must exist"
    concept_content = concept_path.read_text()
    assert "Principal / Distinguished Engineer / Technical Fellow" in concept_content
    assert "L5/L6" not in concept_content


def test_verify_script_checks_exception_swallowing_and_shotgun_surgery():
    """Verify that verify.sh includes deterministic checks for exception swallowing and shotgun surgery."""
    assert VERIFY_SCRIPT.exists(), "verify.sh must exist"
    content = VERIFY_SCRIPT.read_text()

    # Must check for silent exception swallowing in modified files
    assert "suppress(Exception)" in content or "contextlib.suppress" in content
    # Must check for shotgun surgery on modified production files
    assert "shotgun" in content.lower()


def test_verify_skill_mandates_system_design_interview_framework():
    """Verify that SKILL.md + references, wiki entity, and staff-engineer concept mandate the System Design Interview rubric."""
    assert VERIFY_SKILL_MD.exists(), "SKILL.md must exist"
    skill_content = _verify_skill_bundle().lower()

    # Must explicitly bake the system design interview rubric into Tier 7
    assert "system design" in skill_content
    assert "append-only" in skill_content or "mutability" in skill_content
    assert "index" in skill_content
    assert "spof" in skill_content or "single points of failure" in skill_content
    assert "degradation" in skill_content or "graceful degradation" in skill_content

    assert VERIFY_ENTITY_MD.exists(), "wiki/entities/verify-skill.md must exist"
    entity_content = VERIFY_ENTITY_MD.read_text().lower()
    assert "system design" in entity_content

    concept_path = REPO_ROOT / "wiki" / "concepts" / "staff-engineer-verification.md"
    assert concept_path.exists(), "wiki/concepts/staff-engineer-verification.md must exist"
    concept_content = concept_path.read_text().lower()
    assert "system design interview" in concept_content
    assert "spof" in concept_content or "single points of failure" in concept_content


def test_verify_skill_mandates_state_space_minimization_and_debugging_protocol():
    """Verify that SKILL.md + references, staff-engineer-verification concept, and state-machines concept enforce state minimization."""
    assert VERIFY_SKILL_MD.exists(), "SKILL.md must exist"
    skill_content = _verify_skill_bundle().lower()
    assert "state-space minimization" in skill_content or "state space" in skill_content
    assert "make illegal states unrepresentable" in skill_content
    assert "state-machines" in skill_content
    assert "10/10" in skill_content
    assert "locate & reproduce" in skill_content
    assert "minimal fix" in skill_content

    concept_path = REPO_ROOT / "wiki" / "concepts" / "staff-engineer-verification.md"
    assert concept_path.exists()
    concept_content = concept_path.read_text().lower()
    assert "state-space minimization" in concept_content
    assert "make illegal states unrepresentable" in concept_content
    assert "10/10 agentic debugging protocol" in concept_content
    assert "[[concepts/state-machines]]" in concept_content

    state_machines_path = REPO_ROOT / "wiki" / "concepts" / "state-machines.md"
    assert state_machines_path.exists(), "wiki/concepts/state-machines.md must exist"
    sm_raw = state_machines_path.read_text()
    sm_content = sm_raw.lower()
    assert "canonical state machine registry" in sm_content
    assert "implicit state debt" in sm_content

    # Strict file existence check: verify all source files cited in state-machines.md exist
    import re

    from execution.validation import ValidationStatus

    file_refs = re.findall(r"`((?:apps|packages|scripts|db|docker)/[^`]+)`", sm_raw)
    assert len(file_refs) >= 8, f"state-machines.md must cite at least 8 source files, found: {file_refs}"
    for ref in file_refs:
        target = REPO_ROOT / ref
        assert target.exists(), f"state-machines.md references non-existent file on disk: {ref}"

    # Strict enum parity check: verify ValidationStatus variants are documented
    for status in ValidationStatus:
        assert status.value in sm_raw, f"ValidationStatus.{status.name} must be documented in state-machines.md"

    # Strict stage parity check for catalyst radar
    for stage in ["upcoming", "active", "digesting", "expired"]:
        assert f"`{stage}`" in sm_raw, f"Catalyst radar stage `{stage}` must be documented in state-machines.md"

    entity_path = REPO_ROOT / "wiki" / "entities" / "verify-skill.md"
    assert entity_path.exists()
    entity_content = entity_path.read_text().lower()
    assert "state-space minimization" in entity_content
    assert "10/10" in entity_content
    assert "[[concepts/state-machines]]" in entity_content


def test_verify_skill_stays_compact_and_free_of_retired_principle_numbers():
    """SKILL.md must stay <= 5KB (detailed checklists live in references/) and cite zero retired Principle numbers."""
    import re

    assert VERIFY_SKILL_MD.is_file()
    size = VERIFY_SKILL_MD.stat().st_size
    assert size <= 5_000, f".agents/skills/verify/SKILL.md must stay <= 5KB (got {size} bytes)"

    text = VERIFY_SKILL_MD.read_text()
    stale_refs = re.findall(r"\bPrinciple\s+\d+\b", text)
    assert not stale_refs, f"SKILL.md cites retired Principle numbers: {stale_refs}"


def test_cold_reviewer_checks_state_space_and_implicit_lifecycles():
    """Cold reviewer prompt (.pi/agents/reviewer.md) must audit implicit state machines."""
    reviewer_md = REPO_ROOT / ".pi" / "agents" / "reviewer.md"
    assert reviewer_md.is_file(), ".pi/agents/reviewer.md must exist"
    content = reviewer_md.read_text().lower()
    assert "wiki/concepts/state-machines.md" in content
    assert "implicit" in content and ("boolean" in content or "nullable" in content)
    assert "state" in content and "transition" in content


def test_cold_reviewer_checks_diff_proportionality_without_blocking():
    """Cold reviewer prompt must check diff size against goal as advisory, never BLOCKING."""
    reviewer_md = REPO_ROOT / ".pi" / "agents" / "reviewer.md"
    assert reviewer_md.is_file(), ".pi/agents/reviewer.md must exist"
    content = reviewer_md.read_text()
    lower = content.lower()
    assert "git diff --stat" in lower
    assert "proportionality" in lower or "proportional" in lower
    assert "non-blocking" in lower and "simpler design" in lower


def test_verify_script_prints_always_on_diff_footprint(tmp_path):
    """verify.sh must define print_diff_footprint and split prod vs test lines accurately."""
    import os
    import re
    import subprocess

    content = VERIFY_SCRIPT.read_text()
    match = re.search(r"print_diff_footprint\(\)\s*\{.*?\n\}", content, re.DOTALL)
    assert match is not None, "verify.sh must define print_diff_footprint()"

    repo = tmp_path / "repo"
    (repo / "apps" / "engine" / "tests").mkdir(parents=True)
    (repo / "apps" / "engine" / "tasks").mkdir(parents=True)
    (repo / "apps" / "engine" / "tasks" / "backtest_runner.py").write_text("x = 1\n")
    (repo / "apps" / "engine" / "tests" / "test_backtest.py").write_text("def test_x():\n    assert True\n")
    (repo / "pnpm-lock.yaml").write_text("lock: 1\n")

    # Strip GIT_* vars inherited from outer git hooks (pre-commit sets GIT_DIR/GIT_INDEX_FILE).
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    subprocess.run(["git", "-C", str(repo), "init", "-q"], env=clean_env, check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], env=clean_env, check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], env=clean_env, check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], env=clean_env, check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], env=clean_env, check=True)

    # Modify 2 prod lines (+2/-1 -> net +1), 3 test lines (+3/-0), and lockfile (ignored).
    (repo / "apps" / "engine" / "tasks" / "backtest_runner.py").write_text("x = 2\ny = 3\n")
    (repo / "apps" / "engine" / "tests" / "test_backtest.py").write_text(
        "def test_x():\n    assert True\n\ndef test_y():\n    assert 1 == 1\n"
    )
    (repo / "pnpm-lock.yaml").write_text("lock: 2\nmore: 3\n")

    script = f"{match.group(0)}\nBASE_REF=HEAD\nprint_diff_footprint\n"
    res = subprocess.run(["bash", "-c", script], cwd=repo, env=clean_env, capture_output=True, text=True, check=True)
    assert "Diff footprint: prod +2/-1 (net +1, 1 files) | tests +3/-0 (1 files)" in res.stdout
    assert "WARNING [DIFF SIZE > 300 LINES]" not in res.stdout

    # Renames from prod to test must still classify each file accurately via --no-renames + -F'\t'.
    subprocess.run(
        ["git", "-C", str(repo), "mv", "apps/engine/tasks/backtest_runner.py", "apps/engine/tests/test_moved.py"],
        env=clean_env,
        check=True,
    )
    res_mv = subprocess.run(["bash", "-c", script], cwd=repo, env=clean_env, capture_output=True, text=True, check=True)
    assert "Diff footprint: prod +0/-1 (net -1, 1 files) | tests +5/-0 (2 files)" in res_mv.stdout


def test_verify_skill_finish_gate_includes_diff_footprint():
    """Finish Gate Changed: line in verify/SKILL.md must include diff footprint."""
    content = VERIFY_SKILL_MD.read_text()
    assert "prod +" in content and "tests +" in content
