-- Начальная схема по ERD лабораторной №1 (docs/diagrams/erd.dbml): 17 таблиц.
-- gen_random_uuid() встроена в PostgreSQL начиная с версии 13.

CREATE TYPE product_type AS ENUM ('FLOWER', 'PACKAGING', 'DECOR', 'SERVICE');
CREATE TYPE order_status AS ENUM (
    'NEW', 'CONFIRMED', 'NEEDS_APPROVAL', 'ASSEMBLING', 'READY', 'COMPLETED', 'CANCELLED'
);
CREATE TYPE movement_type AS ENUM (
    'RECEIPT', 'RESERVATION', 'RELEASE', 'WRITE_OFF', 'SALE', 'ADJUSTMENT', 'TRANSFER'
);

-- Пользователи и роли --------------------------------------------------------

CREATE TABLE users (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email         VARCHAR(255) NOT NULL UNIQUE CHECK (email = lower(email) AND position('@' IN email) > 1),
    password_hash VARCHAR(255) NOT NULL,
    full_name     VARCHAR(255) NOT NULL CHECK (length(trim(full_name)) > 0),
    is_active     BOOLEAN      NOT NULL DEFAULT true,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE roles (
    id   SMALLINT PRIMARY KEY,
    code VARCHAR(40)  NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL
);

-- Роли удаленного пользователя удаляются вместе с ним; удалить роль,
-- назначенную хотя бы одному пользователю, нельзя.
CREATE TABLE user_roles (
    user_id UUID     NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    role_id SMALLINT NOT NULL REFERENCES roles (id) ON DELETE RESTRICT,
    PRIMARY KEY (user_id, role_id)
);
CREATE INDEX idx_user_roles_role ON user_roles (role_id);

CREATE TABLE customer_profiles (
    user_id         UUID PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    phone           VARCHAR(30) NOT NULL CHECK (length(trim(phone)) >= 10),
    default_address TEXT
);

-- Каталог ----------------------------------------------------------------------

CREATE TABLE categories (
    id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(100) NOT NULL UNIQUE CHECK (length(trim(name)) > 0)
);

-- Категорию с товарами удалить нельзя: товары не должны остаться без категории.
CREATE TABLE products (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    category_id  UUID           NOT NULL REFERENCES categories (id) ON DELETE RESTRICT,
    sku          VARCHAR(64)    NOT NULL UNIQUE CHECK (length(trim(sku)) > 0),
    name         VARCHAR(255)   NOT NULL CHECK (length(trim(name)) > 0),
    product_type product_type   NOT NULL,
    unit         VARCHAR(20)    NOT NULL CHECK (length(trim(unit)) > 0),
    price        NUMERIC(12, 2) NOT NULL CHECK (price >= 0),
    min_quantity NUMERIC(10, 3) NOT NULL DEFAULT 1 CHECK (min_quantity > 0),
    max_quantity NUMERIC(10, 3),
    is_active    BOOLEAN        NOT NULL DEFAULT true,
    created_at   TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT chk_products_quantity_range
        CHECK (max_quantity IS NULL OR max_quantity >= min_quantity)
);
-- PostgreSQL не создает индексы на столбцах внешних ключей автоматически.
CREATE INDEX idx_products_category ON products (category_id);
CREATE INDEX idx_products_active ON products (is_active);

-- Склад --------------------------------------------------------------------------

CREATE TABLE warehouses (
    id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name      VARCHAR(150) NOT NULL CHECK (length(trim(name)) > 0),
    address   TEXT,
    is_active BOOLEAN      NOT NULL DEFAULT true
);

-- Остаток — учетная запись склада: склад или товар с остатками удалить нельзя.
CREATE TABLE stock_balances (
    warehouse_id UUID           NOT NULL REFERENCES warehouses (id) ON DELETE RESTRICT,
    product_id   UUID           NOT NULL REFERENCES products (id) ON DELETE RESTRICT,
    on_hand      NUMERIC(12, 3) NOT NULL DEFAULT 0 CHECK (on_hand >= 0),
    reserved     NUMERIC(12, 3) NOT NULL DEFAULT 0 CHECK (reserved >= 0),
    updated_at   TIMESTAMPTZ    NOT NULL DEFAULT now(),
    PRIMARY KEY (warehouse_id, product_id),
    CONSTRAINT chk_stock_reserved_le_on_hand CHECK (reserved <= on_hand)
);
CREATE INDEX idx_stock_balances_product ON stock_balances (product_id);

-- Рецепты и черновики букетов -------------------------------------------------

CREATE TABLE bouquet_recipes (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(255) NOT NULL CHECK (length(trim(name)) > 0),
    description TEXT,
    is_active   BOOLEAN      NOT NULL DEFAULT true
);

-- Состав — часть рецепта и удаляется вместе с ним; товар из рецепта удалить нельзя.
CREATE TABLE recipe_items (
    recipe_id   UUID           NOT NULL REFERENCES bouquet_recipes (id) ON DELETE CASCADE,
    product_id  UUID           NOT NULL REFERENCES products (id) ON DELETE RESTRICT,
    quantity    NUMERIC(10, 3) NOT NULL CHECK (quantity > 0),
    is_required BOOLEAN        NOT NULL DEFAULT false,
    PRIMARY KEY (recipe_id, product_id)
);
CREATE INDEX idx_recipe_items_product ON recipe_items (product_id);

-- Черновик — личные временные данные клиента: удаляется вместе с пользователем.
CREATE TABLE bouquet_drafts (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id UUID         NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    name        VARCHAR(255),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX idx_drafts_customer ON bouquet_drafts (customer_id);

-- Товар, использованный в черновике, архивируется, а не удаляется (RESTRICT).
CREATE TABLE bouquet_draft_items (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    draft_id   UUID           NOT NULL REFERENCES bouquet_drafts (id) ON DELETE CASCADE,
    product_id UUID           NOT NULL REFERENCES products (id) ON DELETE RESTRICT,
    quantity   NUMERIC(10, 3) NOT NULL CHECK (quantity > 0),
    CONSTRAINT uq_draft_product UNIQUE (draft_id, product_id)
);
CREATE INDEX idx_draft_items_product ON bouquet_draft_items (product_id);

-- Заказы -------------------------------------------------------------------------

CREATE SEQUENCE order_number_seq;

-- Заказ — финансовая история: пользователя с заказами удалить нельзя.
CREATE TABLE orders (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    number           VARCHAR(32)    NOT NULL UNIQUE,
    customer_id      UUID           NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    status           order_status   NOT NULL DEFAULT 'NEW',
    fulfillment_type VARCHAR(20)    NOT NULL,
    delivery_address TEXT,
    scheduled_at     TIMESTAMPTZ,
    delivery_fee     NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
    created_at       TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT chk_orders_fulfillment_type CHECK (fulfillment_type IN ('DELIVERY', 'PICKUP')),
    CONSTRAINT chk_orders_delivery_address CHECK (
        fulfillment_type <> 'DELIVERY'
        OR (delivery_address IS NOT NULL AND length(trim(delivery_address)) > 0)
    )
);
CREATE INDEX idx_orders_customer ON orders (customer_id);
CREATE INDEX idx_orders_status ON orders (status);
CREATE INDEX idx_orders_created_at ON orders (created_at);

-- Строки — часть заказа (CASCADE); товар из истории продаж удалить нельзя (RESTRICT).
CREATE TABLE order_items (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id              UUID           NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    product_id            UUID           NOT NULL REFERENCES products (id) ON DELETE RESTRICT,
    product_name_snapshot VARCHAR(255)   NOT NULL,
    unit_price_snapshot   NUMERIC(12, 2) NOT NULL CHECK (unit_price_snapshot >= 0),
    quantity              NUMERIC(10, 3) NOT NULL CHECK (quantity > 0)
);
CREATE INDEX idx_order_items_order ON order_items (order_id);
CREATE INDEX idx_order_items_product ON order_items (product_id);

CREATE TABLE reservations (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id     UUID           NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    warehouse_id UUID           NOT NULL REFERENCES warehouses (id) ON DELETE RESTRICT,
    product_id   UUID           NOT NULL REFERENCES products (id) ON DELETE RESTRICT,
    quantity     NUMERIC(12, 3) NOT NULL CHECK (quantity > 0),
    expires_at   TIMESTAMPTZ    NOT NULL,
    released_at  TIMESTAMPTZ
);
CREATE INDEX idx_reservations_order ON reservations (order_id);
CREATE INDEX idx_reservations_expires ON reservations (expires_at);
CREATE INDEX idx_reservations_warehouse ON reservations (warehouse_id);
CREATE INDEX idx_reservations_product ON reservations (product_id);

CREATE TABLE order_status_history (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id    UUID         NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    from_status order_status,
    to_status   order_status NOT NULL,
    changed_by  UUID         NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    comment     TEXT,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX idx_status_history_order ON order_status_history (order_id);
CREATE INDEX idx_status_history_author ON order_status_history (changed_by);

-- Журнал движений — аудит склада: ни одна из связанных записей не удаляется каскадно.
CREATE TABLE stock_movements (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    warehouse_id  UUID           NOT NULL REFERENCES warehouses (id) ON DELETE RESTRICT,
    product_id    UUID           NOT NULL REFERENCES products (id) ON DELETE RESTRICT,
    movement_type movement_type  NOT NULL,
    quantity      NUMERIC(12, 3) NOT NULL CHECK (quantity > 0),
    reason        VARCHAR(255)   NOT NULL CHECK (length(trim(reason)) > 0),
    order_id      UUID           REFERENCES orders (id) ON DELETE RESTRICT,
    created_by    UUID           NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    created_at    TIMESTAMPTZ    NOT NULL DEFAULT now()
);
CREATE INDEX idx_movements_stock ON stock_movements (warehouse_id, product_id);
CREATE INDEX idx_movements_product ON stock_movements (product_id);
CREATE INDEX idx_movements_order ON stock_movements (order_id);
CREATE INDEX idx_movements_author ON stock_movements (created_by);
