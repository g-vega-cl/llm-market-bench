"""Tests to verify GitHub Actions workflow schedule configurations."""

import re
from pathlib import Path

import yaml


def test_workflow_schedule():
    """Verify that ingest.yml relies on Cloudflare Worker workflow_dispatch and does not have native schedule."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    ingest_yml_path = root / ".github" / "workflows" / "ingest.yml"

    assert ingest_yml_path.exists(), f"Could not find workflow file at {ingest_yml_path}"

    with open(ingest_yml_path) as f:
        config = yaml.safe_load(f)

    # PyYAML safe_load parses 'on' as boolean True
    on_key = "on" if "on" in config else True
    schedule = config.get(on_key, {}).get("schedule", [])
    assert not schedule, f"Expected no native schedule in ingest.yml, found: {schedule}"


def test_update_prices_workflow_removed():
    """The MiniPC daemon is the single owner of price fetching and strategy hooks.

    GitHub Actions no longer polls prices: the old update-prices.yml workflow was
    deleted so the same data can never be fetched and written by two schedulers.
    """
    root = Path(__file__).resolve().parent.parent.parent.parent
    prices_yml_path = root / ".github" / "workflows" / "update-prices.yml"

    assert not prices_yml_path.exists(), (
        "update-prices.yml must stay deleted: trading/runner.py owns quotes, marks, "
        "history refresh and the time-gated strategy hooks on the MiniPC"
    )

    runner_path = root / "apps" / "engine" / "trading" / "runner.py"
    runner_src = runner_path.read_text()
    for owned in (
        "run_systematic_strategy_hooks",
        "refresh_portfolio_marks",
        "fetch_benchmark_history",
    ):
        assert owned in runner_src, f"runner.py must own {owned}"


def _schedule_crons(workflow_path: Path) -> list[str]:
    with open(workflow_path) as f:
        config = yaml.safe_load(f)
    on_key = "on" if "on" in config else True
    schedule = config.get(on_key, {}).get("schedule", []) or []
    return [str(trigger["cron"]) for trigger in schedule if isinstance(trigger, dict) and "cron" in trigger]


def test_weekly_predictor_workflows_are_dispatch_only():
    """The weekly predictor lanes run on local systemd timers, not GitHub's scheduler.

    GitHub's ``schedule:`` trigger drifted up to ten hours late on this repo, so the
    three weekly lanes were moved to ``llm-bench-predictor-*.timer``. Their workflows
    must stay dispatch-only or the work runs twice.
    """
    root = Path(__file__).resolve().parent.parent.parent.parent
    for name in ("sector-predictions.yml", "daily-predictor.yml", "autoresearch.yml"):
        workflow = root / ".github" / "workflows" / name
        assert workflow.exists(), f"Could not find workflow file at {workflow}"
        assert _schedule_crons(workflow) == [], (
            f"{name} must not carry a schedule trigger; found {_schedule_crons(workflow)}"
        )


def test_sync_alpaca_workflow_is_dispatch_only():
    """The order-status sync runs on ``llm-bench-sync-alpaca.timer``.

    GitHub's ``*/15 13-21 * * 1-5`` cron fired zero times on 2026-12-14 while the
    session was open, so eleven fills read SUBMITTED on the site until a manual
    dispatch repaired them. The timer owns the cadence now; the workflow stays for
    that repair path only, and must not carry a schedule or the work runs twice.
    """
    root = Path(__file__).resolve().parent.parent.parent.parent
    workflow = root / ".github" / "workflows" / "sync-alpaca.yml"
    assert workflow.exists(), f"Could not find workflow file at {workflow}"
    assert _schedule_crons(workflow) == [], (
        f"sync-alpaca.yml must not carry a schedule trigger; found {_schedule_crons(workflow)}"
    )

    with open(workflow) as f:
        config = yaml.safe_load(f)
    on_key = "on" if "on" in config else True
    assert "workflow_dispatch" in config[on_key], "the manual repair dispatch must stay"


def test_daily_predictor_schedule_routes_to_autoresearch():
    """Verify daily-predictor.yml no longer routes schedule events and has no fragile hour check."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    predictor_yml_path = root / ".github" / "workflows" / "daily-predictor.yml"

    content = predictor_yml_path.read_text()
    # The schedule branch is gone with the trigger: every run is a dispatch now.
    assert 'elif [ "${{ github.event_name }}" = "schedule" ]; then' not in content
    # Must NOT have fragile HOUR=22 check that defaults to daily-predictor on runner delay
    assert '[ "$HOUR" = "22" ]' not in content, (
        'Found fragile \'[ "HOUR" = "22" ]\' check in daily-predictor.yml which fails on runner queue delays.'
    )


