# Лабораторная работа №6 — слой доступа к данным (Repository)

Тема: реализация слоя доступа к данным с паттерном Repository.

Предметная область: информационная система управления заказами и товарными запасами цветочного магазина с интерактивным конструктором букетов.

Источник требований — `Lab#06_Repository_Data_access_layer.pdf`, 16 страниц, из [папки лабораторных работ](https://drive.google.com/drive/folders/1fwY7O8OnPeHtRFqjpxeAQ4JUWXz45qph). Требуются доменные модели и ошибки, интерфейсы репозиториев отдельно от реализаций, реализации для PostgreSQL только на параметризованных запросах, преобразование ошибок СУБД в доменные и не менее пяти интеграционных тестов. Дополнительное задание — транзакционная операция с `SELECT ... FOR UPDATE`.

## Результат и границы работы

Доступ к данным собран в слое `repository`. Сервисы следующей лабораторной будут работать только с интерфейсами и доменными моделями, не зная о psycopg и SQL. HTTP-операции каталога и заказов в этой работе не добавляются: репозитории проверяются интеграционными тестами на реальной PostgreSQL.

## Структура

```text
src/flower_shop/
├── domain/
│   ├── errors.py          # NotFoundError, AlreadyExistsError, ConflictError, InvalidInputError
│   └── models.py          # User, Product, BouquetDraft, Order, StockBalance и перечисления
└── repository/
    ├── interfaces.py      # Protocol-интерфейсы репозиториев и UnitOfWork
    └── postgres/
        ├── db.py          # выполнение запросов, SQLSTATE → доменная ошибка
        ├── users.py       # PostgresUserRepository
        ├── products.py    # PostgresProductRepository, PostgresCategoryRepository
        ├── drafts.py      # PostgresDraftRepository
        ├── orders.py      # PostgresOrderRepository
        ├── stock.py       # PostgresStockRepository: резерв, списание, приход
        └── unit_of_work.py# одна транзакция и репозитории, привязанные к ней
tests/integration/test_repositories.py
```

## Доменные модели и ошибки

Модели — dataclass-классы Python с полями столбцов из миграции ЛР5. Деньги и количества имеют тип `Decimal`: `NUMERIC` из PostgreSQL читается без потери точности. Перечисления `Role`, `ProductType`, `OrderStatus`, `FulfillmentType`, `MovementType` совпадают с ENUM-типами БД. Поле `User.password_hash` объявлено с `repr=False`: хеш не попадает в журнал при выводе объекта, а в JSON модели не сериализуются вовсе — для ответов будут отдельные DTO. Расчетные значения (`line_total`, `subtotal`, `total`, `available`) — свойства моделей, они не хранятся в таблицах.

## Интерфейсы

[repository/interfaces.py](../src/flower_shop/repository/interfaces.py) описывает интерфейсы через `typing.Protocol`. Реализации их не наследуют: достаточно иметь методы с теми же сигнатурами. Поэтому в модульных тестах сервиса подойдет простая заглушка в памяти.

| Интерфейс | Методы |
|---|---|
| `UserRepository` | `create`, `get_by_id`, `get_by_email`, `list(limit, offset)`, `set_roles`, `delete` |
| `ProductRepository` | `create`, `get_by_id`, `list(limit, offset, фильтры)`, `update`, `delete` |
| `DraftRepository` | `create`, `get_by_id`, `list_by_customer`, `add_item`, `update_item`, `remove_item` |
| `OrderRepository` | `create`, `get_by_id`, `get_for_update`, `list(limit, offset, фильтры)`, `update_status`, `add_status_history` |
| `StockRepository` | `reserve`, `release`, `consume`, `apply_movement`, `list_balances`, `default_warehouse_id` |
| `UnitOfWork` | Атрибуты-репозитории и контекстный менеджер транзакции |

`create` возвращает значения, сгенерированные СУБД, через `INSERT ... RETURNING id, created_at`.

## Правила запросов

- Только параметры `%(name)s` psycopg: текст SQL и значения передаются в PostgreSQL раздельно. Строк, склеенных со значениями клиента, нет.
- Динамическая часть есть только в фильтрах `list`: в текст запроса добавляются фиксированные фрагменты вроде `category_id = %(category_id)s`, а значения по-прежнему идут параметрами.
- Явный список столбцов вместо `SELECT *`.
- `list` сортирует однозначно: `ORDER BY created_at DESC, id`. Размер страницы ограничен 1–100 (по умолчанию 20), отрицательный offset заменяется нулем.
- `update` и `delete` проверяют число затронутых строк: 0 → `NotFoundError`.
- Курсоры закрываются контекстным менеджером, соединение возвращается в пул.

## Преобразование ошибок

[db.py](../src/flower_shop/repository/postgres/db.py) перехватывает `psycopg.Error` и поднимает доменную ошибку, сохраняя исходную в `__cause__`. HTTP-статус выбирает транспортный слой (ЛР7); репозиторий об HTTP не знает.

| Ситуация в системе | Признак PostgreSQL / psycopg | Доменная ошибка | HTTP |
|---|---|---|---|
| Товар, заказ, черновик или пользователь не найден | Нет строк; 0 строк в UPDATE/DELETE | `NotFoundError` | 404 |
| SKU или email уже заняты, товар уже в черновике | SQLSTATE 23505 `UniqueViolation` | `AlreadyExistsError` | 409 |
| Удаление товара из заказа, несуществующая категория | SQLSTATE 23503 `ForeignKeyViolation` | `ConflictError` | 409 |
| Недостаточно товара для резерва или списания | Проверка после `SELECT ... FOR UPDATE` | `ConflictError` | 409 |
| Отрицательная цена, доставка без адреса, NULL | SQLSTATE 23514 `CheckViolation`, 23502 | `InvalidInputError` | 400 |
| Неверный формат значения | SQLSTATE 22P02, 22003 | `InvalidInputError` | 400 |
| Сеть, таймаут, прочее | Любая другая `psycopg.Error` | `DatabaseError` с исходной причиной | 500 |

## Транзакции и дополнительное задание

Граница транзакции — бизнес-операция, поэтому ее определяет сервис через `UnitOfWork`. Методичка называет этот подход среди допустимых: сервис открывает транзакцию и получает репозитории, привязанные к ней.

```python
with uow_factory() as uow:
    order = uow.orders.create(order)
    uow.stock.reserve(order.id, warehouse_id, lines, expires_at, actor_id)
```

Выход без исключения выполняет `COMMIT`, исключение — `ROLLBACK`, соединение возвращается в пул. Фабрика создается в [main.py](../src/flower_shop/main.py) из пула ЛР5 и хранится в контейнере зависимостей; сервисы получат ее в ЛР7.

Аналог бронирования без пересечений в нашей системе — резерв товаров под заказ. `PostgresStockRepository.reserve` в одной транзакции:

1. блокирует нужные строки `stock_balances` запросом `SELECT ... FOR UPDATE` в порядке `product_id` — одинаковый порядок исключает взаимную блокировку;
2. проверяет `on_hand - reserved >= quantity` для каждого товара, иначе `ConflictError("insufficient stock")`;
3. увеличивает `reserved`, создает `reservations` и движения `RESERVATION` в журнале.

Пока транзакция не завершена, второй заказ тех же товаров ждет блокировку и затем видит уже уменьшенный доступный остаток. `release` (отмена) и `consume` (начало сборки, списание `SALE`) блокируют те же строки.

## Интеграционные тесты

Тесты в [test_repositories.py](../tests/integration/test_repositories.py) работают с отдельной БД `flower_shop_test`. Схема создается перед сессией из тех же файлов `migrations/`. Каждый тест выполняется в своей транзакции и откатывает ее после завершения.

| Сценарий методички | Тест |
|---|---|
| Создание и чтение: id и дата создания заполняются СУБД | `test_create_fills_id_and_created_at_and_get_reads_same_values` |
| Чтение несуществующей записи → ErrNotFound | `test_get_missing_record_raises_not_found` |
| Повтор уникального значения → ErrAlreadyExists | `test_duplicate_unique_value_raises_already_exists` |
| Страница не больше limit | `test_list_returns_at_most_limit_records_in_stable_order`, `test_list_limit_is_capped` |
| Удаление и последующее чтение → ErrNotFound | `test_delete_then_get_raises_not_found` |
| SQL-инъекция в GetByEmail → ErrNotFound | `test_get_by_email_is_safe_against_sql_injection` |
| Дополнительное задание: пересечение отклоняется | `test_insufficient_stock_is_rejected_without_partial_changes`, `test_concurrent_reservations_cannot_oversell_last_items` |

Кроме этих сценариев проверяются: Update, CHECK → `InvalidInputError`, FK → `ConflictError`, запрет удаления товара из заказа, роли и профиль пользователя, черновики, снимки цен в заказе, резерв, освобождение, списание и запрет списывать зарезервированное. Тест конкурентного резерва запускает два потока с отдельными соединениями: оба одновременно требуют 3 розы из 4. Один получает резерв, второй — `ConflictError`, итоговый резерв равен 3.

Запуск: тестовая БД создается один раз, затем pytest запускается с адресом БД на компьютере.

```powershell
docker compose up -d db
docker compose exec db psql -U app_user -d flower_shop -c "CREATE DATABASE flower_shop_test;"
$env:TEST_DATABASE_URL = "postgresql://app_user:change_me@localhost:5432/flower_shop_test"
.\.venv\Scripts\python.exe -m pytest tests/integration -v
```

Без `TEST_DATABASE_URL` интеграционные тесты пропускаются, а модульные выполняются как обычно.

## Соответствие методичке

| Требование | Реализация |
|---|---|
| Доменные модели и ошибки в отдельном модуле | `domain/models.py`, `domain/errors.py` |
| Интерфейсы отдельно от реализаций | `repository/interfaces.py` и `repository/postgres/` |
| Не менее трех сущностей: Create, GetByID, List, Delete | Пользователи, товары, заказы, черновики |
| Update для одной сущности, GetByEmail | `PostgresProductRepository.update`, `PostgresUserRepository.get_by_email` |
| Параметризованные запросы, явные столбцы, сортировка и limit | Все запросы репозиториев; фильтры — фиксированные фрагменты |
| Проверка числа затронутых строк | `update`, `delete`, `update_item`, `remove_item`, `update_status` |
| Преобразование ошибок СУБД | `db.py`: 23505, 23503, 23514/23502, 22P02/22003 |
| Репозитории создаются в main с пулом ЛР5 | `PostgresUnitOfWorkFactory(pool)` в `build_postgres_container` |
| Не менее пяти интеграционных тестов | 20 тестов репозиториев на PostgreSQL |
| Дополнительно: транзакция с `SELECT ... FOR UPDATE` | `PostgresStockRepository.reserve` и тест конкурентного резерва |
| Контрольные вопросы | [Семь ответов](control-questions-lab6.md) |
