import json

from tests import dataset
from tests.conftest import query, run_module


def test_row_counts(seeded):
    assert query("select count(*) from restaurants")[0][0] == 120
    assert query("select count(*) from dishes")[0][0] == 3000


def test_every_row_matches_the_dataset(seeded):
    restaurants = [dict(r) for r in query("select * from restaurants order by id")]
    assert restaurants == dataset.RESTAURANTS
    dishes = [dict(r) for r in query("select * from dishes order by id")]
    assert dishes == dataset.DISHES


def test_seeding_again_repairs_rows_without_duplicates(seeded):
    query("update dishes set price = 1 where id = 'D0001'")
    query("update restaurants set is_open = not is_open where id = 'R001'")
    run_module("app.seed")
    test_row_counts(None)
    test_every_row_matches_the_dataset(None)


def test_row_level_security_is_on_for_every_table_with_no_policies(seeded):
    tables = query("select relname, relrowsecurity from pg_class c join pg_namespace n "
                   "on n.oid = c.relnamespace where n.nspname = 'public' and relkind = 'r'")
    assert {"users", "profiles", "restaurants", "dishes", "alembic_version"} <= {
        t["relname"] for t in tables
    }
    assert [t["relname"] for t in tables if not t["relrowsecurity"]] == []
    assert query("select * from pg_policies where schemaname = 'public'") == []


def test_models_and_migrations_agree(seeded):
    assert "No new upgrade operations detected" in run_module("alembic", "check")


def test_dataset_has_not_been_edited():
    assert len(dataset.RESTAURANTS) == 120
    assert len(dataset.DISHES) == 3000
    assert json.dumps(dataset.DISHES[0]["id"]) == '"D0001"'
