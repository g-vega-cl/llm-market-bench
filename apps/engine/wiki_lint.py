#!/usr/bin/env python3
"""Structural lint for wiki/ (frontmatter, orphans, broken links, index & graph parity)."""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

try:
    from secret_scanner import scan_text
    from wiki_graph import (
        SCAFFOLD_FILES,
        format_topic_map,
        resolve_affected_pages,
    )
    from wiki_graph import (
        build_code_to_wiki_map as _build_map,
    )
except ImportError:
    from apps.engine.secret_scanner import scan_text
    from apps.engine.wiki_graph import (
        SCAFFOLD_FILES,
        format_topic_map,
        resolve_affected_pages,
    )
    from apps.engine.wiki_graph import (
        build_code_to_wiki_map as _build_map,
    )

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WIKI_DIR = REPO_ROOT / "wiki"

# Matches strings starting with key project directories inside backticks or markdown/file:// links
PATH_RE = re.compile(
    r"(?:`|\[.*?\]\((?:file://[^\)]*?/llm-market-bench/)?)(apps|packages|scripts|db|wiki|\.github|\.agents|\.pi|\.husky)\/([a-zA-Z0-9_\-\.\/]+)(?:#L[0-9\-]+)?(?:`|\))"
)

# Files to exclude from codebase path checks (their content is schemas / guidelines containing templates/examples)
EXCLUDED_FROM_CODEBASE_CHECK = {"SCHEMA.md", "concepts/code-reference-validation.md"}


def validate_codebase_references(content: str, repo_root: Path, file_rel: str) -> list[str]:
    """Scans content for repo paths and validates their existence on disk."""
    if file_rel in EXCLUDED_FROM_CODEBASE_CHECK:
        return []

    errors = []
    matches = PATH_RE.findall(content)
    for prefix, subpath in matches:
        relative_path = f"{prefix}/{subpath}"
        cleaned_path = relative_path.rstrip(".,;")

        # Skip placeholders, temp-broken fixtures, or git-ignored generated/runtime artifacts
        if (
            "YYYY-MM" in cleaned_path
            or "nonexistent" in cleaned_path
            or "temp-broken" in cleaned_path
            or "APPEND_SYSTEM.md" in cleaned_path
            or ".env" in cleaned_path
            or ".venv" in cleaned_path
            or ".husky/_" in cleaned_path
            or "node_modules" in cleaned_path
            or cleaned_path.endswith("/dist")
            or "/dist/" in cleaned_path
        ):
            continue

        full_path = repo_root / cleaned_path
        if not full_path.exists():
            errors.append(f"Broken code reference: `{cleaned_path}` does not exist on disk")

    return errors


def validate_config_parity(pages: dict[str, Path], repo_root: Path) -> list[str]:
    """Validates that configured models and tools are documented in wiki/."""
    errors = []
    combined_wiki_text = " ".join(path.read_text() for path in pages.values())

    # 1. Models parity
    models_path = repo_root / "packages" / "config" / "models.json"
    if models_path.is_file():
        try:
            models_data = json.loads(models_path.read_text())
            active_models = []
            if isinstance(models_data, dict):
                for k, v in models_data.items():
                    if isinstance(v, str) and not k.startswith("AUTORESEARCH_"):
                        active_models.append(v)
            for model_name in active_models:
                if model_name not in combined_wiki_text:
                    errors.append(
                        f"Undocumented model: `{model_name}` from packages/config/models.json is missing in wiki/"
                    )
        except Exception as e:
            errors.append(f"Failed to read models.json for parity check: {e}")

    # 2. Tools parity
    tools_path = repo_root / "packages" / "config" / "tools.json"
    if tools_path.is_file():
        try:
            tools_data = json.loads(tools_path.read_text())
            tool_names = []
            if isinstance(tools_data, list):
                tool_names = [t["name"] for t in tools_data if isinstance(t, dict) and "name" in t]
            elif isinstance(tools_data, dict):
                tool_names = [t["name"] for t in tools_data.get("tools", []) if isinstance(t, dict) and "name" in t]

            for tool_name in tool_names:
                if tool_name not in combined_wiki_text:
                    errors.append(
                        f"Undocumented tool: `{tool_name}` from packages/config/tools.json is missing in wiki/"
                    )
        except Exception as e:
            errors.append(f"Failed to read tools.json for parity check: {e}")

    return errors


