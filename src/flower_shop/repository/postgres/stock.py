"""Склад: stock_balances, reservations и журнал stock_movements.

Операции, меняющие остатки, блокируют строки stock_balances через SELECT ... FOR UPDATE.
Пока транзакция не завершена, параллельный заказ тех же товаров ждет, поэтому
два клиента не могут одновременно зарезервировать последний доступный товар.
Строки блокируются в порядке product_id, чтобы транзакции не попадали во взаимную блокировку.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import psycopg

from flower_shop.domain.errors import ConflictError, NotFoundError
from flower_shop.domain.models import MovementType, StockBalance, StockLine, StockMovement
from flower_shop.repository.postgres.db import Row, execute, fetch_all, fetch_one


def to_balance(row: Row) -> StockBalance:
    return StockBalance(
        warehouse_id=row["warehouse_id"],
        product_id=row["product_id"],
        on_hand=row["on_hand"],
        reserved=row["reserved"],
        updated_at=row.get("updated_at"),
    )


def merge_lines(lines: list[StockLine]) -> dict[UUID, Decimal]:
    totals: dict[UUID, Decimal] = defaultdict(Decimal)
    for line in lines:
        totals[line.product_id] += line.quantity
    return dict(totals)


class PostgresStockRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._db = connection

    def default_warehouse_id(self) -> UUID:
        row = fetch_one(
            self._db, "SELECT id FROM warehouses WHERE is_active ORDER BY name, id LIMIT 1"
        )
        if row is None:
            raise NotFoundError("no active warehouse")
        return row["id"]

    def list_balances(
        self,
        *,
        warehouse_id: UUID | None = None,
        product_id: UUID | None = None,
        only_available: bool = False,
    ) -> list[StockBalance]:
        conditions = []
        params: dict[str, object] = {}
        if warehouse_id is not None:
            conditions.append("warehouse_id = %(warehouse_id)s")
            params["warehouse_id"] = warehouse_id
        if product_id is not None:
            conditions.append("product_id = %(product_id)s")
            params["product_id"] = product_id
        if only_available:
            conditions.append("on_hand - reserved > 0")
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = fetch_all(
            self._db,
            f"""
            SELECT warehouse_id, product_id, on_hand, reserved, updated_at
            FROM stock_balances {where}
            ORDER BY warehouse_id, product_id
            LIMIT 500
            """,
            params,
        )
        return [to_balance(row) for row in rows]

    def reserve(
        self,
        order_id: UUID,
        warehouse_id: UUID,
        lines: list[StockLine],
        expires_at: datetime,
        actor_id: UUID,
    ) -> None:
        wanted = merge_lines(lines)
        balances = self._lock_balances(warehouse_id, list(wanted))
        for product_id, quantity in wanted.items():
            balance = balances.get(product_id)
            if balance is None or balance.available < quantity:
                available = balance.available if balance else Decimal("0")
                raise ConflictError(
                    f"insufficient stock for product {product_id}: "
                    f"requested {quantity}, available {available}"
                )
        for product_id, quantity in wanted.items():
            execute(
                self._db,
                """
                UPDATE stock_balances SET reserved = reserved + %(quantity)s, updated_at = now()
                WHERE warehouse_id = %(warehouse_id)s AND product_id = %(product_id)s
                """,
                {"quantity": quantity, "warehouse_id": warehouse_id, "product_id": product_id},
            )
            execute(
                self._db,
                """
                INSERT INTO reservations (order_id, warehouse_id, product_id, quantity, expires_at)
                VALUES (%(order_id)s, %(warehouse_id)s, %(product_id)s, %(quantity)s, %(expires_at)s)
                """,
                {
                    "order_id": order_id,
                    "warehouse_id": warehouse_id,
                    "product_id": product_id,
                    "quantity": quantity,
                    "expires_at": expires_at,
                },
            )
            self._journal(
                warehouse_id, product_id, MovementType.RESERVATION, quantity,
                "order reservation", actor_id, order_id,
            )

    def release(self, order_id: UUID, actor_id: UUID, reason: str) -> None:
        """Освобождает активные резервы заказа (отмена или истечение срока)."""
        for reservation in self._active_reservations(order_id):
            execute(
                self._db,
                """
                UPDATE stock_balances SET reserved = reserved - %(quantity)s, updated_at = now()
                WHERE warehouse_id = %(warehouse_id)s AND product_id = %(product_id)s
                """,
                reservation,
            )
            self._close_reservation(reservation["id"])
            self._journal(
                reservation["warehouse_id"], reservation["product_id"], MovementType.RELEASE,
                reservation["quantity"], reason, actor_id, order_id,
            )

    def consume(self, order_id: UUID, actor_id: UUID) -> None:
        """Списывает зарезервированные товары при начале сборки: резерв закрывается, остаток уменьшается."""
        for reservation in self._active_reservations(order_id):
            execute(
                self._db,
                """
                UPDATE stock_balances
                SET on_hand = on_hand - %(quantity)s, reserved = reserved - %(quantity)s,
                    updated_at = now()
                WHERE warehouse_id = %(warehouse_id)s AND product_id = %(product_id)s
                """,
                reservation,
            )
            self._close_reservation(reservation["id"])
            self._journal(
                reservation["warehouse_id"], reservation["product_id"], MovementType.SALE,
                reservation["quantity"], "order assembly", actor_id, order_id,
            )

    def apply_movement(self, movement: StockMovement) -> StockMovement:
        """Ручной приход или списание. Зарезервированный товар списать нельзя."""
        if movement.movement_type is MovementType.RECEIPT:
            execute(
                self._db,
                """
                INSERT INTO stock_balances (warehouse_id, product_id, on_hand)
                VALUES (%(warehouse_id)s, %(product_id)s, %(quantity)s)
                ON CONFLICT (warehouse_id, product_id)
                DO UPDATE SET on_hand = stock_balances.on_hand + EXCLUDED.on_hand, updated_at = now()
                """,
                {
                    "warehouse_id": movement.warehouse_id,
                    "product_id": movement.product_id,
                    "quantity": movement.quantity,
                },
            )
        elif movement.movement_type is MovementType.WRITE_OFF:
            balance = self._lock_balances(movement.warehouse_id, [movement.product_id]).get(
                movement.product_id
            )
            if balance is None or balance.available < movement.quantity:
                raise ConflictError("not enough unreserved stock to write off")
            execute(
                self._db,
                """
                UPDATE stock_balances SET on_hand = on_hand - %(quantity)s, updated_at = now()
                WHERE warehouse_id = %(warehouse_id)s AND product_id = %(product_id)s
                """,
                {
                    "quantity": movement.quantity,
                    "warehouse_id": movement.warehouse_id,
                    "product_id": movement.product_id,
                },
            )
        else:
            raise ConflictError(f"movement type {movement.movement_type} is managed by orders")
        row = self._journal(
            movement.warehouse_id, movement.product_id, movement.movement_type,
            movement.quantity, movement.reason, movement.created_by, movement.order_id,
        )
        movement.id, movement.created_at = row["id"], row["created_at"]
        return movement

    def _lock_balances(self, warehouse_id: UUID, product_ids: list[UUID]) -> dict[UUID, StockBalance]:
        rows = fetch_all(
            self._db,
            """
            SELECT warehouse_id, product_id, on_hand, reserved
            FROM stock_balances
            WHERE warehouse_id = %(warehouse_id)s AND product_id = ANY(%(product_ids)s)
            ORDER BY product_id
            FOR UPDATE
            """,
            {"warehouse_id": warehouse_id, "product_ids": sorted(product_ids)},
        )
        return {row["product_id"]: to_balance(row) for row in rows}

    def _active_reservations(self, order_id: UUID) -> list[Row]:
        reservations = fetch_all(
            self._db,
            """
            SELECT id, warehouse_id, product_id, quantity
            FROM reservations
            WHERE order_id = %(order_id)s AND released_at IS NULL
            ORDER BY product_id
            FOR UPDATE
            """,
            {"order_id": order_id},
        )
        for warehouse_id in {row["warehouse_id"] for row in reservations}:
            self._lock_balances(
                warehouse_id, [row["product_id"] for row in reservations if row["warehouse_id"] == warehouse_id]
            )
        return reservations

    def _close_reservation(self, reservation_id: UUID) -> None:
        execute(
            self._db,
            "UPDATE reservations SET released_at = now() WHERE id = %(id)s",
            {"id": reservation_id},
        )

    def _journal(
        self,
        warehouse_id: UUID,
        product_id: UUID,
        movement_type: MovementType,
        quantity: Decimal,
        reason: str,
        actor_id: UUID,
        order_id: UUID | None,
    ) -> Row:
        row = fetch_one(
            self._db,
            """
            INSERT INTO stock_movements (warehouse_id, product_id, movement_type, quantity,
                                         reason, order_id, created_by)
            VALUES (%(warehouse_id)s, %(product_id)s, %(movement_type)s, %(quantity)s,
                    %(reason)s, %(order_id)s, %(created_by)s)
            RETURNING id, created_at
            """,
            {
                "warehouse_id": warehouse_id,
                "product_id": product_id,
                "movement_type": movement_type.value,
                "quantity": quantity,
                "reason": reason,
                "order_id": order_id,
                "created_by": actor_id,
            },
        )
        assert row is not None
        return row
