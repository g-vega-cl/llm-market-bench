"""Zero-dependency Python AST architecture fitness checks with coaching error messages."""

import ast
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
ENGINE_ROOT = REPO_ROOT / "apps" / "engine"

ISOLATED_FROM_AUTORESEARCH = {
    "analysis",
    "analytics",
    "attribution",
    "audit",
    "execution",
    "ingest",
    "memory",
    "pipeline",
    "recipes",
    "tools",
    "trading",
}

# Standalone root-invokable CLI utilities in apps/engine/*.py that guard `try: from apps.engine... except ImportError:`
DUAL_ENTRYPOINT_SCRIPTS = {"apps/engine/wiki_lint.py", "apps/engine/sync_knowledge_db.py"}

# Local virtualenvs, vendored site-packages, caches, and scratch trees are not
# first-party engine code and may contain non-UTF-8 or generated files.
_VENDOR_PARTS = {
    ".venv",
    "venv",
    "market",
    "__pycache__",
    "scratch",
    ".scratch",
    ".worktrees",
    ".hypothesis",
    ".git",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "htmlcov",
    "coverage",
    ".pytest_cache",
}
_DEAD_CODE_SCOPE_PACKAGES = {"core", "ingest", "trading"}


def _is_vendored_or_generated(path: Path) -> bool:
    """True when a path lives under a local venv, vendored tree, cache, or scratch dir."""
    return any(part in _VENDOR_PARTS for part in path.parts)


def _iter_py_files(root: Path) -> list[Path]:
    """Walk `root` for `.py` files while pruning vendored/venv/scratch/node_modules subtrees in-place."""
    if not root.exists():
        return []
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _VENDOR_PARTS)
        base = Path(dirpath)
        for name in sorted(filenames):
            if name.endswith(".py"):
                found.append(base / name)
    return found


# Ratchet caps on preexisting >800 LOC legacy files so none can grow and zero new >800 LOC files can land.
LEGACY_ENGINE_LOC_CAPS: dict[str, int] = {
    "apps/engine/tests/test_autoresearch.py": 2460,
    "apps/engine/core/llm/tools.py": 2035,
    "apps/engine/local_autoresearch/double_ratchet.py": 1340,
    "apps/engine/local_autoresearch/runner.py": 1160,
    "apps/engine/local_autoresearch/single_prompt_ratchet.py": 1145,
    "apps/engine/tests/test_portfolio_auditor.py": 1140,
    "apps/engine/tasks/backtest_autoresearch.py": 1000,
    "apps/engine/execution/providers/massive.py": 970,
    "apps/engine/local_autoresearch/test_double_ratchet.py": 955,
    "apps/engine/tasks/daily_autoresearch.py": 950,
    "apps/engine/auto_wiki.py": 920,
    "apps/engine/tests/test_alpaca_broker.py": 920,
    "apps/engine/memory/store.py": 915,
    "apps/engine/tests/test_daily_predictor.py": 895,
    "apps/engine/recipes/test_push_runner.py": 825,
    "apps/engine/tests/test_verification.py": 820,
    "apps/engine/tests/test_portfolio.py": 805,
    "apps/engine/execution/sector_trading.py": 760,
}


def _imported_roots(tree: ast.AST) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append((node.lineno, node.module))
    return found


def scan_forbidden_imports(source: str, rel_path: str) -> list[str]:
    """Return coaching violation strings for forbidden import boundaries."""
    tree = ast.parse(source, filename=rel_path)
    errors: list[str] = []
    parts = rel_path.split("/")
    pkg_name = parts[2] if len(parts) > 3 and parts[0] == "apps" and parts[1] == "engine" else ""
    is_isolated_slice = pkg_name in ISOLATED_FROM_AUTORESEARCH

    for lineno, mod in _imported_roots(tree):
        if (mod == "apps.engine" or mod.startswith("apps.engine.")) and rel_path not in DUAL_ENTRYPOINT_SCRIPTS:
            errors.append(
                f"{rel_path}:{lineno} imports `{mod}`. "
                "REMEDIATION: CI runs with working-directory=apps/engine; import relative to apps/engine "
                "(e.g., `from core.config import ...` instead of `from apps.engine.core.config import ...`)."
            )
        top = mod.split(".")[0]
        if is_isolated_slice and top in {"autoresearch", "local_autoresearch"}:
            errors.append(
                f"{rel_path}:{lineno} imports `{mod}` inside `{pkg_name}/`. "
                "REMEDIATION: Production trading/execution/recipe slices must never depend on autoresearch internals; "
                "read promoted prompt or model state via `core.config` or database contracts instead."
            )
    return errors


