"""Static contracts for the SQL in db/migrations — the checks a local psql run cannot give us.

A `CREATE OR REPLACE FUNCTION` is accepted with a body Postgres never validates, so a
migration can apply clean and fail on the first call (or fail at a later statement that
names a signature the file just dropped). Both happened in
20261126150000_execute_portfolio_trade_reasoning_trace.sql.
"""

import os
import re
from pathlib import Path

# Resolve from this file, never from the cwd: `../../db/migrations` from a worktree root
# lands in the main checkout and validates the wrong tree.
_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _migrations() -> list[tuple[str, str]]:
    if not _MIGRATIONS.is_dir():
        raise FileNotFoundError(f"Could not find {_MIGRATIONS}")
    return [
        (name, (_MIGRATIONS / name).read_text(encoding="utf-8"))
        for name in sorted(os.listdir(_MIGRATIONS))
        if name.endswith(".sql")
    ]


def _split_top_level(text: str) -> list[str]:
    """Split on commas that are not inside parens, quotes, or a dollar-quoted body."""
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    i = 0
    quote: str | None = None
    while i < len(text):
        ch = text[i]
        if quote:
            if quote == "$" and text.startswith("$$", i):
                quote = None
                current.append("$$")
                i += 2
                continue
            if ch == quote:
                quote = None
            current.append(ch)
        elif ch in ("'", '"'):
            quote = ch
            current.append(ch)
        elif text.startswith("$$", i):
            quote = "$"
            current.append("$$")
            i += 2
            continue
        elif ch == "(":
            depth += 1
            current.append(ch)
        elif ch == ")":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
        i += 1
    tail = "".join(current).strip()
    if tail:
        parts.append(tail)
    return parts


def _paren_span(text: str, start: int) -> tuple[str, int]:
    """Return (contents, index past the closing paren) for the group at `start`.

    Quoted strings and `$$` bodies are skipped, so `VALUES ('(', 2)` is two values, not
    an unbalanced-paren error.
    """
    assert text[start] == "("
    depth = 0
    i = start
    while i < len(text):
        ch = text[i]
        if ch == "'":
            i += 1
            while i < len(text):
                if text[i] == "'" and text[i + 1 : i + 2] == "'":
                    i += 2  # escaped quote inside a literal
                    continue
                if text[i] == "'":
                    break
                i += 1
        elif text.startswith("$$", i):
            end = text.find("$$", i + 2)
            if end == -1:
                raise AssertionError("unterminated $$ body")
            i = end + 1
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i], i + 1
        i += 1
    raise AssertionError("unbalanced parentheses")


def _paren_group(text: str, start: int) -> str:
    """Return the contents of the paren group beginning at `start` (which must be '(')."""
    return _paren_span(text, start)[0]


def _insert_arity_offenders(name: str, sql: str) -> tuple[list[str], int]:
    """Every `INSERT INTO t (…) VALUES (…)` in `sql` must supply one value per column.

    Returns the offending statements and how many INSERTs were actually compared, so a
    caller can tell a clean file from a scanner that matched nothing.
    """
    offenders: list[str] = []
    inspected = 0
    tuple_start = re.compile(r"\s*,\s*\(", re.IGNORECASE)
    for match in re.finditer(r"INSERT\s+INTO\s+[\w.\"]+\s*\(", sql, re.IGNORECASE):
        columns, after_columns = _paren_span(sql, match.end() - 1)
        n_columns = len(_split_top_level(columns))
        values_match = re.compile(r"\s*VALUES\s*\(", re.IGNORECASE).match(sql, after_columns)
        if not values_match:
            continue  # INSERT ... SELECT has no VALUES list to compare
        inspected += 1
        position = values_match.end() - 1
        while True:
            values, position = _paren_span(sql, position)
            n_values = len(_split_top_level(values))
            if n_values != n_columns:
                offenders.append(
                    f"{name}: INSERT INTO {sql[match.start() : match.end()][:50]!r} has "
                    f"{n_columns} columns but supplies {n_values} values"
                )
            next_tuple = tuple_start.match(sql, position)
            if not next_tuple:
                break
            position = next_tuple.end() - 1
    return offenders, inspected


