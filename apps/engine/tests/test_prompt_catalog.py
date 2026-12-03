"""Drift guard for `packages/config/prompt-catalog.json`.

The public prompt library renders the engine's own system prompts from that JSON,
so a prompt edit that never regenerates it ships a page that disagrees with what
the models actually receive. This test rebuilds the catalogue in memory and
compares it to the committed file.
"""

import importlib.util
import json
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = ENGINE_DIR.parent.parent
CATALOG_PATH = REPO_ROOT / "packages" / "config" / "prompt-catalog.json"
EXPORTER_PATH = ENGINE_DIR / "scripts" / "export_prompt_catalog.py"


def _load_exporter():
    spec = importlib.util.spec_from_file_location("export_prompt_catalog", EXPORTER_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_catalog_matches_the_engine_prompts():
    module = _load_exporter()
    committed = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    rebuilt = json.loads(module.render(module.build_catalog()))
    assert committed == rebuilt, (
        "packages/config/prompt-catalog.json is stale; run "
        "./apps/engine/.venv/bin/python3 apps/engine/scripts/export_prompt_catalog.py"
    )


def test_catalog_entries_are_renderable():
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    prompts = catalog["prompts"]
    assert len(prompts) >= 5
    assert len({prompt["slug"] for prompt in prompts}) == len(prompts)
    for prompt in prompts:
        assert prompt["title"]
        assert prompt["summary"]
        assert prompt["source"].startswith("apps/engine/core/llm/")
        assert prompt["sections"], prompt["slug"]
        for section in prompt["sections"]:
            assert section["label"].strip(), prompt["slug"]
            assert section["text"].strip(), f"{prompt['slug']} / {section['label']}"
        joined = "\n\n".join(section["text"] for section in prompt["sections"])
        assert prompt["char_count"] == len(joined)


def test_model_slots_resolve_against_the_shared_registry():
    """A renamed config slot must fail here, not render a blank model line."""
    models_json = json.loads((REPO_ROOT / "packages" / "config" / "models.json").read_text())
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    for prompt in catalog["prompts"]:
        assert prompt["models"], prompt["slug"]
        for slot in prompt["models"]:
            assert slot in models_json, f"{prompt['slug']} names unknown slot {slot}"


def test_portfolio_entry_is_labelled_as_baseline_constants():
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    portfolio = next(p for p in catalog["prompts"] if p["slug"] == "portfolio-core-analysis")
    assert "baseline" in portfolio["title"].lower()
    assert portfolio["runtime_note"].strip()


def test_every_domain_prompt_is_frozen_split_where_it_should_be():
    """The autoresearcher mutates one block; the constraints must stay separate."""
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    by_slug = {prompt["slug"]: prompt for prompt in catalog["prompts"]}
    for slug in ("portfolio-core-analysis", "daily-spy-predictor", "weekly-sector-predictor"):
        labels = [section["label"] for section in by_slug[slug]["sections"]]
        assert labels == [
            "Constraints (frozen)",
            "Strategy (mutable)",
            "Output format (frozen)",
        ]
