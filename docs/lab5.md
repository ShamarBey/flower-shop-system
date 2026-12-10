# Лабораторная работа №5 — PostgreSQL, миграции и Docker Compose

Тема: интеграция серверного приложения с СУБД PostgreSQL, миграции схемы базы данных и оркестрация сервисов с помощью Docker Compose.

Предметная область: информационная система управления заказами и товарными запасами цветочного магазина с интерактивным конструктором букетов.

Источник требований — `Lab#05_PostgreSQL_migrations_Docker_Compose.pdf`, 14 страниц, из [папки лабораторных работ](https://drive.google.com/drive/folders/1fwY7O8OnPeHtRFqjpxeAQ4JUWXz45qph). Требуются SQL-миграция по ERD с ограничениями целостности, `docker-compose.yml` с сервисами db, migrate и app, параметры подключения в `.env`, модуль конфигурации, пул соединений с повторными попытками и `GET /health` с ответом 503 при недоступной СУБД.

## Результат и границы работы

ERD из лабораторной №1 переведена в версионируемые SQL-миграции. Сервер FastAPI при старте подключается к PostgreSQL через ограниченный пул psycopg, повторяя попытки, пока СУБД не будет готова. `GET /api/v1/health` выполняет `SELECT 1` и отвечает 200 со `status: UP` или 503 со `status: DOWN`.

Бизнес-операции (каталог, заказы, склад) в этой работе не реализуются: схема для них создана, доступ к данным появится в лабораторной №6.

## Миграции

Инструмент — golang-migrate, рекомендованный методичкой. Он запускается отдельным контейнером и не зависит от языка приложения. Служебная таблица `schema_migrations` хранит номер последней примененной миграции и признак `dirty`.

| Файл | Содержание |
|---|---|
| [000001_init_schema.up.sql](../migrations/000001_init_schema.up.sql) | Три ENUM-типа, последовательность номеров заказов и все 17 таблиц ERD |
| [000001_init_schema.down.sql](../migrations/000001_init_schema.down.sql) | Удаление в обратном порядке: сначала зависимые таблицы, затем справочники и типы |
| [000002_seed_reference_data.up.sql](../migrations/000002_seed_reference_data.up.sql) | Справочники: пять ролей, четыре категории, основной склад |
| [000002_seed_reference_data.down.sql](../migrations/000002_seed_reference_data.down.sql) | Удаление только этих справочных записей |

Таблицы находятся в 3НФ, как и в ERD: состав заказа хранится строками, справочники связаны ключами, суммы заказа не хранятся. Используются:

- первичные ключи UUID с `DEFAULT gen_random_uuid()` и составные ключи у связующих таблиц;
- `NOT NULL`, `UNIQUE` (email, SKU, номер заказа, товар в черновике);
- `CHECK`: цена и количества неотрицательны, резерв не превышает физический остаток, для доставки обязателен адрес, email хранится в нижнем регистре;
- `NUMERIC(12,2)` для денег и `TIMESTAMPTZ` для времени;
- индекс на каждом столбце внешнего ключа: PostgreSQL не создает их автоматически.

По сравнению с ERD лабораторной №1 в `products` добавлен `created_at`: он нужен для однозначной сортировки страниц каталога. DBML и SVG обновлены.

### Правила ON DELETE

| Связь | Правило | Обоснование |
|---|---|---|
| `user_roles → users`, `customer_profiles → users`, `bouquet_drafts → users` | CASCADE | Роли, профиль и черновики принадлежат пользователю и без него не нужны |
| `order_items`, `reservations`, `order_status_history → orders` | CASCADE | Части агрегата заказа удаляются вместе с ним |
| `bouquet_draft_items → bouquet_drafts`, `recipe_items → bouquet_recipes` | CASCADE | Состав — часть черновика или рецепта |
| `orders → users` | RESTRICT | Заказ — финансовая история; пользователя с заказами удалить нельзя |
| `products → categories` | RESTRICT | Товар не должен остаться без категории |
| Ссылки на `products` из остатков, движений, заказов, рецептов и черновиков | RESTRICT | Товар с историей не удаляется, а архивируется (`is_active = false`) |
| Ссылки на `warehouses`, `stock_movements → orders/users`, `user_roles → roles` | RESTRICT | Складской журнал — аудит; записи не должны исчезать незаметно |

## Docker Compose

[docker-compose.yml](../docker-compose.yml) описывает три сервиса.

| Сервис | Назначение |
|---|---|
| `db` | PostgreSQL 16 (`postgres:16-alpine`, версия зафиксирована). Данные — в именованном томе `pgdata`. Healthcheck `pg_isready` сообщает о готовности принимать соединения |
| `migrate` | Одноразовый контейнер `migrate/migrate:v4.18.1`. Стартует после `db: service_healthy`, применяет новые миграции и завершается с кодом 0 |
| `app` | Сервер из лабораторной №4. Стартует только после `migrate: service_completed_successfully`, поэтому схема к этому моменту актуальна |

Приложение подключается к хосту `db` — это имя сервиса во внутренней сети Compose. Пароли в файле не записаны: Compose подставляет `${DB_USER}`, `${DB_PASSWORD}` и `${DB_NAME}` из `.env`. Для обязательных переменных используется форма `${DB_PASSWORD:?...}`: без `.env` Compose остановится с понятной ошибкой. Порты публикуются только на `127.0.0.1`: БД на `DB_HOST_PORT` (по умолчанию 5432), API на `APP_HOST_PORT` (по умолчанию 8081, как в ЛР4).

## Конфигурация и пул соединений

[config/settings.py](../src/flower_shop/config/settings.py) читает `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `DB_MAX_CONNS`. Обязательные переменные не имеют значений по умолчанию. Если какой-то из них нет, `python -m flower_shop` завершается с кодом 1 и сообщением `[CONFIG] required environment variable DB_HOST is not set`. Пароль хранится как `SecretStr` и не выводится ни в лог, ни в текст ошибки. Строка подключения собирается функцией psycopg `make_conninfo`, которая экранирует спецсимволы пароля.

[repository/postgres/pool.py](../src/flower_shop/repository/postgres/pool.py) создает `psycopg_pool.ConnectionPool`:

| Параметр | Значение |
|---|---|
| `max_size` | `DB_MAX_CONNS` (1–100, по умолчанию 10) |
| `min_size` | `min(2, DB_MAX_CONNS)` — «теплые» соединения |
| `max_lifetime` / `max_idle` | 30 минут / 5 минут |
| `check` | Перед выдачей соединения из пула проверяется, что оно живое |

При старте пул открывается и проверяется запросом `SELECT 1`. При неудаче выполняется до 10 попыток с линейно растущей паузой: 1, 2, 3… секунды. В журнал пишется `[DATABASE] attempt N/10 failed`, после успеха — `[DATABASE] Successfully connected to PostgreSQL at db:5432`. Если СУБД так и не стала доступна, процесс завершается с ошибкой, а Compose перезапускает его по `restart: unless-stopped`.

Ориентир по размеру пула: (число экземпляров приложения) × `DB_MAX_CONNS` должно быть меньше `max_connections` PostgreSQL (по умолчанию 100) с запасом для миграций и администрирования.

## Health-check

| Свойство | Значение |
|---|---|
| Метод и маршрут | `GET /api/v1/health`, без авторизации |
| БД доступна | `200 OK`, `{"status":"UP","db":"UP",...}` |
| БД недоступна | `503 Service Unavailable`, `{"status":"DOWN","db":"DOWN",...}` |
| Остальные поля | `app_name`, `version`, `environment`, `uptime` — как в ЛР3 |

Вместо значения `pass` из ЛР3 используется пара `UP`/`DOWN`: так видно и состояние сервиса, и состояние БД. Встроенный Docker `HEALTHCHECK` из ЛР4 теперь ожидает `status == "UP"`, поэтому контейнер без связи с СУБД становится `unhealthy`. Сервис health не импортирует драйвер: он получает объект с методом `is_available()`, а реализация `PostgresProbe` находится в слое repository.

## Запуск и проверка

Команды выполняются в PowerShell из корня репозитория. Нужен Docker Desktop с запущенным движком Linux-контейнеров.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build -d
docker compose ps -a
docker compose logs migrate
docker compose logs app
```

Ожидается: `db` — `Up (healthy)`, `migrate` — `Exited (0)` и строки `1/u init_schema`, `2/u seed_reference_data`, `app` — `Up` и строка `[DATABASE] Successfully connected`.

Схема и версия миграций:

```powershell
docker compose exec db psql -U app_user -d flower_shop -c "\dt"
docker compose exec db psql -U app_user -d flower_shop -c "SELECT version, dirty FROM schema_migrations;"
```

Ожидаются 17 таблиц системы, `schema_migrations` и строка `version = 2`, `dirty = f`.

Health при работающей и остановленной БД:

```powershell
curl.exe -i http://127.0.0.1:8081/api/v1/health
docker compose stop db
curl.exe -i http://127.0.0.1:8081/api/v1/health
docker compose start db
```

Первый запрос — 200 и `UP`, второй — 503 и `DOWN`. Через несколько секунд после `start` пул восстанавливает соединения и health снова возвращает 200.

Ограничения целостности: первая команда выполняется, вторая завершается ошибкой `violates check constraint`.

```powershell
docker compose exec db psql -U app_user -d flower_shop -c "INSERT INTO products (category_id, sku, name, product_type, unit, price) VALUES ('10000000-0000-0000-0000-000000000001', 'ROSE-RED', 'Роза красная', 'FLOWER', 'stem', 350);"
docker compose exec db psql -U app_user -d flower_shop -c "INSERT INTO products (category_id, sku, name, product_type, unit, price) VALUES ('10000000-0000-0000-0000-000000000001', 'ROSE-BAD', 'Роза', 'FLOWER', 'stem', -10);"
```

Сохранность данных: `down` удаляет контейнеры, но не том.

```powershell
docker compose down
docker compose up -d
docker compose exec db psql -U app_user -d flower_shop -c "SELECT sku, name FROM products;"
```

Запись `ROSE-RED` должна остаться. Команда `docker compose down -v` удаляет и том — ее используют только для полного сброса учебной БД.

Откат и повторное применение. `docker compose run` заменяет аргументы из `command`, поэтому строка подключения указывается явно. Сначала удалите тестовый товар: справочник категорий нельзя откатить, пока на него ссылаются товары.

```powershell
docker compose exec db psql -U app_user -d flower_shop -c "DELETE FROM products WHERE sku = 'ROSE-RED';"
docker compose run --rm migrate -path=/migrations -database "postgres://app_user:change_me@db:5432/flower_shop?sslmode=disable" down -all
docker compose exec db psql -U app_user -d flower_shop -c "\dt"
docker compose run --rm migrate -path=/migrations -database "postgres://app_user:change_me@db:5432/flower_shop?sslmode=disable" up
```

После отката остается только `schema_migrations`, после повторного применения появляются все таблицы. Для отката одной миграции используется `down 1`.

## Тесты

Модульные тесты не требуют БД: конфигурация, сообщения о пропущенных переменных, повторные попытки пула, ответы health 200/503. Интеграционные тесты в [tests/integration](../tests/integration/) работают с отдельной тестовой БД. Они применяют те же SQL-файлы, проверяют откат и повторное применение, индексы на всех внешних ключах, ограничения CHECK, UNIQUE и FK. Без переменной `TEST_DATABASE_URL` они пропускаются.

```powershell
docker compose exec db psql -U app_user -d flower_shop -c "CREATE DATABASE flower_shop_test;"
$env:TEST_DATABASE_URL = "postgresql://app_user:change_me@localhost:5432/flower_shop_test"
.\.venv\Scripts\python.exe -m pytest
```

## Соответствие методичке

| Требование | Реализация или действие при сдаче |
|---|---|
| Миграция `000001_init_schema` (up/down) по ERD, не менее 3–4 таблиц | 17 таблиц, PK, FK с обоснованным ON DELETE, NOT NULL, UNIQUE, CHECK, индексы FK |
| `.env.example` и `.env`, `.env` в `.gitignore` | Шаблон в репозитории, `.env` игнорируется Git |
| `docker-compose.yml`: db, migrate, app | Именованный том, healthcheck, `service_healthy` и `service_completed_successfully` |
| Модуль конфигурации `DB_*` с понятной ошибкой | `config/settings.py`, `load_settings()` и выход с кодом 1 |
| Пул с ограниченным размером и повторными попытками | `repository/postgres/pool.py` |
| `GET /health` с 503 при недоступной СУБД | `GET /api/v1/health` |
| Применение, откат и повторное применение миграций | Команды выше; автотест `test_down_removes_schema_and_up_restores_it` |
| Сохранность данных после перезапуска контейнеров | `docker compose down` и `up` с проверкой записи |
| Контрольные вопросы | [Восемь ответов](control-questions-lab5.md) |

Фактически выполненные проверки и ограничения среды перечислены в [отчете о проверках](validation-report.md).
