"""SQL migration implicit state scanner and status CHECK ratchet helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

SQL_LIFECYCLE_COL_RE = re.compile(
    r"^(?:.*_(?:at|trade_id)|evaluated_.*|closed_.*|cancelled_.*|canceled_.*|"
    r"exited_.*|filled_.*|is_champion|is_active|is_paused)$",
    re.IGNORECASE,
)
SQL_STATUS_COL_RE = re.compile(r"^(?:[a-zA-Z0-9_]*_)?status$", re.IGNORECASE)


@dataclass(frozen=True)
class SqlSignal:
    kind: str
    detail: str
    line: int
    weight: float


@dataclass
class _TableState:
    origin_file: str
    status_cols: set[str] = field(default_factory=set)
    nullable_lifecycle: set[str] = field(default_factory=set)
    checks: list[str] = field(default_factory=list)
    has_transition_trigger: bool = False


def strip_sql_comments(sql: str) -> str:
    """Remove -- line comments and /* ... */ block comments from SQL."""
    no_block = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", "", no_block)


def extract_paren_body(text: str, open_idx: int) -> str:
    """Return substring inside balanced parentheses starting at open_idx."""
    depth = 0
    for idx in range(open_idx, len(text)):
        ch = text[idx]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1 : idx]
    return text[open_idx + 1 :]


def _has_status_check_in_scope(scope_sql: str, col_name: str) -> bool:
    col_re = re.compile(rf"\b{re.escape(col_name)}\b", re.IGNORECASE)
    for m in re.finditer(r"\bCHECK\s*\(", scope_sql, re.IGNORECASE):
        if col_re.search(extract_paren_body(scope_sql, m.end() - 1)):
            return True
    return False


ALTER_TABLE_RE = re.compile(
    r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:public\.)?([a-zA-Z0-9_]+)\b([^;]*)(?:;|$)",
    re.IGNORECASE | re.DOTALL,
)
ADD_STATUS_COL_RE = re.compile(
    r"\bADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?\"?((?:[a-zA-Z0-9_]*_)?status)\"?\s+"
    r"(?:TEXT|VARCHAR(?:\s*\(\s*\d+\s*\))?)\b",
    re.IGNORECASE,
)


def _iter_alter_table_stmts(cleaned_sql: str) -> list[tuple[str, str]]:
    """Return (table_name, stmt_body) pairs for every ALTER TABLE statement."""
    return [(m.group(1).lower(), m.group(2)) for m in ALTER_TABLE_RE.finditer(cleaned_sql)]


def _table_alter_scopes(cleaned_sql: str, table: str) -> str:
    return "\n".join(stmt for tbl, stmt in _iter_alter_table_stmts(cleaned_sql) if tbl == table)


def find_unconstrained_status_columns(sql: str) -> list[str]:
    """Return table.column names for *status TEXT columns lacking a table-scoped CHECK."""
    cleaned = strip_sql_comments(sql)
    missing: list[str] = []

    for m in re.finditer(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)\s*\(",
        cleaned,
        re.IGNORECASE,
    ):
        table = m.group(1).lower()
        body = extract_paren_body(cleaned, m.end() - 1)
        scope = body + "\n" + _table_alter_scopes(cleaned, table)
        for col_m in re.finditer(
            r"(?:^|,)\s*\"?((?:[a-zA-Z0-9_]*_)?status)\"?\s+(?:TEXT|VARCHAR(?:\s*\(\s*\d+\s*\))?)\b",
            body,
            re.IGNORECASE | re.MULTILINE,
        ):
            col = col_m.group(1).lower()
            if not _has_status_check_in_scope(scope, col):
                missing.append(f"{table}.{col}")

    for table, stmt in _iter_alter_table_stmts(cleaned):
        scope = _table_alter_scopes(cleaned, table)
        for col_m in ADD_STATUS_COL_RE.finditer(stmt):
            col = col_m.group(1).lower()
            if not _has_status_check_in_scope(scope, col):
                missing.append(f"{table}.{col}")

    return sorted(set(missing))


def _parse_table_columns(body: str) -> tuple[set[str], set[str], list[str]]:
    status_cols: set[str] = set()
    nullable_lifecycle: set[str] = set()
    checks = [extract_paren_body(body, m.end() - 1) for m in re.finditer(r"\bCHECK\s*\(", body, re.IGNORECASE)]

    for raw_line in body.splitlines():
        line = raw_line.strip().rstrip(",")
        if not line or re.match(r"^(?:CONSTRAINT|PRIMARY|UNIQUE|FOREIGN|CHECK)\b", line, re.IGNORECASE):
            continue
        col_m = re.match(r'^"?([a-zA-Z_][a-zA-Z0-9_]*)"?\s+([A-Z]+)', line, re.IGNORECASE)
        if not col_m:
            continue
        col, col_type = col_m.group(1).lower(), col_m.group(2).upper()
        if SQL_STATUS_COL_RE.match(col) and col_type in {"TEXT", "VARCHAR"}:
            status_cols.add(col)
        if SQL_LIFECYCLE_COL_RE.match(col) and "NOT NULL" not in line.upper() and col != "created_at":
            nullable_lifecycle.add(col)
    return status_cols, nullable_lifecycle, checks


def _apply_migration(tables: dict[str, _TableState], filename: str, sql: str) -> None:
    cleaned = strip_sql_comments(sql)
    for m in re.finditer(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)\s*\(",
        cleaned,
        re.IGNORECASE,
    ):
        table = m.group(1).lower()
        status_cols, nullable_cols, checks = _parse_table_columns(extract_paren_body(cleaned, m.end() - 1))
        entry = tables.setdefault(table, _TableState(origin_file=f"db/migrations/{filename}"))
        entry.status_cols.update(status_cols)
        entry.nullable_lifecycle.update(nullable_cols)
        entry.checks.extend(checks)

    for m in re.finditer(r"DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)", cleaned, re.IGNORECASE):
        tables.pop(m.group(1).lower(), None)

    for table, stmt in _iter_alter_table_stmts(cleaned):
        if table not in tables:
            continue
        entry = tables[table]
        for chk in re.finditer(r"\bCHECK\s*\(", stmt, re.IGNORECASE):
            entry.checks.append(extract_paren_body(stmt, chk.end() - 1))
        for add in re.finditer(
            r"ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?\"?([a-zA-Z_][a-zA-Z0-9_]*)\"?\s+([A-Z]+)([^,;]*)",
            stmt,
            re.IGNORECASE,
        ):
            col, col_type, rest = add.group(1).lower(), add.group(2).upper(), add.group(3)
            if SQL_STATUS_COL_RE.match(col) and col_type in {"TEXT", "VARCHAR"}:
                entry.status_cols.add(col)
            if SQL_LIFECYCLE_COL_RE.match(col) and "NOT NULL" not in rest.upper() and col != "created_at":
                entry.nullable_lifecycle.add(col)

    for m in re.finditer(
        r"CREATE\s+TRIGGER\b[^;]*\bBEFORE\s+UPDATE\b[^;]*\bON\s+(?:public\.)?([a-zA-Z0-9_]+)",
        cleaned,
        re.IGNORECASE | re.DOTALL,
    ):
        if m.group(1).lower() in tables:
            tables[m.group(1).lower()].has_transition_trigger = True


def _check_covers_col(checks: list[str], col: str) -> bool:
    pat = re.compile(rf"\b{re.escape(col)}\b", re.IGNORECASE)
    return any(pat.search(c) for c in checks)


def _has_cross_column_check(checks: list[str], cols: set[str]) -> bool:
    for chk in checks:
        matched = sum(1 for col in cols if re.search(rf"\b{re.escape(col)}\b", chk, re.IGNORECASE))
        if matched >= 2 or (matched >= 1 and re.search(r"\bstatus\b", chk, re.IGNORECASE)):
            return True
    return False


def scan_migration_tables(sql_files: list[tuple[str, str]]) -> list[tuple[str, list[SqlSignal]]]:
    """Scan ordered SQL migrations and return (origin_file, signals) per flagged active table."""
    tables: dict[str, _TableState] = {}
    for filename, content in sql_files:
        _apply_migration(tables, filename, content)

    findings: list[tuple[str, list[SqlSignal]]] = []
    for table, state in sorted(tables.items()):
        signals: list[SqlSignal] = []
        for col in sorted(state.status_cols):
            if not _check_covers_col(state.checks, col):
                signals.append(
                    SqlSignal("unconstrained_status_col", f"table `{table}` column `{col}` has no CHECK", 1, 3.0)
                )
        if len(state.nullable_lifecycle) >= 2 and not (
            state.has_transition_trigger or _has_cross_column_check(state.checks, state.nullable_lifecycle)
        ):
            cols = ", ".join(sorted(state.nullable_lifecycle)[:5])
            signals.append(
                SqlSignal(
                    "nullable_lifecycle_cols",
                    f"table `{table}` has {len(state.nullable_lifecycle)} nullable lifecycle cols ({cols})",
                    1,
                    2.2 + 0.3 * len(state.nullable_lifecycle),
                )
            )
        if signals:
            findings.append((state.origin_file, signals))
    return findings
