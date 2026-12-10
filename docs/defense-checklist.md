# Защита лабораторных работ

[Вернуться в README](../README.md) · [Что говорить и как объяснять код](defense-guide.md)

## До начала демонстрации

1. Открыть README нужной версии репозитория. На GitHub выбрать ветку, в которую вошли подготовленные материалы; перед сдачей убедиться, что нужный PR объединен с `main`.
2. Заранее установить зависимости по README и проверить `npm run validate` и `.\.venv\Scripts\python.exe -m pytest`. Не оставлять скачивание пакетов и базового образа на время ответа.
3. Для ЛР5–10 поднять окружение: `docker compose up --build -d` (API на `8081`) и выполнить `docker compose exec app python -m flower_shop.cli seed-demo`. Для ЛР2 запустить статическую документацию на `8080`; для ЛР3–4 — состояние тех работ по тегам `lab3`/`lab4`. Уже работающие экземпляры повторно не запускать.
4. Проверить health на `8081`. Для Swagger работающего FastAPI нужен доступ к CDN; при его отсутствии показать JSON через `curl.exe -i`. Статический Swagger после `npm ci` использует локальные ресурсы.
5. Держать открытыми C4, ERD, `openapi.yaml`, `docker-compose.yml`, `src/flower_shop/main.py` и `Dockerfile`. Показать разные результаты лабораторных по порядку ниже.

## Лабораторная №1

1. Открыть README и назвать тему и назначение системы.
2. В ARCHITECTURE показать роли и шесть основных Use Cases; подробности находятся в docs/use-cases.md.
3. Показать C4 Container и объяснить взаимодействие веб-клиента, Backend API и хранилищ.
4. Открыть docs/diagrams/erd.svg отдельно с увеличением: 17 таблиц, 23 связи. Исходник схемы — erd.dbml.
5. Объяснить PK/FK, уникальность, проверки и индексы. Пример N:M: bouquet_recipes → recipe_items ← products; роли пользователя связаны через user_roles.
6. Объяснить 3NF, исторические снимки цены и названия; показать, что line_total, subtotal и total рассчитываются для API и не дублируются в таблицах (docs/domain-model.md).
7. Подготовить ответы из docs/control-questions.md.

## Лабораторная №2

1. Выполнить npm ci, затем npm run validate.
2. Показать раздел REST API Specs в ARCHITECTURE и openapi.yaml. В ЛР2 было 22 бизнес-операции; позже добавлены health (ЛР3) и категории (ЛР7) — сейчас 24. Состояние на момент ЛР2 — `git checkout lab3`.
3. Запустить python -m http.server 8080 --bind 127.0.0.1 и открыть http://127.0.0.1:8080/docs/swagger-ui.html.
4. Развернуть POST /auth/login, GET /products, POST /orders и PATCH позиции букета; показать схемы запросов, ответов, ошибки и JWT.
5. Объяснить 401/403/404/409, отличие GET/POST/PATCH/DELETE и Query/Path/Body.
6. Ответы на все пять вопросов — docs/control-questions-lab2.md.

Статическая страница Swagger UI визуализирует полный контракт и не отправляет запросы. Выполнение операций показывается в Swagger работающего сервера на `8081` (ЛР7–10).

## Лабораторная №3

1. Открыть дерево `src/flower_shop`: показать `api`, `service`, `repository`, `config`, точку сборки `main.py` и запуск `__main__.py`.
2. Показать, что контроллер вызывает сервис, а сервис не зависит от HTTP и FastAPI. Объяснить, почему health-check не требует репозитория или подключения к БД.
3. Открыть `.env.example` и `.gitignore`. Выполнить `git ls-files .env .env.example`: в отслеживаемых файлах должен быть только `.env.example`.
4. Установить зависимости и запустить приложение по разделу README «Запуск сервера — лабораторная №3».
5. Открыть `http://127.0.0.1:8000/api/v1/health` или выполнить `curl.exe -i http://127.0.0.1:8000/api/v1/health`. Показать `200 OK`, `application/json`, название, версию, окружение и uptime.
6. Через несколько секунд повторить запрос и показать рост uptime. При необходимости изменить `APP_NAME` в локальном `.env`, перезапустить процесс и показать новое название. После демонстрации восстановить свое значение.
7. Открыть `http://127.0.0.1:8000/docs`: это Swagger UI реализованного сервера с health-check, в отличие от полного проектного контракта на статическом порту `8080`.
8. Выполнить `.\.venv\Scripts\python.exe -m pytest` и подготовить ответы из `docs/control-questions-lab3.md`.

