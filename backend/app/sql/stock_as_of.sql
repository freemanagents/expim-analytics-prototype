-- Остатки по партиям на дату :as_of (NULL = на текущий момент).
-- Остаток партии = поступило − списано продажами + возвращено возвратами
-- по движениям не позже этой даты. Стоимость остатка = остаток × цена закупки партии.
SELECT
    l.id          AS lot_id,
    l.product_id,
    p.name        AS product,
    l.purchased_at,
    l.quantity,
    l.unit_cost,
    l.quantity - COALESCE((
        SELECT SUM(m.quantity)
        FROM cost_movements m
        WHERE m.lot_id = l.id
          AND (:as_of IS NULL OR m.moved_at <= :as_of)
    ), 0)         AS remaining
FROM purchase_lots l
JOIN products p ON p.id = l.product_id
WHERE (:as_of IS NULL OR l.purchased_at <= :as_of)
  AND (:product_id IS NULL OR l.product_id = :product_id)
ORDER BY p.name, l.purchased_at, l.id;
