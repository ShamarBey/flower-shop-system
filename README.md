# Информационная система цветочного магазина

[![CI](https://github.com/ShamarBey/flower-shop-system/actions/workflows/ci.yml/badge.svg)](https://github.com/ShamarBey/flower-shop-system/actions/workflows/ci.yml)

Информационная система управления заказами и товарными запасами цветочного магазина с интерактивным конструктором букетов.

Клиент собирает букет в конструкторе, сразу видит цену и наличие, оформляет заказ на доставку или самовывоз и отменяет его, пока сборка не началась. Сотрудники ведут каталог, склад и статусы заказов. Проект выполнен как сквозная учебная работа по разработке серверного приложения (ЛР1–10).

## О продукте

| | |
|---|---|
| Вариант | ИС управления заказами и товарными запасами цветочного магазина с конструктором букетов |
| Стек | Python 3.13, FastAPI, Pydantic, PostgreSQL 16, psycopg 3 + пул, golang-migrate, PyJWT, bcrypt, Docker Compose, pytest |
| Архитектура | Модульный монолит со слоями `api` → `service` → `repository` → PostgreSQL; подробно — [ARCHITECTURE.md](ARCHITECTURE.md), схема БД (17 таблиц, 3НФ) — [ERD](docs/diagrams/erd.svg) |
| Роли | `CUSTOMER`, `MANAGER`, `STOCKKEEPER`, `FLORIST`, `ADMIN` |
| API | 24 операции, контракт [openapi.yaml](openapi.yaml), Swagger работающего сервера — `http://127.0.0.1:8081/docs` |

### Быстрый старт

Нужен Docker Desktop с запущенным движком Linux-контейнеров. Команды PowerShell из корня репозитория:

```powershell
Copy-Item .env.example .env            # затем задайте свои DB_PASSWORD и JWT_SECRET
docker compose up --build -d           # БД, миграции и API
docker compose ps -a                   # db healthy, migrate Exited (0), app healthy
curl.exe -i http://127.0.0.1:8081/api/v1/health
docker compose exec app python -m flower_shop.cli seed-demo   # демо-товары и остатки
```

Запуск с чистого листа: `docker compose down -v`, затем `docker compose up --build -d` — БД создается заново, миграции применяются автоматически.

Администратор для операций каталога и склада создается без хранения пароля в репозитории:

```powershell
docker compose exec -e NEW_USER_PASSWORD=AdminPass123 app python -m flower_shop.cli create-user --email admin@example.com --full-name "Администратор" --phone "+79990000001" --role ADMIN
```

### Тесты

Все тесты (модульные, HTTP-уровня, интеграционные и сквозной сценарий) одной командой; тестовая БД создается автоматически:

```powershell
docker compose --profile test run --rm tests
```

Те же проверки (чистый запуск Compose, health 200/503, журнал, все тесты в контейнере) автоматически выполняет GitHub Actions — [ci.yml](.github/workflows/ci.yml).

Локально без Docker-образа тестов: `.\.venv\Scripts\python.exe -m pytest` (интеграционные тесты выполняются при заданной `TEST_DATABASE_URL`).

### Примеры запросов

```powershell
$api = "http://127.0.0.1:8081/api/v1"
# Регистрация и вход
curl.exe -s -X POST "$api/auth/register" -H "Content-Type: application/json" -d '{\"email\":\"anna@example.com\",\"password\":\"StrongPass123\",\"full_name\":\"Анна Иванова\",\"phone\":\"+79991234567\"}'
$token = (Invoke-RestMethod -Method Post "$api/auth/login" -ContentType "application/json" -Body '{"email":"anna@example.com","password":"StrongPass123"}').access_token
$auth = @{ Authorization = "Bearer $token" }
# Каталог (публичный)
Invoke-RestMethod "$api/products?limit=10"
# Черновик букета, позиция и заказ
$draft = Invoke-RestMethod -Method Post "$api/bouquet-drafts" -Headers $auth -ContentType "application/json" -Body '{"name":"Для мамы"}'
$rose = (Invoke-RestMethod "$api/products?limit=100").items | Where-Object sku -eq "ROSE-RED"
Invoke-RestMethod -Method Post "$api/bouquet-drafts/$($draft.id)/items" -Headers $auth -ContentType "application/json" -Body (@{product_id=$rose.id; quantity=7} | ConvertTo-Json)
$when = (Get-Date).ToUniversalTime().AddDays(1).ToString("yyyy-MM-ddTHH:mm:ssZ")
Invoke-RestMethod -Method Post "$api/orders" -Headers $auth -ContentType "application/json" -Body (@{draft_id=$draft.id; fulfillment_type="PICKUP"; scheduled_at=$when} | ConvertTo-Json)
# Свои заказы
Invoke-RestMethod "$api/orders" -Headers $auth
```

Ошибки возвращаются в едином формате `{"error": {"code", "message", "details", "requestId", "timestamp"}}`; каждый ответ содержит `X-Request-ID`, по которому запрос находится в журнале `docker compose logs app`.

## С чего начать при сдаче

1. Прочитайте [сценарий защиты](docs/defense-guide.md): что говорить, какие файлы открывать и как объяснять код.
2. Подготовьте окружение по инструкциям запуска ниже, затем пройдите [чек-лист демонстрации](docs/defense-checklist.md).
3. Откройте материалы нужной лабораторной из таблицы. Все работы находятся в одном проекте; отдельная копия сервера для каждой работы не нужна. Состояние на момент сдачи отмечено тегами `lab3`, `lab4`, `lab5` и т. д.: `git checkout lab4` показывает проект ровно таким, каким он был в ЛР4.

| Лабораторная | Что выполнено | Что открыть на защите | Ответы на вопросы |
|---|---|---|---|
| №1 — архитектура и данные | Роли, 6 Use Cases, C4, ERD: 17 таблиц и 23 связи | [Архитектура](ARCHITECTURE.md), [C4](docs/diagrams/c4-container.svg), [ERD](docs/diagrams/erd.svg) | [Вопросы №1](docs/control-questions.md) |
| №2 — REST API | Контракт OpenAPI 3.0.3: 22 бизнес-операции; позже добавлен health, всего 23 | [openapi.yaml](openapi.yaml), статический Swagger на порту 8080 | [Вопросы №2](docs/control-questions-lab2.md) |
| №3 — серверный каркас | Слои API/Service/Repository/Config, настройки и рабочий health-check | [Код](src/flower_shop/main.py), [описание ЛР3](docs/lab3.md), сервер на порту 8000 | [Вопросы №3](docs/control-questions-lab3.md) |
| №4 — Docker | Сборка образа, запуск с настройками, HEALTHCHECK и жизненный цикл | [Dockerfile](Dockerfile), [.dockerignore](.dockerignore), [описание ЛР4](docs/lab4.md), контейнер на порту 8081 | [Вопросы №4](docs/control-questions-lab4.md) |
| №5 — PostgreSQL и Compose | Миграции 17 таблиц ERD, сервисы db/migrate/app, пул соединений, health 200/503 | [migrations/](migrations/), [docker-compose.yml](docker-compose.yml), [описание ЛР5](docs/lab5.md), API на порту 8081 | [Вопросы №5](docs/control-questions-lab5.md) |
| №6 — слой доступа к данным | Доменные модели и ошибки, интерфейсы и PostgreSQL-репозитории, транзакционный резерв с `FOR UPDATE`, 20 интеграционных тестов | [repository/](src/flower_shop/repository/), [domain/](src/flower_shop/domain/), [описание ЛР6](docs/lab6.md) | [Вопросы №6](docs/control-questions-lab6.md) |
| №7 — сервисы и CRUD | Сервисы с бизнес-правилами, CRUD товаров, конструктор букетов, создание и отмена заказа с резервом, модульные тесты сервиса | [service/](src/flower_shop/service/), [api/](src/flower_shop/api/), [описание ЛР7](docs/lab7.md) | [Вопросы №7](docs/control-questions-lab7.md) |
| №8 — валидация и ошибки | Декларативные правила DTO, строгий JSON, единый формат ошибок, X-Request-ID в ответах и журнале, HTTP-тесты | [api/dto.py](src/flower_shop/api/dto.py), [api/errors.py](src/flower_shop/api/errors.py), [описание ЛР8](docs/lab8.md) | [Вопросы №8](docs/control-questions-lab8.md) |
| №9 — JWT и роли | Регистрация и вход с bcrypt, JWT (HS256) в `Authorization: Bearer`, роли и проверка владельца заказа, 401/403 в едином формате, HTTP-тесты безопасности | [api/deps.py](src/flower_shop/api/deps.py), [service/auth.py](src/flower_shop/service/auth.py), [security/](src/flower_shop/security/), [описание ЛР9](docs/lab9.md) | [Вопросы №9](docs/control-questions-lab9.md) |
| №10 — тесты и финальная сборка | Health с проверкой БД, структурированный журнал запросов, healthcheck в Compose, сквозной E2E-тест, все тесты одной командой, итоговые README и OpenAPI | [api/access_log.py](src/flower_shop/api/access_log.py), [test_e2e.py](tests/integration/test_e2e.py), [описание ЛР10](docs/lab10.md) | [Вопросы №10](docs/control-questions-lab10.md) |

Реализованы все 24 операции контракта: health, авторизация, каталог, конструктор букетов, заказы и склад. Результаты выполненных проверок находятся в [отчете](docs/validation-report.md).

### Какие страницы показывать

| Адрес при запущенном окружении | Содержание | Действие на защите |
|---|---|---|
| `http://127.0.0.1:8081/docs` | Работающий API в Docker Compose вместе с PostgreSQL | Выполнить запросы через Try it out → Execute; для защищенных — кнопка Authorize с JWT |
| `http://127.0.0.1:8080/docs/swagger-ui.html` | Проектный контракт `openapi.yaml` | Развернуть запросы, ответы, схемы ошибок и безопасности |
| `http://127.0.0.1:8000/docs` | Тот же сервер, запущенный без Docker | Для ЛР3 и отладки |

Адреса локальные: у преподавателя они заработают после запуска проекта на его компьютере. Для просмотра исходников и диаграмм на GitHub запуск сервера не требуется.

## Цель системы

Система должна позволять клиенту собрать индивидуальный букет, сразу увидеть доступность компонентов и итоговую стоимость, оформить заказ и отслеживать его статус. Сотрудники магазина управляют каталогом, запасами, рецептами букетов и обработкой заказов.

## Документы проекта

- [ARCHITECTURE.md](ARCHITECTURE.md) — назначение системы, роли, требования, архитектурные решения и границы MVP.
- [Use Cases](docs/use-cases.md) — пользовательские сценарии и правила доступа.
- [Модель предметной области](docs/domain-model.md) — сущности и бизнес-правила.
- [Бизнес-правила конструктора и склада](docs/business-rules.md) — расчет цены, совместимость, резервирование и списание.
- [C4 Container Diagram](docs/diagrams/c4-container.mmd) — исходник архитектурной диаграммы.
- [ERD](docs/diagrams/erd.dbml) — исходник схемы базы данных для dbdiagram.io.
- [Контрольные вопросы](docs/control-questions.md) — ответы по архитектуре и моделированию данных.
- [OpenAPI 3.0 спецификация](openapi.yaml) — REST-контракт второй лабораторной работы.
- [Swagger UI](docs/swagger-ui.html) — локальный просмотр REST-контракта.
- [Контрольные вопросы лабораторной №2](docs/control-questions-lab2.md) — ответы по REST и OpenAPI.
- [Лабораторная №3](docs/lab3.md) — структура серверного каркаса, конфигурация и соответствие методичке.
- [Контрольные вопросы лабораторной №3](docs/control-questions-lab3.md) — ответы по слоям, конфигурации и Dependency Inversion.
- [Лабораторная №4](docs/lab4.md) — сборка образа, запуск контейнера и соответствие методичке.
- [Контрольные вопросы лабораторной №4](docs/control-questions-lab4.md) — ответы по Docker, кэшу сборки и портам.
- [Лабораторная №5](docs/lab5.md) и [вопросы](docs/control-questions-lab5.md) — миграции, Docker Compose, пул соединений.
- [Лабораторная №6](docs/lab6.md) и [вопросы](docs/control-questions-lab6.md) — репозитории, ошибки СУБД, транзакции.
- [Лабораторная №7](docs/lab7.md) и [вопросы](docs/control-questions-lab7.md) — сервисы, бизнес-правила, CRUD.
- [Лабораторная №8](docs/lab8.md) и [вопросы](docs/control-questions-lab8.md) — валидация и единый формат ошибок.
- [Лабораторная №9](docs/lab9.md) и [вопросы](docs/control-questions-lab9.md) — JWT, роли, владение ресурсом.
- [Лабораторная №10](docs/lab10.md) и [вопросы](docs/control-questions-lab10.md) — тесты, наблюдаемость, финальная сборка.
- [Результаты проверки](docs/validation-report.md) — выполненные проверки и границы результата.

## Принятые допущения MVP

- интерфейс — веб-приложение;
- архитектура — модульный монолит;
- backend — FastAPI;
- frontend — Vue 3 + TypeScript;
- база данных — PostgreSQL;
- PostgreSQL хранит остатки и резервы; Redis планируется как кэш;
- поддерживаются доставка и самовывоз;
- онлайн-оплата подключается после базового сценария заказа;
- в MVP используется один склад, но модель данных допускает несколько складов.

## Статус

Лабораторные №1–2 содержат архитектуру и контракт будущего REST API. В лабораторной №3 реализованы серверный каркас, загрузка конфигурации и публичный `GET /api/v1/health`. Лабораторная №4 добавляет `Dockerfile`, `.dockerignore` и инструкции запуска этого каркаса в контейнере. Лабораторная №5 переводит ERD в SQL-миграции, подключает сервер к PostgreSQL через пул соединений и запускает БД, мигратор и API одной командой Docker Compose. Лабораторная №6 добавляет слой доступа к данным: доменные модели, интерфейсы репозиториев, их реализации на параметризованном SQL и транзакционный резерв остатков. Лабораторная №7 реализует сервисы и HTTP-операции каталога, конструктора букетов и заказов. Лабораторная №8 добавляет декларативную валидацию и централизованную обработку ошибок с идентификатором запроса. Лабораторная №9 добавляет регистрацию, вход по JWT, ролевой доступ и проверку владельца заказа. Лабораторная №10 добавляет диагностический health, журнал запросов, сквозной тест и запуск всех тестов одной командой. Реализованы все 24 операции контракта; веб-интерфейс (Vue по архитектуре) в серверные лабораторные не входит — работа с API идет через Swagger UI и curl. Фактически выполненные проверки перечислены в [отчете](docs/validation-report.md).

## Запуск сервера — лабораторная №3

Требуется Python 3.11 или новее. Начиная с ЛР5 серверу нужна PostgreSQL: проще всего поднять ее из Compose командой `docker compose up -d db migrate` (раздел ЛР5 ниже). В `.env` для запуска с компьютера заданы `DB_HOST=localhost` и `DB_PORT=5432`; с ЛР9 нужен также `JWT_SECRET`. Все команды ниже выполняются в PowerShell из корня репозитория:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m flower_shop
```

Если локальный `.env` уже существует, сохраните его настройки и пропустите копирование. Вызов Python по полному пути внутри `.venv` позволяет обойтись без активации окружения.

При стандартных настройках сервер доступен по адресу `http://127.0.0.1:8000`. Откройте `http://127.0.0.1:8000/api/v1/health` в браузере или выполните в другом окне PowerShell:

```powershell
curl.exe -i http://127.0.0.1:8000/api/v1/health
```

Ожидаются `200 OK`, `Content-Type: application/json` и JSON следующего вида. Значение `uptime` растет с момента запуска и выражается в секундах:

```json
{
  "status": "UP",
  "db": "UP",
  "app_name": "Flower Shop API",
  "version": "1.0.0",
  "environment": "development",
  "uptime": 12.34
}
```

Swagger UI работающего сервера: `http://127.0.0.1:8000/docs`; текущая спецификация работающего сервера: `http://127.0.0.1:8000/openapi.json`. Здесь показан реализованный health-check. Автосхема FastAPI использует OpenAPI 3.1, а проектный `openapi.yaml` сохраняет требуемый методичкой стандарт 3.0.3. Остальные операции находятся в проектном YAML. Стандартный интерфейс FastAPI `/docs` загружает ресурсы Swagger из CDN и требует интернета; сам health-check работает без него.

Остановить сервер можно сочетанием Ctrl+C. Если PostgreSQL недоступна, health отвечает `503` со `status: DOWN`.

## Конфигурация

| Переменная | Назначение | Значение по умолчанию |
|---|---|---|
| `APP_NAME` | Название сервиса в ответе health-check | `Flower Shop API` |
| `APP_VERSION` | Версия сервиса | `1.0.0` |
| `APP_ENV` | Окружение: `development`, `test` или `production` | `development` |
| `HTTP_HOST` | Адрес прослушивания | `127.0.0.1` |
| `HTTP_PORT` | TCP-порт сервера | `8000` |
| `DB_HOST` | Адрес PostgreSQL: `localhost` с компьютера, `db` внутри Compose | обязательна |
| `DB_PORT` | Порт PostgreSQL | `5432` |
| `DB_USER`, `DB_PASSWORD`, `DB_NAME` | Учетная запись и база данных | обязательны |
| `DB_MAX_CONNS` | Максимальный размер пула соединений, 1–100 | `10` |
| `DB_HOST_PORT`, `APP_HOST_PORT` | Порты БД и API на компьютере для Docker Compose | `5432`, `8081` |
| `JWT_SECRET` | Секрет подписи JWT, не короче 32 символов | обязательна |
| `JWT_TTL` | Время жизни токена, секунды | `3600` |
| `TEST_DATABASE_URL` | Тестовая БД для интеграционных тестов (в Compose задается автоматически) | не задана — интеграционные тесты пропускаются |

Шаблон находится в `.env.example`. Приложение читает локальный `.env` из текущего рабочего каталога, поэтому запускайте его из корня проекта. Переменные процесса имеют приоритет над значениями `.env`. Некорректные значения конфигурации останавливают запуск с ошибкой валидации; пропущенная обязательная переменная дает сообщение `[CONFIG] required environment variable DB_HOST is not set`.

`.env` и `.venv` исключены из Git. Шаблон не содержит реальных паролей или токенов; пароль БД не выводится в журнал и в ответ health-check.

## Docker — лабораторная №4

Начиная с ЛР5 сервер не стартует без PostgreSQL, поэтому одиночный `docker run` из этого раздела показывает ЛР4 в исходном виде только после `git checkout lab4`. В текущей версии образ запускается вместе с БД через Docker Compose (раздел ЛР5).

Нужен установленный Docker с запущенным движком Linux-контейнеров. Локальные Python, `.venv` и Node.js для запуска образа не нужны. Выполните `docker info`; если Docker Desktop установлен, но остановлен, запустите его и дождитесь готовности движка.

Из корня репозитория соберите образ:

```powershell
docker build -t flower-shop-api:lab4 .
docker images flower-shop-api
```

Dockerfile использует отдельные стадии сборки и исполнения на базе Python 3.13 slim. Зависимости копируются и устанавливаются раньше исходников для использования кэша. В итоговом образе приложение запускается от непривилегированного пользователя; `.env`, локальное окружение, тесты, Git и документация в контекст сборки не включаются.

Запустите контейнер, передав настройки через `-e`:

```powershell
docker run --name flower-shop-lab4 -d -p 127.0.0.1:8081:8000 -e APP_ENV=development -e "APP_NAME=Flower Shop API (Docker)" flower-shop-api:lab4
curl.exe -i http://127.0.0.1:8081/api/v1/health
docker ps --filter name=flower-shop-lab4
docker logs flower-shop-lab4
docker inspect --format '{{.State.Health.Status}}' flower-shop-lab4
```

Если имя `flower-shop-lab4` уже занято предыдущим контейнером, сначала проверьте его через `docker ps -a --filter name=flower-shop-lab4`; повторно создать контейнер с тем же именем нельзя. Остановку и удаление своего учебного контейнера выполняйте командами ниже.

В ответе health-check ожидаются `200 OK`, `status: pass`, `app_name: Flower Shop API (Docker)` и `environment: development`. Значение `uptime` относится к процессу в контейнере. Статус Docker HEALTHCHECK после успешной проверки должен стать `healthy`; сразу после запуска он может быть `starting`.

Адрес контейнера: `http://127.0.0.1:8081/api/v1/health`, Swagger UI: `http://127.0.0.1:8081/docs`. Порт `8081` не пересекается с локальным сервером на `8000` и статической документацией на `8080`.

Внутри образа сервер слушает `0.0.0.0:8000`, чтобы Docker мог направить к нему трафик. Снаружи публикация ограничена `127.0.0.1:8081`. Команда `EXPOSE 8000` описывает внутренний порт; доступ с компьютера предоставляет именно `-p`.

Локальный `.env` автоматически не переносится в контейнер. В частности, его `HTTP_HOST=127.0.0.1` предназначен для запуска без Docker и мешал бы пробросу порта контейнера. Для учебного запуска используйте показанные `-e`; пароль или токен не нужно добавлять в Dockerfile.

Для остановки и удаления учебного контейнера:

```powershell
docker stop flower-shop-lab4
docker rm flower-shop-lab4
```

Образ `flower-shop-api:lab4` после удаления контейнера сохраняется и может быть запущен снова. Полный порядок демонстрации и проверки внутри контейнера приведен в [docs/lab4.md](docs/lab4.md).

## PostgreSQL и Docker Compose — лабораторная №5

Нужен Docker Desktop с запущенным движком Linux-контейнеров. Из корня репозитория:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build -d
docker compose ps -a
curl.exe -i http://127.0.0.1:8081/api/v1/health
```

Compose запускает три сервиса: `db` (PostgreSQL 16, том `pgdata`, healthcheck `pg_isready`), `migrate` (golang-migrate применяет [migrations/](migrations/) и завершается с кодом 0) и `app` (API стартует после успешных миграций). Ожидается `db` — healthy, `migrate` — `Exited (0)`, health — `200` со `status: UP` и `db: UP`. После `docker compose stop db` health возвращает `503`, после `docker compose start db` снова `200`.

Если порт 5432 занят локальной PostgreSQL, задайте в `.env` `DB_HOST_PORT=5433` и `DB_PORT=5433`. Остановка без потери данных — `docker compose down`; полный сброс учебной БД вместе с томом — `docker compose down -v`. Проверки схемы, отката миграций и сохранности данных — в [docs/lab5.md](docs/lab5.md).

## ЛР 7 — сервисный слой и CRUD

Запуск приложения вместе с БД и демо-данными:

```powershell
docker compose up --build -d
docker compose exec app python -m flower_shop.cli seed-demo
```

Команда `seed-demo` создает клиента `customer@example.com`, четыре товара и приход на склад и печатает `id` клиента. С ЛР9 конструктор, заказы и изменение каталога требуют JWT (раздел «ЛР 9» ниже); временный заголовок `X-User-Id` больше не используется. Swagger UI работающего сервера — `http://127.0.0.1:8081/docs`.

Тесты одной командой (модульные тесты сервиса БД не требуют):

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Пример: создание товара и заказ из черновика. Полный набор приемочных проверок П1–П9 — в [docs/lab7.md](docs/lab7.md).

```powershell
$api = "http://127.0.0.1:8081/api/v1"
curl.exe -i -X POST "$api/products" -H "Content-Type: application/json" -d '{\"category_id\":\"10000000-0000-0000-0000-000000000003\",\"sku\":\"RIBBON-RED\",\"name\":\"Лента\",\"product_type\":\"DECOR\",\"unit\":\"m\",\"price\":50}'
```

## ЛР 8 — валидация и формат ошибок

Все ошибки API имеют один формат; `requestId` совпадает с заголовком `X-Request-ID`, который есть в каждом ответе, и с идентификатором в строке журнала сервера:

```json
{"error": {"code": "VALIDATION_ERROR", "message": "request validation failed",
  "details": [{"field": "price", "issue": "Input should be greater than or equal to 0"}],
  "requestId": "946e6624-40bc-4e56-abe0-5ddc60f16423", "timestamp": "2026-12-10T08:07:12Z"}}
```

| Код | Статус | Когда |
|---|---|---|
| `VALIDATION_ERROR` | 400 | Нарушены правила DTO, параметров запроса или пути |
| `MALFORMED_JSON` | 400 | Синтаксис JSON, неизвестное поле, неверный тип значения |
| `INVALID_INPUT` | 400 | Нарушено бизнес-правило сервиса |
| `NOT_FOUND` | 404 | Ресурс не найден или неизвестный путь |
| `CONFLICT` | 409 | Дубликат или недопустимое состояние |
| `INTERNAL_ERROR` | 500 | Непредвиденная ошибка: только общее сообщение, подробности в журнале |

Тесты на уровне HTTP (БД не нужна): `.\.venv\Scripts\python.exe -m pytest tests/test_api_errors.py -v`. Приемочные проверки — в [docs/lab8.md](docs/lab8.md).

## ЛР 9 — аутентификация и роли

Пароли хранятся как bcrypt-хэш, вход выдает JWT (HS256), который передается в заголовке `Authorization: Bearer <token>`. Секрет подписи `JWT_SECRET` (не короче 32 символов) и время жизни `JWT_TTL` (секунды, по умолчанию 3600) задаются в `.env`; без `JWT_SECRET` сервер и Compose не запустятся.

| Роль | Что доступно |
|---|---|
| `CUSTOMER` (регистрация через `/auth/register`) | Черновики букетов, свои заказы: создание, просмотр, отмена `NEW` и `CONFIRMED` |
| `MANAGER` | Изменение каталога, все заказы, любые переходы статусов, отмена также `NEEDS_APPROVAL`, остатки |
| `FLORIST` | Просмотр заказов, переходы `CONFIRMED → ASSEMBLING` и `ASSEMBLING → READY` |
| `STOCKKEEPER` | Остатки, приход и списание |
| `ADMIN` | Все операции |

Публичны только `/health`, `/auth/register`, `/auth/login`, `GET /categories`, `GET /products` и `GET /products/{id}`. Остальные операции без действительного токена возвращают 401 `UNAUTHORIZED`, при нехватке роли или для чужого заказа — 403 `FORBIDDEN`. Полная матрица доступа — в [docs/lab9.md](docs/lab9.md#матрица-доступа).

Администратор создается командой CLI (пароль из `NEW_USER_PASSWORD` или запрашивается):

```powershell
docker compose exec -e NEW_USER_PASSWORD=Adm1n-pass app python -m flower_shop.cli create-user --email admin@example.com --full-name "Администратор" --role ADMIN
```

Пример авторизованного запроса:

```powershell
$api = "http://127.0.0.1:8081/api/v1"
$token = (Invoke-RestMethod -Method Post "$api/auth/login" -ContentType "application/json" -Body '{"email":"admin@example.com","password":"Adm1n-pass"}').access_token
curl.exe -i "$api/orders?limit=5" -H "Authorization: Bearer $token"
```

Тесты безопасности (БД не нужна): `.\.venv\Scripts\python.exe -m pytest tests/test_auth_api.py -v`. Приемочные проверки П1–П9 — в [docs/lab9.md](docs/lab9.md).

## ЛР 10 — тестирование, наблюдаемость и сборка

- `GET /api/v1/health` выполняет `SELECT 1`: 200 `{"status":"UP","db":"UP"}` или 503 `{"status":"DOWN","db":"DOWN"}`; на это реагирует healthcheck контейнера `app`.
- Каждый запрос — одна JSON-строка в журнале: `requestId`, `method`, `path`, `status`, `latency_ms`, `userId`; заголовок `Authorization`, тела запросов, пароли и токены не пишутся. Просмотр: `docker compose logs --tail=20 app`.
- Все тесты одной командой: `docker compose --profile test run --rm tests`. Сквозной сценарий — [test_e2e.py](tests/integration/test_e2e.py).
- Проверка контракта: `npm ci`, затем `npm run validate`.

Приемочные проверки П1–П7 — в [docs/lab10.md](docs/lab10.md).

## Просмотр полного проектного API — лабораторная №2

Требуются Node.js 22.14+ и Python. Из корня репозитория один раз установите инструменты по lock-файлу:

```bash
npm ci
```

Запустите статический сервер только на локальном интерфейсе:

```bash
python -m http.server 8080 --bind 127.0.0.1
```

Откройте в браузере `http://127.0.0.1:8080/docs/swagger-ui.html`. Страница загрузит `openapi.yaml` — 24 операции текущего контракта (в ЛР2 их было 22, затем добавлены health и категории). Swagger UI установлен локально: после `npm ci` доступ в интернет для просмотра не нужен. Отправка запросов из этой статической страницы отключена; для выполнения запросов используйте Swagger работающего сервера `http://127.0.0.1:8081/docs`. Остановить статический сервер можно клавишами Ctrl+C.

Статический сервер документации работает на порту `8080`, а FastAPI по умолчанию — на `8000`: их можно запускать одновременно.

## Проверка материалов

Тесты серверного каркаса:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Интеграционные тесты работают с отдельной БД `flower_shop_test` и пропускаются без переменной `TEST_DATABASE_URL`:

```powershell
docker compose exec db psql -U app_user -d flower_shop -c "CREATE DATABASE flower_shop_test;"
$env:TEST_DATABASE_URL = "postgresql://app_user:change_me@localhost:5432/flower_shop_test"
.\.venv\Scripts\python.exe -m pytest
```

Проверка документации и спецификации после `npm ci`:

```bash
npm run diagrams
npm run validate
```

ERD строится из `docs/diagrams/erd.dbml` (17 таблиц, 23 связи); ручное редактирование SVG не требуется. Сохраняются SVG и Graphviz DOT с полями, ключами и кратностью. Для перегенерации обеих диаграмм также доступно `python tools/render_diagrams.py` после `npm ci`.

Проверка включает OpenAPI, синтаксис DBML, соответствие таблицы эндпоинтов спецификации, публичность каталога, ссылки документов и состав ERD. [Порядок защиты](docs/defense-checklist.md) описывает, что открыть на сдаче.