Подробное соответствие требованиям находится в [lab3.md](lab3.md). Рабочий серверный каркас выполняет health-check; заказы, каталог, авторизация и база данных на этом этапе еще не реализованы.

## Лабораторная №4

1. Убедиться, что Docker Engine запущен для Linux-контейнеров: выполнить `docker info`.
2. Показать корневые `Dockerfile` и `.dockerignore`. Объяснить стадии builder/runtime, исключение `.env`, тестов и локальных зависимостей, порядок слоев кэша и запуск без root.
3. Из корня проекта выполнить `docker build -t flower-shop-api:lab4 .`. Показать успешный результат сборки и `docker images flower-shop-api`.
4. Выполнить `docker run --name flower-shop-lab4 -d -p 127.0.0.1:8081:8000 -e APP_ENV=development -e "APP_NAME=Flower Shop API (Docker)" flower-shop-api:lab4`. Если такое имя уже используется вашим предыдущим учебным контейнером, сначала проверить его и выполнить остановку/удаление по шагу 8.
5. Показать `docker ps --filter name=flower-shop-lab4` и `docker logs flower-shop-lab4`.
6. Открыть `http://127.0.0.1:8081/api/v1/health` или вызвать `curl.exe -i` по этому адресу. Показать HTTP 200, имя с пометкой `(Docker)`, окружение `development` и uptime.
7. Показать проверку через `docker exec` из [lab4.md](lab4.md) и `docker inspect --format '{{.State.Health.Status}}' flower-shop-lab4`: после успешного HEALTHCHECK ожидается `healthy`.
8. Выполнить `docker stop flower-shop-lab4`, затем `docker rm flower-shop-lab4`; объяснить, почему образ при этом сохраняется.
9. Подготовить пять ответов из [control-questions-lab4.md](control-questions-lab4.md), особенно отличие `EXPOSE` от публикации `-p` и причину `HTTP_HOST=0.0.0.0` внутри контейнера.

База данных и Docker Compose относятся к следующим лабораторным. При сдаче требуется показать реальные сборку и запуск: один Dockerfile без работающего контейнера не закрывает практическую часть.

## Лабораторная №5

