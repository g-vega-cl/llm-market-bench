---
tags: [cli, entry-point, routing, engine]
category: entity
---

# CLI Package

The `apps/engine/cli/` package is the command-line interface layer for the engine. It was extracted from the former monolithic `apps/engine/main.py` (which had grown past 1,200 LOC) so that argument parsing, command routing, and domain dispatch live in small, isolated vertical slices. `main.py` is now a thin entry point (< 150 LOC) that simply calls `run_cli()`.

## Structure

| Module | Responsibility |
| :--- | :--- |
| `cli/parser.py` | `build_parser()` — the single argparse schema. Declares the `command` positional (all `COMMAND_*` choices, including `COMMAND_RESEARCH_COMPANY`, and the stock-picker trio `COMMAND_STOCK_PICKER` / `COMMAND_EVALUATE_STOCK_PICKS` / `COMMAND_STOCK_PICKER_AUTORESEARCH`) and every shared flag (`--dry-run`, `--force`, `--track-id`, `--model`, `--action`, `--timeframe`, `--situation`, `--ticker`, `--cold-start`, `--days`, etc.). |
| `cli/router.py` | `DISPATCH_MAP` maps each command constant to its handler; `dispatch(args)` looks up and invokes the handler; `run_cli(args_list)` is the top-level entry point that parses then dispatches. |
| `cli/ingest.py` | Ingestion, calendar, government, cause-and-effect, post-analysis, and LIN Renko handlers. |
| `cli/predictions.py` | Daily predictor, prediction evaluation, daily/gainers postmortems, newsletter generation, on-demand company research, historical analog research, and the daily stock picker / stock-pick evaluation handlers. |
| `cli/trading.py` | Sector rotation, daily SPY MOO/target/close trades, Frontier Tech, and Future Forces thematic portfolios. |
| `cli/autoresearch.py` | Continuous autoresearch loops, bootstrap, daily autoresearch, multi-week backtests, and weekly stock-picker autoresearch. |
| `cli/audit.py` | Pipeline integrity audit, Alpaca reconciliation, read-only system health auditor, statistical trust audit (`audit-trust`), model epoch sync (`model-epoch`), and database cleanup. |

## Dispatch Flow

1. `run_cli()` builds the parser and parses `sys.argv` (or an explicit arg list).
2. `dispatch(args)` looks up `args.command` in `DISPATCH_MAP`.
3. The matched handler lazily imports its domain module and runs it via `asyncio.run(...)`. Unknown commands raise `ValueError`.

Handlers import their heavy dependencies lazily (inside the function body) so that unrelated commands do not pay the import cost and so tests can patch the domain modules directly.

## Company Research Command

`handle_research_company` (in `cli/predictions.py`) routes `COMMAND_RESEARCH_COMPANY` (`research-company`). It builds a `CompanyMention` from `--ticker` (default `NVDA`), optional `--name` / `--sector`, and calls `tasks.research_newsletter_tickers.research_single_target` with `session="on_demand"` and `force_refresh=args.force`, then prints the verdict and conviction score. See [[entities/company-research-reports]].

```bash
./apps/engine/.venv/bin/python3 apps/engine/main.py research-company --ticker NVDA [--force]
```

## Daily Stock Picker Commands

The Daily Stock Picker Arena (3 Up, 3 Down) exposes four commands. See [[entities/daily-stock-picker]].

| Command | Handler | Target |
| :--- | :--- | :--- |
| `stock-picker` (`COMMAND_STOCK_PICKER`) | `handle_stock_picker` → `tasks.stock_picker.run_daily_stock_picker(target_date=..., force=...)` | Morning multi-model arena that persists per-model and consensus baskets |
| `evaluate-stock-picks` (`COMMAND_EVALUATE_STOCK_PICKS`) | `handle_evaluate_stock_picks` → `tasks.evaluate_stock_picks.evaluate_stock_picks(target_date=..., force_recalc=...)` | Post-close RTH Open/Close evaluation of baskets and picks |
| `stock-picker-autoresearch` (`COMMAND_STOCK_PICKER_AUTORESEARCH`) | `handle_stock_picker_autoresearch` → `tasks.stock_picker_autoresearch.run_stock_picker_autoresearch(days=..., dry_run=..., cold_start=...)` | Weekly per-track prompt ratchet (Sunday 18:00 ET) |
| `picks-trade` (`COMMAND_PICKS_TRADE`) | `handle_picks_trade` → `execution.stock_picks_trading.run_picks_trade(action=..., target_date=..., dry_run=...)` | `sys-picks-*` long/short portfolio entry, close-print exit, or status |

