# Лабораторная работа №9 — аутентификация и авторизация (JWT и роли)

Тема: аутентификация пользователей по JSON Web Token и ролевая модель доступа (RBAC) с проверкой владения ресурсом.

Предметная область: информационная система управления заказами и товарными запасами цветочного магазина с интерактивным конструктором букетов.

Источник требований — `Lab#09_Authentication_and_Authorization.pdf` из [папки лабораторных работ](https://drive.google.com/drive/folders/1fwY7O8OnPeHtRFqjpxeAQ4JUWXz45qph). Требуются: параметры `JWT_SECRET` и `JWT_TTL` из окружения, регистрация с хэшированием пароля и 409 при повторном email, вход с выдачей JWT и общим сообщением при ошибке, компонент проверки `Authorization: Bearer`, 401 без действительного токена, 403 при нехватке роли и при доступе к чужой записи, не менее четырех HTTP-тестов, `bearerAuth` и ответы 401/403 в OpenAPI.

## Результат

Временный заголовок `X-User-Id` из ЛР7 заменен проверкой JWT. Сервисы по-прежнему получают `Actor(user_id, roles)`, поэтому их сигнатуры почти не изменились: добавились только проверки владения и ролей там, где они зависят от данных.

Что добавлено:

- регистрация `POST /auth/register`, вход `POST /auth/login`, профиль `GET /auth/me`;
- пароли хранятся только как bcrypt-хэш (`users.password_hash`), в ответах и журнале их нет;
- JWT подписывается HS256 секретом `JWT_SECRET`, живет `JWT_TTL` секунд; в нем `sub` (id пользователя), `role` (основная роль), `roles`, `iat`, `exp`;
- зависимость `current_actor` проверяет токен, `require_roles(...)` — роль, `OrderService` — владельца заказа;
- операции из контракта, которых не было в ЛР7: `GET /orders`, `PATCH /orders/{id}/status`, `GET /inventory/stock`, `POST /inventory/movements`;
- команды `create-user` и `set-role` в [cli.py](../src/flower_shop/cli.py) для учетной записи администратора;
- коды `UNAUTHORIZED` (401, с заголовком `WWW-Authenticate: Bearer`) и `FORBIDDEN` (403) в едином формате ошибок ЛР8.

## Структура

```text
src/flower_shop/
├── config/settings.py     # JWT_SECRET (SecretStr, ≥ 32 символов), JWT_TTL (60..86400, по умолчанию 3600)
├── security/
│   ├── passwords.py       # BcryptPasswordHasher — bcrypt, стоимость 12
│   └── tokens.py          # JwtTokenService — PyJWT, HS256: issue / verify
├── domain/errors.py       # UnauthorizedError, ForbiddenError
├── service/
│   ├── auth.py            # протоколы PasswordHasher, TokenService; AuthService: register, login, me
│   ├── orders.py          # владение заказом, список, граф статусов
│   └── inventory.py       # InventoryService: остатки, приход и списание
├── api/
│   ├── deps.py            # HTTPBearer, current_actor, optional_actor, require_roles
│   ├── auth.py            # /auth/register, /auth/login, /auth/me
│   ├── inventory.py       # /inventory/stock, /inventory/movements
│   ├── dto.py             # RegisterRequest, LoginRequest, UserResponse, TokenResponse, ...
│   └── errors.py          # UNAUTHORIZED 401, FORBIDDEN 403
└── cli.py                 # create-user, set-role
tests/
├── test_auth_api.py           # 17 HTTP-тестов безопасности
├── test_order_service.py      # +5 тестов: роли, граф статусов, списание
└── integration/test_auth.py   # регистрация и вход на реальной PostgreSQL
```

Сервисный слой не импортирует `jwt`, `bcrypt` и пакет `security`: [test_architecture.py](../tests/test_architecture.py) проверяет это вместе с прежними запретами (FastAPI, pydantic, psycopg, конфигурация). `AuthService` получает реализации протоколов в [main.py](../src/flower_shop/main.py).

## Матрица доступа

Все пути — с префиксом `/api/v1`. «Любой с JWT» — пользователь с действительным токеном и любой ролью.

| Эндпоинт | Аутентификация | Роли | Владение |
|---|---|---|---|
| `GET /health` | Нет | Все | — |
| `POST /auth/register`, `POST /auth/login` | Нет | Все | — |
| `GET /auth/me` | JWT | Любой с JWT | Свой профиль |
| `GET /categories`, `GET /products/{id}` | Нет | Все | — |
| `GET /products` | Нет (токен проверяется, если передан) | Все; `is_active=false` — MANAGER, ADMIN, иначе 403 | — |
| `POST /products`, `PUT /products/{id}`, `DELETE /products/{id}` | JWT | MANAGER, ADMIN; иначе 403 | — |
| `/bouquet-drafts/*` (7 операций) | JWT | Любой с JWT | Только свои; чужой черновик — 404 |
| `POST /orders` | JWT | Любой с JWT | Только из своего черновика (чужой — 404) |
| `GET /orders` | JWT | CUSTOMER — свои; MANAGER, FLORIST, ADMIN — все; STOCKKEEPER — 403 | Фильтр `customer_id` для клиента |
| `GET /orders/{id}` | JWT | Владелец, MANAGER, FLORIST, ADMIN; иначе 403 | Да |
| `PATCH /orders/{id}/status` | JWT | MANAGER, ADMIN — переходы графа; FLORIST — только `CONFIRMED → ASSEMBLING`, `ASSEMBLING → READY`; иначе 403 | — |
| `POST /orders/{id}/cancellations` | JWT | Владелец (`NEW`, `CONFIRMED`); MANAGER, ADMIN (еще `NEEDS_APPROVAL`); иначе 403 | Да |
| `GET /inventory/stock` | JWT | STOCKKEEPER, MANAGER, ADMIN; иначе 403 | — |
| `POST /inventory/movements` | JWT | STOCKKEEPER, ADMIN; иначе 403 | — |

Роль `admin` из методички соответствует `ADMIN`, роль `user` — `CUSTOMER`. У пользователя может быть несколько ролей (`user_roles`); основная роль в токене выбирается по старшинству `ADMIN > MANAGER > STOCKKEEPER > FLORIST > CUSTOMER`, а проверки используют весь список `roles`.

Черновик букета — личный: чужой UUID дает 404, чтобы не раскрывать само существование черновика (как в ЛР7). Заказ видят сотрудники магазина, поэтому для чужого заказа клиент получает 403, как требует А7.

## Коды ошибок

Формат ответа — из ЛР8: `{"error": {"code", "message", "details", "requestId", "timestamp"}}`.

| Код | Статус | Когда возникает | Пример `message` |
|---|---|---|---|
| `UNAUTHORIZED` | 401 | Нет заголовка `Authorization` или схема не Bearer | `authentication required` |
| `UNAUTHORIZED` | 401 | Токен поврежден, подписан другим ключом, другой алгоритм | `invalid token` |
| `UNAUTHORIZED` | 401 | Истек срок `exp` | `token has expired` |
| `UNAUTHORIZED` | 401 | Неизвестный email, неверный пароль, неактивная учетная запись при входе | `invalid email or password` |
| `FORBIDDEN` | 403 | Роль не допускает операцию | `insufficient role for this operation` |
| `FORBIDDEN` | 403 | Чужой заказ (просмотр, отмена) | `access denied to another user's order` |
| `CONFLICT` | 409 | Email уже зарегистрирован | `email is already registered` |
| `CONFLICT` | 409 | Переход статуса не из графа, нехватка остатка при списании | `order status cannot change from NEW to READY` |

Ответ 401 содержит заголовок `WWW-Authenticate: Bearer` (RFC 6750). Соответствие доменной ошибки и кода задано одной таблицей `DOMAIN_ERRORS` в [api/errors.py](../src/flower_shop/api/errors.py).

## Ключевые решения

**Хэширование.** [BcryptPasswordHasher](../src/flower_shop/security/passwords.py) использует библиотеку `bcrypt` напрямую (passlib не поддерживается с bcrypt 4+). Соль генерируется для каждого пароля и хранится в самом хэше `$2b$12$...`. bcrypt учитывает только 72 байта, поэтому `RegisterRequest` ограничивает пароль 8–72 символами и 72 байтами UTF-8. Пробелы в пароле не обрезаются.

**Выпуск и проверка JWT.** [JwtTokenService](../src/flower_shop/security/tokens.py):

```python
payload = {"sub": str(user.id), "role": primary_role(user.roles).value,
           "roles": [role.value for role in user.roles], "iat": ..., "exp": ...}
jwt.encode(payload, self._secret, algorithm="HS256")
...
claims = jwt.decode(token, self._secret, algorithms=["HS256"], options={"require": ["sub", "iat", "exp"]})
```

Список `algorithms` задан явно, поэтому токен с `alg: none` или другим алгоритмом отклоняется. В payload нет пароля, email и других секретов: он только закодирован Base64Url.

**Middleware.** В FastAPI роль фильтра выполняет зависимость [current_actor](../src/flower_shop/api/deps.py) с `HTTPBearer(auto_error=False)`: при отсутствии заголовка FastAPI не отвечает сам, а зависимость поднимает `UnauthorizedError`, и ответ получает единый формат. Результат проверки — `Actor(user_id, roles)` — сохраняется в `request.state.actor` и передается обработчику, а из него в сервис. В БД при этом не обращаются; актуальные данные пользователя читает только `/auth/me`.

**RBAC и владение.** Роль проверяется до вызова сервиса зависимостью `require_roles(...)`: например, `POST /products` с токеном CUSTOMER получает 403 еще до проверки полей тела. Исключение — синтаксически неверный JSON: FastAPI разбирает его раньше зависимостей и отвечает 400. Владение требует самой записи, поэтому проверяется в [OrderService](../src/flower_shop/service/orders.py):

```python
def get(self, actor: Actor, order_id: UUID) -> Order:
    with self._uow() as uow:
        order = uow.orders.get_by_id(order_id)
    if order.customer_id != actor.user_id and not actor.has_any_role(*ORDER_VIEWERS):
        raise ForbiddenError("access denied to another user's order")
    return order
```

**Вход.** `AuthService.login` возвращает одно сообщение для неизвестного email, неверного пароля и неактивной учетной записи. Для неизвестного email пароль все равно проверяется по фиктивному хэшу, чтобы время ответа не выдавало, зарегистрирован ли адрес. В журнал пишется только факт неудачной попытки, без email и пароля.

**Смена статуса.** Граф из [business-rules.md](business-rules.md) задан словарем `TRANSITIONS`. Флорист с целевым статусом, отличным от `ASSEMBLING` и `READY`, получает 403 до чтения заказа; переход не из графа — 409. Заказ читается с `SELECT ... FOR UPDATE`, переход `CONFIRMED → ASSEMBLING` вызывает `stock.consume` (резерв закрывается, движение `SALE`), каждая смена пишется в `order_status_history`. Все это — одна транзакция.

**Секрет.** `JWT_SECRET` — обязательная переменная без значения по умолчанию, не короче 32 символов; в `.env.example` — только шаблон, Compose без нее не запустит `app` (`${JWT_SECRET:?...}`). В тестах используется отдельный тестовый секрет из [conftest.py](../tests/conftest.py).

## Тесты

[tests/test_auth_api.py](../tests/test_auth_api.py) — HTTP-тесты через `TestClient` без БД. `AuthService` настоящий, с хранилищем пользователей в памяти и bcrypt минимальной стоимости; токены выпускает настоящий `JwtTokenService` с тестовым секретом.

| Тест | Что проверяет |
|---|---|
| `test_register_returns_201_without_password_and_stores_bcrypt_hash` | 201, роль CUSTOMER, в ответе нет пароля, в хранилище хэш `$2b$` |
| `test_register_with_existing_email_is_conflict` | Повтор email → 409 CONFLICT |
| `test_register_validates_email_and_password_length` | Неверный email и короткий пароль → 400 |
| `test_login_returns_jwt_with_user_id_and_role` | 200, `sub` = id, `role` = CUSTOMER, `exp - iat` = 3600, `/auth/me` по токену |
| `test_wrong_password_and_unknown_email_get_the_same_401` | Одинаковое сообщение, `WWW-Authenticate: Bearer` |
| `test_protected_endpoint_without_token_is_401` | Без заголовка и со схемой Basic → 401 |
| `test_corrupted_token_is_401`, `test_expired_token_is_401` | `invalid.token` и истекший `exp` → 401 |
| `test_token_signed_with_another_secret_is_401` | Поддельный ADMIN-токен → 401 |
| `test_public_endpoints_do_not_need_token` | `/health`, `/products` без токена → 200 |
| `test_customer_cannot_create_product_but_admin_can` | CUSTOMER → 403, сервис не вызван; ADMIN → 201 |
| `test_archived_products_are_visible_to_manager_only` | `is_active=false`: аноним и клиент — 403, менеджер — 200 |
| `test_customer_cannot_view_or_cancel_another_customers_order` | Чужой заказ: GET и отмена → 403, резерв не тронут |
| `test_owner_and_florist_can_view_order` | Владелец и флорист → 200 |
| `test_stockkeeper_cannot_list_orders_and_customer_cannot_see_stock` | STOCKKEEPER на `GET /orders`, CUSTOMER на склад → 403 |
| `test_customer_lists_only_own_orders` | Список клиента фильтруется по его id |
| `test_customer_cannot_change_order_status` | CUSTOMER на `PATCH /status` → 403 |

В [test_order_service.py](../tests/test_order_service.py) добавлены модульные тесты смены статуса: флорист и `COMPLETED` → 403 без открытия транзакции; `NEW → READY` и `NEW → ASSEMBLING` → 409; `CONFIRMED → ASSEMBLING` вызывает `consume` и пишет историю; подтверждение склад не трогает; отмена чужого заказа → 403. [Интеграционный тест](../tests/integration/test_auth.py) проходит регистрацию, повтор, вход, `/auth/me` и 403 на реальной PostgreSQL и проверяет, что в `users.password_hash` лежит bcrypt-хэш.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_auth_api.py tests/test_order_service.py -v
```

Ожидается `31 passed`. Полный прогон без БД — `68 passed, 29 skipped`; с `TEST_DATABASE_URL` — `97 passed`.

## Запуск и приемочные проверки

Команды выполняются в PowerShell из корня репозитория. В `.env` нужно задать свой `JWT_SECRET` (шаблон — [.env.example](../.env.example)), например:

```powershell
python -c "import secrets; print('JWT_SECRET=' + secrets.token_urlsafe(48))" | Add-Content .env
docker compose up --build -d
docker compose exec app python -m flower_shop.cli seed-demo
docker compose exec -e NEW_USER_PASSWORD=Adm1n-pass app python -m flower_shop.cli create-user --email admin@example.com --full-name "Администратор" --role ADMIN
$API = "http://127.0.0.1:8081/api/v1"
```

Без `-e NEW_USER_PASSWORD` команда спросит пароль без отображения ввода. Роли существующего пользователя меняет `set-role --email ... --role MANAGER`.

Вспомогательная функция печатает код ответа и тело; токен передается необязательным параметром:

```powershell
function Api([string]$Method, [string]$Path, $Body = $null, [string]$Token = "") {
    $req = @{ Method = $Method; Uri = "$API$Path"; Headers = @{}; UseBasicParsing = $true }
    if ($Token) { $req.Headers["Authorization"] = "Bearer $Token" }
    if ($null -ne $Body) {
        $req.ContentType = "application/json; charset=utf-8"
        $req.Body = [Text.Encoding]::UTF8.GetBytes(($Body | ConvertTo-Json -Compress))
    }
    try {
        $r = Invoke-WebRequest @req
        Write-Host $r.StatusCode
        $text = [Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
        if ($text) { $text | ConvertFrom-Json }
    } catch {
        Write-Host ([int]$_.Exception.Response.StatusCode) $_.ErrorDetails.Message
    }
}
$user = @{ email = "user@example.com"; password = "Us3r-pass"; full_name = "Иван Петров"; phone = "+79991112233" }
$ribbon = @{ category_id = "10000000-0000-0000-0000-000000000003"; sku = "RIBBON-LAB9"; name = "Лента"; product_type = "DECOR"; unit = "pcs"; price = 90 }
```

П1–П4 — регистрация и вход:

```powershell
Api POST /auth/register $user                                             # П1: 201, без password
Api POST /auth/register $user                                             # П2: 409 CONFLICT
Api POST /auth/login @{ email = $user.email; password = "wrong-pass" }    # П3: 401 UNAUTHORIZED
$USER_TOKEN = (Api POST /auth/login @{ email = $user.email; password = $user.password }).access_token   # П4: 200
$ADMIN_TOKEN = (Api POST /auth/login @{ email = "admin@example.com"; password = "Adm1n-pass" }).access_token
```

П5–П8 — токен и роли:

```powershell
Api GET /orders                                   # П5: 401, нет заголовка
Api GET /orders $null "invalid.token"             # П6: 401, поврежденный токен
Api POST /products $ribbon $USER_TOKEN            # П7: 403 FORBIDDEN
Api POST /products $ribbon $ADMIN_TOKEN           # П8: 201
```

П9 — второй клиент оформляет заказ, первый пытается его открыть и отменить:

```powershell
$other = @{ email = "other@example.com"; password = "0ther-pass"; full_name = "Мария Смирнова"; phone = "+79994445566" }
Api POST /auth/register $other | Out-Null
$OTHER_TOKEN = (Api POST /auth/login @{ email = $other.email; password = $other.password }).access_token
$rose = (Api GET "/products?limit=100").items | Where-Object sku -eq "ROSE-RED"
$draft = Api POST /bouquet-drafts @{ name = "Букет" } $OTHER_TOKEN
Api POST "/bouquet-drafts/$($draft.id)/items" @{ product_id = $rose.id; quantity = 5 } $OTHER_TOKEN | Out-Null
$when = (Get-Date).ToUniversalTime().AddDays(1).ToString("yyyy-MM-ddTHH:mm:ss'Z'")
$order = Api POST /orders @{ draft_id = $draft.id; fulfillment_type = "PICKUP"; scheduled_at = $when } $OTHER_TOKEN
Api GET "/orders/$($order.id)" $null $USER_TOKEN                     # П9: 403
Api POST "/orders/$($order.id)/cancellations" $null $USER_TOKEN      # П9: 403
Api GET "/orders/$($order.id)" $null $ADMIN_TOKEN                    # администратору — 200
```

Swagger UI работающего сервера — `http://127.0.0.1:8081/docs`: кнопка Authorize принимает значение `access_token`.

Проверки выполнены 10.12.2026 curl-запросами на локальном сервере (порт 18009) с PostgreSQL 16.16 после `seed-demo` и `create-user --role ADMIN`; команды PowerShell выше выполняют те же запросы на порту Compose 8081.

| № | Проверка | Ожидаемый результат | Фактический результат |
|---|---|---|---|
| П1 | `POST /auth/register` | 201, без `password` и `password_hash` | 201, `{"id":"9082899f-...","email":"user9@example.com","full_name":"Иван Петров","phone":"+79991112233","role":"CUSTOMER","roles":["CUSTOMER"],"created_at":...}` |
| П2 | Повторная регистрация | 409 CONFLICT | 409, `CONFLICT`, `email is already registered` |
| П3 | Вход с неверным паролем | 401, общее сообщение | 401, `UNAUTHORIZED`, `invalid email or password`, `WWW-Authenticate: Bearer` |
| П4 | Вход с верными данными | 200, JWT | 200, `access_token` (payload: `sub` = id, `role: CUSTOMER`, `roles`, `iat`, `exp` = `iat` + 3600), `token_type: bearer`, `expires_in: 3600` |
| П5 | `GET /orders` без `Authorization` | 401 | 401, `UNAUTHORIZED`, `authentication required` |
| П6 | `Authorization: Bearer invalid.token` | 401 | 401, `UNAUTHORIZED`, `invalid token` |
| П7 | `POST /products` с токеном CUSTOMER | 403 | 403, `FORBIDDEN`, `insufficient role for this operation` |
| П8 | `POST /products` с токеном ADMIN | 201 | 201, `Location: /api/v1/products/6f9db87a-...`, товар `RIBBON-LAB9` |
| П9 | Чужой заказ: `GET /orders/{id}` и отмена | 403 | 403 и 403, `access denied to another user's order`; владельцу — 200 |

Дополнительно проверено: `GET /orders` — клиенту 0 заказов, администратору — все; `GET /inventory/stock` клиенту — 403; флорист: `CONFIRMED` → 403, `ASSEMBLING` из `NEW` → 409; после подтверждения администратором флорист переводит заказ в `ASSEMBLING`, остаток роз 50 → 45, резерв 5 → 0; `POST /inventory/movements` `RECEIPT` → 201, `WRITE_OFF` сверх остатка → 409; `GET /products?is_active=false` анониму — 403, администратору — 200. В журнале сервера нет паролей и токенов.

## Сдача

| Часть | Состояние |
|---|---|
| Коммит «ЛР9: аутентификация и авторизация JWT» с тегом `lab9` | Коммит сделан; тег ставится при сдаче |
| Раздел «ЛР 9» в README.md: роли, защищенные эндпоинты, пример запроса | Есть |
| `bearerAuth`, ответы 401 и 403 в [openapi.yaml](../openapi.yaml) | Есть; Redocly без ошибок |
| Отчет `ЛР9_Фамилия_Группа.pdf` по таблице 6 методички | Оформляет студент: матрица доступа и коды — из таблиц выше, снимки экрана тестов и проверок П1, П5, П7, П9 |

## Соответствие методичке

| Требование | Реализация |
|---|---|
| А1. `JWT_SECRET`, `JWT_TTL` из окружения, шаблон в `.env.example` | [settings.py](../src/flower_shop/config/settings.py), [.env.example](../.env.example), [docker-compose.yml](../docker-compose.yml) |
| А2. Регистрация: валидация, 409 при дубликате, хэш, 201 без пароля | `RegisterRequest` (EmailStr, пароль 8–72), `AuthService.register`, bcrypt; П1, П2 |
| А3. Вход: JWT с userId и role, 401 с общим сообщением | `AuthService.login`, `JwtTokenService.issue`; П3, П4 |
| А4. Проверка `Authorization: Bearer`, подписи и срока; данные в контексте запроса | `current_actor` в `api/deps.py`, `request.state.actor`; П5, П6 |
| А5. Публичны только health, register, login и чтение каталога | Остальные маршруты зависят от `CurrentActor` |
| А6. Администрирование — только admin, иначе 403 | `require_roles(MANAGER, ADMIN)` на изменение каталога, роли склада и статусов; П7, П8 |
| А7. Владение: чужая запись — 403, администратору можно | `OrderService.get` и `cancel`; П9 |
| А8. Не менее четырех HTTP-тестов | 17 тестов в `tests/test_auth_api.py`, запуск одной командой `pytest` |
| OpenAPI: `bearerAuth`, 401, 403 | `components.securitySchemes.bearerAuth`, ответы `Unauthorized` и `Forbidden` у защищенных операций |
| Контрольные вопросы | [Семь ответов](control-questions-lab9.md) |

Отклонения от методички: роли называются по ролевой модели ЛР1 (`CUSTOMER`, `MANAGER`, `STOCKKEEPER`, `FLORIST`, `ADMIN`) вместо `user`/`admin`; поле токена — `access_token` (snake_case, как во всем контракте), а не `accessToken`; ответ входа дополнительно содержит данные пользователя. Администратор создается командой CLI, а не миграцией: пароль начальной учетной записи не должен попадать в репозиторий.