def test_insert_column_lists_match_their_values():
    """`INSERT INTO t (a, b, c) VALUES (x, y)` is 3 columns and 2 values — reject it statically."""
    offenders: list[str] = []
    inspected = 0
    for name, sql in _migrations():
        found, count = _insert_arity_offenders(name, sql)
        offenders.extend(found)
        inspected += count
    # The floor keeps a broken scanner from passing silently; a migration that drops its
    # INSERT entirely is a behaviour change no static check can see.
    assert inspected >= 30, f"only {inspected} INSERT statements were inspected — the scanner is not matching"
    assert not offenders, "\n".join(offenders)


def test_insert_guard_handles_rows_quotes_and_selects():
    """The arity scan must survive a paren inside a literal and check every VALUES row."""
    quoted = "INSERT INTO public.t (a, b) VALUES ('(', 2), (3, 4);"
    assert _insert_arity_offenders("synthetic.sql", quoted) == ([], 1)

    multi_row = "INSERT INTO public.t (a, b, c) VALUES (1, 2, 3), (4, 5);"
    offenders, inspected = _insert_arity_offenders("synthetic.sql", multi_row)
    assert inspected == 1
    assert len(offenders) == 1 and "2 values" in offenders[0]

    select_only = "INSERT INTO public.t (a, b) SELECT a, b FROM public.u;"
    assert _insert_arity_offenders("synthetic.sql", select_only) == ([], 0)


_TYPE_START = re.compile(
    r"^(?:extensions\.|uuid|text|integer|int|int4|int8|bigint|smallint|numeric|decimal|real|double|"
    r"boolean|bool|jsonb|json|date|timestamp|timestamptz|time|interval|bytea|varchar|character|char|"
    r"vector|tsvector|serial|inet|money)",
    re.IGNORECASE,
)


def _function_arg_types(args: str) -> tuple[str, ...]:
    """Normalise a parameter list to bare types, dropping parameter names and defaults."""
    types = []
    for arg in _split_top_level(args):
        arg = re.split(r"\bDEFAULT\b|=", arg, maxsplit=1, flags=re.IGNORECASE)[0].strip()
        tokens = arg.split()
        if len(tokens) > 1 and not _TYPE_START.match(tokens[0]) and _TYPE_START.match(tokens[1]):
            tokens = tokens[1:]  # drop the parameter name, keep `double precision` intact
        types.append(" ".join(tokens).lower())
    return tuple(types)


def test_grants_name_a_signature_the_file_creates():
    """A file that recreates a function must not then GRANT/REVOKE/COMMENT an older arity."""
    offenders = []
    for name, sql in _migrations():
        created: dict[str, set[tuple[str, ...]]] = {}
        for match in re.finditer(
            r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(?:public\.)?(\w+)\s*\(", sql, re.IGNORECASE
        ):
            created.setdefault(match.group(1).lower(), set()).add(
                _function_arg_types(_paren_group(sql, match.end() - 1))
            )
        if not created:
            continue
        for match in re.finditer(
            r"(?:REVOKE|GRANT|COMMENT)[^;]*?ON\s+FUNCTION\s+(?:public\.)?(\w+)\s*\(",
            sql,
            re.IGNORECASE | re.DOTALL,
        ):
            fn = match.group(1).lower()
            if fn not in created:
                continue
            signature = _function_arg_types(_paren_group(sql, match.end() - 1))
            if signature not in created[fn]:
                offenders.append(
                    f"{name}: {match.group(0).split()[0].upper()} ON FUNCTION {fn} names "
                    f"{len(signature)} args {signature}, but the file creates {sorted(created[fn])}"
                )
    assert not offenders, "\n".join(offenders)