def scan_unconditional_skips(source: str, rel_path: str) -> list[str]:
    """Return coaching errors if a test file uses pytest.mark.skip or pytest.skip() to mask failures."""
    tree = ast.parse(source, filename=rel_path)
    errors: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "skip":
            if isinstance(node.value, ast.Attribute) and node.value.attr == "mark":
                errors.append(
                    f"{rel_path}:{node.lineno} uses `@pytest.mark.skip`. "
                    "REMEDIATION: Never silence tests with `.skip`; fix the code/mock boundary or delete obsolete tests."
                )
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "skip"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in {"pytest", "unittest"}
        ):
            errors.append(
                f"{rel_path}:{node.lineno} calls `{node.func.value.id}.skip(...)`. "
                "REMEDIATION: Never skip assertions dynamically in hermetic unit tests; mock external I/O instead."
            )
    return errors


def test_engine_import_boundaries_hold():
    """All dynamically discovered production engine modules must obey import-root and slice boundaries."""
    violations: list[str] = []
    for py_file in _iter_py_files(ENGINE_ROOT):
        if "tests" in py_file.parts:
            continue
        if py_file.name.startswith("test_") or py_file.name.endswith("_test.py"):
            continue
        rel = str(py_file.relative_to(REPO_ROOT))
        violations.extend(scan_forbidden_imports(py_file.read_text(), rel))
    assert not violations, "Architecture import violations:\n" + "\n".join(violations)


def test_zero_skipped_tests_in_engine():
    """Engine test files must not add @pytest.mark.skip or pytest.skip()."""
    violations: list[str] = []
    for py_file in _iter_py_files(ENGINE_ROOT):
        if py_file.name.startswith("test_") or py_file.name.endswith("_test.py"):
            rel = str(py_file.relative_to(REPO_ROOT))
            violations.extend(scan_unconditional_skips(py_file.read_text(), rel))
    assert not violations, "Forbidden skipped tests detected:\n" + "\n".join(violations)


def test_engine_800_loc_hard_ceiling():
    """No new Python file in apps/engine may exceed 800 LOC, and legacy files may not grow past their cap."""
    violations: list[str] = []
    for py_file in _iter_py_files(ENGINE_ROOT):
        rel = str(py_file.relative_to(REPO_ROOT))
        lines = len(py_file.read_text().splitlines())
        cap = LEGACY_ENGINE_LOC_CAPS.get(rel, 800)
        if lines > cap:
            violations.append(
                f"{rel} is {lines} LOC (ceiling: {cap}). "
                "REMEDIATION: Extract a cohesive vertical slice helper module to stay under the 400/800 LOC budget."
            )
    assert not violations, "File size ceiling violations:\n" + "\n".join(violations)


def test_vendored_paths_are_excluded_from_fitness_scans():
    """Vendored/non-first-party trees must be skipped without hiding engine test files."""
    assert _is_vendored_or_generated(Path("apps/engine/market/lib/python3.13/site-packages/joblib/test/x.py"))
    assert _is_vendored_or_generated(Path("apps/engine/.venv/lib/python3.13/site-packages/x.py"))
    assert _is_vendored_or_generated(Path("apps/engine/__pycache__/x.py"))
    assert _is_vendored_or_generated(Path("apps/engine/.scratch/tmp_probe.py"))
    assert _is_vendored_or_generated(Path(".worktrees/foo/apps/engine/bar.py"))
    assert not _is_vendored_or_generated(Path("apps/engine/execution/portfolio.py"))
    assert not _is_vendored_or_generated(Path("apps/engine/tests/test_portfolio.py"))


def test_scanners_emit_coaching_remediation_messages():
    """Verify scanners reject synthetic violations with actionable REMEDIATION guidance."""
    bad_import = "from apps.engine.core import config\nimport autoresearch.evaluator\n"
    imp_errs = scan_forbidden_imports(bad_import, "apps/engine/execution/sample.py")
    assert len(imp_errs) == 2
    assert all("REMEDIATION:" in e for e in imp_errs)

    bad_skip = "import pytest\n@pytest.mark.skip(reason='later')\ndef test_x():\n    pytest.skip('nope')\n"
    skip_errs = scan_unconditional_skips(bad_skip, "apps/engine/tests/test_sample.py")
    assert len(skip_errs) == 2
    assert all("REMEDIATION:" in e for e in skip_errs)