def test_daily_predictor_workflow_env_keys():
    """Verify daily-predictor.yml includes MINIMAX_API_KEY for the MiniMax model arena runner."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    predictor_yml_path = root / ".github" / "workflows" / "daily-predictor.yml"

    assert predictor_yml_path.exists(), f"Could not find workflow file at {predictor_yml_path}"

    with open(predictor_yml_path) as f:
        config = yaml.safe_load(f)

    jobs = config.get("jobs", {})
    predictor_job = jobs.get("run-daily-predictor", {})
    steps = predictor_job.get("steps", [])

    run_step = next((s for s in steps if s.get("name") == "Run Daily Predictor Command"), None)
    assert run_step is not None, "Could not find 'Run Daily Predictor Command' step in daily-predictor.yml"

    step_env = run_step.get("env", {})
    assert "MINIMAX_API_KEY" in step_env, f"Expected MINIMAX_API_KEY in step env, found: {list(step_env.keys())}"
    assert step_env["MINIMAX_API_KEY"] == "${{ secrets.MINIMAX_API_KEY }}"
    assert "ALPACA_API_KEY" in step_env, f"Expected ALPACA_API_KEY in step env, found: {list(step_env.keys())}"
    assert "ALPACA_SECRET_KEY" in step_env, f"Expected ALPACA_SECRET_KEY in step env, found: {list(step_env.keys())}"

    # Neither instrument trades in this workflow any more: the daemon's daily session lane
    # owns the 09:31 entry and the close-10/close-3 exits for SPY and TLT. Nothing here may
    # submit a daily order, or it would race the lane inside the window.
    assert not [s for s in steps if "daily-trade" in str(s.get("run", ""))], (
        "daily-predictor.yml must not submit daily trades; the session lane owns entry and exit"
    )
    assert not [s for s in steps if "Market-On-Open" in str(s.get("name", ""))]
    # The dispatch step runs `main.py ${{ inputs.command }}`, so a surviving choice would let a
    # manual run invoke the lane at any hour. The lane's window guard would refuse, but the
    # workflow should not offer the button at all.
    choices = str(config.get("on", config.get(True, {})) or "")
    assert "daily-trade" not in choices, "daily-trade must not be dispatchable from the workflow"

    # Duplicate audit-portfolios step was removed from daily-predictor.yml (owned by post-analysis.yml).
    assert not [s for s in steps if "audit-portfolios" in str(s.get("run", ""))], (
        "daily-predictor.yml must not duplicate audit-portfolios (scheduled in post-analysis.yml)"
    )


def test_generate_newsletter_workflow_schedule():
    """Verify generate-newsletter.yml relies on Cloudflare Worker workflow_dispatch and does not have native schedule."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    newsletter_yml_path = root / ".github" / "workflows" / "generate-newsletter.yml"

    assert newsletter_yml_path.exists(), f"Could not find workflow file at {newsletter_yml_path}"

    with open(newsletter_yml_path) as f:
        config = yaml.safe_load(f)

    on_key = "on" if "on" in config else True
    schedule = config.get(on_key, {}).get("schedule", [])
    assert not schedule, f"Expected no native schedule in generate-newsletter.yml, found: {schedule}"


def test_generate_newsletter_chains_daily_predictor():
    """Verify generate-newsletter.yml triggers daily-predictor.yml upon completion."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    newsletter_yml_path = root / ".github" / "workflows" / "generate-newsletter.yml"

    assert newsletter_yml_path.exists(), f"Could not find workflow file at {newsletter_yml_path}"

    with open(newsletter_yml_path) as f:
        config = yaml.safe_load(f)

    jobs = config.get("jobs", {})
    job = jobs.get("generate-newsletter", {})
    permissions = job.get("permissions", {})
    assert permissions.get("actions") == "write", f"Expected actions: write in job permissions, found: {permissions}"

    steps = job.get("steps", [])

    trigger_step = next(
        (
            s
            for s in steps
            if "daily-predictor" in s.get("name", "").lower() or "daily predictor" in s.get("name", "").lower()
        ),
        None,
    )
    assert trigger_step is not None, "Could not find step triggering daily-predictor in generate-newsletter.yml"
    assert "daily-predictor" in trigger_step.get("run", "")


def test_daily_predictor_safety_window_blocks_after_hours():
    """Verify daily-predictor.yml safety check blocks pre-market predictions after 9:30 AM ET (570 mins) without leaking past 20:00 UTC."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    predictor_yml_path = root / ".github" / "workflows" / "daily-predictor.yml"

    content = predictor_yml_path.read_text()
    assert '[ "$NY_MINUTES" -ge 570 ]' in content
    assert 'TZ="America/New_York"' in content
    # Crucial regression check: Must NOT have '< 1200' upper bound which let 20:00-24:00 UTC evening runs leak through
    assert "-lt 1200" not in content, (
        "Found fragile '-lt 1200' check in daily-predictor.yml which allows rogue evening runs after 8 PM UTC."
    )


