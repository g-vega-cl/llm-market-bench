"""Hermetic contract tests for the 4-layer progressive agent context layout."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_root_agents_md_is_canonical_and_compact():
    """Root AGENTS.md must be canonical, <= 60 lines, <= 2.5KB, with GEMINI.md symlinked to it."""
    agents_md = REPO_ROOT / "AGENTS.md"
    gemini_md = REPO_ROOT / "GEMINI.md"

    assert agents_md.is_file() and not agents_md.is_symlink(), "AGENTS.md must be the canonical regular file"
    assert gemini_md.is_symlink(), "GEMINI.md must be a symlink to AGENTS.md"
    assert gemini_md.resolve() == agents_md.resolve(), "GEMINI.md must resolve to AGENTS.md"

    text = agents_md.read_text()
    line_count = len(text.splitlines())
    byte_count = agents_md.stat().st_size
    assert line_count <= 60, f"AGENTS.md must stay <= 60 lines (got {line_count})"
    assert byte_count <= 2_500, f"AGENTS.md must stay <= 2.5KB as a minimal root map (got {byte_count} bytes)"

    for required in (
        ".worktrees/",
        "### QMD Search",
        "--cov-config=.coveragerc",
        "apps/engine/AGENTS.md",
        "apps/web/AGENTS.md",
        "PRODUCT.md",
        ".agents/rules/design-spec.md",
        "State:",
        "Next:",
        "READY_TO_SHIP",
        "apps/engine/",
        "apps/web/",
    ):
        assert required in text, f"AGENTS.md missing required token: {required}"


def test_four_layer_loop_contracts_across_skills_and_reviewer():
    """Skills, web AGENTS.md, and reviewer.md must codify PROGRESS.md, blind-spot compounding, multimodal QA, and Layer 4 evals."""
    implement_text = (REPO_ROOT / ".agents" / "skills" / "implement" / "SKILL.md").read_text()
    assert "PROGRESS.md" in implement_text
    assert "Failed" in implement_text

    ship_text = (REPO_ROOT / ".agents" / "skills" / "ship" / "SKILL.md").read_text()
    assert "PROGRESS.md" in ship_text
    assert "regression test" in ship_text.lower()

    qa_text = (REPO_ROOT / ".agents" / "skills" / "qa" / "SKILL.md").read_text()
    for token in (".scratch/qa/", "take_screenshot", "read_file", "360x800", "1280x900"):
        assert token in qa_text, f"qa/SKILL.md missing multimodal inspection token: {token}"

    verify_text = (REPO_ROOT / ".agents" / "skills" / "verify" / "SKILL.md").read_text()
    assert "agent_trace_eval.py" in verify_text
    assert ".scratch/qa/" in verify_text

    web_agents_text = (REPO_ROOT / "apps" / "web" / "AGENTS.md").read_text()
    assert "screenshot" in web_agents_text.lower()

    reviewer_text = (REPO_ROOT / ".pi" / "agents" / "reviewer.md").read_text()
    assert ".scratch/qa/" in reviewer_text


def test_legacy_harness_clutter_removed():
    """Obsolete or progressive-loading-blocking files must not exist."""
    for legacy_rel in (".hermes.md", ".pi/APPEND_SYSTEM.md", "opencode.json", ".claude", "DESIGN.md"):
        target = REPO_ROOT / legacy_rel
        assert not target.exists() and not target.is_symlink(), f"Legacy file/dir must be removed: {legacy_rel}"


def test_scoped_domain_rules_and_product_md_exist():
    """Progressive domain AGENTS.md files and PRODUCT.md must exist and stay compact."""
    engine_agents = REPO_ROOT / "apps" / "engine" / "AGENTS.md"
    web_agents = REPO_ROOT / "apps" / "web" / "AGENTS.md"
    product_md = REPO_ROOT / "PRODUCT.md"

    assert engine_agents.stat().st_size <= 2_500, (
        f"apps/engine/AGENTS.md exceeds 2.5KB budget ({engine_agents.stat().st_size} bytes)"
    )
    assert web_agents.stat().st_size <= 1_500, (
        f"apps/web/AGENTS.md exceeds 1.5KB budget ({web_agents.stat().st_size} bytes)"
    )
    assert product_md.stat().st_size < 8_000, f"PRODUCT.md exceeds 8KB budget ({product_md.stat().st_size} bytes)"

    assert "receipts" in product_md.read_text().lower(), "PRODUCT.md must preserve the 'show the receipts' positioning"
    assert "PGRST205" in engine_agents.read_text(), "apps/engine/AGENTS.md must document PostgREST replica reload"
    assert "Zero Compute on Frontend" in web_agents.read_text(), "apps/web/AGENTS.md must enforce zero frontend compute"


def test_gitignore_excludes_worktrees():
    """Ensure .gitignore ignores .worktrees/ for isolated task checkouts."""
    gitignore_text = (REPO_ROOT / ".gitignore").read_text()
    assert ".worktrees/" in gitignore_text


def test_post_merge_hook_dispatches_non_blocking_background_sync():
    """Ensure .husky/post-merge runs QMD/git-history sync in the background under flock without blocking merges."""
    post_merge = REPO_ROOT / ".husky" / "post-merge"
    assert post_merge.is_file()
    text = post_merge.read_text()
    assert "nohup" in text, ".husky/post-merge must detach background jobs with nohup"
    assert "flock -n" in text, ".husky/post-merge must guard QMD/git-history sync with non-blocking flock -n"
    non_comment_lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    assert non_comment_lines[-1].endswith("&"), ".husky/post-merge must background the sync job with trailing &"


def test_design_spec_stays_compact_and_preserves_section_anchors():
    """Ensure .agents/rules/design-spec.md stays <= 4.5KB, UI-scoped, and preserves editorial tokens."""
    design_spec = REPO_ROOT / ".agents" / "rules" / "design-spec.md"
    assert design_spec.is_file()
    byte_count = design_spec.stat().st_size
    assert byte_count <= 4_500, f"design-spec.md must stay <= 4.5KB (got {byte_count} bytes)"

    text = design_spec.read_text()
    for required in (
        "trigger: glob",
        "apps/web/**/*.tsx",
        "packages/ui-design-system/**/*.tsx",
        "## 1.",
        "## 2.",
        "## 3.",
        "## 4.",
        "## 5.",
        "withPadding={false}",
        "LCP <= 2.5s",
        "INP <= 200ms",
        "CLS <= 0.1",
        "#FDFCF9",
        "#FAF6EE",
        "#F5F2EB",
        "#FFFFFF",
        "#1E1B2E",
        "#5C586E",
        "#E5E0D5",
        "#166534",
        "#B8371F",
        "#92400E",
        "Instrument Serif",
        "SegmentedControl",
        "InteractiveRow",
    ):
        assert required in text, f"design-spec.md missing required section/token: {required}"


def test_redundant_rule_files_removed_and_concise_style_in_root():
    """Redundant communication.md and python-execution.md stay removed; root AGENTS.md holds concise style rules."""
    for removed in (".agents/rules/communication.md", ".agents/rules/python-execution.md"):
        assert not (REPO_ROOT / removed).exists(), f"Redundant rule file should stay removed: {removed}"

    agents_text = (REPO_ROOT / "AGENTS.md").read_text()
    for required in ("<= 10", "5", "explain", "State:", "Next:"):
        assert required in agents_text, f"AGENTS.md missing concise style token: {required}"

    finish_gate_text = (REPO_ROOT / ".pi" / "extensions" / "finish-gate.ts").read_text()
    assert "READY_TO_SHIP" in finish_gate_text
    assert "communication.md" not in finish_gate_text, "Pi finish-gate.ts should not inject Goal Card ceremony"


def test_reviewer_nit_cap_and_plain_agents_instructions():
    """Ensure reviewer.md caps nits/skips CI noise/flags patterns, and AGENTS.md files avoid folder tours and ALL-CAPS shouting."""
    reviewer_text = (REPO_ROOT / ".pi" / "agents" / "reviewer.md").read_text()
    reviewer_lower = reviewer_text.lower()
    assert any(("cap at 5" in ln or "max 5" in ln) and "non-blocking" in ln for ln in reviewer_lower.splitlines()), (
        "reviewer.md must cap NON-BLOCKING nits at 5 to prevent churn loops"
    )
    assert "lockfiles" in reviewer_lower and "ci already" in reviewer_lower, (
        "reviewer.md must explicitly skip lockfiles, generated code, and checks CI already runs"
    )
    assert "pattern" in reviewer_lower, "reviewer.md must instruct flagging repeat bug patterns across the diff"
    assert "MUST" not in reviewer_text, "reviewer.md should use plain sentences rather than ALL-CAPS MUST"

    root_agents = (REPO_ROOT / "AGENTS.md").read_text()
    assert "## Repository Map" not in root_agents, "AGENTS.md should not carry a rot-prone folder tour"
    assert "PRECEDENCE DIRECTIVE" not in root_agents, "AGENTS.md should avoid ALL-CAPS shouting headers"

    for rel in ("AGENTS.md", "apps/engine/AGENTS.md", "apps/web/AGENTS.md"):
        scoped_text = (REPO_ROOT / rel).read_text()
        assert "(MANDATORY)" not in scoped_text, f"{rel} should avoid ALL-CAPS (MANDATORY) headers"
        assert "DEPRECATED" not in scoped_text, f"{rel} should avoid ALL-CAPS DEPRECATED markers"
