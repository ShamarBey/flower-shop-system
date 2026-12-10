-- Удаление в порядке, обратном созданию: сначала зависимые таблицы.
-- Индексы удаляются вместе со своими таблицами.
DROP TABLE IF EXISTS stock_movements;
DROP TABLE IF EXISTS order_status_history;
DROP TABLE IF EXISTS reservations;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP SEQUENCE IF EXISTS order_number_seq;
DROP TABLE IF EXISTS bouquet_draft_items;
DROP TABLE IF EXISTS bouquet_drafts;
DROP TABLE IF EXISTS recipe_items;
DROP TABLE IF EXISTS bouquet_recipes;
DROP TABLE IF EXISTS stock_balances;
DROP TABLE IF EXISTS warehouses;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS customer_profiles;
DROP TABLE IF EXISTS user_roles;
DROP TABLE IF EXISTS roles;
DROP TABLE IF EXISTS users;
DROP TYPE IF EXISTS movement_type;
DROP TYPE IF EXISTS order_status;
DROP TYPE IF EXISTS product_type;
