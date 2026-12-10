"""Интеграционные тесты репозиториев на реальной PostgreSQL (ЛР6).

Каждый тест работает в своей транзакции, которая откатывается после теста.
Тест конкурентного резерва фиксирует данные: ему нужны два независимых соединения.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import threading
from uuid import UUID, uuid4

import psycopg
import pytest

from flower_shop.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
)
from flower_shop.domain.models import (
    BouquetDraft,
    FulfillmentType,
    MovementType,
    Order,
    OrderItem,
    OrderStatus,
    Product,
    ProductType,
    Role,
    StockLine,
    StockMovement,
    User,
)
from flower_shop.repository.postgres.drafts import PostgresDraftRepository
from flower_shop.repository.postgres.orders import PostgresOrderRepository
from flower_shop.repository.postgres.products import (
    PostgresCategoryRepository,
    PostgresProductRepository,
)
from flower_shop.repository.postgres.stock import PostgresStockRepository
from flower_shop.repository.postgres.users import PostgresUserRepository

FLOWERS = UUID("10000000-0000-0000-0000-000000000001")
WAREHOUSE = UUID("20000000-0000-0000-0000-000000000001")


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


@pytest.fixture
def db(database_url):
    connection = psycopg.connect(database_url)
    yield connection
    connection.rollback()
    connection.close()


def new_product(db, **overrides) -> Product:
    values = {
        "category_id": FLOWERS,
        "sku": unique("ROSE"),
        "name": "Роза красная",
        "product_type": ProductType.FLOWER,
        "unit": "stem",
        "price": Decimal("350.00"),
    }
    values.update(overrides)
    return PostgresProductRepository(db).create(Product(**values))


def new_user(db, *roles: Role) -> User:
    return PostgresUserRepository(db).create(
        User(
            email=f"{unique('client')}@example.com",
            password_hash="$2b$12$hash",
            full_name="Анна Иванова",
            phone="+79991234567",
            roles=roles or (Role.CUSTOMER,),
        )
    )


def receive(db, product: Product, quantity: str, actor: User) -> None:
    PostgresStockRepository(db).apply_movement(
        StockMovement(
            warehouse_id=WAREHOUSE,
            product_id=product.id,
            movement_type=MovementType.RECEIPT,
            quantity=Decimal(quantity),
            reason="поставка",
            created_by=actor.id,
        )
    )


def new_order(db, customer: User, product: Product, quantity: str = "3") -> Order:
    return PostgresOrderRepository(db).create(
        Order(
            customer_id=customer.id,
            fulfillment_type=FulfillmentType.PICKUP,
            scheduled_at=datetime.now(UTC) + timedelta(days=1),
            items=[
                OrderItem(
                    product_id=product.id,
                    product_name=product.name,
                    unit_price=product.price,
                    quantity=Decimal(quantity),
                )
            ],
        )
    )


# --- Обязательные сценарии методички -------------------------------------------


def test_create_fills_id_and_created_at_and_get_reads_same_values(db):
    product = new_product(db, price=Decimal("123.45"), max_quantity=Decimal("50"))

    assert product.id is not None and product.created_at is not None
    stored = PostgresProductRepository(db).get_by_id(product.id)
    assert stored.sku == product.sku
    assert stored.price == Decimal("123.45")
    assert stored.max_quantity == Decimal("50.000")
    assert stored.product_type is ProductType.FLOWER


def test_get_missing_record_raises_not_found(db):
    with pytest.raises(NotFoundError):
        PostgresProductRepository(db).get_by_id(uuid4())


def test_duplicate_unique_value_raises_already_exists(db):
    sku = unique("TULIP")
    new_product(db, sku=sku)

    with pytest.raises(AlreadyExistsError):
        new_product(db, sku=sku)


def test_list_returns_at_most_limit_records_in_stable_order(db):
    for _ in range(3):
        new_product(db)
    repository = PostgresProductRepository(db)

    first, total = repository.list(2, 0)
    second, _ = repository.list(2, 2)

    assert len(first) == 2
    assert total >= 3
    assert {product.id for product in first}.isdisjoint({product.id for product in second})
    assert [p.created_at for p in first] == sorted((p.created_at for p in first), reverse=True)


def test_list_limit_is_capped(db):
    products, _ = PostgresProductRepository(db).list(10_000, -5)

    assert len(products) <= 100


def test_delete_then_get_raises_not_found(db):
    repository = PostgresProductRepository(db)
    product = new_product(db)

    repository.delete(product.id)

    with pytest.raises(NotFoundError):
        repository.get_by_id(product.id)
    with pytest.raises(NotFoundError):
        repository.delete(product.id)


def test_get_by_email_is_safe_against_sql_injection(db):
    new_user(db)  # в таблице есть хотя бы один пользователь

    with pytest.raises(NotFoundError):
        PostgresUserRepository(db).get_by_email("' OR '1'='1")


# --- Update, GetByEmail и преобразование ошибок ---------------------------------


def test_update_changes_row_and_missing_row_raises_not_found(db):
    repository = PostgresProductRepository(db)
    product = new_product(db)
    product.price = Decimal("400.00")
    product.is_active = False

    repository.update(product)

    stored = repository.get_by_id(product.id)
    assert stored.price == Decimal("400.00") and stored.is_active is False
    product.id = uuid4()
    with pytest.raises(NotFoundError):
        repository.update(product)


def test_check_violation_maps_to_invalid_input(db):
    with pytest.raises(InvalidInputError):
        new_product(db, price=Decimal("-10"))


def test_foreign_key_violation_maps_to_conflict(db):
    with pytest.raises(ConflictError):
        new_product(db, category_id=uuid4())


def test_product_used_in_order_cannot_be_deleted(db):
    product = new_product(db)
    new_order(db, new_user(db), product)

    with pytest.raises(ConflictError):
        PostgresProductRepository(db).delete(product.id)


def test_user_roundtrip_by_email_with_roles_and_profile(db):
    repository = PostgresUserRepository(db)
    user = new_user(db, Role.CUSTOMER)

    found = repository.get_by_email(user.email.upper())
    promoted = repository.set_roles(user.id, (Role.MANAGER, Role.ADMIN))

    assert found.id == user.id and found.phone == "+79991234567"
    assert found.roles == (Role.CUSTOMER,)
    assert promoted.roles == (Role.MANAGER, Role.ADMIN)
    assert "hash" not in repr(found)


def test_categories_come_from_reference_migration(db):
    names = {category.name for category in PostgresCategoryRepository(db).list()}

    assert {"Цветы", "Упаковка", "Декор", "Услуги"} <= names


# --- Черновики и заказы ------------------------------------------------------


def test_draft_items_are_unique_per_product_and_scoped_to_draft(db):
    repository = PostgresDraftRepository(db)
    customer = new_user(db)
    product = new_product(db)
    draft = repository.create(BouquetDraft(customer_id=customer.id, name="Для мамы"))

    item = repository.add_item(draft.id, product.id, Decimal("5"))
    repository.update_item(draft.id, item.id, Decimal("7"))
    stored = repository.get_by_id(draft.id)

    assert stored.items[0].quantity == Decimal("7.000")
    assert stored.total_price == Decimal("2450.00")
    with pytest.raises(NotFoundError):
        repository.remove_item(uuid4(), item.id)
    with pytest.raises(AlreadyExistsError):
        repository.add_item(draft.id, product.id, Decimal("1"))


def test_order_is_created_with_number_items_and_snapshots(db):
    product = new_product(db, price=Decimal("100.00"))
    order = new_order(db, new_user(db), product, quantity="3")

    stored = PostgresOrderRepository(db).get_by_id(order.id)

    assert stored.number.startswith("FS-")
    assert stored.status is OrderStatus.NEW
    assert [(item.product_name, item.quantity) for item in stored.items] == [
        ("Роза красная", Decimal("3.000"))
    ]
    assert stored.subtotal == Decimal("300.00")


# --- Дополнительное задание: транзакционный резерв с SELECT ... FOR UPDATE -----


def test_reservation_moves_stock_and_release_returns_it(db):
    customer = new_user(db)
    product = new_product(db)
    receive(db, product, "10", customer)
    order = new_order(db, customer, product, quantity="4")
    stock = PostgresStockRepository(db)

    stock.reserve(order.id, WAREHOUSE, [StockLine(product.id, Decimal("4"))], datetime.now(UTC), customer.id)
    reserved = stock.list_balances(product_id=product.id)[0]
    stock.release(order.id, customer.id, "order cancelled")
    released = stock.list_balances(product_id=product.id)[0]

    assert (reserved.on_hand, reserved.reserved, reserved.available) == (10, 4, 6)
    assert (released.on_hand, released.reserved) == (10, 0)


def test_consume_writes_off_reserved_stock(db):
    customer = new_user(db)
    product = new_product(db)
    receive(db, product, "10", customer)
    order = new_order(db, customer, product, quantity="7")
    stock = PostgresStockRepository(db)
    stock.reserve(order.id, WAREHOUSE, [StockLine(product.id, Decimal("7"))], datetime.now(UTC), customer.id)

    stock.consume(order.id, customer.id)

    balance = stock.list_balances(product_id=product.id)[0]
    assert (balance.on_hand, balance.reserved) == (3, 0)


def test_insufficient_stock_is_rejected_without_partial_changes(db):
    customer = new_user(db)
    product = new_product(db)
    receive(db, product, "5", customer)
    order = new_order(db, customer, product, quantity="6")
    db.commit()  # фиксируем исходное состояние, чтобы проверить откат резерва
    stock = PostgresStockRepository(db)

    with pytest.raises(ConflictError, match="insufficient stock"):
        stock.reserve(order.id, WAREHOUSE, [StockLine(product.id, Decimal("6"))], datetime.now(UTC), customer.id)
    db.rollback()

    balance = stock.list_balances(product_id=product.id)[0]
    assert (balance.on_hand, balance.reserved) == (5, 0)


def test_write_off_cannot_take_reserved_items(db):
    customer = new_user(db)
    product = new_product(db)
    receive(db, product, "5", customer)
    order = new_order(db, customer, product, quantity="4")
    stock = PostgresStockRepository(db)
    stock.reserve(order.id, WAREHOUSE, [StockLine(product.id, Decimal("4"))], datetime.now(UTC), customer.id)

    with pytest.raises(ConflictError):
        stock.apply_movement(
            StockMovement(
                warehouse_id=WAREHOUSE,
                product_id=product.id,
                movement_type=MovementType.WRITE_OFF,
                quantity=Decimal("2"),
                reason="брак",
                created_by=customer.id,
            )
        )


def test_concurrent_reservations_cannot_oversell_last_items(database_url):
    """Два заказа одновременно требуют 3 из 4 доступных роз: успешен только один."""
    with psycopg.connect(database_url) as setup:
        customer = new_user(setup)
        product = new_product(setup)
        receive(setup, product, "4", customer)
        orders = [new_order(setup, customer, product, quantity="3") for _ in range(2)]

    start = threading.Barrier(2)

    def reserve(order: Order) -> str:
        with psycopg.connect(database_url) as connection:
            start.wait()
            try:
                PostgresStockRepository(connection).reserve(
                    order.id, WAREHOUSE, [StockLine(product.id, Decimal("3"))],
                    datetime.now(UTC), customer.id,
                )
            except ConflictError:
                return "conflict"
            return "reserved"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = sorted(executor.map(reserve, orders))

    assert results == ["conflict", "reserved"]
    with psycopg.connect(database_url) as check:
        balance = PostgresStockRepository(check).list_balances(product_id=product.id)[0]
    assert (balance.on_hand, balance.reserved) == (4, 3)
