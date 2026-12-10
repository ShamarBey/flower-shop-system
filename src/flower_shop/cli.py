"""Служебные команды: python -m flower_shop.cli seed-demo.

seed-demo создает демонстрационного клиента, товары и приход на склад,
чтобы проверить API сразу после чистого запуска.
"""

import argparse
from decimal import Decimal
import sys
from uuid import UUID

from flower_shop.config.settings import ConfigurationError, load_settings
from flower_shop.domain.errors import NotFoundError
from flower_shop.domain.models import MovementType, Product, ProductType, Role, StockMovement, User
from flower_shop.repository.postgres.pool import connect
from flower_shop.repository.postgres.unit_of_work import PostgresUnitOfWork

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
        # До ЛР9 входа по паролю нет: хеш '!' не совпадает ни с одним паролем.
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m flower_shop.cli")
    parser.add_argument("command", choices=["seed-demo"])
    parser.parse_args(argv)
    try:
        settings = load_settings()
    except ConfigurationError as error:
        print(f"[CONFIG] {error}", file=sys.stderr)
        return 1
    pool = connect(settings.database_conninfo(), 2, target=f"{settings.db_host}:{settings.db_port}")
    try:
        with PostgresUnitOfWork(pool) as uow:
            customer = seed_demo(uow)
    finally:
        pool.close()
    print(f"demo customer: {customer.email} id={customer.id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