def _is_all_export_stmt(node: ast.AST) -> bool:
    if isinstance(node, ast.Assign):
        return any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets)
    if isinstance(node, ast.AnnAssign | ast.AugAssign):
        return isinstance(node.target, ast.Name) and node.target.id == "__all__"
    return False


def _collect_subtree_refs(root: ast.AST, *, ignore_name: str | None = None) -> set[str]:
    """Collect load-context names, attributes, `from`-imports, and `__all__` exports in one AST."""
    refs: set[str] = set()
    for node in ast.walk(root):
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Store):
            if node.id != ignore_name:
                refs.add(node.id)
        elif isinstance(node, ast.Attribute):
            if node.attr != ignore_name:
                refs.add(node.attr)
        elif isinstance(node, ast.ImportFrom):
            refs.update(alias.name for alias in node.names if alias.name != ignore_name)
        elif _is_all_export_stmt(node) and getattr(node, "value", None) is not None:
            for elt in ast.walk(node.value):
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    refs.add(elt.value)
    return refs


def _extract_top_level_defs(rel: str, tree: ast.Module) -> tuple[list[tuple[str, int]], set[str]]:
    """Return `(checkable_defs, refs)` from one parsed module in a single AST pass."""
    filename = Path(rel).name
    defs: list[tuple[str, int]] = []
    refs: set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            refs.update(_collect_subtree_refs(stmt, ignore_name=stmt.name))
            is_exempt = (
                bool(stmt.decorator_list)
                or stmt.name == "main"
                or (stmt.name.startswith("__") and stmt.name.endswith("__"))
                or (filename == "conftest.py" and stmt.name.startswith("pytest_"))
            )
            if not is_exempt:
                defs.append((stmt.name, stmt.lineno))
        else:
            refs.update(_collect_subtree_refs(stmt))
    return defs, refs


def find_unreferenced_symbols(module_sources: dict[str, str], reference_sources: dict[str, str]) -> list[str]:
    """Return coaching errors for unreferenced undecorated top-level functions/classes."""
    refs: set[str] = set()
    defs_by_file: dict[str, list[tuple[str, int]]] = {}
    parsed: set[str] = set()

    for rel, src in sorted(module_sources.items()):
        tree = ast.parse(src, filename=rel)
        defs, file_refs = _extract_top_level_defs(rel, tree)
        defs_by_file[rel] = defs
        refs.update(file_refs)
        parsed.add(rel)

    for rel, src in reference_sources.items():
        if rel not in parsed:
            refs.update(_collect_subtree_refs(ast.parse(src, filename=rel)))

    violations: list[str] = []
    for rel, defs in sorted(defs_by_file.items()):
        for name, lineno in defs:
            if name not in refs:
                violations.append(
                    f"{rel}:{lineno} defines `{name}` with zero references across repo. "
                    "REMEDIATION: Delete dead top-level symbols or wire/test them."
                )
    return violations


def _is_dead_code_target(rel_parts: tuple[str, ...], filename: str) -> bool:
    if filename.startswith("test_") or filename.endswith("_test.py"):
        return False
    if len(rel_parts) == 3 and rel_parts[:2] == ("apps", "engine"):
        return True
    return len(rel_parts) >= 4 and rel_parts[:2] == ("apps", "engine") and rel_parts[2] in _DEAD_CODE_SCOPE_PACKAGES


def test_zero_unreferenced_top_level_symbols():
    """Typed/guardrail engine slices must contain zero dead unreferenced top-level functions or classes."""
    module_sources: dict[str, str] = {}
    reference_sources: dict[str, str] = {}
    for root_name in ("apps", "scripts", "tests"):
        for py_file in _iter_py_files(REPO_ROOT / root_name):
            rel = str(py_file.relative_to(REPO_ROOT))
            src = py_file.read_text(encoding="utf-8")
            reference_sources[rel] = src
            if _is_dead_code_target(py_file.relative_to(REPO_ROOT).parts, py_file.name):
                module_sources[rel] = src

    violations = find_unreferenced_symbols(module_sources, reference_sources)
    assert not violations, "Unreferenced top-level symbols detected:\n" + "\n".join(violations)


