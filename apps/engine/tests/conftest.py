"""Shared pytest fixtures specific to main.py integration tests.

Session-wide socket guards, dummy credentials, rate-limiter mocks, and embedding stubs
live in root apps/engine/conftest.py so every vertical-slice test inherits them.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.fixture
def fully_mocked_main():
    """Complete mocking for main.py dependencies to keep entrypoint tests hermetic."""
    with (
        patch("main.get_supabase_client") as mock_db,
        patch("main._stage_dust_cleanup", new_callable=AsyncMock) as mock_dust,
        patch("main.ingest_newsletters", new_callable=AsyncMock) as mock_ingest,
        patch("main.bulk_upsert_newsletter_snapshots"),
        patch("main.upsert_newsletter_snapshot") as mock_upsert,
        patch("main.Portfolio") as MockPortfolio,
        patch("execution.market_data.MarketDataManager") as MockMDM,
        patch("core.utils.MarketDataManager") as MockMDMUtils,
        patch("main.logger") as mock_logger,
    ):
        mock_portfolio_instance = MagicMock()
        MockPortfolio.return_value = mock_portfolio_instance
        mock_portfolio_instance.positions = {}
        mock_portfolio_instance.initialize = AsyncMock()
        mock_portfolio_instance.metrics = MagicMock(total_equity=10000, buying_power=8000, sma=10000)
        mock_portfolio_instance._check_and_sell_dust_positions = AsyncMock()
        mock_portfolio_instance.calculate_reg_t_metrics = MagicMock()
        mock_portfolio_instance.save_metrics = AsyncMock()
        mock_portfolio_instance.get_portfolio_summary = AsyncMock(return_value="Portfolio: $10,000 cash")

        mock_mdm_instance = MagicMock()
        MockMDM.return_value = mock_mdm_instance
        mock_mdm_instance.get_quote = AsyncMock(return_value=MagicMock(price=100.0, exists=True))
        mock_mdm_instance.get_quotes = AsyncMock(return_value={})
        mock_mdm_instance.get_history = AsyncMock(return_value=[])
        mock_mdm_instance.is_market_open = AsyncMock(return_value=True)
        mock_mdm_instance.is_trading_day = AsyncMock(return_value=True)

        mock_mdm_utils_instance = MagicMock()
        MockMDMUtils.return_value = mock_mdm_utils_instance
        mock_mdm_utils_instance.is_market_open = AsyncMock(return_value=True)

        yield {
            "db": mock_db,
            "dust_cleanup": mock_dust,
            "ingest": mock_ingest,
            "upsert": mock_upsert,
            "portfolio_cls": MockPortfolio,
            "portfolio": mock_portfolio_instance,
            "mdm_cls": MockMDM,
            "mdm": mock_mdm_instance,
            "mdm_utils": mock_mdm_utils_instance,
            "logger": mock_logger,
        }


@pytest.fixture(autouse=True)
def _session_open_by_default(monkeypatch):
    """Offline tests have no market calendar: describe a trade sent during the session."""
    try:
        from execution import attestation as _att
    except Exception:
        return
    monkeypatch.setattr(_att, "session_is_open", lambda *a, **k: True)
    monkeypatch.setattr(_att, "session_open_utc_iso", lambda *a, **k: "2026-12-02T14:30:00+00:00")
