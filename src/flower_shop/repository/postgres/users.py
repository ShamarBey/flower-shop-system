"""Пользователи: users + user_roles + customer_profiles."""

from __future__ import annotations

from uuid import UUID

import psycopg

from flower_shop.domain.errors import NotFoundError
from flower_shop.domain.models import Role, User
from flower_shop.repository.interfaces import clamp_page
from flower_shop.repository.postgres.db import Row, execute, fetch_all, fetch_one, fetch_required

# Явный список столбцов вместо SELECT *; роли собираются в массив по коду.
SELECT_USER = """
    SELECT u.id, u.email, u.password_hash, u.full_name, u.is_active, u.created_at,
           p.phone,
           COALESCE(
               array_agg(r.code ORDER BY r.id) FILTER (WHERE r.code IS NOT NULL),
               '{}'
           ) AS roles
    FROM users u
    LEFT JOIN customer_profiles p ON p.user_id = u.id
    LEFT JOIN user_roles ur ON ur.user_id = u.id
    LEFT JOIN roles r ON r.id = ur.role_id
"""
GROUP_USER = " GROUP BY u.id, p.phone"


def to_user(row: Row) -> User:
    return User(
        id=row["id"],
        email=row["email"],
        password_hash=row["password_hash"],
        full_name=row["full_name"],
        phone=row["phone"],
        roles=tuple(Role(code) for code in row["roles"]),
        is_active=row["is_active"],
        created_at=row["created_at"],
    )


class PostgresUserRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._db = connection

    def create(self, user: User) -> User:
        row = fetch_one(
            self._db,
            """
            INSERT INTO users (email, password_hash, full_name, is_active)
            VALUES (%(email)s, %(password_hash)s, %(full_name)s, %(is_active)s)
            RETURNING id, created_at
            """,
            {
                "email": user.email.lower(),
                "password_hash": user.password_hash,
                "full_name": user.full_name,
                "is_active": user.is_active,
            },
        )
        assert row is not None
        user_id = row["id"]
        if user.phone is not None:
            execute(
                self._db,
                "INSERT INTO customer_profiles (user_id, phone) VALUES (%(user_id)s, %(phone)s)",
                {"user_id": user_id, "phone": user.phone},
            )
        self._insert_roles(user_id, user.roles)
        return self.get_by_id(user_id)

    def get_by_id(self, user_id: UUID) -> User:
        row = fetch_required(
            self._db,
            SELECT_USER + " WHERE u.id = %(id)s" + GROUP_USER,
            {"id": user_id},
            f"user {user_id} not found",
        )
        return to_user(row)

    def get_by_email(self, email: str) -> User:
        # Значение передается параметром: ввод вида ' OR '1'='1 остается просто строкой.
        row = fetch_required(
            self._db,
            SELECT_USER + " WHERE u.email = %(email)s" + GROUP_USER,
            {"email": email.lower()},
            "user not found",
        )
        return to_user(row)

    def list(self, limit: int, offset: int) -> list[User]:
        limit, offset = clamp_page(limit, offset)
        rows = fetch_all(
            self._db,
            SELECT_USER + GROUP_USER + " ORDER BY u.created_at DESC, u.id LIMIT %(limit)s OFFSET %(offset)s",
            {"limit": limit, "offset": offset},
        )
        return [to_user(row) for row in rows]

    def set_roles(self, user_id: UUID, roles: tuple[Role, ...]) -> User:
        self.get_by_id(user_id)
        execute(self._db, "DELETE FROM user_roles WHERE user_id = %(id)s", {"id": user_id})
        self._insert_roles(user_id, roles)
        return self.get_by_id(user_id)

    def delete(self, user_id: UUID) -> None:
        affected = execute(self._db, "DELETE FROM users WHERE id = %(id)s", {"id": user_id})
        if affected == 0:
            raise NotFoundError(f"user {user_id} not found")

    def _insert_roles(self, user_id: UUID, roles: tuple[Role, ...]) -> None:
        for role in roles:
            execute(
                self._db,
                """
                INSERT INTO user_roles (user_id, role_id)
                SELECT %(user_id)s, id FROM roles WHERE code = %(code)s
                """,
                {"user_id": user_id, "code": role.value},
            )
