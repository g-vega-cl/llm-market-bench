"""Hermetic tests for the starter recipe catalogue and its idempotent seeder."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from recipes.push_schema import PushStrategy
from recipes.starter_templates import load_starter_recipes, seed_starter_recipes


def _existing_rows() -> list[dict[str, object]]:
    """Seeded rows that already match the catalogue, as the DB returns them."""
    rows: list[dict[str, object]] = []
    for index, template in enumerate(load_starter_recipes()):
        rows.append(
            {
                "id": f"template-{index}",
                "name": template["name"],
                "description": template.get("description", ""),
                "cadence": template.get("cadence", "3h"),
                "graph_json": template,
            }
        )
    return rows


def test_seed_starter_recipes_inserts_missing_templates():
    sb = MagicMock()
    tbl = MagicMock()
    sb.table.return_value = tbl

    tbl.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = []

    count = seed_starter_recipes(sb)
    assert count == len(load_starter_recipes())
    assert tbl.insert.call_count == count
    first_row = tbl.insert.call_args_list[0][0][0]
    assert first_row["is_template"] is True
    assert first_row["is_public"] is True
    assert first_row["graph_json"]["version"] == "2.0-push"
    assert tbl.update.call_count == 0


def test_seed_starter_recipes_is_idempotent():
    sb = MagicMock()
    tbl = MagicMock()
    sb.table.return_value = tbl

    tbl.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = (
        _existing_rows()
    )

    count = seed_starter_recipes(sb)
    assert count == 0
    tbl.insert.assert_not_called()
    tbl.update.assert_not_called()


def test_seed_starter_recipes_repairs_a_drifted_template_row():
    """A catalogue edit must reach the row forks and backtests actually read."""
    sb = MagicMock()
    tbl = MagicMock()
    sb.table.return_value = tbl

    rows = _existing_rows()
    rows[0]["description"] = "stale text"
    rows[0]["graph_json"] = load_starter_recipes()[0] | {"description": "stale text"}
    tbl.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = rows

    count = seed_starter_recipes(sb)
    assert count == 1
    tbl.insert.assert_not_called()
    assert tbl.update.call_count == 1
    changes = tbl.update.call_args_list[0][0][0]
    assert changes["graph_json"] == load_starter_recipes()[0]
    assert changes["description"] == load_starter_recipes()[0].get("description", "")
    tbl.update.return_value.eq.assert_called_with("id", "template-0")


def test_seed_starter_recipes_updates_cadence_without_touching_updated_at():
    sb = MagicMock()
    tbl = MagicMock()
    sb.table.return_value = tbl

    rows = _existing_rows()
    rows[1]["cadence"] = "not-a-cadence"
    tbl.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = rows

    assert seed_starter_recipes(sb) == 1
    changes = tbl.update.call_args_list[0][0][0]
    assert "updated_at" not in changes
    assert changes["cadence"] == load_starter_recipes()[1].get("cadence", "3h")


def test_seed_starter_recipes_treats_jsonb_round_trip_as_unchanged():
    """Fail closed on JSONB normalisation: 24 vs 24.0 must not rewrite a row."""
    sb = MagicMock()
    tbl = MagicMock()
    sb.table.return_value = tbl

    rows = _existing_rows()
    # Postgres returns numerics as floats; Python compares 24.0 == 24 as equal,
    # so a healthy row must produce no UPDATE and no updated_at bump.
    rows[2]["graph_json"] = _floatify(rows[2]["graph_json"])
    tbl.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = rows

    assert seed_starter_recipes(sb) == 0
    tbl.update.assert_not_called()


def test_the_seeder_uses_the_installed_postgrest_order_signature():
    """The fake builder must carry the real signature, or the call drifts unnoticed.

    `MagicMock.order` accepts any keyword, which is how `.order("name", ascending=True)`
    passed seven tests while every worker start raised
    `TypeError: BaseSelectRequestBuilder.order() got an unexpected keyword argument 'ascending'`.
    """
    builder = _StrictBuilder(rows=[])
    sb = MagicMock()
    sb.table.return_value = builder

    count = seed_starter_recipes(sb)

    assert count == len(load_starter_recipes())
    assert builder.order_calls == [{"column": "name", "desc": False, "nullsfirst": None, "foreign_table": None}]


class _StrictBuilder:
    """Select/insert builder exposing postgrest 2.x's real `order()` signature."""

    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows
        self.order_calls: list[dict[str, object]] = []
        self.inserted: list[dict[str, object]] = []

    def select(self, *_args: object, **_kwargs: object) -> _StrictBuilder:
        return self

    def eq(self, *_args: object, **_kwargs: object) -> _StrictBuilder:
        return self

    def order(
        self,
        column: str,
        *,
        desc: bool = False,
        nullsfirst: bool | None = None,
        foreign_table: str | None = None,
    ) -> _StrictBuilder:
        self.order_calls.append(
            {"column": column, "desc": desc, "nullsfirst": nullsfirst, "foreign_table": foreign_table}
        )
        return self

    def limit(self, *_args: object, **_kwargs: object) -> _StrictBuilder:
        return self

    def insert(self, payload: dict[str, object], **_kwargs: object) -> _StrictBuilder:
        self.inserted.append(payload)
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=list(self._rows))


def _floatify(value: object) -> object:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return float(value)
    if isinstance(value, dict):
        return {key: _floatify(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_floatify(item) for item in value]
    return value


def test_load_starter_recipes_are_all_valid_single_stage_graphs():
    """Every seeded template must pass the same validator the worker enforces."""
    templates = load_starter_recipes()
    assert len(templates) >= 5
    assert len({tmpl["name"] for tmpl in templates}) == len(templates)
    for tmpl in templates:
        PushStrategy.model_validate(tmpl)


def test_starter_templates_are_single_llm_stage():
    templates = load_starter_recipes()
    assert templates
    for tmpl in templates:
        assert len(tmpl["stages"]) == 1, tmpl["name"]
        PushStrategy(**tmpl)
