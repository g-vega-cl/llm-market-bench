"""Configuration and environment setup for the AI Wall Street Engine.

This module loads environment variables, configures logging, and defines
constants used throughout the application.
"""

import json
import logging
import os
import re
from pathlib import Path

from dotenv import load_dotenv

# --- Paths ---
BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

# Load environment variables
load_dotenv(dotenv_path=ENV_PATH)

# --- Logging Configuration ---
LOG_FORMAT = "[%(asctime)s] [%(name)s] %(levelname)s: %(message)s"
logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("engine")


# --- Archive Database Configuration ---
def _resolve_archive_db_env(primary_key: str, legacy_key: str) -> str | None:
    value = os.getenv(primary_key)
    if value:
        return value
    legacy_value = os.getenv(legacy_key)
    if legacy_value:
        logger.warning(
            "Environment variable %s is deprecated; rename it to %s.",
            legacy_key,
            primary_key,
        )
    return legacy_value


ARCHIVE_DB_URL = _resolve_archive_db_env("ARCHIVE_DB_URL", "SUPABASE_PROJECT_URL")
ARCHIVE_DB_SERVICE_ROLE_KEY = _resolve_archive_db_env("ARCHIVE_DB_SERVICE_ROLE_KEY", "SUPABASE_SERVICE_ROLE_KEY")

