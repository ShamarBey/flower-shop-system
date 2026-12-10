# Лабораторная работа №10 — тестирование, наблюдаемость и финальная сборка

Тема: тестирование API, эксплуатационная готовность и финальная сборка сквозного проекта.

Предметная область: информационная система управления заказами и товарными запасами цветочного магазина с интерактивным конструктором букетов.

Источник требований — `Lab#10_Testing_Observability_and_Final_Build.pdf` из [папки лабораторных работ](https://drive.google.com/drive/folders/1fwY7O8OnPeHtRFqjpxeAQ4JUWXz45qph). Требования Ф1–Ф8: диагностический `/health`, журнал запросов, healthcheck в Compose и запуск с чистого листа, сквозной интеграционный тест, модульные тесты бизнес-логики, синхронный `openapi.yaml`, README как документация продукта, чистый репозиторий и прогон всех тестов одной командой.

## Результат

Проект запускается с нуля одной командой Docker Compose: поднимается PostgreSQL, применяются миграции, стартует API. Все автотесты (модульные, HTTP-уровня, интеграционные и сквозной сценарий) выполняются одной командой в контейнере. Каждый запрос оставляет одну структурированную запись в журнале, а health честно сообщает о потере связи с БД.

## Ф1. Диагностический health-check

`GET /api/v1/health` ([api/health.py](../src/flower_shop/api/health.py), [service/health.py](../src/flower_shop/service/health.py)) выполняет `SELECT 1` через пул соединений (`PostgresProbe`).

| Состояние БД | Ответ |
|---|---|
| Доступна | `200 OK`, `{"status":"UP","db":"UP","app_name":...,"version":...,"environment":...,"uptime":...}` |
| Недоступна | `503 Service Unavailable`, `{"status":"DOWN","db":"DOWN",...}` |

На 503 реагируют `HEALTHCHECK` в Dockerfile и `healthcheck` сервиса `app` в `docker-compose.yml`: контейнер становится `unhealthy`. После возвращения БД пул восстанавливает соединения без перезапуска API.

## Ф2. Журнал запросов

[api/access_log.py](../src/flower_shop/api/access_log.py) — middleware внутри middleware идентификатора запроса. На каждый запрос пишется одна JSON-строка:

```text
2026-12-10 09:15:02,114 INFO [5f0c...] flower_shop.access: {"requestId": "5f0c...", "method": "POST", "path": "/api/v1/orders", "status": 201, "latency_ms": 18.4, "userId": "b685d507-..."}
```

Путь пишется без query-строки. Заголовок `Authorization`, тело запроса, пароли и токены не журналируются. Стандартный access log Uvicorn отключен, чтобы не дублировать записи. Тест `test_access_log_has_request_fields_and_no_secrets` проверяет поля записи и отсутствие токена.

## Ф3. Compose и запуск с чистого листа

| Сервис | Healthcheck и порядок запуска |
|---|---|
| `db` | `pg_isready`, том `pgdata` |
| `migrate` | после `db: service_healthy`, применяет `migrations/` и завершается с кодом 0 |
| `app` | после `migrate: service_completed_successfully`; healthcheck — HTTP-запрос к `/api/v1/health` |
| `tests` (профиль `test`) | стадия `test` Dockerfile; все автотесты против отдельной БД `<DB_NAME>_test` |

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose down -v
docker compose up --build -d
docker compose ps -a
```

Ручных действий не требуется: миграции применяются автоматически.

## Ф4–Ф5, Ф8. Тесты

| Уровень | Файлы | Что проверяют | Нужна БД |
|---|---|---|---|
| Модульные (сервисы) | `tests/test_order_service.py` и тесты сервисов ЛР9 | Время заказа, адрес доставки, состав букета, нехватка остатка, повторная отмена, переходы статусов, права ролей | Нет |
| Веб-слой | `tests/test_api_errors.py`, `tests/test_health.py`, тесты авторизации ЛР9 | Валидация, единый формат ошибок, `X-Request-ID`, 401/403, health 200/503, журнал запросов | Нет |
| Интеграционные | `tests/integration/test_repositories.py`, `test_migrations.py` | SQL, ошибки СУБД, транзакции, `FOR UPDATE`, миграции | Да |
| Сквозной (E2E) | `tests/integration/test_e2e.py` | Регистрация → вход → черновик → заказ → карточка и список → 409 при нехватке остатка → удаление позиции → отмена и повторная 409 | Да |

Все тесты одной командой:

```powershell
docker compose --profile test run --rm tests
```

Тестовая БД создается автоматически, схема пересоздается из тех же SQL-миграций. Локально без Docker: `$env:TEST_DATABASE_URL = "postgresql://app_user:change_me@localhost:5432/flower_shop_test"`, затем `.\.venv\Scripts\python.exe -m pytest`.

## Ф6. OpenAPI

[openapi.yaml](../openapi.yaml) описывает все реализованные операции, DTO запросов и ответов, схему безопасности `bearerAuth` и общую схему ошибки `ErrorResponse` с ответами 400, 401, 403, 404, 409, 500. Проверка — `npm run validate` (Redocly и сверка таблицы REST API в ARCHITECTURE.md с путями спецификации).

## Ф7. README

[README](../README.md) содержит описание варианта, стек, архитектуру, таблицу переменных окружения, запуск через Docker Compose, запуск тестов и примеры `curl`.

## Приемочные проверки

| № | Проверка | Ожидаемый результат |
|---|---|---|
| П1 | `docker compose down -v; docker compose up --build -d` | Все контейнеры запускаются, миграции применяются автоматически |
| П2 | `curl.exe -i http://127.0.0.1:8081/api/v1/health` | 200, `status: UP`, `db: UP` |
| П3 | `docker compose stop db`, тот же запрос, затем `docker compose start db` | 503, `status: DOWN`, `db: DOWN` |
| П4 | `docker compose logs --tail=20 app` после серии запросов | JSON-записи с requestId, методом, путем, статусом, временем; паролей и токенов нет |
| П5 | `docker compose --profile test run --rm tests` | Все тесты проходят, код выхода 0 |
| П6 | `npm ci; npm run validate` | 0 ошибок, эндпоинты соответствуют коду |
| П7 | `git status --ignored`, `git ls-files .env` | `.env` и артефакты сборки не отслеживаются; README содержит инструкции |

Фактические результаты проверок, выполненных при подготовке, — в [отчете о проверках](validation-report.md#итоговая-сборка--лабораторная-10).

## Соответствие методичке

| Требование | Реализация |
|---|---|
| Ф1 health с проверкой PostgreSQL, 200/503 | `GET /api/v1/health`, `PostgresProbe` |
| Ф2 журнал запросов без секретов | `api/access_log.py` |
| Ф3 healthcheck app и db, запуск с нуля | `docker-compose.yml`, `Dockerfile` |
| Ф4 сквозной интеграционный тест | `tests/integration/test_e2e.py` |
| Ф5 не менее двух модульных тестов бизнес-логики | `tests/test_order_service.py` и тесты сервисов ЛР9 |
| Ф6 OpenAPI синхронизирован | `openapi.yaml`, `npm run validate` |
| Ф7 README — документация продукта | `README.md` |
| Ф8 чистый репозиторий, тесты одной командой | `.gitignore`, `.dockerignore`, сервис `tests` |
| Контрольные вопросы | [Семь ответов](control-questions-lab10.md) |