The autoresearch handler accepts `--cold-start` (forcing a clean-sheet mutation), `--days` (rolling lookback window, default `7`), and the shared `--dry-run` flag.

```bash
./apps/engine/.venv/bin/python3 apps/engine/main.py stock-picker [--target-date YYYY-MM-DD] [--force]
./apps/engine/.venv/bin/python3 apps/engine/main.py evaluate-stock-picks [--target-date YYYY-MM-DD] [--force]
./apps/engine/.venv/bin/python3 apps/engine/main.py stock-picker-autoresearch [--days 7] [--cold-start] [--dry-run]
./apps/engine/.venv/bin/python3 apps/engine/main.py picks-trade --action entry|exit|status [--target-date YYYY-MM-DD] [--dry-run]
```

## Audit, Trust, and Epoch Commands

`cli/audit.py` routes diagnostic, statistical trust, and bookkeeping commands (35 commands total in `DISPATCH_MAP` on `main`; 36 with `daily-recap`, landing on `feat/agent-harness-unification`):
- `audit` (`COMMAND_AUDIT`): Pipeline integrity audit across LLM predictions and DB records.
- `audit-alpaca` (`COMMAND_AUDIT_ALPACA`): Reconciles simulated broker trade decisions against Alpaca API executions.
- `audit-portfolios` (`COMMAND_AUDIT_PORTFOLIOS`): Dispatches `run_portfolio_auditor_cli` in `apps/engine/audit/portfolio_auditor.py` (see [[entities/portfolio-auditor]]). Strictly read-only with no `--fix` flag: flags unliquidated Friday sector legs, missing daily SPY executions, entry-price drift (`INVALID_ENTRY_PRICE_DAILY_SPY`), and stale picks legs without modifying the ledger.
- `audit-trust` (`COMMAND_AUDIT_TRUST`): Runs `apps/engine/audit/strategy_trust.py` to compute Newey-West HAC p-values, sequential mSPRT, CUSUM decay, Alpaca receipt coverage, and 4-state promotion verdicts into `portfolio_trust_audits` and `portfolio_trust_audit_history` (see [[entities/strategy-trust]]).
- `model-epoch` (`COMMAND_MODEL_EPOCH`): Closes the open `portfolio_model_epochs` row and opens the next epoch for `--slot <slot>` after a model version bump in `packages/config/models.json`.
- `cleanup` (`COMMAND_CLEANUP`): Log retention and database table pruning.

## Design Notes

- Each router file is kept under 200 LOC, enforced by `apps/engine/tests/test_cli_decomposition.py`.
- `DISPATCH_MAP` completeness against all `COMMAND_*` constants is asserted by the same test suite.
- The `--action` flag is shared across `sector-trade`, `daily-trade`, and `picks-trade`; `daily-trade` routes `entry`/`open` and `exit`/`close` to the SPY session lane or the TLT bond lane by `--ticker`, while `picks-trade` routes `entry`/`open`, `exit`/`close`, and `status`. The retired `target-orders` action is gone, and `--ticker SPY` refuses `--target-date` because the session lane only trades its own window.

## Related

- [[entities/engine]] — the engine as a whole
- [[entities/pipeline]] — the orchestration layer the CLI dispatches into
- [[entities/daily-stock-picker]] — daily 3-UP / 3-DOWN equity selection arena
- [[entities/company-research-reports]] — the `research-company` command target
- [[entities/portfolio-auditor]] — system health auditor and auto-healer
- [[concepts/backfilled-trades]] — backfilled trade reconciliation and UI badges
- [[concepts/vertical-slice-islands]] — the decomposition principle behind this package
