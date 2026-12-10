"""Каталог: categories и products."""

from __future__ import annotations

from uuid import UUID

import psycopg

from flower_shop.domain.errors import NotFoundError
from flower_shop.domain.models import Category, Product, ProductType
from flower_shop.repository.interfaces import clamp_page
from flower_shop.repository.postgres.db import Row, execute, fetch_all, fetch_one, fetch_required

PRODUCT_COLUMNS = """
    id, category_id, sku, name, product_type, unit, price,
    min_quantity, max_quantity, is_active, created_at
"""


def to_product(row: Row, prefix: str = "") -> Product:
    return Product(
        id=row[f"{prefix}id"],
        category_id=row[f"{prefix}category_id"],
        sku=row[f"{prefix}sku"],
        name=row[f"{prefix}name"],
        product_type=ProductType(row[f"{prefix}product_type"]),
        unit=row[f"{prefix}unit"],
        price=row[f"{prefix}price"],
        min_quantity=row[f"{prefix}min_quantity"],
        max_quantity=row[f"{prefix}max_quantity"],
        is_active=row[f"{prefix}is_active"],
        created_at=row[f"{prefix}created_at"],
    )


class PostgresCategoryRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._db = connection

    def list(self) -> list[Category]:
        rows = fetch_all(self._db, "SELECT id, name FROM categories ORDER BY name, id")
        return [Category(id=row["id"], name=row["name"]) for row in rows]


class PostgresProductRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._db = connection

    def create(self, product: Product) -> Product:
        row = fetch_one(
            self._db,
            """
            INSERT INTO products (category_id, sku, name, product_type, unit, price,
                                  min_quantity, max_quantity, is_active)
            VALUES (%(category_id)s, %(sku)s, %(name)s, %(product_type)s, %(unit)s, %(price)s,
                    %(min_quantity)s, %(max_quantity)s, %(is_active)s)
            RETURNING id, created_at
            """,
            self._values(product),
        )
        assert row is not None
        product.id = row["id"]
        product.created_at = row["created_at"]
        return product

    def get_by_id(self, product_id: UUID) -> Product:
        row = fetch_required(
            self._db,
            f"SELECT {PRODUCT_COLUMNS} FROM products WHERE id = %(id)s",
            {"id": product_id},
            f"product {product_id} not found",
        )
        return to_product(row)

    def list(
        self,
        limit: int,
        offset: int,
        *,
        category_id: UUID | None = None,
        product_type: ProductType | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[Product], int]:
        limit, offset = clamp_page(limit, offset)
        # В текст запроса попадают только фиксированные фрагменты, значения — параметрами.
        conditions = []
        params: dict[str, object] = {"limit": limit, "offset": offset}
        if category_id is not None:
            conditions.append("category_id = %(category_id)s")
            params["category_id"] = category_id
        if product_type is not None:
            conditions.append("product_type = %(product_type)s")
            params["product_type"] = product_type.value
        if is_active is not None:
            conditions.append("is_active = %(is_active)s")
            params["is_active"] = is_active
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = fetch_all(
            self._db,
            f"""
            SELECT {PRODUCT_COLUMNS}, count(*) OVER () AS total
            FROM products {where}
            ORDER BY created_at DESC, id
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            params,
        )
        if rows:
            total = rows[0]["total"]
        else:
            counted = fetch_one(self._db, f"SELECT count(*) AS total FROM products {where}", params)
            total = counted["total"] if counted else 0
        return [to_product(row) for row in rows], total

    def update(self, product: Product) -> Product:
        row = fetch_one(
            self._db,
            """
            UPDATE products
            SET category_id = %(category_id)s, sku = %(sku)s, name = %(name)s,
                product_type = %(product_type)s, unit = %(unit)s, price = %(price)s,
                min_quantity = %(min_quantity)s, max_quantity = %(max_quantity)s,
                is_active = %(is_active)s
            WHERE id = %(id)s
            RETURNING created_at
            """,
            {**self._values(product), "id": product.id},
        )
        if row is None:  # 0 затронутых строк
            raise NotFoundError(f"product {product.id} not found")
        product.created_at = row["created_at"]
        return product

    def delete(self, product_id: UUID) -> None:
        # Товар в заказах, черновиках или остатках защищен RESTRICT → ConflictError.
        affected = execute(self._db, "DELETE FROM products WHERE id = %(id)s", {"id": product_id})
        if affected == 0:
            raise NotFoundError(f"product {product_id} not found")

    @staticmethod
    def _values(product: Product) -> dict[str, object]:
        return {
            "category_id": product.category_id,
            "sku": product.sku,
            "name": product.name,
            "product_type": product.product_type.value,
            "unit": product.unit,
            "price": product.price,
            "min_quantity": product.min_quantity,
            "max_quantity": product.max_quantity,
            "is_active": product.is_active,
        }
