"""Hermetic unit tests for apps/engine/state_audit.py."""

from __future__ import annotations

import json
from pathlib import Path

from hotspots import HotspotMetric
from state_audit import (
    audit_repo,
    format_terminal,
    scan_migrations,
    scan_python_source,
    scan_web_source,
)


def test_scan_python_detects_lifecycle_flag_sprawl_and_multi_none_guards():
    source = """
class OrderSession:
    def __init__(self):
        self.is_connected = False
        self.is_reconnecting = False
        self.has_synced = False
        self.closed_at = None

    def tick(self, row):
        if row.entry_trade_id is not None and row.exit_trade_id is None:
            return "open"
        if row.status == "pending" or row.status == "submitted":
            return "active"
        return "done"
"""
    signals = scan_python_source(source, "apps/engine/trading/session.py")
    kinds = {s.kind for s in signals}
    assert "class_lifecycle_flags" in kinds
    assert "multi_none_guard" in kinds
    assert "raw_status_literal" in kinds


def test_scan_python_ignores_clean_enum_and_small_dataclass():
    source = """
from enum import StrEnum

class JobPhase(StrEnum):
    IDLE = "idle"
    DONE = "done"

class JobView:
    def __init__(self):
        self.phase = JobPhase.IDLE
        self.name = "alpha"

def spread(y10, y2):
    if y10 is not None and y2 is not None:
        return y10 - y2
    return None
"""
    signals = scan_python_source(source, "apps/engine/core/job.py")
    assert signals == []


def test_scan_web_detects_correlated_use_state_and_ref_latches():
    source = """
import { useRef, useState } from 'react';

export function BotPanel() {
    const [isLoading, setIsLoading] = useState(false);
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [status, setStatus] = useState('idle');
    const inFlightRef = useRef(false);
    return null;
}
"""
    signals = scan_web_source(source, "apps/web/src/features/bots/BotPanel.tsx")
    kinds = {s.kind for s in signals}
    assert "correlated_use_state" in kinds
    assert "ref_latch" in kinds


def test_scan_web_ignores_single_union_state():
    source = """
import { useState } from 'react';

type Phase = { kind: 'idle' } | { kind: 'loading' } | { kind: 'error'; message: string };

export function CleanPanel() {
    const [phase, setPhase] = useState<Phase>({ kind: 'idle' });
    const blocksTabRef = useRef<HTMLButtonElement>(null);
    return null;
}
"""
    signals = scan_web_source(source, "apps/web/src/features/bots/CleanPanel.tsx")
    assert signals == []


def test_scan_migrations_flags_unconstrained_status_and_nullable_sentinels():
    sql_files = [
        (
            "20260101000000_create_orders.sql",
            """
            CREATE TABLE public.orders (
                id uuid PRIMARY KEY,
                status TEXT NOT NULL DEFAULT 'pending',
                submitted_at TIMESTAMPTZ,
                filled_at TIMESTAMPTZ,
                exit_trade_id UUID
            );
            """,
        ),
        (
            "20260102000000_create_clean_picks.sql",
            """
            CREATE TABLE public.clean_picks (
                id uuid PRIMARY KEY,
                status TEXT NOT NULL CHECK (status IN ('pending', 'evaluated', 'cancelled')),
                evaluated_at TIMESTAMPTZ,
                CONSTRAINT chk_eval CHECK (
                    (status = 'pending' AND evaluated_at IS NULL)
                    OR (status != 'pending' AND evaluated_at IS NOT NULL)
                )
            );
            """,
        ),
        (
            "20260103000000_create_and_drop.sql",
            """
            CREATE TABLE public.temp_jobs (id uuid, status TEXT NOT NULL);
            DROP TABLE public.temp_jobs;
            """,
        ),
    ]
    candidates = scan_migrations(sql_files)
    flagged_tables = {c.path: {s.kind for s in c.signals} for c in candidates}
    assert "db/migrations/20260101000000_create_orders.sql" in flagged_tables
    assert "unconstrained_status_col" in flagged_tables["db/migrations/20260101000000_create_orders.sql"]
    assert "nullable_lifecycle_cols" in flagged_tables["db/migrations/20260101000000_create_orders.sql"]
    assert "db/migrations/20260102000000_create_clean_picks.sql" not in flagged_tables
    assert "db/migrations/20260103000000_create_and_drop.sql" not in flagged_tables


def test_audit_repo_cross_ranks_with_hotspot_fix_ratio_and_domain_weight(tmp_path: Path):
    exec_file = tmp_path / "apps" / "engine" / "execution" / "runner.py"
    exec_file.parent.mkdir(parents=True)
    exec_file.write_text(
        "class ExecState:\n"
        "    def __init__(self):\n"
        "        self.is_open = False\n"
        "        self.is_filled = False\n"
        "        self.has_error = False\n",
        encoding="utf-8",
    )

    ui_file = tmp_path / "apps" / "web" / "src" / "features" / "demo" / "Demo.tsx"
    ui_file.parent.mkdir(parents=True)
    ui_file.write_text(
        "export function Demo() {\n"
        "  const [isLoading, setIsLoading] = useState(false);\n"
        "  const [isError, setIsError] = useState(false);\n"
        "  const [isReady, setIsReady] = useState(false);\n"
        "  return null;\n"
        "}\n",
        encoding="utf-8",
    )

    hotspots = {
        "apps/engine/execution/runner.py": HotspotMetric(
            path="apps/engine/execution/runner.py",
            churn=20,
            bug_fixes=10,
            fix_ratio=0.5,
            loc=120,
            score=200.0,
            risk_level="CRITICAL",
        )
    }

    report = audit_repo(tmp_path, hotspot_map=hotspots, top_n=10)
    assert len(report.candidates) == 2
    assert report.candidates[0].path == "apps/engine/execution/runner.py"
    assert report.candidates[0].final_score > report.candidates[1].final_score
    assert report.candidates[0].hotspot_fix_ratio == 0.5

    payload = json.loads(report.to_json())
    assert payload["total_candidates"] == 2
    rendered = format_terminal(report)
    assert "apps/engine/execution/runner.py" in rendered
    assert "50%" in rendered


def test_main_wires_run_git_log_into_hotspot_ranking(tmp_path: Path, monkeypatch, capsys):
    import state_audit

    target = tmp_path / "apps" / "engine" / "execution" / "orders.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        "class OrderFlow:\n"
        "    def __init__(self):\n"
        "        self.is_submitted = False\n"
        "        self.is_filled = False\n"
        "        self.has_error = False\n",
        encoding="utf-8",
    )

    fake_git = (
        "COMMIT:abc1234:::fix(orders): prevent double submit:::dev:::dev@x:::2026-12\n"
        "apps/engine/execution/orders.py\n"
        "COMMIT:def5678:::feat(orders): add order flow:::dev:::dev@x:::2026-12\n"
        "apps/engine/execution/orders.py\n"
    )
    monkeypatch.setattr(state_audit, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(state_audit, "run_git_log", lambda _since: fake_git)

    rc = state_audit.main(["--json", "--top", "5"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["candidates"][0]["path"] == "apps/engine/execution/orders.py"
    assert out["candidates"][0]["hotspot_fix_ratio"] == 0.5
    assert out["candidates"][0]["hotspot_churn"] == 2