def test_unreferenced_symbol_scanner_catches_synthetic_dead_def():
    """Verify the stdlib AST dead-symbol scanner catches orphans (including self-recursive) and honors exports/hooks."""
    errs = find_unreferenced_symbols(
        {
            "apps/engine/mod.py": (
                "def alive():\n    return 1\n\n"
                "def dead_recursive():\n    return dead_recursive()\n\n"
                "def shadowed_local():\n    return 3\n\n"
                "def exported_all():\n    return 4\n\n"
                "__all__: list[str] = ['exported_all']\n"
            ),
            "apps/engine/conftest.py": "def pytest_configure(config):\n    return config\n",
        },
        {
            "apps/engine/caller.py": "from mod import alive\nshadowed_local = 123\nx = alive()\n",
        },
    )
    assert len(errs) == 2
    assert "dead_recursive" in errs[0] and "shadowed_local" in errs[1]
    assert all("REMEDIATION:" in e for e in errs)


_SLEEP_TEST_ALLOWLIST = {
    "apps/engine/recipes/test_runner.py",
    "apps/engine/tests/test_audit_runner.py",
    "apps/engine/tests/test_concurrency_invariants.py",
    "apps/engine/tests/test_ingest_pipeline_optimizations.py",
    "apps/engine/tests/test_macro_options.py",
    "apps/engine/tests/test_market_barometer.py",
    "apps/engine/tests/test_minimax_alpaca_duplicate_mirror.py",
    "apps/engine/tests/test_newsletter.py",
    "apps/engine/tests/test_pipeline_optimizations.py",
    "apps/engine/tests/test_streaming_analysis.py",
    "apps/engine/trading/test_market_calendar.py",
    "apps/engine/trading/test_tape_stream.py",
}


def find_unallowlisted_test_sleeps(test_sources: dict[str, str], allowlist: set[str] | None = None) -> list[str]:
    """Return violations for non-zero time.sleep / asyncio.sleep calls in unallowlisted test files."""
    allowed = _SLEEP_TEST_ALLOWLIST if allowlist is None else allowlist
    violations: list[str] = []
    for rel, src in sorted(test_sources.items()):
        if rel in allowed:
            continue
        tree = ast.parse(src, filename=rel)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr != "sleep":
                continue
            owner = node.func.value
            if isinstance(owner, ast.Name) and owner.id in {"time", "_time", "asyncio"}:
                arg0 = node.args[0] if node.args else None
                if isinstance(arg0, ast.Constant) and not isinstance(arg0.value, bool) and arg0.value == 0:
                    continue
                violations.append(
                    f"{rel}:{node.lineno} calls {owner.id}.sleep(). "
                    "REMEDIATION: Mock boundaries or use asyncio.Event instead of real sleep in tests."
                )
    return violations


def test_zero_new_sleep_calls_in_tests():
    """Engine tests outside the legacy ratchet must not introduce unmocked time.sleep or asyncio.sleep calls."""
    test_sources: dict[str, str] = {}
    for py_file in _iter_py_files(REPO_ROOT / "apps" / "engine"):
        if py_file.name.startswith("test_") or py_file.name.endswith("_test.py"):
            rel = str(py_file.relative_to(REPO_ROOT))
            test_sources[rel] = py_file.read_text(encoding="utf-8")

    violations = find_unallowlisted_test_sleeps(test_sources)
    assert not violations, "New sleep() calls detected in tests:\n" + "\n".join(violations)


def test_sleep_scanner_catches_synthetic_sleep():
    """Verify the AST sleep guard catches time.sleep / asyncio.sleep > 0 and permits asyncio.sleep(0)."""
    errs = find_unallowlisted_test_sleeps(
        {
            "apps/engine/tests/test_sample.py": (
                "import asyncio, time\n"
                "def test_ok():\n    asyncio.sleep(0)\n"
                "def test_bad_sync():\n    time.sleep(0.5)\n"
                "async def test_bad_async():\n    await asyncio.sleep(0.1)\n"
            )
        },
        allowlist=set(),
    )
    assert len(errs) == 2
    assert "time.sleep()" in errs[0] and "asyncio.sleep()" in errs[1]
