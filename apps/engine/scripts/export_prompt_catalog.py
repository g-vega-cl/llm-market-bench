"""Export the engine's own prompt set into a shared, renderable catalogue.

The web app cannot import Python, so every "show our prompts" surface needs the
same text the engine sends to the models. This script is the only writer of
`packages/config/prompt-catalog.json`: it reads the canonical constants and
renders a deterministic catalogue, so a prompt edit in `apps/engine/core/llm/`
shows up in one regenerated file instead of a hand-copied duplicate.

Run: `./apps/engine/.venv/bin/python3 apps/engine/scripts/export_prompt_catalog.py`
`apps/engine/tests/test_prompt_catalog.py` fails when the committed file drifts.

Sections mirror the frozen / mutable split the autoresearcher depends on: the
header and output-format footer are constraints, only the middle block mutates.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.llm.bond_predictor_prompts import (
    BOND_PREDICTOR_CONSTRAINTS_FOOTER,
    BOND_PREDICTOR_CONSTRAINTS_HEADER,
    BOND_PREDICTOR_MUTABLE_STRATEGIES,
)
from core.llm.daily_predictor_prompts import (
    DAILY_PREDICTOR_CONSTRAINTS_FOOTER,
    DAILY_PREDICTOR_CONSTRAINTS_HEADER,
    DAILY_PREDICTOR_MUTABLE_STRATEGIES,
)
from core.llm.earnings_predictor_prompts import EARNINGS_PREDICTOR_PROMPT
from core.llm.max_pain_prompts import MAX_PAIN_DEFAULT_CRITERIA, MAX_PAIN_JEV_INSTRUCTIONS
from core.llm.pead_prompts import PEAD_DEFAULT_CRITERIA, PEAD_JEV_INSTRUCTIONS
from core.llm.predictor_prompts import (
    SECTOR_PREDICTOR_CONSTRAINTS_FOOTER,
    SECTOR_PREDICTOR_CONSTRAINTS_HEADER,
    SECTOR_PREDICTOR_MUTABLE_STRATEGIES,
)
from core.llm.prompts import (
    SYSTEM_PROMPT_CONSTRAINTS_FOOTER,
    SYSTEM_PROMPT_CONSTRAINTS_HEADER,
    SYSTEM_PROMPT_MUTABLE_STRATEGIES,
)
from core.llm.stock_picker_prompts import (
    STOCK_PICKER_CONSTRAINTS_FOOTER,
    STOCK_PICKER_CONSTRAINTS_HEADER,
    STOCK_PICKER_MUTABLE_STRATEGIES,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_PATH = REPO_ROOT / "packages" / "config" / "prompt-catalog.json"

HEADER_LABEL = "Constraints (frozen)"
STRATEGY_LABEL = "Strategy (mutable)"
FOOTER_LABEL = "Output format (frozen)"


def _section(label: str, text: str) -> dict[str, str]:
    return {"label": label, "text": text.strip()}


def _frozen_split(header: str, mutable: str, footer: str) -> list[dict[str, str]]:
    return [
        _section(HEADER_LABEL, header),
        _section(STRATEGY_LABEL, mutable),
        _section(FOOTER_LABEL, footer),
    ]


def _structured(prompt: Any) -> str:
    """Render an instructor-style request object the way the model receives it."""
    rows = [f"- {key}: {value}" for key, value in prompt.items()]
    return "\n".join(rows)


def _entry(
    *,
    slug: str,
    title: str,
    domain: str,
    summary: str,
    source: str,
    models: list[str],
    sections: list[dict[str, str]],
    extra_sections: list[dict[str, str]] | None = None,
    runtime_note: str = "",
) -> dict[str, Any]:
    """Render one catalogue entry.

    `models` holds `core.config` slot names, never vendor ids: the web resolves
    them through `packages/config/models.json`, so a model swap edits one file.
    `runtime_note` names whatever the engine composes on top of these constants.
    """
    all_sections = sections + (extra_sections or [])
    text = "\n\n".join(section["text"] for section in all_sections)
    return {
        "slug": slug,
        "title": title,
        "domain": domain,
        "summary": summary,
        "source": source,
        "models": models,
        "runtime_note": runtime_note,
        "sections": all_sections,
        "char_count": len(text),
    }


def build_catalog() -> dict[str, Any]:
    prompts = [
        _entry(
            slug="portfolio-core-analysis",
            title="Portfolio agent — baseline prompt constants",
            domain="portfolio",
            summary=(
                "The constants every portfolio agent call is built from: one tool-first LLM "
                "call per turn over point-in-time news, memories and technical filters, with "
                "the middle block as the only part the autoresearcher may rewrite."
            ),
            models=[
                "ANTHROPIC_MODEL",
                "GEMINI_MODEL",
                "OPENAI_MODEL",
                "DEEPSEEK_FLASH_MODEL",
                "MINIMAX_MODEL",
            ],
            runtime_note=(
                "At run time the factory swaps the strategy block for the track's active "
                "prompt, injects the enabled modular prompt blocks, and prepends a MiniMax-only "
                "tool-use preamble. This is the baseline those compose into."
            ),
            source="apps/engine/core/llm/prompts.py",
            sections=_frozen_split(
                SYSTEM_PROMPT_CONSTRAINTS_HEADER,
                SYSTEM_PROMPT_MUTABLE_STRATEGIES,
                SYSTEM_PROMPT_CONSTRAINTS_FOOTER,
            ),
        ),
        _entry(
            slug="daily-spy-predictor",
            title="Daily S&P 500 open-to-close predictor",
            domain="daily",
            summary=(
                "Predicts whether SPY closes above or below the 09:30 ET open, with a "
                "zero-mean base-rate mandate so a model cannot win by always guessing up."
            ),
            models=["DEEPSEEK_FLASH_MODEL", "MINIMAX_MODEL", "JEV_MODEL"],
            source="apps/engine/core/llm/daily_predictor_prompts.py",
            sections=_frozen_split(
                DAILY_PREDICTOR_CONSTRAINTS_HEADER,
                DAILY_PREDICTOR_MUTABLE_STRATEGIES,
                DAILY_PREDICTOR_CONSTRAINTS_FOOTER,
            ),
        ),
        _entry(
            slug="weekly-sector-predictor",
            title="Weekly sector predictor",
            domain="sector",
            summary=(
                "Ranks the eleven GICS sectors for the week ahead and names worst-sector "
                "avoidance, scored against a percentile baseline rather than a flat return."
            ),
            models=["DEEPSEEK_FLASH_MODEL", "MINIMAX_MODEL", "GEMINI_MODEL", "OPENAI_MODEL"],
            source="apps/engine/core/llm/predictor_prompts.py",
            sections=_frozen_split(
                SECTOR_PREDICTOR_CONSTRAINTS_HEADER,
                SECTOR_PREDICTOR_MUTABLE_STRATEGIES,
                SECTOR_PREDICTOR_CONSTRAINTS_FOOTER,
            ),
        ),
        _entry(
            slug="daily-stock-picker",
            title="Daily stock picker (three up, three down)",
            domain="picks",
            summary=(
                "Picks three names expected to outperform and three to underperform the "
                "benchmark on the day, long/short relative selection rather than direction."
            ),
            models=["DEEPSEEK_FLASH_MODEL", "MINIMAX_MODEL", "OPENAI_MODEL"],
            source="apps/engine/core/llm/stock_picker_prompts.py",
            sections=_frozen_split(
                STOCK_PICKER_CONSTRAINTS_HEADER,
                STOCK_PICKER_MUTABLE_STRATEGIES,
                STOCK_PICKER_CONSTRAINTS_FOOTER,
            ),
        ),
        _entry(
            slug="bond-yield-predictor",
            title="Bond yield predictor",
            domain="bond",
            summary=(
                "Forecasts the next session's direction for the long bond, with a "
                "baseline-carry strategy that only mutates inside the frozen constraints."
            ),
            models=["OPENAI_MODEL", "DEEPSEEK_FLASH_MODEL", "JEV_MODEL"],
            source="apps/engine/core/llm/bond_predictor_prompts.py",
            sections=_frozen_split(
                BOND_PREDICTOR_CONSTRAINTS_HEADER,
                BOND_PREDICTOR_MUTABLE_STRATEGIES,
                BOND_PREDICTOR_CONSTRAINTS_FOOTER,
            ),
        ),
        _entry(
            slug="earnings-day-one",
            title="Day-one earnings predictor",
            domain="earnings",
            summary=(
                "Calls the reaction to an earnings print before the options market prices "
                "it, using the pre-print tape, guidance framing and historical surprise streaks."
            ),
            models=["JEV_MODEL"],
            source="apps/engine/core/llm/earnings_predictor_prompts.py",
            sections=[_section("System prompt", EARNINGS_PREDICTOR_PROMPT)],
        ),
        _entry(
            slug="pead-drift",
            title="Post-earnings drift classifier",
            domain="pead",
            summary=(
                "Decides whether a name is set up for post-earnings announcement drift — "
                "the multi-day continuation after the print rather than the print itself."
            ),
            models=["JEV_MODEL"],
            source="apps/engine/core/llm/pead_prompts.py",
            sections=[_section("Instructions", PEAD_JEV_INSTRUCTIONS)],
            extra_sections=[
                _section("Default criteria", _structured(PEAD_DEFAULT_CRITERIA)),
            ],
        ),
        _entry(
            slug="max-pain-options",
            title="Options max-pain classifier",
            domain="options",
            summary=(
                "Judges whether the max-pain strike is likely to pin the underlying into "
                "expiry, from the open-interest profile and the distance to the strike."
            ),
            models=["JEV_MODEL"],
            source="apps/engine/core/llm/max_pain_prompts.py",
            sections=[_section("Instructions", MAX_PAIN_JEV_INSTRUCTIONS)],
            extra_sections=[
                _section("Default criteria", _structured(MAX_PAIN_DEFAULT_CRITERIA)),
            ],
        ),
    ]
    return {
        "version": 1,
        "generated_by": "apps/engine/scripts/export_prompt_catalog.py",
        "prompts": prompts,
    }


def render(catalog: dict[str, Any]) -> str:
    return json.dumps(catalog, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def write_catalog(path: Path = OUTPUT_PATH) -> Path:
    path.write_text(render(build_catalog()), encoding="utf-8")
    return path


if __name__ == "__main__":
    written = write_catalog()
    print(f"wrote {written}")