def test_generate_newsletter_workflow_auto_session_and_safety():
    """Verify generate-newsletter.yml defaults to auto session, has 15m timeout, and blocks downstream predictor past 9:30 AM ET."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    newsletter_yml_path = root / ".github" / "workflows" / "generate-newsletter.yml"

    content = newsletter_yml_path.read_text()
    with open(newsletter_yml_path) as f:
        config = yaml.safe_load(f)

    on_key = "on" if "on" in config else True
    inputs = config.get(on_key, {}).get("workflow_dispatch", {}).get("inputs", {})
    session_input = inputs.get("session", {})

    assert session_input.get("default") == "auto", (
        f"Expected default 'auto' for session input, got {session_input.get('default')}"
    )
    assert "auto" in session_input.get("options", []), (
        f"Expected 'auto' in session options, got {session_input.get('options')}"
    )

    job = config.get("jobs", {}).get("generate-newsletter", {})
    assert job.get("timeout-minutes") == 15, f"Expected 15m timeout, got {job.get('timeout-minutes')}"

    # Verify downstream step guards against triggering daily-predictor past 9:30 AM ET (570 mins)
    assert '[ "$NY_MINUTES" -ge 570 ]' in content, (
        "Expected downstream trigger step to check for 9:30 AM ET (570 mins) cutoff."
    )
    assert 'TZ="America/New_York"' in content


def test_cron_dispatcher_917_schedule():
    """Verify apps/cron-dispatcher/src/index.ts targets 9:17 AM ET for open newsletter synthesis and no longer has 9:20 or 5:15 branches."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    index_ts_path = root / "apps" / "cron-dispatcher" / "src" / "index.ts"

    assert index_ts_path.exists(), f"Could not find index.ts file at {index_ts_path}"

    content = index_ts_path.read_text()
    assert "nyHour === 9 && nyMinute === 17" in content, (
        "Expected index.ts to check for nyHour === 9 && nyMinute === 17"
    )
    assert "nyHour === 9 && nyMinute === 20" not in content, (
        "Did not expect index.ts to have standalone 9:20 AM check (now chained from newsletter)"
    )
    assert "nyHour === 17 && nyMinute === 15" not in content, (
        "Did not expect index.ts to have standalone 5:15 PM check (now chained from close newsletter)"
    )


def test_cron_dispatcher_wrangler_triggers():
    """Verify apps/cron-dispatcher/wrangler.jsonc has <= 5 triggers including 9:17 AM ET (13:17 / 14:17 UTC)."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    wrangler_path = root / "apps" / "cron-dispatcher" / "wrangler.jsonc"

    assert wrangler_path.exists(), f"Could not find wrangler.jsonc at {wrangler_path}"

    with open(wrangler_path) as f:
        # wrangler.jsonc is JSON with comments/schema, but loads cleanly as yaml
        config = yaml.safe_load(f)

    crons = config.get("triggers", {}).get("crons", [])
    assert len(crons) <= 5, f"Expected at most 5 cron triggers for Workers Free plan, found {len(crons)}: {crons}"
    assert "17 13,14 * * MON-FRI" in crons, f"Expected '17 13,14 * * MON-FRI' in crons, found: {crons}"
    assert "0 21,22 * * MON-FRI" in crons, f"Expected '0 21,22 * * MON-FRI' in crons, found: {crons}"
    assert "35 13-16 * * MON-FRI" in crons, f"Expected '35 13-16 * * MON-FRI' in crons, found: {crons}"
    assert "30 19,20 * * MON-FRI" in crons, f"Expected '30 19,20 * * MON-FRI' in crons, found: {crons}"


def test_autoresearch_workflow_env_keys():
    """Verify autoresearch.yml includes MINIMAX_API_KEY for track_openai meta-evaluator LLM routing."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    autoresearch_yml_path = root / ".github" / "workflows" / "autoresearch.yml"

    assert autoresearch_yml_path.exists(), f"Could not find workflow file at {autoresearch_yml_path}"

    with open(autoresearch_yml_path) as f:
        config = yaml.safe_load(f)

    jobs = config.get("jobs", {})
    autoresearch_job = jobs.get("auto-research", {})
    steps = autoresearch_job.get("steps", [])

    run_step = next((s for s in steps if s.get("name") == "Run auto-research cycle"), None)
    assert run_step is not None, "Could not find 'Run auto-research cycle' step in autoresearch.yml"

    step_env = run_step.get("env", {})
    assert "MINIMAX_API_KEY" in step_env, f"Expected MINIMAX_API_KEY in step env, found: {list(step_env.keys())}"
    assert step_env["MINIMAX_API_KEY"] == "${{ secrets.MINIMAX_API_KEY }}"
    assert "MASSIVE_API_KEY" in step_env, f"Expected MASSIVE_API_KEY in step env, found: {list(step_env.keys())}"
    assert step_env["MASSIVE_API_KEY"] == "${{ secrets.MASSIVE_API_KEY }}"


