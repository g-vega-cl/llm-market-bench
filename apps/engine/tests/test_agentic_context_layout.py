"""Hermetic contract tests for the 4-layer progressive agent context layout."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_root_agents_md_is_canonical_and_compact():
    """Root AGENTS.md must be canonical, <= 125 lines, < 6KB, with GEMINI.md symlinked to it."""
    agents_md = REPO_ROOT / "AGENTS.md"
    gemini_md = REPO_ROOT / "GEMINI.md"

    assert agents_md.is_file() and not agents_md.is_symlink(), "AGENTS.md must be the canonical regular file"
    assert gemini_md.is_symlink(), "GEMINI.md must be a symlink to AGENTS.md"
    assert gemini_md.resolve() == agents_md.resolve(), "GEMINI.md must resolve to AGENTS.md"

    text = agents_md.read_text()
    line_count = len(text.splitlines())
    byte_count = agents_md.stat().st_size
    assert line_count <= 125, f"AGENTS.md must stay <= 125 lines (got {line_count})"
    assert byte_count <= 5_000, f"AGENTS.md must stay <= 5.0KB as a lean Layer 1 map (got {byte_count} bytes)"

    for required in (
        "Plan-Gated",
        "worktree",
        "Minimal-Code Ladder",
        "### QMD Search",
        "Core Web Vitals",
        "LCP",
        "INP",
        "CLS",
        "2.5",
        "200",
        "0.1",
        "[[concepts/core-web-vitals]]",
        "--cov-config=.coveragerc",
        "apps/engine/AGENTS.md",
        "apps/web/AGENTS.md",
        "PRODUCT.md",
        ".agents/rules/design-spec.md",
        "State:",
        "Next:",
        "READY_TO_SHIP",
        "Layer 1",
        "Layer 2",
        "Layer 3",
        "Layer 4",
        "PROGRESS.md",
        "agent_trace_eval.py",
        "apps/engine/",
        "apps/web/",
        "packages/",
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

    for path in (engine_agents, web_agents, product_md):
        assert path.is_file(), f"Expected scoped context file: {path.relative_to(REPO_ROOT)}"
        assert path.stat().st_size < 8_000, f"{path.relative_to(REPO_ROOT)} exceeds 8KB scoped budget"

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
    """Ensure .agents/rules/design-spec.md stays <= 11KB while preserving all section numbers and tokens."""
    design_spec = REPO_ROOT / ".agents" / "rules" / "design-spec.md"
    assert design_spec.is_file()
    byte_count = design_spec.stat().st_size
    assert byte_count <= 11_000, f"design-spec.md must stay <= 11KB (got {byte_count} bytes)"

    text = design_spec.read_text()
    for required in (
        "trigger: glob",
        'globs: "**/*.tsx, **/*.ts, **/*.css"',
        "## 1.",
        "## 2.",
        "## 3.",
        "## 4.",
        "### 4a.",
        "### 4b.",
        "## 5.",
        "## 6.",
        "## 7.",
        "## 8.",
        "## 9.",
        "## 10.",
        "## 11.",
        "## 12.",
        "withPadding={false}",
        "isQuerySettled",
        "LCP <= 2.5s",
        "INP <= 200ms",
        "CLS <= 0.1",
        "[[concepts/core-web-vitals]]",
        "[[concepts/living-scene-backdrops]]",
        "#141c18",
        "#1d2822",
        "#26362e",
        "#101713",
        "#f2ead3",
        "#9eb0a3",
        "#f0a830",
        "#68d391",
        "#e56b55",
        "#7ab89e",
        "rounded-none",
        ".voxel-card",
        ".voxel-trough",
        ".voxel-btn",
    ):
        assert required in text, f"design-spec.md missing required section/token: {required}"


def test_communication_rule_and_cross_harness_wiring():
    """Ensure .agents/rules/communication.md is always-on, compact, and wired across AGENTS.md and Pi finish-gate."""
    comm_rule = REPO_ROOT / ".agents" / "rules" / "communication.md"
    assert comm_rule.is_file(), "Expected always-on rule: .agents/rules/communication.md"
    byte_count = comm_rule.stat().st_size
    assert byte_count <= 4_000, f"communication.md must stay <= 4KB (got {byte_count} bytes)"

    rule_text = comm_rule.read_text()
    for required in (
        "trigger: always_on",
        "Goal:",
        "Done when:",
        "Not doing:",
        "<= 10",
        "5 items",
        "explain",
        "unslop",
        "State:",
        "Next:",
    ):
        assert required in rule_text, f"communication.md missing required contract token: {required}"

    agents_text = (REPO_ROOT / "AGENTS.md").read_text()
    assert ".agents/rules/communication.md" in agents_text, "AGENTS.md must point to .agents/rules/communication.md"
    assert "Goal:" in agents_text and "Done when:" in agents_text and "Not doing:" in agents_text

    finish_gate_text = (REPO_ROOT / ".pi" / "extensions" / "finish-gate.ts").read_text()
    assert "communication.md" in finish_gate_text, "Pi finish-gate.ts must reference .agents/rules/communication.md"
    assert "Goal:" in finish_gate_text and "Done when:" in finish_gate_text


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
