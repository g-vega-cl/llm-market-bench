"""CI installs from the pinned requirements.lock and the lock covers requirements.txt.

Unpinned CI installs let upstream majors float into scheduled jobs: openai 3.x shipped
its httpx2 transport to the runner while the committed venv still ran openai 2.x.
"""

from __future__ import annotations

import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.version import Version

REPO_ROOT = Path(__file__).resolve().parents[3]
ENGINE = REPO_ROOT / "apps" / "engine"
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
REQ_NAME_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _entries(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for raw in path.read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = REQ_NAME_RE.match(line)
        if match:
            entries[_canonical(match.group(1))] = line
    return entries


def test_lock_covers_every_direct_requirement_with_a_compatible_version() -> None:
    manifest: dict[str, str] = {}
    for raw in (ENGINE / "requirements.txt").read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            req = Requirement(line)
            manifest[_canonical(req.name)] = line

    lock = _entries(ENGINE / "requirements.lock")
    missing = sorted(set(manifest) - set(lock))
    assert not missing, f"requirements.lock is missing direct deps: {missing}"

    incompatible: list[str] = []
    for name, raw_req in manifest.items():
        req = Requirement(raw_req)
        pinned = lock[name].split("==", 1)[1].strip() if "==" in lock[name] else None
        if pinned is None or not req.specifier.contains(Version(pinned)):
            incompatible.append(f"{raw_req} vs lock entry {lock[name]!r}")
    assert not incompatible, "requirements.lock violates requirements.txt constraints:\n" + "\n".join(incompatible)


def test_every_workflow_installs_the_pinned_lockfile() -> None:
    violations: list[str] = []
    installs = 0
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for line in path.read_text().splitlines():
            if "pip install" not in line or "requirements" not in line:
                continue
            installs += 1
            if "requirements.lock" not in line:
                violations.append(f"{path.name}: {line.strip()}")
    assert installs > 0, "no workflow requirements installs found — the glob is wrong"
    assert not violations, "workflows install unpinned requirements.txt:\n" + "\n".join(violations)


def test_trader_dockerfile_installs_the_pinned_lockfile() -> None:
    dockerfile = REPO_ROOT / "docker" / "archive" / "Dockerfile.trader"
    install_lines = [line.strip() for line in dockerfile.read_text().splitlines() if "pip install" in line]
    assert install_lines, "Dockerfile.trader must install engine requirements"
    assert all("requirements.lock" in line for line in install_lines), install_lines
    assert "requirements.txt" not in dockerfile.read_text()