1. Убедиться, что Docker Engine запущен (`docker info`) и в корне есть `.env`: `if (-not (Test-Path .env)) { Copy-Item .env.example .env }`. Выполнить `git ls-files .env .env.example` — отслеживается только шаблон.
2. Показать `migrations/`: пары `.up.sql`/`.down.sql`, PK, FK с ON DELETE, NOT NULL, UNIQUE, CHECK и индексы FK. Объяснить порядок удаления в down-миграции.
3. Показать `docker-compose.yml`: три сервиса, том `pgdata`, healthcheck, условия `depends_on`, отсутствие паролей.
4. Выполнить `docker compose up --build -d` и `docker compose ps -a`: `db` — healthy, `migrate` — `Exited (0)`, `app` — Up.
5. `docker compose logs migrate` — строки `1/u init_schema`, `2/u seed_reference_data`; `docker compose logs app` — `[CONFIG] ... loaded` и `[DATABASE] Successfully connected`.
6. `docker compose exec db psql -U app_user -d flower_shop -c "\dt"` и запрос к `schema_migrations`: 17 таблиц, `version = 2`, `dirty = f`.
7. `curl.exe -i http://127.0.0.1:8081/api/v1/health` — 200, `UP`. Затем `docker compose stop db`, тот же запрос — 503, `DOWN`. `docker compose start db` и через несколько секунд снова 200.
8. Вставить корректный товар и товар с ценой `-10` командами из [lab5.md](lab5.md#запуск-и-проверка): вторая команда падает на CHECK.
9. `docker compose down`, `docker compose up -d`, выборка из `products` — запись сохранилась.
10. Удалить тестовый товар, выполнить откат `down -all` и `\dt` (осталась `schema_migrations`), затем `up` (таблицы вернулись). Команды — в lab5.md.
11. Подготовить ответы из [control-questions-lab5.md](control-questions-lab5.md).

## Лабораторная №6

1. Показать `src/flower_shop/domain` (модели и ошибки) и `repository/interfaces.py` — интерфейсы объявлены отдельно от `repository/postgres`.
2. Открыть `repository/postgres/products.py` и `users.py`: только параметры `%(name)s`, явные столбцы, `RETURNING`, сортировка с `id`, ограничение limit, проверка числа затронутых строк.
3. Открыть `repository/postgres/db.py` и пройти таблицу ошибок из [lab6.md](lab6.md#преобразование-ошибок).
4. Поднять БД: `docker compose up -d db migrate`. Один раз создать тестовую БД: `docker compose exec db psql -U app_user -d flower_shop -c "CREATE DATABASE flower_shop_test;"`.
5. `$env:TEST_DATABASE_URL = "postgresql://app_user:change_me@localhost:5432/flower_shop_test"`, затем `.\.venv\Scripts\python.exe -m pytest tests/integration -v` — все тесты PASSED.
6. Показать в выводе шесть сценариев методички и тест конкурентного резерва; объяснить `SELECT ... FOR UPDATE`.
7. Подготовить ответы из [control-questions-lab6.md](control-questions-lab6.md).

## Лабораторная №7

1. `docker compose up --build -d`, затем `docker compose exec app python -m flower_shop.cli seed-demo` — запомнить `id` клиента.
2. Показать слои: `api/catalog.py` и `api/orders.py` (нет SQL и правил), `service/orders.py` (правила, нет HTTP), `api/errors.py` (единственное место ошибка → код), `main.py` → `build_services` (зависимости и часы передаются извне).
3. Выполнить П1–П9 из [lab7.md](lab7.md) в Swagger `http://127.0.0.1:8081/docs` или curl; для П1, П6, П7 сделать снимки экрана.
4. `.\.venv\Scripts\python.exe -m pytest tests/test_order_service.py -v` — модульные тесты без БД.
5. Подготовить ответы из [control-questions-lab7.md](control-questions-lab7.md).

## Лабораторная №8

1. Показать `api/dto.py`: правила рядом с полями, `extra="forbid"`, проверки связи полей (`max_quantity`, `delivery_address`); `api/catalog.py`: `limit` 1–100, `offset` ≥ 0.
2. Показать `api/errors.py`: один компонент обработки, коды таблицы 3, middleware `X-Request-ID`; `request_context.py` — requestId в журнале.
3. Выполнить П1–П9 из [lab8.md](lab8.md). Для П9: `docker compose stop db`, запрос, `docker compose logs app` — строка с тем же requestId, затем `docker compose start db`. Снимки экрана для П1, П3, П9.
4. `.\.venv\Scripts\python.exe -m pytest tests/test_api_errors.py -v`.
5. Подготовить ответы из [control-questions-lab8.md](control-questions-lab8.md).

## Лабораторная №9

1. Показать `.env.example` (шаблон `JWT_SECRET`, `JWT_TTL`), `config/settings.py` (секрет обязателен, ≥ 32 символов, `SecretStr`) и `docker-compose.yml` (`${JWT_SECRET:?...}`).
2. Показать `security/passwords.py` (bcrypt, соль в хэше) и `security/tokens.py` (claims `sub`, `role`, `roles`, `iat`, `exp`; `algorithms=["HS256"]`).
3. Показать `api/deps.py` (`current_actor`, `require_roles`) и `service/orders.py` (`get`, `cancel` — проверка владельца, `change_status` — граф и роль флориста).
4. `docker compose up --build -d`, `seed-demo`, `create-user --role ADMIN`, затем П1–П9 из [lab9.md](lab9.md#запуск-и-приемочные-проверки). Снимки экрана для П1, П5, П7, П9.
5. `.\.venv\Scripts\python.exe -m pytest tests/test_auth_api.py tests/test_order_service.py -v` — тесты безопасности и переходов статусов.
6. Подготовить ответы из [control-questions-lab9.md](control-questions-lab9.md).

## Лабораторная №10

1. Чистый запуск: `docker compose down -v`, затем `docker compose up --build -d`; `docker compose ps -a` — `db` и `app` healthy, `migrate` — `Exited (0)` (П1).
2. `curl.exe -i http://127.0.0.1:8081/api/v1/health` — 200 `UP/UP` (П2); `docker compose stop db`, повторить — 503 `DOWN/DOWN`, затем `docker compose start db` (П3).
3. Выполнить несколько запросов из README (регистрация, вход, заказ), затем `docker compose logs --tail=20 app` — JSON-записи с requestId, методом, путем, статусом, `latency_ms`, без паролей и токенов (П4).
4. `docker compose --profile test run --rm tests` — все тесты проходят, код выхода 0 (П5).
5. `npm ci`, `npm run validate` — 0 ошибок (П6). `git status --ignored`, `git ls-files .env` — `.env` не отслеживается (П7).
6. Демонстрация ролей: клиент (регистрация, заказ), администратор (`create-user --role ADMIN`, создание товара) в Swagger `http://127.0.0.1:8081/docs` через Authorize.
7. Подготовить ответы из [control-questions-lab10.md](control-questions-lab10.md).