# --- LLM API Keys ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
MINIMAX_API_KEY = os.getenv("MINIMAX_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
FREE_LLM_PROXY_URL = os.getenv("FREE_LLM_PROXY_URL", "https://llm.clvg.uk/v1").strip()
FREE_PROXY_MASTER_KEY = os.getenv("FREE_PROXY_MASTER_KEY", "")
AUTO_GO_MODEL = "auto-go"
AUTO_MODEL = "auto"

# --- Model Selection ---
# Loaded from the shared packages/config/models.json — the single source of truth.
# To change a model, edit that JSON file. Both Python and TypeScript read from it.
_MODELS_JSON = Path(__file__).resolve().parent.parent.parent.parent / "packages" / "config" / "models.json"
with open(_MODELS_JSON) as _f:
    _models = json.load(_f)

OPENAI_MODEL: str = _models["OPENAI_MODEL"]
ANTHROPIC_MODEL: str = _models["ANTHROPIC_MODEL"]
GEMINI_MODEL: str = _models["GEMINI_MODEL"]
GEMINI_EMBEDDING_MODEL: str = _models["GEMINI_EMBEDDING_MODEL"]
DEEPSEEK_MODEL: str = _models["DEEPSEEK_MODEL"]
DEEPSEEK_FLASH_MODEL: str = _models["DEEPSEEK_FLASH_MODEL"]
MINIMAX_MODEL: str = _models["MINIMAX_MODEL"]
JEV_MODEL: str = _models.get("JEV_MODEL", "~typesafe/jev-latest")

# Version-free portfolio owner id per model family. A model version bump edits the
# `*_MODEL` value plus this map; the portfolio row (owner_id, UUID, equity, history)
# continues and the version is recorded per trade (`trades.model_version` / epochs).
PORTFOLIO_MODELS: dict[str, str] = dict(_models.get("PORTFOLIO_MODELS", {}))
MODEL_TO_PORTFOLIO_OWNER: dict[str, str] = {model: slot for slot, model in PORTFOLIO_MODELS.items()}


def portfolio_owner_for_model(model_name: str | None) -> str:
    """Return the version-free portfolio owner id for a model id (slots and unknown ids pass through)."""
    clean = str(model_name or "").strip()
    if not clean:
        return ""
    if clean in PORTFOLIO_MODELS:
        return clean
    return MODEL_TO_PORTFOLIO_OWNER.get(clean, clean)


def model_for_portfolio(owner_id: str | None) -> str:
    """Return the model version currently mapped to a portfolio owner (unmapped owners pass through)."""
    clean = str(owner_id or "").strip()
    if not clean:
        return ""
    return PORTFOLIO_MODELS.get(clean, clean)


# Weights for consensus protocol (higher = more influence)
# Explicitly covers all models in packages/config/models.json — see P1 fix
MODEL_WEIGHTS = {
    OPENAI_MODEL: 1.0,
    ANTHROPIC_MODEL: 1.0,
    GEMINI_MODEL: 1.0,
    DEEPSEEK_MODEL: 1.0,
    DEEPSEEK_FLASH_MODEL: 1.0,
    MINIMAX_MODEL: 1.0,
}

# Guard: ensure every active model has a weight entry
assert MINIMAX_MODEL in MODEL_WEIGHTS, "MODEL_WEIGHTS missing MINIMAX_MODEL"
assert DEEPSEEK_FLASH_MODEL in MODEL_WEIGHTS, "MODEL_WEIGHTS missing DEEPSEEK_FLASH_MODEL"

# Dedup threshold for memory promotion — decoupled from semantic grouping (0.75)
# Using 0.90 prevents false collisions like Sim 0.77 (Gas Pipeline vs AI Chips) seen 2026-08-27
MEMORY_DEDUP_THRESHOLD = 0.90

# --- Gmail Configuration ---
GMAIL_EMAIL = os.getenv("GMAIL_EMAIL")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
GMAIL_CREDENTIALS_JSON = os.getenv("GMAIL_CREDENTIALS_JSON")
GMAIL_TOKEN_JSON = os.getenv("GMAIL_TOKEN_JSON")
GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


# --- Newsletter Configuration ---
NEWSLETTER_SENDERS = [
    "no-reply@connect.etoro.com",
    "crew@morningbrew.com",
    "notifications@e-news.wealthsimple.com",
    "squad@thedailyupside.com",
    "noreply@news.bloomberg.com",
    "newsletter+211@tradingcentral.com",
    "daily@chartr.co",
    "brewmarkets@morningbrew.com",
    "contact@stockanalysis.com",
    "themacrocompass@substack.com",
    "markets@axios.com",
    "calculatedrisk@substack.com",
    "macro@axios.com",
    "techbrew@morningbrew.com",
    "closer@axios.com",
    "ftav@substack.com",
    "thebearcave@substack.com",
    "ideabrunch@substack.com",
    "william@puck.new",
    "hello@snacks.robinhood.com",
    "netinterest@substack.com",
    "newsletter@investingmail.com",
    "email@stratechery.com",
    "puck@puck.news",
]
# --- Memory Retention & Decay (Step 15+) ---
MEMORIES_RELEVANCE_DECAY_HALF_LIFE_DAYS = 30  # Memories lose 50% relevance every 30 days
MEMORIES_DECAY_THRESHOLD = 0.05  # Stop decaying if relevance drops below this

# --- Commands ---
COMMAND_INGEST = "ingest"
COMMAND_WEEKEND_INGEST = "weekend-ingest"
COMMAND_POST_ANALYSIS = "post-analysis"
COMMAND_GOVERNMENT = "government"
COMMAND_CALENDAR = "calendar"
COMMAND_CAUSE_AND_EFFECT = "analyze-impact"
COMMAND_AUDIT = "audit"
COMMAND_AUTORESEARCH = "autoresearch"
COMMAND_BOOTSTRAP_AUTORESEARCH = "bootstrap-autoresearch"
COMMAND_CLEANUP = "cleanup"
COMMAND_DAILY_PREDICTOR = "daily-predictor"
COMMAND_EVALUATE_DAILY_PREDICTIONS = "evaluate-daily-predictions"
COMMAND_DAILY_AUTORESEARCH = "daily-autoresearch"
COMMAND_BACKTEST_DAILY_AUTORESEARCH = "backtest-daily-autoresearch"
COMMAND_SEED_DAILY_PREDICTOR = "seed-daily-predictor"
COMMAND_GENERATE_NEWSLETTER = "generate-newsletter"
COMMAND_RESEARCH_COMPANY = "research-company"
COMMAND_LIN_RENKO = "lin-renko"
COMMAND_AUDIT_ALPACA = "audit-alpaca"
COMMAND_ALLOCATION_BOOKS = "allocation-books"
COMMAND_FRONTIER_TECH = "frontier-tech"
COMMAND_SECTOR_TRADE = "sector-trade"
COMMAND_GAINERS_POSTMORTEM = "gainers-postmortem"
COMMAND_HISTORICAL_ANALOG = "analog"
COMMAND_FUTURE_FORCES = "future-forces"
COMMAND_TAIL_RISK = "tail-risk"
COMMAND_DAILY_POSTMORTEM = "daily-postmortem"
COMMAND_DAILY_TRADE = "daily-trade"
COMMAND_PICKS_TRADE = "picks-trade"
COMMAND_AUDIT_PORTFOLIOS = "audit-portfolios"
COMMAND_AUDIT_TRUST = "audit-trust"
COMMAND_MODEL_EPOCH = "model-epoch"
COMMAND_EARNINGS_PREDICTOR = "earnings-predictor"
COMMAND_EVALUATE_EARNINGS_PREDICTIONS = "evaluate-earnings-predictions"
COMMAND_STOCK_PICKER = "stock-picker"
COMMAND_EVALUATE_STOCK_PICKS = "evaluate-stock-picks"
COMMAND_STOCK_PICKER_AUTORESEARCH = "stock-picker-autoresearch"
COMMAND_LIVE_TRADER_AUTORESEARCH = "live-trader-autoresearch"
COMMAND_ETORO_STATUS = "etoro-status"
COMMAND_ETORO_SMOKE = "etoro-smoke"
COMMAND_ETORO_SYNC_INITIAL = "etoro-sync-initial"
COMMAND_SWARM_DAILY = "swarm-daily"
COMMAND_SWARM_AUTORESEARCH = "swarm-autoresearch"
COMMAND_SWARM_TRUST = "swarm-trust"


# --- Content Constants ---
NO_CONTENT_FOUND = "No content found"

# --- Momentum Analysis Configuration ---
MOMENTUM_SIMILARITY_THRESHOLD = 0.75
MOMENTUM_BASELINE_DAYS = 30
MOMENTUM_EXTENDED_WINDOW_DAYS = 90
MOMENTUM_CONCEPT_MERGE_THRESHOLD = 0.85
MOMENTUM_DECAY_HALF_LIFE_DAYS = 28  # Velocity halves every 28 days of inactivity

# --- Financial Data Configuration ---
FMP_API_KEY = os.getenv("FMP_API_KEY")
FRED_API_KEY = os.getenv("FRED_API_KEY", "")
FRED_CACHE_TTL_HOURS = int(os.getenv("FRED_CACHE_TTL_HOURS", 12))

# --- Monid free-tier ingestion lane ---
# The key is the only setting: the lane runs whenever it is non-empty, and $0 endpoints are
# enforced in code (see ingest/monid_news.py).
MONID_API_KEY = os.getenv("MONID_API_KEY", "")

# --- Treg free-tier X catalyst lane ---
# Presence of the team token is the enable switch; the lane only calls the literal
# `treg.x.search.posts:free` job with a $0 route cap (see ingest/treg_news.py).
TREG_TOKEN = os.getenv("TREG_TOKEN", "")

# --- Self-hosted Firecrawl (workstation) ---
FIRECRAWL_BASE_URL = os.getenv("FIRECRAWL_BASE_URL", "").rstrip("/")

MASSIVE_API_KEY = os.getenv("MASSIVE_API_KEY") or os.getenv("POLYGON_API_KEY", "")
MASSIVE_BASE_URL = os.getenv("MASSIVE_BASE_URL", "https://api.polygon.io").rstrip("/")
OPTIONS_CACHE_TTL_SECONDS = int(os.getenv("OPTIONS_CACHE_TTL_SECONDS", 3600))  # 1 hour default
MACRO_OPTIONS_TICKERS: tuple[str, ...] = tuple(
    t.strip().upper() for t in os.getenv("MACRO_OPTIONS_TICKERS", "SPY,QQQ,IWM,GLD").split(",") if t.strip()
)
FINANCIAL_PROVIDER = os.getenv("FINANCIAL_PROVIDER", "fmp")

# --- Validation Guardrails ---
MIN_MARKET_CAP_BILLIONS = 2.0
MAX_PRICE_DEVIATION_PCT = 5.0
MIN_TRADE_VALUE = 1000.0  # Minimum purchase/sell value for LLM-driven trades
# Per-position weight ceiling applied to LLM BUY sizing, percent of total equity.
# The 22% cap used to live only in prompts; 0 disables the clamp.
MAX_POSITION_WEIGHT_PCT = float(os.getenv("MAX_POSITION_WEIGHT_PCT", "22"))
FINANCIAL_API_THROTTLE_SECONDS = 0.2
MARKET_DATA_CACHE_TTL_SECONDS = int(
    os.getenv("MARKET_DATA_CACHE_TTL_SECONDS", 300)
)  # Default 5-minute cache TTL for market data
MARKET_DATA_RETRIES = int(os.getenv("MARKET_DATA_RETRIES", 2))

# --- Alpaca Paper Trading Configuration ---
# Enable web search grounding for LLM agents
ENABLE_ANTHROPIC_WEB_SEARCH = os.getenv("ENABLE_ANTHROPIC_WEB_SEARCH", "true").lower() == "true"
ENABLE_GEMINI_WEB_SEARCH = os.getenv("ENABLE_GEMINI_WEB_SEARCH", "true").lower() == "true"
ENABLE_OPENAI_WEB_SEARCH = (
    os.getenv("ENABLE_OPENAI_WEB_SEARCH", "false").lower() == "true"
)  # Limited support in Chat API
ENABLE_DEEPSEEK_WEB_SEARCH = os.getenv("ENABLE_DEEPSEEK_WEB_SEARCH", "true").lower() == "true"

# Anthropic web search tool version
# Use 'web_search_20250305' for ZDR compliance, 'web_search_20260209' for dynamic filtering
ANTHROPIC_WEB_SEARCH_VERSION = os.getenv("ANTHROPIC_WEB_SEARCH_VERSION", "web_search_20250305")

# Maximum web searches per request
ANTHROPIC_MAX_WEB_SEARCHES = int(os.getenv("ANTHROPIC_MAX_WEB_SEARCHES", "3"))

# MiniMax Anthropic-format base URL (M3 supports both OpenAI- and Anthropic-compatible endpoints).
# Default per https://platform.minimax.io/docs/api-reference/text-anthropic-api.md
MINIMAX_ANTHROPIC_BASE_URL = os.getenv("MINIMAX_ANTHROPIC_BASE_URL", "https://api.minimax.io/anthropic")

# --- Auto-Research Configuration ---
# Model used for the weekly meta-evaluation (prompt improvement).
# Defaults to DeepSeek Flash; override via AUTORESEARCH_MODEL env var.
AUTORESEARCH_MODEL = os.getenv("AUTORESEARCH_MODEL", DEEPSEEK_FLASH_MODEL)

# Which agent portfolios receive auto-researched prompts (experiment group).
# The remaining agents use the hardcoded baseline prompt (control group).
AUTORESEARCH_EXPERIMENT_OWNER_IDS = frozenset(_models.get("AUTORESEARCH_EXPERIMENT_OWNER_IDS", []))

# Auto-research multi-track mappings (track_id -> list of owner_ids)
AUTORESEARCH_TRACKS = dict(_models.get("AUTORESEARCH_TRACKS", {}))

# Auto-research track meta-evaluator LLM models (track_id -> model_name)
AUTORESEARCH_TRACK_MODELS = dict(
    _models.get(
        "AUTORESEARCH_TRACK_MODELS",
        {
            "track_default": DEEPSEEK_FLASH_MODEL,
            "track_claude": DEEPSEEK_FLASH_MODEL,
            "track_openai": MINIMAX_MODEL,
        },
    )
)

# Retired portfolios: rows are preserved forever, but they are no longer active.
# Declared once in packages/config/models.json and read by both the Python engine
# (bulk price-update mark-to-market) and the web layer (is_active derivation).
ARCHIVED_PORTFOLIO_OWNER_IDS = frozenset(_models.get("ARCHIVED_PORTFOLIO_OWNER_IDS", []))


def _normalize_owner_id(owner_id: str | None) -> str:
    if not owner_id:
        return ""
    return re.sub(r"[\s_-]+", "-", str(owner_id).lower()).strip("-")


_NORMALIZED_ARCHIVED_OWNER_IDS = frozenset(_normalize_owner_id(oid) for oid in ARCHIVED_PORTFOLIO_OWNER_IDS)


def is_archived_portfolio(owner_id: str | None) -> bool:
    """Return True when this portfolio owner is retired and must stop being updated."""
    if not owner_id:
        return False
    return _normalize_owner_id(owner_id) in _NORMALIZED_ARCHIVED_OWNER_IDS


# Canonical Daily SPY system portfolio allowlist (derived from models.json; excludes OPENAI_MODEL / gpt-6-luna).
SYS_DAILY_SPY_OWNER_PREFIX = "sys-daily-spy-"
SYS_DAILY_SPY_CLOSE_OWNER_PREFIX = "sys-daily-spy-close-"
# TLT has one family only: every bond prediction trades the close-exit lane.
SYS_DAILY_TLT_CLOSE_OWNER_PREFIX = "sys-daily-tlt-close-"
ALLOWED_DAILY_SPY_MODELS: frozenset[str] = frozenset({DEEPSEEK_FLASH_MODEL, MINIMAX_MODEL, JEV_MODEL})


def is_allowed_daily_spy_model(model_name: str | None) -> bool:
    """Return True when model_name belongs to the active Daily SPY predictor arena."""
    if not isinstance(model_name, str) or not model_name:
        return False
    return model_name in ALLOWED_DAILY_SPY_MODELS


def _allowed_daily_spy_owner_suffixes() -> frozenset[str]:
    """Portfolio owner suffixes allowed in the Daily SPY arena (slots for the allowed models)."""
    return frozenset(portfolio_owner_for_model(model_name) for model_name in ALLOWED_DAILY_SPY_MODELS)


def is_allowed_daily_spy_owner(owner_id: str | None) -> bool:
    """Return True when owner_id is an active, canonical Daily SPY system portfolio."""
    if not isinstance(owner_id, str) or not owner_id or owner_id != owner_id.strip():
        return False
    if is_archived_portfolio(owner_id):
        return False
    suffixes = _allowed_daily_spy_owner_suffixes()
    if owner_id.startswith(SYS_DAILY_SPY_CLOSE_OWNER_PREFIX):
        return owner_id.removeprefix(SYS_DAILY_SPY_CLOSE_OWNER_PREFIX) in suffixes
    if owner_id.startswith(SYS_DAILY_SPY_OWNER_PREFIX):
        suffix = owner_id.removeprefix(SYS_DAILY_SPY_OWNER_PREFIX)
        return suffix in suffixes and "jev" not in suffix.lower()
    return False


def assert_allowed_daily_spy_owner(owner_id: str | None) -> None:
    """Reject creating or initializing unapproved or archived sys-daily-spy* portfolios."""
    raw = "" if owner_id is None else str(owner_id)
    if raw.strip().startswith("sys-daily-spy") and not is_allowed_daily_spy_owner(owner_id):
        raise ValueError(
            f"Refusing to create or initialize unapproved daily SPY portfolio '{raw}'. "
            f"Allowed models: {sorted(ALLOWED_DAILY_SPY_MODELS)}"
        )


def resolve_daily_spy_owners(model_name: str | None, expected_return_pct: float | None = 0.0) -> list[str]:
    """Return the canonical active sys-daily-spy* owner IDs for an allowed Daily SPY model."""
    clean_model = str(model_name or "").strip()
    if not is_allowed_daily_spy_model(clean_model):
        return []
    owner_suffix = portfolio_owner_for_model(clean_model)
    target_pct = abs(float(expected_return_pct)) if expected_return_pct is not None else 0.0
    candidates = [f"{SYS_DAILY_SPY_CLOSE_OWNER_PREFIX}{owner_suffix}"]
    if target_pct > 0.0:
        candidates.append(f"{SYS_DAILY_SPY_OWNER_PREFIX}{owner_suffix}")
    return [oid for oid in candidates if is_allowed_daily_spy_owner(oid)]


# --- Alpaca Paper Trading Configuration ---
# Hardcoded constant — single source of truth for the audit layer.
ALPACA_ENABLED = True
ALPACA_API_KEY = os.getenv("ALPACA_API_KEY")
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY")
# Second paper account: every sell receipt goes here, so a buy and a sell for the same
# symbol are never open on one account at the same time (Alpaca 40310000).
ALPACA_API_KEY_ACC0002 = os.getenv("ALPACA_API_KEY_ACC0002")
ALPACA_SECRET_KEY_ACC0002 = os.getenv("ALPACA_SECRET_KEY_ACC0002")
SECONDARY_ACCOUNT_ENABLED = bool(ALPACA_API_KEY_ACC0002 and ALPACA_SECRET_KEY_ACC0002)
ALPACA_PAPER_ENDPOINT = "https://paper-api.alpaca.markets"  # Hardcoded — not configurable

# --- eToro Mirror Credentials (secrets only; mode/budgets live in execution/etoro_mirror.py) ---
ETORO_PUBLIC_KEY = os.getenv("ETORO_PUBLIC_KEY", "").strip()
ETORO_PRIVATE_KEY = os.getenv("ETORO_PRIVATE_KEY", "").strip()