MAX_AGENT_RULE_BYTES = 20_000
MAX_SKILL_MD_BYTES = 16_000


def validate_agent_rules_budget(repo_root: Path) -> list[str]:
    """Validate rule and skill byte budgets, repo/wikilink/Principle-N hygiene, and .pi/skills/* symlink parity."""
    errors = []
    rule_files = [
        repo_root / "GEMINI.md",
        repo_root / "AGENTS.md",
        repo_root / "PRODUCT.md",
        repo_root / "apps" / "engine" / "AGENTS.md",
        repo_root / "apps" / "web" / "AGENTS.md",
    ]
    rules_dir = repo_root / ".agents" / "rules"
    if rules_dir.is_dir():
        rule_files.extend(sorted(rules_dir.glob("*.md")))

    for path in rule_files:
        if not path.is_file():
            continue
        size = path.stat().st_size
        rel = path.relative_to(repo_root)
        if size > MAX_AGENT_RULE_BYTES:
            errors.append(
                f"Agent rule file `{rel}` is {size} bytes (exceeds {MAX_AGENT_RULE_BYTES} byte budget; "
                "Antigravity truncates rule files at 24,000 bytes)"
            )

    skills_dir = repo_root / ".agents" / "skills"
    if skills_dir.is_dir():
        for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
            size = skill_md.stat().st_size
            if size > MAX_SKILL_MD_BYTES:
                rel = skill_md.relative_to(repo_root)
                errors.append(
                    f"Skill file `{rel}` is {size} bytes (exceeds {MAX_SKILL_MD_BYTES} byte budget; "
                    "move detailed notes into references/*.md)"
                )

    errors.extend(validate_agent_context(repo_root))
    return errors


def validate_agent_context(repo_root: Path) -> list[str]:
    """Validate repo paths, wikilinks, Principle-N hygiene, and .pi/skills/* symlink parity."""
    errors: list[str] = []
    wiki_dir = repo_root / "wiki"
    rules_dir = repo_root / ".agents" / "rules"
    skills_dir = repo_root / ".agents" / "skills"
    agent_docs = [
        p
        for p in (
            repo_root / "AGENTS.md",
            repo_root / "PRODUCT.md",
            repo_root / "apps" / "engine" / "AGENTS.md",
            repo_root / "apps" / "web" / "AGENTS.md",
        )
        if p.is_file()
    ]
    if rules_dir.is_dir():
        agent_docs.extend(sorted(rules_dir.glob("*.md")))
    if skills_dir.is_dir():
        agent_docs.extend(sorted(skills_dir.glob("*/SKILL.md")))
        agent_docs.extend(sorted(skills_dir.glob("*/references/*.md")))

    principle_re = re.compile(r"\bPrinciple\s+\d+\b")
    for doc in agent_docs:
        rel = str(doc.relative_to(repo_root))
        content = doc.read_text()
        errors.extend(f"{rel}: {err}" for err in validate_codebase_references(content, repo_root, rel))
        for link in extract_links(content):
            if not resolve_link(link, wiki_dir=wiki_dir):
                errors.append(f"{rel}: broken [[{link}]] wikilink")
        if principle_re.search(content):
            errors.append(f"{rel}: cites retired 'Principle N' numbering")

    pi_skills_dir = repo_root / ".pi" / "skills"
    if skills_dir.is_dir():
        if not pi_skills_dir.is_dir():
            errors.append(".pi/skills: missing directory")
        else:
            expected = {d.name for d in skills_dir.iterdir() if d.is_dir()}
            actual = {
                p.name
                for p in pi_skills_dir.iterdir()
                if p.is_symlink() and p.resolve() == (skills_dir / p.name).resolve()
            }
            for missing in sorted(expected - actual):
                errors.append(f".pi/skills/{missing}: missing or broken symlink to .agents/skills/{missing}")
            for extra in sorted({p.name for p in pi_skills_dir.iterdir()} - expected):
                errors.append(f".pi/skills/{extra}: stale or unexpected entry not in .agents/skills/")
    return errors


