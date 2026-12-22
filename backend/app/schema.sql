-- Схема данных: товарный учёт и финансовая аналитика.
-- Диалект SQLite; типы и ограничения подобраны так, чтобы схема переносилась в PostgreSQL
-- (INTEGER → BIGINT, TEXT-даты → DATE, TEXT JSON → JSONB).
-- Деньги хранятся в целых копейках, даты — в формате YYYY-MM-DD.

CREATE TABLE schema_meta (
    version INTEGER NOT NULL
);

-- ---------- Справочники ----------

CREATE TABLE marketplaces (
    id   INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

CREATE TABLE warehouses (
    id   INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

CREATE TABLE products (
    id         INTEGER PRIMARY KEY,
    sku        TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Карточка товара на площадке: у одного товара на Ozon и на WB разные идентификаторы.
CREATE TABLE product_listings (
    id             INTEGER PRIMARY KEY,
    product_id     INTEGER NOT NULL REFERENCES products (id) ON DELETE CASCADE,
    marketplace_id INTEGER NOT NULL REFERENCES marketplaces (id),
    external_id    TEXT NOT NULL,
    UNIQUE (marketplace_id, external_id)
);

-- Виды финансовых операций — справочник, а не жёсткий список в коде:
-- хранение, штрафы, выплаты площадок добавляются строкой.
CREATE TABLE finance_op_types (
    code       TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('expense', 'income')),
    sort_order INTEGER NOT NULL DEFAULT 0
);

-- ---------- Операции (первичные данные) ----------

-- Партия поступления = слой FIFO. Один товар закупается много раз по разным ценам.
CREATE TABLE purchase_lots (
    id           INTEGER PRIMARY KEY,
    product_id   INTEGER NOT NULL REFERENCES products (id),
    warehouse_id INTEGER NOT NULL REFERENCES warehouses (id),
    purchased_at TEXT NOT NULL,
    quantity     INTEGER NOT NULL CHECK (quantity > 0),
    unit_cost    INTEGER NOT NULL CHECK (unit_cost >= 0),
    source       TEXT NOT NULL DEFAULT 'manual',
    external_id  TEXT,
    created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source, external_id)
);

CREATE TABLE sales (
    id             INTEGER PRIMARY KEY,
    product_id     INTEGER NOT NULL REFERENCES products (id),
    marketplace_id INTEGER NOT NULL REFERENCES marketplaces (id),
    listing_id     INTEGER REFERENCES product_listings (id),
    sold_at        TEXT NOT NULL,
    quantity       INTEGER NOT NULL CHECK (quantity > 0),
    unit_price     INTEGER NOT NULL CHECK (unit_price >= 0),
    status         TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')),
    source         TEXT NOT NULL DEFAULT 'manual',
    external_id    TEXT,
    created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source, external_id)
);

CREATE TABLE returns (
    id          INTEGER PRIMARY KEY,
    sale_id     INTEGER NOT NULL REFERENCES sales (id) ON DELETE CASCADE,
    returned_at TEXT NOT NULL,
    quantity    INTEGER NOT NULL CHECK (quantity > 0),
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')),
    source      TEXT NOT NULL DEFAULT 'manual',
    external_id TEXT,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source, external_id)
);

-- Финансовые операции: комиссия, логистика, реклама и любые будущие виды.
-- Привязка к продаже, товару и площадке необязательна: расход на хранение или
-- общехозяйственный расход ложится в ту же таблицу без переделки схемы.
CREATE TABLE finance_operations (
    id             INTEGER PRIMARY KEY,
    op_type        TEXT NOT NULL REFERENCES finance_op_types (code),
    amount         INTEGER NOT NULL CHECK (amount >= 0),
    occurred_at    TEXT NOT NULL,
    marketplace_id INTEGER REFERENCES marketplaces (id),
    product_id     INTEGER REFERENCES products (id),
    sale_id        INTEGER REFERENCES sales (id) ON DELETE CASCADE,
    status         TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')),
    source         TEXT NOT NULL DEFAULT 'manual',
    external_id    TEXT,
    created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source, external_id)
);

-- ---------- Производные данные ----------

-- Движения себестоимости — результат FIFO-расчёта, полностью пересобирается по товару.
-- quantity > 0: продажа списала единицы из партии; quantity < 0: возврат вернул их в партию.
-- Себестоимость за период = SUM(quantity * unit_cost); остаток партии = lot.quantity - SUM(quantity).
CREATE TABLE cost_movements (
    id        INTEGER PRIMARY KEY,
    lot_id    INTEGER NOT NULL REFERENCES purchase_lots (id) ON DELETE CASCADE,
    sale_id   INTEGER NOT NULL REFERENCES sales (id) ON DELETE CASCADE,
    return_id INTEGER REFERENCES returns (id) ON DELETE CASCADE,
    moved_at  TEXT NOT NULL,
    quantity  INTEGER NOT NULL CHECK (quantity <> 0),
    unit_cost INTEGER NOT NULL
);

-- ---------- Интеграции ----------

-- Журнал запусков синхронизации со счётчиками — основа контроля полноты.
CREATE TABLE sync_runs (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,
    scenario    TEXT NOT NULL,
    started_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TEXT,
    status      TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'partial')),
    fetched     INTEGER NOT NULL DEFAULT 0,
    inserted    INTEGER NOT NULL DEFAULT 0,
    updated     INTEGER NOT NULL DEFAULT 0,
    unchanged   INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0
);

-- Сырой слой: ответ площадки сохраняется как есть. Журнал только пополняется: если
-- запись пришла с другим содержимым (другой хеш), добавляется новая версия, старая
-- не затирается — видно, что и когда площадка изменила задним числом. Запись, которую
-- не удалось применить, остаётся здесь со статусом error и текстом причины.
CREATE TABLE raw_events (
    id           INTEGER PRIMARY KEY,
    sync_run_id  INTEGER NOT NULL REFERENCES sync_runs (id) ON DELETE CASCADE,
    source       TEXT NOT NULL,
    event_type   TEXT NOT NULL CHECK (event_type IN ('sale', 'return', 'finance')),
    external_id  TEXT NOT NULL,
    payload      TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('ok', 'error')),
    error        TEXT,
    received_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_raw_events_key ON raw_events (source, event_type, external_id, id);

-- ---------- Индексы под отчёты ----------

CREATE INDEX idx_lots_product_date ON purchase_lots (product_id, purchased_at);
CREATE INDEX idx_sales_date ON sales (sold_at);
CREATE INDEX idx_sales_product_marketplace ON sales (product_id, marketplace_id);
CREATE INDEX idx_returns_date ON returns (returned_at);
CREATE INDEX idx_returns_sale ON returns (sale_id);
CREATE INDEX idx_finance_date ON finance_operations (occurred_at);
CREATE INDEX idx_finance_sale ON finance_operations (sale_id);
CREATE INDEX idx_movements_date ON cost_movements (moved_at);
CREATE INDEX idx_movements_sale ON cost_movements (sale_id);
CREATE INDEX idx_movements_lot ON cost_movements (lot_id);

-- ---------- Постоянные справочные данные ----------

INSERT INTO marketplaces (id, code, name) VALUES
    (1, 'ozon', 'Ozon'),
    (2, 'wb', 'Wildberries');

INSERT INTO warehouses (id, code, name) VALUES
    (1, 'main', 'Основной склад');

INSERT INTO finance_op_types (code, name, kind, sort_order) VALUES
    ('commission', 'Комиссия', 'expense', 1),
    ('logistics', 'Логистика', 'expense', 2),
    ('advertising', 'Реклама', 'expense', 3);
