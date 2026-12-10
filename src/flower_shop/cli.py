"""Служебные команды: python -m flower_shop.cli <команда>.

seed-demo   — демонстрационный клиент, товары и приход на склад;
create-user — учетная запись с ролями (например, администратор для приемки ЛР9);
set-role    — заменить роли существующего пользователя.

Пароль create-user берется из переменной NEW_USER_PASSWORD или запрашивается без эха;
в аргументах командной строки его нет, поэтому он не попадает в историю оболочки.
"""

import argparse
from decimal import Decimal
from getpass import getpass
import os
import sys
from uuid import UUID

from flower_shop.config.settings import ConfigurationError, load_settings
from flower_shop.domain.errors import AlreadyExistsError, NotFoundError
from flower_shop.domain.models import MovementType, Product, ProductType, Role, StockMovement, User
from flower_shop.repository.postgres.pool import connect
from flower_shop.repository.postgres.unit_of_work import PostgresUnitOfWork
from flower_shop.security import BcryptPasswordHasher

FLOWERS = UUID("10000000-0000-0000-0000-000000000001")
PACKAGING = UUID("10000000-0000-0000-0000-000000000002")
DEMO_PRODUCTS = [
    (FLOWERS, "ROSE-RED", "Роза красная", ProductType.FLOWER, "stem", "350.00", "1", "101", "50"),
    (FLOWERS, "TULIP-WHITE", "Тюльпан белый", ProductType.FLOWER, "stem", "150.00", "1", "51", "40"),
    (FLOWERS, "EUCALYPTUS", "Эвкалипт", ProductType.FLOWER, "branch", "120.00", "1", "15", "30"),
    (PACKAGING, "WRAP-KRAFT", "Крафт-упаковка", ProductType.PACKAGING, "pcs", "200.00", "1", "1", "20"),
]


def seed_demo(uow: PostgresUnitOfWork) -> User:
    try:
        customer = uow.users.get_by_email("customer@example.com")
    except NotFoundError:
        # Хеш '!' не совпадает ни с одним паролем: под демо-клиентом войти нельзя,
        # для входа используются /auth/register или create-user.
        customer = uow.users.create(
            User(email="customer@example.com", password_hash="!", full_name="Демо-клиент",
                 phone="+79990000000", roles=(Role.CUSTOMER,))
        )
    warehouse = uow.stock.default_warehouse_id()
    existing = {p.sku for p in uow.products.list(100, 0, is_active=None)[0]}
    for category, sku, name, kind, unit, price, low, high, stock in DEMO_PRODUCTS:
        if sku in existing:
            continue
        product = uow.products.create(
            Product(category_id=category, sku=sku, name=name, product_type=kind, unit=unit,
                    price=Decimal(price), min_quantity=Decimal(low), max_quantity=Decimal(high))
        )
        uow.stock.apply_movement(
            StockMovement(warehouse_id=warehouse, product_id=product.id, movement_type=MovementType.RECEIPT,
                          quantity=Decimal(stock), reason="демо-поставка", created_by=customer.id)
        )
    return customer


def read_password() -> str:
    password = os.environ.get("NEW_USER_PASSWORD") or getpass("Password: ")
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        raise ValueError("password must be 8..72 bytes long")
    return password


def create_user(uow: PostgresUnitOfWork, args: argparse.Namespace, password: str) -> User:
    try:
        return uow.users.create(
            User(email=args.email.strip().lower(), password_hash=BcryptPasswordHasher().hash(password),
                 full_name=args.full_name, phone=args.phone, roles=tuple(dict.fromkeys(args.role)))
        )
    except AlreadyExistsError:
        raise ValueError(f"user {args.email} already exists; use set-role") from None


def set_role(uow: PostgresUnitOfWork, args: argparse.Namespace) -> User:
    try:
        user = uow.users.get_by_email(args.email)
    except NotFoundError:
        raise ValueError(f"user {args.email} not found") from None
    return uow.users.set_roles(user.id, tuple(dict.fromkeys(args.role)))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m flower_shop.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-demo", help="демо-клиент, товары и приход на склад")
    roles = [role.value for role in Role]
    create = commands.add_parser("create-user", help="создать пользователя с ролями (пароль из NEW_USER_PASSWORD)")
    create.add_argument("--email", required=True)
    create.add_argument("--full-name", required=True)
    create.add_argument("--phone", default=None)
    create.add_argument("--role", nargs="+", type=Role, choices=list(Role), metavar="{" + ",".join(roles) + "}",
                        default=[Role.CUSTOMER])
    update = commands.add_parser("set-role", help="заменить роли пользователя")
    update.add_argument("--email", required=True)
    update.add_argument("--role", nargs="+", type=Role, choices=list(Role), metavar="{" + ",".join(roles) + "}",
                        required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings()
        password = read_password() if args.command == "create-user" else ""
    except (ConfigurationError, ValueError) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1
    pool = connect(settings.database_conninfo(), 2, target=f"{settings.db_host}:{settings.db_port}")
    try:
        with PostgresUnitOfWork(pool) as uow:
            if args.command == "seed-demo":
                customer = seed_demo(uow)
                print(f"demo customer: {customer.email} id={customer.id}")
                return 0
            user = create_user(uow, args, password) if args.command == "create-user" else set_role(uow, args)
    except ValueError as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1
    finally:
        pool.close()
    print(f"user: {user.email} id={user.id} roles={','.join(user.roles)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
