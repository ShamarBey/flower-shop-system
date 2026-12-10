"""Черновики букетов клиента: bouquet_drafts и bouquet_draft_items."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

import psycopg

from flower_shop.domain.errors import NotFoundError
from flower_shop.domain.models import BouquetDraft, DraftItem
from flower_shop.repository.postgres.db import Row, execute, fetch_all, fetch_one, fetch_required
from flower_shop.repository.postgres.products import to_product

SELECT_ITEMS = """
    SELECT i.id AS item_id, i.draft_id, i.quantity,
           p.id, p.category_id, p.sku, p.name, p.product_type, p.unit, p.price,
           p.min_quantity, p.max_quantity, p.is_active, p.created_at
    FROM bouquet_draft_items i
    JOIN products p ON p.id = i.product_id
"""


def to_item(row: Row) -> DraftItem:
    return DraftItem(id=row["item_id"], product=to_product(row), quantity=row["quantity"])


class PostgresDraftRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._db = connection

    def create(self, draft: BouquetDraft) -> BouquetDraft:
        row = fetch_one(
            self._db,
            """
            INSERT INTO bouquet_drafts (customer_id, name)
            VALUES (%(customer_id)s, %(name)s)
            RETURNING id, created_at, updated_at
            """,
            {"customer_id": draft.customer_id, "name": draft.name},
        )
        assert row is not None
        draft.id, draft.created_at, draft.updated_at = row["id"], row["created_at"], row["updated_at"]
        return draft

    def get_by_id(self, draft_id: UUID) -> BouquetDraft:
        row = fetch_required(
            self._db,
            """
            SELECT id, customer_id, name, created_at, updated_at
            FROM bouquet_drafts WHERE id = %(id)s
            """,
            {"id": draft_id},
            f"bouquet draft {draft_id} not found",
        )
        draft = self._to_draft(row)
        draft.items = self._items([draft_id]).get(draft_id, [])
        return draft

    def list_by_customer(self, customer_id: UUID) -> list[BouquetDraft]:
        rows = fetch_all(
            self._db,
            """
            SELECT id, customer_id, name, created_at, updated_at
            FROM bouquet_drafts WHERE customer_id = %(customer_id)s
            ORDER BY updated_at DESC, id
            LIMIT 100
            """,
            {"customer_id": customer_id},
        )
        drafts = [self._to_draft(row) for row in rows]
        items = self._items([draft.id for draft in drafts if draft.id is not None])
        for draft in drafts:
            draft.items = items.get(draft.id, [])
        return drafts

    def add_item(self, draft_id: UUID, product_id: UUID, quantity: Decimal) -> DraftItem:
        row = fetch_one(
            self._db,
            """
            INSERT INTO bouquet_draft_items (draft_id, product_id, quantity)
            VALUES (%(draft_id)s, %(product_id)s, %(quantity)s)
            RETURNING id
            """,
            {"draft_id": draft_id, "product_id": product_id, "quantity": quantity},
        )
        assert row is not None
        self._touch(draft_id)
        item = fetch_required(
            self._db, SELECT_ITEMS + " WHERE i.id = %(id)s", {"id": row["id"]}, "item not found"
        )
        return to_item(item)

    def update_item(self, draft_id: UUID, item_id: UUID, quantity: Decimal) -> None:
        affected = execute(
            self._db,
            """
            UPDATE bouquet_draft_items SET quantity = %(quantity)s
            WHERE id = %(item_id)s AND draft_id = %(draft_id)s
            """,
            {"quantity": quantity, "item_id": item_id, "draft_id": draft_id},
        )
        if affected == 0:
            raise NotFoundError(f"item {item_id} not found in draft {draft_id}")
        self._touch(draft_id)

    def remove_item(self, draft_id: UUID, item_id: UUID) -> None:
        affected = execute(
            self._db,
            "DELETE FROM bouquet_draft_items WHERE id = %(item_id)s AND draft_id = %(draft_id)s",
            {"item_id": item_id, "draft_id": draft_id},
        )
        if affected == 0:
            raise NotFoundError(f"item {item_id} not found in draft {draft_id}")
        self._touch(draft_id)

    def _touch(self, draft_id: UUID) -> None:
        execute(
            self._db,
            "UPDATE bouquet_drafts SET updated_at = now() WHERE id = %(id)s",
            {"id": draft_id},
        )

    def _items(self, draft_ids: list[UUID]) -> dict[UUID, list[DraftItem]]:
        if not draft_ids:
            return {}
        rows = fetch_all(
            self._db,
            SELECT_ITEMS + " WHERE i.draft_id = ANY(%(ids)s) ORDER BY p.name, i.id",
            {"ids": draft_ids},
        )
        grouped: dict[UUID, list[DraftItem]] = {}
        for row in rows:
            grouped.setdefault(row["draft_id"], []).append(to_item(row))
        return grouped

    @staticmethod
    def _to_draft(row: Row) -> BouquetDraft:
        return BouquetDraft(
            id=row["id"],
            customer_id=row["customer_id"],
            name=row["name"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
