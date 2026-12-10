# Лабораторная работа №8 — валидация входных данных и централизованная обработка ошибок

Тема: декларативная проверка входных данных и обработка всех ошибок в одном компоненте с единым форматом ответа.

Предметная область: информационная система управления заказами и товарными запасами цветочного магазина с интерактивным конструктором букетов.

Источник требований — `Lab#08_Validation_and_Error_handling.pdf`, 11 страниц, из [папки лабораторных работ](https://drive.google.com/drive/folders/1fwY7O8OnPeHtRFqjpxeAQ4JUWXz45qph). Требуются декларативные правила во всех DTO запросов POST и PUT (не слабее ограничений БД из ЛР5), проверка связи двух полей, проверка параметров запроса и пути, отказ на неизвестные поля и неверный JSON, один компонент обработки ошибок, единый формат ответа с кодами из таблицы 3, скрытие подробностей ошибок 500, заголовок `X-Request-ID` и не менее четырех тестов на уровне HTTP.

## Результат и границы работы

Правила формата описаны в pydantic-моделях [api/dto.py](../src/flower_shop/api/dto.py), параметры запроса и пути проверяет FastAPI. Все ошибки, от синтаксиса JSON до обрыва соединения с БД, проходят через [api/errors.py](../src/flower_shop/api/errors.py) и возвращаются в одном формате. Каждый запрос получает идентификатор, который есть в заголовке ответа, в теле ошибки и в каждой строке журнала.

Изменения относительно ЛР7:

- ошибки разбора запроса возвращаются с кодом 400 вместо 422 FastAPI;
- `limit` вне диапазона 1–100 и отрицательный `offset` больше не заменяются значениями по умолчанию, а отклоняются с кодом 400;
- тело ошибки `{"error": "..."}` заменено на объект с `code`, `message`, `details`, `requestId`, `timestamp`.

Бизнес-правила остаются в сервисах: время заказа не раньше чем через 2 часа, наличие остатка, допустимые переходы статуса ([service/orders.py](../src/flower_shop/service/orders.py)). Сервис может вызываться не только из HTTP, поэтому проверку «для доставки нужен адрес» сервис тоже выполняет, хотя DTO ее уже сделал. Вход по JWT и ответы 401/403 — тема ЛР9, пользователь пока передается заголовком `X-User-Id`.

## Структура

```text
src/flower_shop/
├── request_context.py   # contextvar request_id, RequestIdFilter, формат журнала
├── __main__.py          # configure_logging() при запуске сервера
├── main.py              # register_error_handlers(app)
└── api/
    ├── dto.py           # RequestModel(extra="forbid") и правила полей
    ├── catalog.py       # limit Query(ge=1, le=100), offset Query(ge=0), product_id: UUID
    └── errors.py        # обработчики ошибок, error_response, middleware request_context
tests/test_api_errors.py # 10 тестов на уровне HTTP без БД
```

## Уровни проверки

| Уровень | Что проверяется | Пример из проекта |
|---|---|---|
| DTO и параметры | Обязательность, длина строк, диапазоны, форматы UUID и даты, перечисления, связь двух полей | `price ≥ 0`; `max_quantity ≥ min_quantity`; адрес обязателен для `DELIVERY`; `limit` от 1 до 100 |
| Сервис | Правила, зависящие от времени и состояния системы | Заказ не раньше чем через 2 часа; товар активен; хватает остатка; заказ еще не отменен |
| База данных | Ограничения целостности — последний рубеж | `CHECK (price >= 0)`, `UNIQUE (sku)`, `chk_products_quantity_range`, внешние ключи |

## Правила валидации DTO

Все DTO запросов наследуют `RequestModel`:

```python
class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
```

`extra="forbid"` отклоняет неизвестные поля. `str_strip_whitespace` обрезает пробелы до проверки длины, поэтому `min_length=1` соответствует `CHECK (length(trim(...)) > 0)` в БД. Поля без значения по умолчанию обязательны: отсутствующее поле дает ошибку `Field required`, а `0` проверяется правилом диапазона.

Общие типы: `Price` — `Decimal`, `ge=0`, не более 12 цифр и 2 знаков после запятой (как `NUMERIC(12,2)`); `Quantity` — `Decimal`, `gt=0`, не более 10 цифр и 3 знаков (как `NUMERIC(10,3)`).

`ProductRequest` (`POST /products`, `PUT /products/{id}`):

| Поле | Правило | Ограничение БД (`products`) |
|---|---|---|
| `category_id` | Обязательно, UUID | `UUID NOT NULL REFERENCES categories` |
| `sku` | Обязательно, 1–64 символа, только `A-Z a-z 0-9 . _ -` | `VARCHAR(64) NOT NULL UNIQUE CHECK (length(trim(sku)) > 0)`; уникальность проверяет БД → 409 |
| `name` | Обязательно, 1–255 символов | `VARCHAR(255) NOT NULL CHECK (length(trim(name)) > 0)` |
| `product_type` | Обязательно, `FLOWER`, `PACKAGING`, `DECOR` или `SERVICE` | ENUM `product_type NOT NULL` |
| `unit` | Обязательно, 1–20 символов | `VARCHAR(20) NOT NULL CHECK (length(trim(unit)) > 0)` |
| `price` | Обязательно, `Price` (≥ 0) | `NUMERIC(12,2) NOT NULL CHECK (price >= 0)` |
| `min_quantity` | `Quantity` (> 0), по умолчанию 1 | `NUMERIC(10,3) NOT NULL DEFAULT 1 CHECK (min_quantity > 0)` |
| `max_quantity` | `Quantity` (> 0) или `null`; **не меньше `min_quantity`** (связь полей, `field_validator`) | `NUMERIC(10,3)`, `chk_products_quantity_range` |
| `is_active` | Логическое, по умолчанию `true` | `BOOLEAN NOT NULL DEFAULT true` |

`DraftCreateRequest` (`POST /bouquet-drafts`):

| Поле | Правило | Ограничение БД (`bouquet_drafts`) |
|---|---|---|
| `name` | Необязательно; если передано — 1–255 символов | `VARCHAR(255)`, допускает `NULL` |

`DraftItemRequest` (`POST /bouquet-drafts/{id}/items`) и `DraftItemQuantityRequest` (`PATCH .../items/{itemId}`):

| Поле | Правило | Ограничение БД (`bouquet_draft_items`) |
|---|---|---|
| `product_id` (только `DraftItemRequest`) | Обязательно, UUID | `UUID NOT NULL REFERENCES products`; повтор товара — `uq_draft_product` → 409 |
| `quantity` | Обязательно, `Quantity` (> 0) | `NUMERIC(10,3) NOT NULL CHECK (quantity > 0)` |

`OrderCreateRequest` (`POST /orders`):

| Поле | Правило | Ограничение БД (`orders`) |
|---|---|---|
| `draft_id` | Обязательно, UUID | Черновик ищет сервис, нет — 404 |
| `fulfillment_type` | Обязательно, `DELIVERY` или `PICKUP` | `VARCHAR(20) NOT NULL`, `chk_orders_fulfillment_type` |
| `scheduled_at` | Обязательно, дата и время ISO 8601 **с часовым поясом** (`AwareDatetime`) | `TIMESTAMPTZ` |
| `delivery_address` | До 500 символов; **обязательно и непусто при `DELIVERY`** (связь полей) | `TEXT`, `chk_orders_delivery_address` |
| `comment` | Необязательно, до 1000 символов | `order_status_history.comment TEXT` |

`CancelOrderRequest` (`POST /orders/{id}/cancellations`, тело необязательно):

| Поле | Правило | Ограничение БД |
|---|---|---|
| `reason` | Необязательно, до 255 символов | `order_status_history.comment TEXT` и `stock_movements.reason VARCHAR(255)` — правило не слабее более строгого столбца |

Связь двух полей проверяется методом с `@field_validator`. Pydantic проверяет поля по порядку, поэтому `max_quantity` видит уже проверенный `min_quantity` в `info.data`:

```python
@field_validator("max_quantity")
@classmethod
def max_not_less_than_min(cls, value, info):
    minimum = info.data.get("min_quantity")
    if value is not None and minimum is not None and value < minimum:
        raise ValueError("must be greater than or equal to min_quantity")
    return value
```

## Параметры запроса и пути

| Параметр | Правило | Где |
|---|---|---|
| `limit` | Целое от 1 до 100, по умолчанию 20 | `Query(ge=1, le=100)` в `GET /products` |
| `offset` | Целое ≥ 0, по умолчанию 0 | `Query(ge=0)` |
| `category_id`, `product_type`, `is_active` | UUID, значение перечисления, логическое | Аннотации типов фильтров |
| `product_id`, `draft_id`, `item_id`, `order_id` | UUID | Аннотация `UUID` у параметра пути |
| `X-User-Id` | Обязателен, UUID | `Header` в [api/deps.py](../src/flower_shop/api/deps.py) |

## Формат ответа об ошибке

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "request validation failed",
    "details": [{"field": "price", "issue": "Input should be greater than or equal to 0"}],
    "requestId": "946e6624-40bc-4e56-abe0-5ddc60f16423",
    "timestamp": "2026-12-10T01:02:03Z"
  }
}
```

| Поле | Обязательно | Назначение |
|---|---|---|
| `code` | Да | Машиночитаемый код из таблицы ниже |
| `message` | Да | Сообщение для человека; для 500 — только `internal server error` |
| `details` | Нет (пустой список) | Ошибочные поля: `field` — имя поля в JSON или параметра, `issue` — описание |
| `requestId` | Да | Совпадает с заголовком `X-Request-ID` |
| `timestamp` | Да | Время ошибки в UTC, ISO 8601 с `Z` |

Схема `Error` и ответы 400, 404, 409, 500 описываются в [openapi.yaml](../openapi.yaml).

## Коды ошибок

| Код | Статус | Когда возникает в проекте |
|---|---|---|
| `VALIDATION_ERROR` | 400 | Нарушено правило DTO, параметра запроса, пути или заголовка (`RequestValidationError`) |
| `MALFORMED_JSON` | 400 | Синтаксис JSON, неизвестное поле, неверный тип значения в теле (`json_invalid`, `extra_forbidden`, `*_type`, `*_parsing`) |
| `INVALID_INPUT` | 400 | `InvalidInputError` из сервиса или нарушение `CHECK`/`NOT NULL` в БД |
| `NOT_FOUND` | 404 | `NotFoundError` из сервиса или неизвестный путь |
| `CONFLICT` | 409 | `ConflictError`, `AlreadyExistsError` (дубликат SKU, повторная отмена, нехватка остатка, удаление товара со связями) |
| `INTERNAL_ERROR` | 500 | Любая непредвиденная ошибка: нет связи с БД, ошибка в коде |
| `METHOD_NOT_ALLOWED` и др. | 405 и др. | Прочие ошибки фреймворка, код совпадает с названием статуса |

## Централизованный обработчик

[api/errors.py](../src/flower_shop/api/errors.py) регистрирует обработчики в `register_error_handlers(app)`. Обработчики маршрутов ничего не перехватывают: они получают проверенные DTO и только поднимают доменные исключения.

| Исключение | Обработчик | Ответ |
|---|---|---|
| `RequestValidationError` | `validation_error_handler` | `MALFORMED_JSON`, если хотя бы одна ошибка относится к разбору тела, иначе `VALIDATION_ERROR` со всеми полями в `details` |
| `DomainError` | `domain_error_handler` | Статус и код по списку `DOMAIN_ERRORS` |
| `StarletteHTTPException` | `http_error_handler` | 404 `NOT_FOUND` или код по названию статуса |
| Любое другое | `unhandled_error` | 500 `INTERNAL_ERROR`, общее сообщение; полный текст и стек — `logger.error(..., exc_info=error)` |

Все ответы собирает одна функция `error_response`, поэтому формат нельзя нарушить в отдельном месте. Непредвиденная ошибка всегда превращается в 500 с общим сообщением: текст SQL или драйвера клиенту не попадает.

## Идентификатор запроса

Middleware `request_context` выполняется до обработчика маршрута:

```python
@app.middleware("http")
async def request_context(request, call_next):
    request_id = str(uuid4())
    token = request_id_var.set(request_id)
    try:
        try:
            response = await call_next(request)
        except Exception as error:
            response = await unhandled_error(error)
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        request_id_var.reset(token)
```

Идентификатор хранится в `ContextVar` из [request_context.py](../src/flower_shop/request_context.py): у каждого запроса свое значение, даже при параллельной обработке. `RequestIdFilter` добавляет его в каждую запись журнала, формат строки:

```text
%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s
```

Заголовок `X-Request-ID` есть в каждом ответе, и успешном, и ошибочном. В теле ошибки то же значение лежит в `requestId`.

## Тесты на уровне HTTP

[tests/test_api_errors.py](../tests/test_api_errors.py) поднимает приложение через `TestClient`, сервисы заменены `MagicMock`, БД не нужна. Хелпер `assert_error` в каждом тесте проверяет статус, `code`, совпадение `requestId` с заголовком `X-Request-ID` и `timestamp` с `Z`.

| Тест | Что проверяет |
|---|---|
| `test_several_invalid_fields_are_reported_together` | Пустое имя, цена −10, `min_quantity` 0 → 400 `VALIDATION_ERROR`, в `details` все три поля, сервис не вызван |
| `test_relation_between_two_fields_is_validated` | `max_quantity < min_quantity` → `VALIDATION_ERROR`, поле `max_quantity` |
| `test_delivery_without_address_is_rejected_by_dto` | `DELIVERY` без адреса → `VALIDATION_ERROR`, поле `delivery_address` |
| `test_unknown_field_is_rejected_as_malformed` | `"role": "admin"` → `MALFORMED_JSON`, `{"field": "role", "issue": "unknown field"}` |
| `test_syntax_error_in_json_is_malformed` | Тело `{"name":` → `MALFORMED_JSON` |
| `test_query_and_path_parameters_are_validated` | `limit=1000` и `/products/abc` → `VALIDATION_ERROR`, поля `limit` и `product_id` |
| `test_not_found_from_service_and_unknown_path` | `NotFoundError` из сервиса и неизвестный путь → 404 `NOT_FOUND` |
| `test_business_rule_and_conflict_codes` | `InvalidInputError` → 400 `INVALID_INPUT`, `ConflictError` → 409 `CONFLICT` |
| `test_internal_error_is_hidden_from_client_but_logged_with_request_id` | `RuntimeError` с текстом SQL → 500, общее сообщение, текста нет в ответе, но он есть в журнале |
| `test_every_response_has_request_id` | У двух успешных запросов разные `X-Request-ID` |

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_api_errors.py -v
```

Ожидается `10 passed`.

## Приемочные проверки

Команды выполняются в PowerShell из корня репозитория. Запуск и демо-данные — как в [ЛР7](lab7.md):

```powershell
docker compose up --build -d
$seed = docker compose exec -T app python -m flower_shop.cli seed-demo
$USER_ID = [regex]::Match(($seed -join "`n"), 'id=([0-9a-f-]{36})').Groups[1].Value
$API = "http://127.0.0.1:8081/api/v1"
```

Функция печатает код ответа, `X-Request-ID` и тело. Параметр `-Raw` отправляет текст как есть, чтобы проверить неверный JSON. Работает в Windows PowerShell 5.1 и PowerShell 7:

```powershell
function Api([string]$Method, [string]$Path, $Body = $null, [string]$Raw = $null) {
    $req = @{ Method = $Method; Uri = "$API$Path"; Headers = @{ "X-User-Id" = $USER_ID }; UseBasicParsing = $true }
    if ($Raw -or $null -ne $Body) {
        $json = if ($Raw) { $Raw } else { $Body | ConvertTo-Json -Compress }
        $req.ContentType = "application/json; charset=utf-8"
        $req.Body = [Text.Encoding]::UTF8.GetBytes($json)
    }
    try {
        $r = Invoke-WebRequest @req
        Write-Host $r.StatusCode "X-Request-ID:" $r.Headers["X-Request-ID"]
        [Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
    } catch {
        $resp = $_.Exception.Response
        $rid = if ($resp.Headers -is [Net.WebHeaderCollection]) { $resp.Headers["X-Request-ID"] } else { $resp.Headers.GetValues("X-Request-ID") -join "" }
        Write-Host ([int]$resp.StatusCode) "X-Request-ID:" $rid
        $_.ErrorDetails.Message
    }
}
$CAT = "10000000-0000-0000-0000-000000000003"
```

П1–П8:

```powershell
# П1: несколько ошибочных полей
Api POST /products @{ category_id = $CAT; sku = ""; name = ""; product_type = "DECOR"; unit = "pcs"; price = -10; min_quantity = 0 }
# П2: связь полей
Api POST /products @{ category_id = $CAT; sku = "RIBBON-2"; name = "Лента"; product_type = "DECOR"; unit = "pcs"; price = 90; min_quantity = 5; max_quantity = 2 }
# П3: неизвестное поле
Api POST /products @{ category_id = $CAT; sku = "RIBBON-3"; name = "Лента"; product_type = "DECOR"; unit = "pcs"; price = 90; role = "admin" }
# П4: синтаксически неверный JSON
Api POST /products -Raw '{"name":'
# П5, П6: параметры запроса и пути
Api GET "/products?limit=1000"
Api GET /products/abc
# П7: бизнес-правило сервиса — заказ на прошедшее время
Api POST /orders @{ draft_id = [guid]::NewGuid().ToString(); fulfillment_type = "PICKUP"; scheduled_at = "2026-01-01T10:00:00Z" }
# П8: товар не найден, X-Request-ID совпадает с requestId
Api GET /products/00000000-0000-0000-0000-000000000000
```

П9 — запрос при остановленной БД и поиск записи журнала по `requestId` из ответа:

```powershell
docker compose stop db
Api GET /products/00000000-0000-0000-0000-000000000000
docker compose logs app | Select-String "<requestId из ответа>"
docker compose start db
```

Проверки выполнены 10.12.2026 на локальном сервере с PostgreSQL 16.

| № | Проверка | Ожидаемый результат | Фактический результат |
|---|---|---|---|
| П1 | `POST /products`: `sku` "", `name` "", `price` −10, `min_quantity` 0 | 400, `VALIDATION_ERROR`, в `details` все ошибочные поля | 400 `VALIDATION_ERROR`, в `details` поля `sku`, `name`, `price` («Input should be greater than or equal to 0»), `min_quantity` («Input should be greater than 0») |
| П2 | `min_quantity` 5, `max_quantity` 2 | 400, `VALIDATION_ERROR` | 400 `VALIDATION_ERROR`, `max_quantity`: «must be greater than or equal to min_quantity» |
| П3 | Лишнее поле `"role":"admin"` | 400, `MALFORMED_JSON` | 400 `MALFORMED_JSON`, `details`: `[{"field":"role","issue":"unknown field"}]` |
| П4 | Тело `{"name":` | 400, `MALFORMED_JSON` | 400 `MALFORMED_JSON`, поле `body` |
| П5 | `GET /products?limit=1000` | 400, `VALIDATION_ERROR`, поле `limit` | 400 `VALIDATION_ERROR`, поле `limit` |
| П6 | `GET /products/abc` | 400, `VALIDATION_ERROR` | 400 `VALIDATION_ERROR`, поле `product_id` |
| П7 | `POST /orders` на прошедшее время | 400, `INVALID_INPUT` | 400 `INVALID_INPUT`, «scheduled_at must be at least 2 hours in the future» |
| П8 | `GET /products/{несуществующий id}` | 404, `NOT_FOUND` | 404 `NOT_FOUND`, заголовок `x-request-id` совпадает с `requestId` в теле |
| П9 | Запрос при остановленной БД | 500, `INTERNAL_ERROR`, общее сообщение; в журнале — полный текст с тем же `requestId` | 500 `INTERNAL_ERROR`, «internal server error», `requestId` `87ef6bad-6e26-4180-92ae-cebebd161ad4`; в журнале `2026-12-10 01:07:17,612 ERROR [87ef6bad-6e26-4180-92ae-cebebd161ad4] flower_shop.errors: Unhandled error: couldn't get a connection after 5.00 sec` и стек вызовов |

## Сдача

| Часть | Состояние |
|---|---|
| Коммит «ЛР8: валидация и обработка ошибок» с тегом `lab8` | Будет сделан после проверки |
| Раздел «ЛР 8» в README.md: формат ошибок и команда запуска тестов | Добавляется отдельно |
| Схема `Error` и ответы 400, 404, 409, 500 в `openapi.yaml` | Добавляются отдельно |
| Отчет `ЛР8_Фамилия_Группа.pdf` по таблице 7 методички | Оформляет студент: правила валидации и коды — из таблиц выше, фрагменты — `api/errors.py` и `request_context`, снимки экрана тестов и проверок П1, П3, П9 (ответ и строка журнала) |

## Соответствие методичке

| Требование | Реализация |
|---|---|
| В1. Декларативные правила во всех DTO POST/PUT, не слабее БД | `Field(...)`, `Price`, `Quantity`, `AwareDatetime`, перечисления в `api/dto.py`; таблицы правил выше |
| В2. Проверка связи двух полей | `max_quantity ≥ min_quantity` в `ProductRequest`; адрес при `DELIVERY` в `OrderCreateRequest` |
| В3. `limit`, `offset` и `id` | `Query(ge=1, le=100)`, `Query(ge=0)`, параметры пути типа `UUID` |
| В4. Неизвестные поля и неверный JSON → 400 | `extra="forbid"` в `RequestModel`; `MALFORMED_JSON` в `validation_error_handler` |
| В5. Один компонент обработки | `api/errors.py`, `register_error_handlers`; в маршрутах нет `try/except` и ручных ответов |
| В6. Формат таблицы 2, коды таблицы 3 | `error_response`, `DOMAIN_ERRORS` |
| В7. 500 без подробностей, `X-Request-ID` в ответе, теле и журнале | `unhandled_error`, middleware `request_context`, `RequestIdFilter`; проверка П9 |
| В8. Не менее четырех HTTP-тестов | 10 тестов в `tests/test_api_errors.py`, без БД |
| Приемочные проверки П1–П9 | Таблица выше |
| Контрольные вопросы | [Восемь ответов](control-questions-lab8.md) |
