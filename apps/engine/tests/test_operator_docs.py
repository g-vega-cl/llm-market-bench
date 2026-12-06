"""The operator runbook must stay true, and must stay clean.

Two ways a runbook rots: it stops covering the things that actually run, and it
quietly fills up with values that should never be in a public repository. Both
are mechanical, so both are tests.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
RUNBOOK = ROOT / "wiki" / "entities" / "operator-runbook.md"
COMPOSE_FILES = (
    ROOT / "docker" / "archive" / "docker-compose.yml",
    ROOT / "docker" / "archive" / "docker-compose.secondary.yml",
    ROOT / "apps" / "free_llm_proxy" / "docker-compose.yml",
)

# Values that belong in the recovery kit, never in a public wiki page.
FORBIDDEN = {
    "IPv4 address": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    "UUID": re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
    "email address": re.compile(r"\b[\w.+-]+@[\w-]+\.[A-Za-z]{2,}\b"),
    "gpg key id": re.compile(r"\b[0-9A-F]{16}\b"),
    "home path": re.compile(r"/home/[A-Za-z0-9._-]+"),
    "api token": re.compile(r"\b(?:sk_|ghp_|gho_|xoxb-|xoxp-|[0-9]{8,10}:AA)[A-Za-z0-9_-]{10,}"),
}


def compose_services(path: Path) -> set[str]:
    services: set[str] = set()
    in_services = False
    for line in path.read_text().splitlines():
        if line.startswith("services:"):
            in_services = True
            continue
        if in_services and line and not line.startswith(" ") and not line.startswith("#"):
            in_services = False
        if in_services:
            match = re.match(r"^  ([a-z0-9][a-z0-9-]*):\s*$", line)
            if match:
                services.add(match.group(1))
    return services


def test_runbook_exists():
    assert RUNBOOK.exists(), "wiki/entities/operator-runbook.md is missing"


def test_runbook_covers_every_compose_service():
    documented = RUNBOOK.read_text()
    missing = sorted(
        service
        for path in COMPOSE_FILES
        for service in compose_services(path)
        if service not in documented
    )
    assert missing == [], f"compose services absent from the runbook: {missing}"


def test_runbook_uses_container_names_not_service_names_in_docker_exec():
    """`docker exec` takes a container. Using the compose service name fails at the worst moment."""
    containers = set()
    for path in COMPOSE_FILES:
        containers |= set(re.findall(r"container_name:\s*([A-Za-z0-9_.-]+)", path.read_text()))

    invoked = set(re.findall(r"docker exec(?:\s+-\S+)*\s+([A-Za-z0-9_.-]+)", RUNBOOK.read_text()))
    unknown = sorted(name for name in invoked if name not in containers)
    assert unknown == [], f"runbook runs docker exec against non-container names: {unknown}"


@pytest.mark.parametrize("label", sorted(FORBIDDEN))
def test_runbook_contains_no_sensitive_literals(label):
    text = RUNBOOK.read_text()
    hits = sorted(set(FORBIDDEN[label].findall(text)))
    assert hits == [], f"{label} found in the public runbook: {hits[:5]}"


def test_runbook_links_resolve():
    text = RUNBOOK.read_text()
    broken = []
    for target in re.findall(r"\[\[([^\]]+)\]\]", text):
        slug = target.split("|")[0].strip()
        if not (ROOT / "wiki" / f"{slug}.md").exists():
            broken.append(slug)
    assert broken == [], f"runbook links to missing wiki pages: {broken}"