# Regex for [[page-name]] wiki links
LINK_RE = re.compile(r"\[\[([^\]]+)\]\]")

# Regex for YAML frontmatter
FM_RE = re.compile(r"^---\s*\n(.*?)\n---", re.DOTALL)


def parse_frontmatter(content: str) -> dict | None:
    m = FM_RE.match(content)
    if not m:
        return None
    try:
        return yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        return None


FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


def strip_code(content: str) -> str:
    """Remove code spans and fences before link extraction so literal `[[target]]` examples are ignored."""
    return INLINE_CODE_RE.sub("", FENCED_CODE_RE.sub("", content))


def extract_links(content: str) -> list[str]:
    return [m.strip() for m in LINK_RE.findall(strip_code(content))]


def resolve_link(target: str, wiki_dir: Path = WIKI_DIR) -> str | None:
    """Convert a [[link]] to a relative path from wiki/ root. Returns None if unresolvable."""
    target_clean = target.split("|")[0].strip()
    if not target_clean.endswith(".md"):
        target_clean += ".md"
    candidate = wiki_dir / target_clean
    if candidate.is_file():
        return target_clean
    return None


def find_all_pages() -> dict[str, Path]:
    """Return {relpath: abspath} for all .md files in wiki/."""
    pages = {}
    for f in WIKI_DIR.rglob("*.md"):
        rel = str(f.relative_to(WIKI_DIR))
        if rel.startswith("log/") or rel.startswith("log\\"):
            continue
        pages[rel] = f
    return pages


def build_link_graph(pages: dict[str, Path]) -> dict[str, tuple[set[str], set[str]]]:
    """Return {relpath: (outgoing_links, incoming_links)}."""
    graph = {p: (set(), set()) for p in pages}
    for rel, path in pages.items():
        content = path.read_text()
        outgoing = set()
        for link in extract_links(content):
            resolved = resolve_link(link)
            if resolved:
                outgoing.add(resolved)
                if resolved in graph:
                    graph[resolved][1].add(rel)
        graph[rel] = (outgoing, graph[rel][1])
    return graph


def build_code_to_wiki_map(
    pages: dict[str, Path] | None = None,
    repo_root: Path = REPO_ROOT,
) -> dict[str, list[str]]:
    """Build deterministic reverse index mapping repo code paths to citing wiki pages."""
    return _build_map(pages if pages is not None else find_all_pages(), repo_root=repo_root)


def affected_wiki_pages(
    changed_files: list[str],
    pages: dict[str, Path] | None = None,
    repo_root: Path = REPO_ROOT,
) -> dict[str, list[str]]:
    """Return {changed_file: [wiki_rel_paths]} for exact or parent-package matches."""
    return resolve_affected_pages(changed_files, build_code_to_wiki_map(pages=pages, repo_root=repo_root))


def render_topic_map(pages: dict[str, Path] | None = None, repo_root: Path = REPO_ROOT) -> str:
    """Render wiki/_meta/topic-map.md grouping code-to-wiki reverse links by subsystem."""
    return format_topic_map(build_code_to_wiki_map(pages=pages, repo_root=repo_root))


def _lint_page_content(
    rel: str,
    content: str,
    graph: dict[str, Any],
) -> list[str]:
    issues = []
    if rel not in SCAFFOLD_FILES:
        fm = parse_frontmatter(content)
        if fm is None:
            issues.append(f"[frontmatter] {rel}: missing or malformed YAML frontmatter")
        elif not isinstance(fm, dict):
            issues.append(f"[frontmatter] {rel}: frontmatter is not a YAML mapping")
        else:
            for field in ("tags", "category"):
                if field not in fm or not fm[field]:
                    issues.append(f"[frontmatter] {rel}: missing '{field}' field")

        for link in extract_links(content):
            if not resolve_link(link):
                issues.append(f"[broken-link] {rel}: [[{link}]] does not resolve to a file")

        incoming = graph[rel][1]
        if not incoming:
            issues.append(f"[orphan] {rel}: no incoming links from any wiki page")

    code_errors = validate_codebase_references(content, REPO_ROOT, rel)
    for err in code_errors:
        issues.append(f"[broken-code-ref] {rel}: {err}")

    secret_findings = scan_text(content, filename=rel)
    for finding in secret_findings:
        issues.append(f"[leaked-secret] {rel}:{finding['line']}: [{finding['rule']}] {finding['masked']}")

    return issues


