"""Заказы: orders, order_items и order_status_history."""

from __future__ import annotations

from uuid import UUID

import psycopg

from flower_shop.domain.errors import NotFoundError
from flower_shop.domain.models import FulfillmentType, Order, OrderItem, OrderStatus
from flower_shop.repository.interfaces import clamp_page
from flower_shop.repository.postgres.db import Row, execute, fetch_all, fetch_one, fetch_required

ORDER_COLUMNS = """
    id, number, customer_id, status, fulfillment_type, delivery_address,
    scheduled_at, delivery_fee, created_at
"""


def to_order(row: Row) -> Order:
    return Order(
        id=row["id"],
        number=row["number"],
        customer_id=row["customer_id"],
        status=OrderStatus(row["status"]),
        fulfillment_type=FulfillmentType(row["fulfillment_type"]),
        delivery_address=row["delivery_address"],
        scheduled_at=row["scheduled_at"],
        delivery_fee=row["delivery_fee"],
        created_at=row["created_at"],
        items=[],
    )


class PostgresOrderRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._db = connection

    def create(self, order: Order) -> Order:
        row = fetch_one(
            self._db,
            """
            INSERT INTO orders (number, customer_id, status, fulfillment_type,
                                delivery_address, scheduled_at, delivery_fee)
            VALUES (
                'FS-' || to_char(now() AT TIME ZONE 'UTC', 'YYYYMMDD') || '-'
                    || lpad(nextval('order_number_seq')::text, 4, '0'),
                %(customer_id)s, %(status)s, %(fulfillment_type)s,
                %(delivery_address)s, %(scheduled_at)s, %(delivery_fee)s
            )
            RETURNING id, number, created_at
            """,
            {
                "customer_id": order.customer_id,
                "status": order.status.value,
                "fulfillment_type": order.fulfillment_type.value,
                "delivery_address": order.delivery_address,
                "scheduled_at": order.scheduled_at,
                "delivery_fee": order.delivery_fee,
            },
        )
        assert row is not None
        order.id, order.number, order.created_at = row["id"], row["number"], row["created_at"]
        for item in order.items:
            created = fetch_one(
                self._db,
                """
                INSERT INTO order_items (order_id, product_id, product_name_snapshot,
                                         unit_price_snapshot, quantity)
                VALUES (%(order_id)s, %(product_id)s, %(name)s, %(price)s, %(quantity)s)
                RETURNING id
                """,
                {
                    "order_id": order.id,
                    "product_id": item.product_id,
                    "name": item.product_name,
                    "price": item.unit_price,
                    "quantity": item.quantity,
                },
            )
            assert created is not None
            item.id = created["id"]
        return order

    def get_by_id(self, order_id: UUID) -> Order:
        return self._get(order_id, lock=False)

    def get_for_update(self, order_id: UUID) -> Order:
        """Блокирует строку заказа до конца транзакции: параллельная смена статуса ждет."""
        return self._get(order_id, lock=True)

    def list(
        self,
        limit: int,
        offset: int,
        *,
        customer_id: UUID | None = None,
        status: OrderStatus | None = None,
    ) -> tuple[list[Order], int]:
        limit, offset = clamp_page(limit, offset)
        conditions = []
        params: dict[str, object] = {"limit": limit, "offset": offset}
        if customer_id is not None:
            conditions.append("customer_id = %(customer_id)s")
            params["customer_id"] = customer_id
        if status is not None:
            conditions.append("status = %(status)s")
            params["status"] = status.value
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = fetch_all(
            self._db,
            f"""
            SELECT {ORDER_COLUMNS}, count(*) OVER () AS total
            FROM orders {where}
            ORDER BY created_at DESC, id
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            params,
        )
        orders = [to_order(row) for row in rows]
        self._attach_items(orders)
        if rows:
            total = rows[0]["total"]
        else:
            counted = fetch_one(self._db, f"SELECT count(*) AS total FROM orders {where}", params)
            total = counted["total"] if counted else 0
        return orders, total

    def update_status(self, order_id: UUID, status: OrderStatus) -> None:
        affected = execute(
            self._db,
            "UPDATE orders SET status = %(status)s WHERE id = %(id)s",
            {"status": status.value, "id": order_id},
        )
        if affected == 0:
            raise NotFoundError(f"order {order_id} not found")

    def add_status_history(
        self,
        order_id: UUID,
        from_status: OrderStatus | None,
        to_status: OrderStatus,
        changed_by: UUID,
        comment: str | None,
    ) -> None:
        execute(
            self._db,
            """
            INSERT INTO order_status_history (order_id, from_status, to_status, changed_by, comment)
            VALUES (%(order_id)s, %(from_status)s, %(to_status)s, %(changed_by)s, %(comment)s)
            """,
            {
                "order_id": order_id,
                "from_status": from_status.value if from_status else None,
                "to_status": to_status.value,
                "changed_by": changed_by,
                "comment": comment,
            },
        )

    def _get(self, order_id: UUID, *, lock: bool) -> Order:
        suffix = " FOR UPDATE" if lock else ""
        row = fetch_required(
            self._db,
            f"SELECT {ORDER_COLUMNS} FROM orders WHERE id = %(id)s{suffix}",
            {"id": order_id},
            f"order {order_id} not found",
        )
        order = to_order(row)
        self._attach_items([order])
        return order

    def _attach_items(self, orders: list[Order]) -> None:
        if not orders:
            return
        rows = fetch_all(
            self._db,
            """
            SELECT id, order_id, product_id, product_name_snapshot, unit_price_snapshot, quantity
            FROM order_items WHERE order_id = ANY(%(ids)s)
            ORDER BY product_name_snapshot, id
            """,
            {"ids": [order.id for order in orders]},
        )
        by_order = {order.id: order for order in orders}
        for row in rows:
            by_order[row["order_id"]].items.append(
                OrderItem(
                    id=row["id"],
                    product_id=row["product_id"],
                    product_name=row["product_name_snapshot"],
                    unit_price=row["unit_price_snapshot"],
                    quantity=row["quantity"],
                )
            )
