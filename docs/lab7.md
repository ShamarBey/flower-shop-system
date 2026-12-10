# Лабораторная работа №7 — сервисный слой и CRUD REST API

Тема: реализация слоя бизнес-логики (Service Layer) и CRUD-операций REST API.

Предметная область: информационная система управления заказами и товарными запасами цветочного магазина с интерактивным конструктором букетов.

Источник требований — `Lab#07_Service_Layer_CRUD_REST_API.pdf`, 10 страниц, из [папки лабораторных работ](https://drive.google.com/drive/folders/1fwY7O8OnPeHtRFqjpxeAQ4JUWXz45qph). Для двух связанных сущностей требуются: полный CRUD первой, создание, чтение и изменение состояния второй, не менее трех бизнес-правил в сервисе, внедрение зависимостей, отдельные DTO, преобразование ошибок в коды HTTP в одном месте, заголовок `Location` при создании и не менее двух модульных тестов сервиса без БД.

## Результат и границы работы

Первая сущность — товар каталога (полный CRUD), вторая — заказ (создание из черновика букета, чтение, отмена). Заказ создается из черновика, поэтому реализован и конструктор букета. Сервисы работают с интерфейсами репозиториев ЛР6 и не знают об HTTP, обработчики FastAPI не содержат SQL и бизнес-правил.

Ограничения этой работы:

- входа по паролю и JWT еще нет. Текущий пользователь передается заголовком `X-User-Id` ([api/deps.py](../src/flower_shop/api/deps.py)), в ЛР9 его заменит проверка токена. Сервисы получают готовый `Actor` и при замене не изменятся;
- ролевые проверки доступа (ответы 401/403 из спецификации) появятся вместе с JWT в ЛР9. Пока владелец заказа при `GET /orders/{id}` и отмене не проверяется;
- тело ошибки — `{"error": "..."}`, как в примере методички. Приведение к `ErrorResponse` из [openapi.yaml](../openapi.yaml) (`code`, `message`, `timestamp`) — тема ЛР8.

## Структура

```text
src/flower_shop/
├── main.py              # build_services: внедрение зависимостей, clock=utc_now
├── cli.py               # python -m flower_shop.cli seed-demo
├── domain/models.py     # Product, BouquetDraft, Order, Actor
├── service/
│   ├── common.py        # Clock, UnitOfWorkFactory, utc_now
│   ├── products.py      # ProductService — CRUD товаров
│   ├── drafts.py        # DraftService, check_draft — правила состава букета
│   ├── orders.py        # OrderService — create, get, cancel
│   └── users.py         # UserService.actor — участник операции
└── api/
    ├── catalog.py       # /categories, /products
    ├── bouquets.py      # /bouquet-drafts
    ├── orders.py        # /orders
    ├── dto.py           # DTO запросов и ответов, from_domain
    ├── errors.py        # доменная ошибка → код HTTP
    └── deps.py          # контейнер сервисов и X-User-Id
tests/test_order_service.py  # 9 модульных тестов сервисов
```

## Слои и внедрение зависимостей

| Слой | Модули | Что делает |
|---|---|---|
| Транспортный | `api/*.py` | Разбирает запрос в DTO, вызывает сервис, ставит код и `Location`, собирает ответ через `from_domain` |
| Бизнес-логики | `service/*.py` | Проверяет правила, задает порядок действий и границу транзакции |
| Доступа к данным | `repository/` (ЛР6) | SQL, блокировки, преобразование ошибок СУБД в доменные |

Сервисы ничего не создают сами. `ProductService`, `DraftService` и `UserService` получают в конструкторе фабрику транзакций `UnitOfWorkFactory`. `OrderService` дополнительно получает часы `Clock` — функцию, которая возвращает текущее время. Все связи собираются в одном месте — [main.py](../src/flower_shop/main.py):

```python
def build_services(health: HealthService, uow: Callable[[], UnitOfWork]) -> Container:
    return Container(
        health=health,
        users=UserService(uow),
        products=ProductService(uow),
        drafts=DraftService(uow),
        orders=OrderService(uow, clock=utc_now),
    )
```

В рабочем приложении `uow` — `PostgresUnitOfWorkFactory(pool)`, в тестах — `MagicMock`. Обработчики получают сервис через `Depends(container)` из `app.state.container`. Тест [test_architecture.py](../tests/test_architecture.py) проверяет, что модули `service` не импортируют FastAPI, pydantic, psycopg и конфигурацию.

## Бизнес-правила

Правила заказа проверяет [OrderService.create](../src/flower_shop/service/orders.py). Сначала идут правила без обращения к БД, затем правила черновика, затем запись и резерв в одной транзакции.

| Правило | Ошибка предметной области | Код |
|---|---|---|
| `scheduled_at` не раньше чем через 2 часа от текущего времени (зависит от времени, часы внедряются) | `InvalidInputError` | 400 |
| `scheduled_at` не позже чем через 30 дней | `InvalidInputError` | 400 |
| Для `DELIVERY` обязателен непустой `delivery_address` | `InvalidInputError` | 400 |
| Черновик существует и принадлежит клиенту; чужой черновик неотличим от отсутствующего | `NotFoundError` | 404 |
| Букет не пуст и содержит хотя бы один товар типа `FLOWER` | `InvalidInputError` | 400 |
| Все товары букета активны, количества в пределах `min_quantity..max_quantity` (`check_draft`) | `InvalidInputError` | 400 |
| На складе хватает свободного остатка (зависит от состояния системы): резерв с `SELECT ... FOR UPDATE` в одной транзакции с созданием заказа | `ConflictError` | 409 |
| Отмененный заказ нельзя отменить повторно | `ConflictError` | 409 |
| Клиент отменяет только `NEW` и `CONFIRMED`, менеджер и администратор — также `NEEDS_APPROVAL`; остальные статусы | `ConflictError` | 409 |

Цены в строках заказа — исторический снимок: `unit_price` копируется из товара в момент заказа и не меняется при правке каталога. Для доставки `delivery_fee` = 300, для самовывоза — 0. Если резерв не удался, транзакция откатывается целиком: не остается ни заказа, ни истории статусов, ни частичного резерва. Отмена блокирует строку заказа (`get_for_update`), освобождает резерв, меняет статус и пишет историю тоже в одной транзакции.

Правила конструктора букета и каталога:

| Правило | Ошибка | Код |
|---|---|---|
| В черновик добавляется только активный товар | `ConflictError` | 409 |
| Количество в пределах `min_quantity..max_quantity` товара | `InvalidInputError` | 400 |
| Товар уже есть в черновике (UNIQUE в БД) | `AlreadyExistsError` | 409 |
| Позиция черновика существует | `NotFoundError` | 404 |
| У товара `max_quantity` не меньше `min_quantity` | `InvalidInputError` | 400 |
| SKU товара уникален | `AlreadyExistsError` | 409 |
| Товар, на который ссылаются остатки, заказы или черновики, не удаляется (RESTRICT); его архивируют через `is_active = false` | `ConflictError` | 409 |

## Эндпоинты

Все пути — с префиксом `/api/v1` и совпадают с `openapi.yaml`. Запросы конструктора и заказов требуют заголовок `X-User-Id`: без него FastAPI вернет 422, с неизвестным или неактивным пользователем — 404. Ошибки разбора тела (неверный UUID, нет обязательного поля) FastAPI возвращает с кодом 422.

| Метод | Путь | Успех | Ошибки |
|---|---|---|---|
| GET | `/categories` | 200 | — |
| POST | `/products` | 201 + `Location` | 400, 409 |
| GET | `/products?limit&offset` | 200 | — |
| GET | `/products/{id}` | 200 | 404 |
| PUT | `/products/{id}` | 200 | 400, 404, 409 |
| DELETE | `/products/{id}` | 204 | 404, 409 |
| POST | `/bouquet-drafts` | 201 + `Location` | — |
| GET | `/bouquet-drafts` | 200 | — |
| GET | `/bouquet-drafts/{id}` | 200 | 404 |
| POST | `/bouquet-drafts/{id}/items` | 201 | 400, 404, 409 |
| PATCH | `/bouquet-drafts/{id}/items/{itemId}` | 200 | 400, 404 |
| DELETE | `/bouquet-drafts/{id}/items/{itemId}` | 204 | 404 |
| POST | `/bouquet-drafts/{id}/validations` | 200 | 404 |
| POST | `/orders` | 201 + `Location` | 400, 404, 409 |
| GET | `/orders/{id}` | 200 | 404 |
| POST | `/orders/{id}/cancellations` | 200 | 404, 409 |

Список товаров возвращает `items`, `limit`, `offset`, `total`. Если `limit` вне диапазона 1–100, берется значение по умолчанию 20; отрицательный `offset` заменяется на 0. Дополнительные фильтры: `category_id`, `product_type`, `is_active`.

Отмена оформлена как создание ресурса «отмена» — `POST /orders/{id}/cancellations` с необязательным телом `{"reason": "..."}`. Все правила перехода в `CANCELLED` собраны в `OrderService.cancel`.

## DTO

DTO описаны в [api/dto.py](../src/flower_shop/api/dto.py) отдельно от доменных моделей. Запросы — `ProductRequest`, `DraftCreateRequest`, `DraftItemRequest`, `DraftItemQuantityRequest`, `OrderCreateRequest`, `CancelOrderRequest`. Ответы — `ProductResponse`, `ProductListResponse`, `CategoryResponse`, `DraftResponse`, `DraftValidationResponse`, `OrderResponse`. Каждый ответ собирается методом `from_domain`, поэтому наружу попадают только перечисленные поля: `password_hash`, `customer_id` заказа и служебные поля склада клиенту не отдаются. Деньги и количества хранятся как `Decimal`, а в JSON выводятся числами.

## Преобразование ошибок

Сервисы и репозитории сообщают о нарушениях только доменными ошибками из [domain/errors.py](../src/flower_shop/domain/errors.py). Код HTTP выбирается в одном месте — [api/errors.py](../src/flower_shop/api/errors.py):

```python
STATUS_BY_ERROR: dict[type[DomainError], int] = {
    InvalidInputError: 400,
    NotFoundError: 404,
    AlreadyExistsError: 409,
    ConflictError: 409,
}
```

Обработчик регистрируется для базового `DomainError` через `app.add_exception_handler` и возвращает `{"error": "<сообщение>"}`. Непредвиденные исключения FastAPI превращает в 500 без подробностей. Коды 201, 200 и 204 и заголовок `Location` задают обработчики маршрутов.

## Модульные тесты

[tests/test_order_service.py](../tests/test_order_service.py) создает сервисы вручную: фабрика транзакций возвращает `MagicMock`, часы зафиксированы на `2026-12-10T10:00Z`. БД и веб-сервер не нужны.

| Тест | Что проверяет |
|---|---|
| `test_order_in_the_past_is_rejected_before_touching_storage` | Время в прошлом → 400, транзакция даже не открывается |
| `test_delivery_without_address_is_rejected` | Доставка без адреса → 400 |
| `test_bouquet_without_flowers_is_rejected` | Букет без цветка → 400, заказ не создается |
| `test_foreign_draft_is_reported_as_not_found` | Чужой черновик → 404 |
| `test_insufficient_stock_is_a_conflict` | Резерв не удался → 409 |
| `test_successful_delivery_order_snapshots_prices_and_reserves_stock` | Успешный заказ: сумма 1050 + доставка 300, резерв вызван |
| `test_second_cancellation_is_a_conflict` | Повторная отмена → 409, резерв не освобождается |
| `test_customer_cannot_cancel_order_waiting_for_approval_but_manager_can` | `NEEDS_APPROVAL`: клиенту 409, менеджеру — отмена |
| `test_product_with_inverted_quantity_range_is_rejected` | `max_quantity < min_quantity` → 400 |

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_order_service.py -v
```

Ожидается `9 passed`. Полный прогон `.\.venv\Scripts\python.exe -m pytest` выполняет и тесты предыдущих работ; интеграционные без `TEST_DATABASE_URL` пропускаются.

## Запуск и приемочные проверки

Команды выполняются в PowerShell из корня репозитория. Запуск и демо-данные: клиент `customer@example.com`, четыре товара (роза, тюльпан, эвкалипт, крафт-упаковка) и приход на основной склад, роз — 50 шт. Повторный запуск `seed-demo` ничего не дублирует.

```powershell
docker compose up --build -d
$seed = docker compose exec -T app python -m flower_shop.cli seed-demo
$seed   # demo customer: customer@example.com id=...
$USER_ID = [regex]::Match(($seed -join "`n"), 'id=([0-9a-f-]{36})').Groups[1].Value
$API = "http://127.0.0.1:8081/api/v1"
```

Вспомогательная функция печатает код ответа, `Location` и тело. Она работает в Windows PowerShell 5.1 и PowerShell 7, тело отправляется в UTF-8:

```powershell
function Api([string]$Method, [string]$Path, $Body = $null) {
    $req = @{ Method = $Method; Uri = "$API$Path"; Headers = @{ "X-User-Id" = $USER_ID }; UseBasicParsing = $true }
    if ($null -ne $Body) {
        $req.ContentType = "application/json; charset=utf-8"
        $req.Body = [Text.Encoding]::UTF8.GetBytes(($Body | ConvertTo-Json -Compress))
    }
    try {
        $r = Invoke-WebRequest @req
        Write-Host $r.StatusCode $r.Headers["Location"]
        $text = [Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
        if ($text) { $text | ConvertFrom-Json }
    } catch {
        Write-Host ([int]$_.Exception.Response.StatusCode) $_.ErrorDetails.Message
    }
}
```

П1–П4, П9 — товар:

```powershell
$ribbon = Api POST /products @{ category_id = "10000000-0000-0000-0000-000000000003"; sku = "RIBBON-SATIN"; name = "Лента"; product_type = "DECOR"; unit = "pcs"; price = 90 }
(Api GET "/products?limit=2").items.Count
Api PUT "/products/$($ribbon.id)" @{ category_id = "10000000-0000-0000-0000-000000000003"; sku = "RIBBON-SATIN"; name = "Лента атласная"; product_type = "DECOR"; unit = "pcs"; price = 90 }
Api GET "/products/00000000-0000-0000-0000-000000000000"
Api DELETE "/products/$($ribbon.id)"
$rose = (Api GET "/products?limit=100").items | Where-Object sku -eq "ROSE-RED"
Api DELETE "/products/$($rose.id)"
```

П5–П8 — заказ. Каждый заказ создается из своего черновика с 21 розой:

```powershell
function New-RoseDraft {
    $draft = Api POST /bouquet-drafts @{ name = "21 роза" }
    Api POST "/bouquet-drafts/$($draft.id)/items" @{ product_id = $rose.id; quantity = 21 } | Out-Null
    $draft.id
}
$when = (Get-Date).ToUniversalTime().AddDays(1).ToString("yyyy-MM-ddTHH:mm:ss'Z'")

# П5: 201, номер FS-..., delivery_fee 300
$order = Api POST /orders @{ draft_id = (New-RoseDraft); fulfillment_type = "DELIVERY"; scheduled_at = $when; delivery_address = "ул. Садовая, 1" }
$order | Select-Object number, status, subtotal, delivery_fee, total

# П6: 400, время в прошлом
Api POST /orders @{ draft_id = (New-RoseDraft); fulfillment_type = "PICKUP"; scheduled_at = "2026-01-01T10:00:00Z" }

# П7: второй заказ проходит (остается 8 роз), третий — 409
Api POST /orders @{ draft_id = (New-RoseDraft); fulfillment_type = "PICKUP"; scheduled_at = $when } | Select-Object number
Api POST /orders @{ draft_id = (New-RoseDraft); fulfillment_type = "PICKUP"; scheduled_at = $when }

# П8: отмена — 200, повтор — 409
Api POST "/orders/$($order.id)/cancellations" @{ reason = "клиент передумал" } | Select-Object status
Api POST "/orders/$($order.id)/cancellations"
```

Те же запросы можно выполнить в Swagger UI по адресу `http://127.0.0.1:8081/docs`, указав `X-User-Id` в поле заголовка.

Проверки выполнены 10.12.2026 через curl на локальном сервере с PostgreSQL 16 после `seed-demo`.

| № | Проверка | Ожидаемый результат | Фактический результат |
|---|---|---|---|
| П1 | `POST /products` | 201, `Location`, ресурс с id | 201, `location: /api/v1/products/<id>`, в теле товар с `id` |
| П2 | `GET /products?limit=2` | 200, не более двух элементов | 200, в `items` 2 элемента |
| П3 | `PUT /products/{id}` | 200, измененные данные | 200, `name` изменилось на «Лента атласная» |
| П4 | `GET /products/{несуществующий id}` | 404 | 404, `{"error":"product ... not found"}` |
| П5 | `POST /orders`, `DELIVERY`, 21 роза | 201 | 201, номер `FS-20261210-0001`, `delivery_fee` 300 |
| П6 | `POST /orders`, `scheduled_at` в прошлом | 400 | 400, `scheduled_at must be at least 2 hours in the future` |
| П7 | Третий заказ 21 розы при остатке 8 | 409 | 409, `insufficient stock ... requested 21.000, available 8.000` |
| П8 | `POST /orders/{id}/cancellations`, затем повтор | 200, затем 409 | 200 со статусом `CANCELLED`, затем 409 `order is already cancelled` |
| П9 | `DELETE /products/{id}` без связей | 204, пустое тело | 204; удаление розы с остатками — 409 |

## Сдача

| Часть | Состояние |
|---|---|
| Коммит «ЛР7: сервисный слой и CRUD» с тегом `lab7` | Будет сделан после проверки |
| Раздел «ЛР 7» в README.md с командой запуска и тестов | Добавляется отдельно |
| Отчет `ЛР7_Фамилия_Группа.pdf` по таблице 6 методички | Оформляет студент: бизнес-правила и эндпоинты — из таблиц выше, снимки экрана тестов и проверок П1, П6, П7 |

## Соответствие методичке

| Требование | Реализация |
|---|---|
| Т1. Полный CRUD первой сущности | Товар: `POST`, `GET /{id}`, `GET ?limit&offset`, `PUT`, `DELETE` в `api/catalog.py` и `ProductService` |
| Т2. Создание, чтение и изменение состояния второй сущности | Заказ: `POST /orders`, `GET /orders/{id}`, `POST /orders/{id}/cancellations` |
| Т3. Не менее трех правил, одно зависит от состояния системы | Девять правил заказа; остаток на складе и статус заказа зависят от состояния системы |
| Т4. Зависимости извне, нет SQL и правил в обработчиках, нет HTTP в сервисах | `build_services` в `main.py`, часы `Clock`; `test_architecture.py` |
| Т5. Отдельные DTO, без конфиденциальных полей | `api/dto.py`, метод `from_domain` у каждого ответа |
| Т6. Ошибки в коды в одном месте, `Location` при создании | `api/errors.py`; `Location` у товара, черновика и заказа |
| Т7. Не менее двух модульных тестов с заглушками | 9 тестов в `tests/test_order_service.py`, без БД |
| Приемочные проверки П1–П9 | Таблица выше |
| Контрольные вопросы | [Восемь ответов](control-questions-lab7.md) |