def _try_fix_index_gap(
    rel: str,
    link_without_ext: str,
    new_index_content: str,
) -> tuple[str, str | None]:
    category = rel.split("/")[0].capitalize()
    if not category.endswith("s"):
        return new_index_content, f"[index-gap] {rel}: not referenced in index.md"

    section_header = f"## {category}"
    if section_header not in new_index_content:
        return (
            new_index_content,
            f"[index-gap] {rel}: not referenced in index.md (could not find section {section_header})",
        )

    lines = new_index_content.split("\n")
    for i, line in enumerate(lines):
        if line.strip() == section_header:
            insert_pos = i + 1
            while insert_pos < len(lines) and not lines[insert_pos].strip():
                insert_pos += 1
            lines.insert(insert_pos, f"- [[{link_without_ext}]] — Auto-indexed page")
            print(f"  [fix] index.md: added [[{link_without_ext}]] to {category}")
            return "\n".join(lines), None
    return new_index_content, f"[index-gap] {rel}: not referenced in index.md"


def _check_index_coverage(
    pages: dict[str, Path],
    fix: bool,
) -> tuple[list[str], bool]:
    issues: list[str] = []
    index_path = WIKI_DIR / "index.md"
    if not index_path.is_file():
        return issues, False

    index_content = index_path.read_text()
    index_links = set(extract_links(index_content))
    new_index_content = index_content

    for rel in sorted(pages):
        if rel in SCAFFOLD_FILES:
            continue
        link_without_ext = rel[:-3] if rel.endswith(".md") else rel

        if link_without_ext not in index_links and rel not in index_links:
            if fix:
                new_index_content, err = _try_fix_index_gap(rel, link_without_ext, new_index_content)
                if err:
                    issues.append(err)
            else:
                issues.append(f"[index-gap] {rel}: not referenced in index.md")

    if fix and new_index_content != index_content:
        index_path.write_text(new_index_content)
        return issues, True

    for link in index_links:
        if not resolve_link(link):
            issues.append(f"[dead-index] index.md: [[{link}]] does not resolve to a file")

    return issues, False


def lint(fix: bool = False) -> list[str]:
    issues = []
    pages = find_all_pages()
    graph = build_link_graph(pages)

    for rel, path in sorted(pages.items()):
        issues.extend(_lint_page_content(rel, path.read_text(), graph))

    index_issues, did_reindex = _check_index_coverage(pages, fix)
    if did_reindex:
        return lint(fix=False)
    issues.extend(index_issues)

    for err in validate_config_parity(pages, REPO_ROOT):
        issues.append(f"[config-parity] {err}")

    for err in validate_agent_rules_budget(REPO_ROOT):
        issues.append(f"[agent-rules-budget] {err}")

    return issues


def main():
    parser = argparse.ArgumentParser(description="Lint wiki/ structure and query reverse code-to-wiki map")
    parser.add_argument("--quiet", action="store_true", help="only print errors")
    parser.add_argument("--fix", action="store_true", help="automatically fix simple index gaps")
    parser.add_argument("--topic-map", action="store_true", help="print derived code-to-wiki topic map to stdout")
    parser.add_argument("--affected-by", nargs="+", metavar="PATH", help="print wiki pages citing given repo paths")
    args = parser.parse_args()

    if args.affected_by:
        impacted = affected_wiki_pages(args.affected_by)
        for src, docs in impacted.items():
            print(f"{src}: {', '.join(docs)}")
        sys.exit(0)

    if args.topic_map:
        print(render_topic_map(), end="")
        sys.exit(0)

    issues = lint(fix=args.fix)

    if not issues:
        if not args.quiet:
            print(f"✓ wiki/ is clean ({len(find_all_pages())} pages)")
        sys.exit(0)

    print(f"✗ wiki/ has {len(issues)} issue(s):\n")
    for issue in sorted(issues):
        print(f"  {issue}")

    if not args.quiet:
        print(f"\n{len(issues)} issue(s) total.")

    sys.exit(1)


if __name__ == "__main__":
    main()