def test_cleanup_workflow_env_keys():
    """Verify audit.yml cleanup step includes DEEPSEEK_API_KEY and GEMINI_API_KEY for memory consolidation."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    audit_yml_path = root / ".github" / "workflows" / "audit.yml"

    assert audit_yml_path.exists(), f"Could not find workflow file at {audit_yml_path}"

    with open(audit_yml_path) as f:
        config = yaml.safe_load(f)

    jobs = config.get("jobs", {})
    audit_job = jobs.get("audit", {})
    steps = audit_job.get("steps", [])

    cleanup_step = next((s for s in steps if s.get("name") == "Cleanup old records"), None)
    assert cleanup_step is not None, "Could not find 'Cleanup old records' step in audit.yml"

    step_env = cleanup_step.get("env", {})
    assert "DEEPSEEK_API_KEY" in step_env, f"Expected DEEPSEEK_API_KEY in cleanup env, found: {list(step_env.keys())}"
    assert step_env["DEEPSEEK_API_KEY"] == "${{ secrets.DEEPSEEK_API_KEY }}"
    assert "GEMINI_API_KEY" in step_env, f"Expected GEMINI_API_KEY in cleanup env, found: {list(step_env.keys())}"
    assert step_env["GEMINI_API_KEY"] == "${{ secrets.GEMINI_API_KEY }}"


def test_sector_trade_workflow_schedule_and_env():
    """Verify sector-trade.yml covers Monday entry and Friday exit with required environment variables."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    trade_yml_path = root / ".github" / "workflows" / "sector-trade.yml"

    assert trade_yml_path.exists(), f"Could not find workflow file at {trade_yml_path}"

    with open(trade_yml_path) as f:
        config = yaml.safe_load(f)

    on_key = "on" if "on" in config else True
    schedule = config.get(on_key, {}).get("schedule", [])
    cron_triggers = [t.get("cron") for t in schedule if isinstance(t, dict) and "cron" in t]

    assert "35 13,14 * * 1" in cron_triggers, f"Expected Monday 9:35 AM trigger in {cron_triggers}"
    assert "30 19,20 * * 5" in cron_triggers, f"Expected Friday 3:30 PM trigger in {cron_triggers}"

    jobs = config.get("jobs", {})
    trade_job = jobs.get("trade-sectors", {})
    steps = trade_job.get("steps", [])
    run_step = next((s for s in steps if s.get("name") == "Run Systematic Sector Trading"), None)
    assert run_step is not None

    step_env = run_step.get("env", {})
    assert "FMP_API_KEY" in step_env
    assert "ARCHIVE_DB_URL" in step_env
    assert "ARCHIVE_DB_SERVICE_ROLE_KEY" in step_env
    assert "ALPACA_API_KEY" in step_env
    assert "ALPACA_SECRET_KEY" in step_env


