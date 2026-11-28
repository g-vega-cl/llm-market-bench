"""Hermetic tests for the starter recipe catalogue and its idempotent seeder."""

from unittest.mock import MagicMock

from recipes.push_schema import PushStrategy
from recipes.starter_templates import load_starter_recipes, seed_starter_recipes


def test_seed_starter_recipes_inserts_missing_templates():
    sb = MagicMock()
    tbl = MagicMock()
    sb.table.return_value = tbl

    tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = []

    count = seed_starter_recipes(sb)
    assert count == len(load_starter_recipes())
    assert tbl.insert.call_count == count
    first_row = tbl.insert.call_args_list[0][0][0]
    assert first_row["is_template"] is True
    assert first_row["is_public"] is True
    assert first_row["graph_json"]["version"] == "2.0-push"


def test_seed_starter_recipes_is_idempotent():
    sb = MagicMock()
    tbl = MagicMock()
    sb.table.return_value = tbl

    existing_names = [{"name": r["name"]} for r in load_starter_recipes()]
    tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = existing_names

    count = seed_starter_recipes(sb)
    assert count == 0
    tbl.insert.assert_not_called()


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
