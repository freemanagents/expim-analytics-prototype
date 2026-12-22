-- Отчёт о прибыли за период в разрезе «товар × площадка».
-- Основной запрос управленческой отчётности: из его строк собираются итог,
-- срез по товарам и срез по маркетплейсам.
--
-- Параметры: :date_from, :date_to — границы периода включительно; NULL = без границы.
--
-- Себестоимость берётся из cost_movements — результата FIFO-расчёта по всей истории
-- товара. Фильтр по периоду отбирает движения, но не влияет на сам расчёт FIFO.
WITH rev AS (
    SELECT s.product_id, s.marketplace_id, SUM(s.quantity * s.unit_price) AS amount
    FROM sales s
    WHERE s.status = 'active'
      AND (:date_from IS NULL OR s.sold_at >= :date_from)
      AND (:date_to IS NULL OR s.sold_at <= :date_to)
    GROUP BY s.product_id, s.marketplace_id
),
ret AS (
    -- Возврат уменьшает выручку в периоде своей даты, а не даты продажи.
    SELECT s.product_id, s.marketplace_id, SUM(r.quantity * s.unit_price) AS amount
    FROM returns r
    JOIN sales s ON s.id = r.sale_id
    WHERE r.status = 'active'
      AND s.status = 'active'
      AND (:date_from IS NULL OR r.returned_at >= :date_from)
      AND (:date_to IS NULL OR r.returned_at <= :date_to)
    GROUP BY s.product_id, s.marketplace_id
),
cogs AS (
    -- Списания продаж идут с плюсом, восстановления возвратами — с минусом.
    SELECT s.product_id, s.marketplace_id, SUM(m.quantity * m.unit_cost) AS amount
    FROM cost_movements m
    JOIN sales s ON s.id = m.sale_id
    WHERE (:date_from IS NULL OR m.moved_at >= :date_from)
      AND (:date_to IS NULL OR m.moved_at <= :date_to)
    GROUP BY s.product_id, s.marketplace_id
),
exp AS (
    SELECT f.product_id, f.marketplace_id, SUM(f.amount) AS amount
    FROM finance_operations f
    JOIN finance_op_types t ON t.code = f.op_type
    WHERE f.status = 'active'
      AND t.kind = 'expense'
      AND (:date_from IS NULL OR f.occurred_at >= :date_from)
      AND (:date_to IS NULL OR f.occurred_at <= :date_to)
    GROUP BY f.product_id, f.marketplace_id
),
keys AS (
    -- Объединение ключей: пара «товар × площадка» попадает в отчёт, даже если
    -- в периоде у неё есть только возврат или только расход.
    SELECT product_id, marketplace_id FROM rev
    UNION SELECT product_id, marketplace_id FROM ret
    UNION SELECT product_id, marketplace_id FROM cogs
    UNION SELECT product_id, marketplace_id FROM exp
)
SELECT
    k.product_id,
    p.name                                          AS product,
    k.marketplace_id,
    mp.code                                         AS marketplace_code,
    mp.name                                         AS marketplace,
    COALESCE(rev.amount, 0) - COALESCE(ret.amount, 0) AS revenue,
    COALESCE(cogs.amount, 0)                        AS cogs,
    COALESCE(exp.amount, 0)                         AS expenses
FROM keys k
JOIN products p ON p.id = k.product_id
JOIN marketplaces mp ON mp.id = k.marketplace_id
LEFT JOIN rev ON rev.product_id = k.product_id AND rev.marketplace_id = k.marketplace_id
LEFT JOIN ret ON ret.product_id = k.product_id AND ret.marketplace_id = k.marketplace_id
LEFT JOIN cogs ON cogs.product_id = k.product_id AND cogs.marketplace_id = k.marketplace_id
LEFT JOIN exp ON exp.product_id = k.product_id AND exp.marketplace_id = k.marketplace_id
ORDER BY p.name, mp.name;