def test_generate_newsletter_workflow_openai_key():
    """Verify generate-newsletter.yml includes OPENAI_API_KEY for downstream company research."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    newsletter_yml_path = root / ".github" / "workflows" / "generate-newsletter.yml"

    assert newsletter_yml_path.exists(), f"Could not find workflow file at {newsletter_yml_path}"

    with open(newsletter_yml_path) as f:
        config = yaml.safe_load(f)

    jobs = config.get("jobs", {})
    job = jobs.get("generate-newsletter", {})
    steps = job.get("steps", [])

    run_step = next((s for s in steps if s.get("name") == "Run Newsletter Generator"), None)
    assert run_step is not None, "Could not find 'Run Newsletter Generator' step"

    step_env = run_step.get("env", {})
    assert "OPENAI_API_KEY" in step_env, f"Expected OPENAI_API_KEY in step env, found: {list(step_env.keys())}"
    assert step_env["OPENAI_API_KEY"] == "${{ secrets.OPENAI_API_KEY }}"


def test_sector_predictions_workflow_env_keys():
    """Verify sector-predictions.yml injects FRED_API_KEY and FMP_API_KEY into the sector predictor step."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    sector_yml_path = root / ".github" / "workflows" / "sector-predictions.yml"

    assert sector_yml_path.exists(), f"Could not find workflow file at {sector_yml_path}"

    with open(sector_yml_path) as f:
        config = yaml.safe_load(f)

    jobs = config.get("jobs", {})
    job = jobs.get("run-predictions", {})
    steps = job.get("steps", [])

    pred_step = next((s for s in steps if "sector_predictor.py" in s.get("run", "")), None)
    assert pred_step is not None, "Could not find sector_predictor.py step in sector-predictions.yml"

    step_env = pred_step.get("env", {})
    assert step_env.get("FRED_API_KEY") == "${{ secrets.FRED_API_KEY }}"
    assert step_env.get("FMP_API_KEY") == "${{ secrets.FMP_API_KEY }}"


def _eval_gh_if(expr: str, command: str) -> bool:
    """Evaluate a step's GitHub Actions `if` expression for a non-skipped command."""
    if not expr:
        return True
    py_expr = expr.replace("always()", "True").replace("steps.cmd.outputs.skip != 'true'", "True")
    py_expr = py_expr.replace("steps.cmd.outputs.command", repr(command))
    py_expr = py_expr.replace("&&", " and ").replace("||", " or ")
    return bool(eval(py_expr, {"__builtins__": {}}, {}))


def test_daily_predictor_no_duplicate_subcommand_execution():
    """Verify every workflow_dispatch action runs its target command exactly once."""
    root = Path(__file__).resolve().parent.parent.parent.parent
    predictor_yml_path = root / ".github" / "workflows" / "daily-predictor.yml"

    with open(predictor_yml_path) as f:
        config = yaml.safe_load(f)

    on_key = "on" if "on" in config else True
    options = config[on_key]["workflow_dispatch"]["inputs"]["action"]["options"]
    steps = config.get("jobs", {}).get("run-daily-predictor", {}).get("steps", [])

    run_step = next((s for s in steps if s.get("name") == "Run Daily Predictor Command"), None)
    assert run_step is not None, "Could not find 'Run Daily Predictor Command' step in daily-predictor.yml"
    assert _eval_gh_if(str(run_step.get("if", "")), "unknown-future-action") is False

    for action in options:
        invocations = []
        for step in steps:
            run_script = step.get("run", "")
            if "main.py " not in run_script:
                continue
            if not _eval_gh_if(str(step.get("if", "")), action):
                continue
            resolved = run_script.replace("${{ steps.cmd.outputs.command }}", action)
            if re.search(rf"main\.py {re.escape(action)}\s*$", resolved, re.MULTILINE):
                invocations.append(step.get("name"))
        assert len(invocations) == 1, f"Action {action!r} invoked {len(invocations)} times: {invocations}"


def test_workflow_task_scripts_bootstrap_engine_root():
    """Workflows that run ``tasks/<name>.py`` directly need the engine root on ``sys.path``.

    A bare ``./venv/bin/python3 tasks/smid_compounder_task.py`` puts ``apps/engine/tasks``
    on ``sys.path`` instead of ``apps/engine``, so every scheduled run dies on
    ``ModuleNotFoundError: No module named 'analytics'``. Each task script must either
    carry the sibling-task bootstrap or be invoked with a ``PYTHONPATH=.`` prefix.
    """
    root = Path(__file__).resolve().parent.parent.parent.parent
    engine = root / "apps" / "engine"
    bootstrap = "sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))"
    missing: list[str] = []

    for workflow in sorted((root / ".github" / "workflows").glob("*.yml")):
        config = yaml.safe_load(workflow.read_text()) or {}
        for job in (config.get("jobs") or {}).values():
            for step in job.get("steps") or []:
                for line in (step.get("run") or "").splitlines():
                    match = re.search(r"python3\s+(tasks/[\w./-]+\.py)", line)
                    if not match or "PYTHONPATH=." in line:
                        continue
                    script = engine / match.group(1)
                    if bootstrap not in script.read_text():
                        missing.append(f"{workflow.name}: {match.group(1)}")

    assert not missing, f"Workflow task scripts missing the apps/engine sys.path bootstrap: {missing}"
