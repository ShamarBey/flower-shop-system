import psycopg
from psycopg import errors
import pytest

from tests.integration import migrations

EXPECTED_TABLES = {
    "users", "roles", "user_roles", "customer_profiles", "categories", "products",
    "warehouses", "stock_balances", "stock_movements", "bouquet_recipes", "recipe_items",
    "bouquet_drafts", "bouquet_draft_items", "orders", "order_items", "reservations",
    "order_status_history",
}


def tables(conninfo: str) -> set[str]:
    with psycopg.connect(conninfo) as connection:
        rows = connection.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        ).fetchall()
    return {row[0] for row in rows}


def test_up_creates_erd_tables_and_reference_data(database_url):
    assert tables(database_url) == EXPECTED_TABLES
    with psycopg.connect(database_url) as connection:
        roles = connection.execute("SELECT code FROM roles ORDER BY id").fetchall()
    assert [row[0] for row in roles] == ["CUSTOMER", "MANAGER", "STOCKKEEPER", "FLORIST", "ADMIN"]


def test_down_removes_schema_and_up_restores_it(database_url):
    migrations.reset_schema(database_url)  # down справочников возможен только без пользовательских данных
    migrations.apply(database_url, "up")
    migrations.apply(database_url, "down")
    assert tables(database_url) == set()

    migrations.apply(database_url, "up")
    assert tables(database_url) == EXPECTED_TABLES


def test_every_foreign_key_column_is_indexed(database_url):
    query = """
        SELECT c.conrelid::regclass::text, a.attname
        FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
        WHERE c.contype = 'f'
          AND NOT EXISTS (
              SELECT 1 FROM pg_index i
              WHERE i.indrelid = c.conrelid AND i.indkey[0] = c.conkey[1]
          )
    """
    with psycopg.connect(database_url) as connection:
        assert connection.execute(query).fetchall() == []


@pytest.mark.parametrize(
    ("statement", "error"),
    [
        (
            "INSERT INTO products (category_id, sku, name, product_type, unit, price) "
            "VALUES ('10000000-0000-0000-0000-000000000001', 'NEG-1', 'Bad', 'FLOWER', 'stem', -10)",
            errors.CheckViolation,
        ),
        (
            "INSERT INTO products (category_id, sku, name, product_type, unit, price) "
            "VALUES ('10000000-0000-0000-0000-00000000ffff', 'FK-1', 'Bad', 'FLOWER', 'stem', 10)",
            errors.ForeignKeyViolation,
        ),
        (
            "INSERT INTO orders (number, customer_id, fulfillment_type) "
            "VALUES ('FS-X', gen_random_uuid(), 'DELIVERY')",
            errors.CheckViolation,
        ),
        (
            "INSERT INTO roles (id, code, name) VALUES (9, 'ADMIN', 'Duplicate')",
            errors.UniqueViolation,
        ),
    ],
)
def test_integrity_constraints_reject_invalid_rows(database_url, statement, error):
    with psycopg.connect(database_url) as connection, pytest.raises(error):
        connection.execute(statement)


def test_category_with_products_cannot_be_deleted(database_url):
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "INSERT INTO products (category_id, sku, name, product_type, unit, price) "
            "VALUES ('10000000-0000-0000-0000-000000000001', 'ROSE-T', 'Rose', 'FLOWER', 'stem', 100)"
        )
        with pytest.raises(errors.ForeignKeyViolation):
            connection.execute(
                "DELETE FROM categories WHERE id = '10000000-0000-0000-0000-000000000001'"
            )
        connection.rollback()
