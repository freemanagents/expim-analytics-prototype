-- Расходы за период по видам в разрезе «товар × площадка».
-- Виды берутся из справочника finance_op_types: новый вид расхода появляется
-- в отчёте без изменения запроса.
SELECT f.product_id, f.marketplace_id, f.op_type, SUM(f.amount) AS amount
FROM finance_operations f
JOIN finance_op_types t ON t.code = f.op_type
WHERE f.status = 'active'
  AND t.kind = 'expense'
  AND f.product_id IS NOT NULL
  AND f.marketplace_id IS NOT NULL
  AND (:date_from IS NULL OR f.occurred_at >= :date_from)
  AND (:date_to IS NULL OR f.occurred_at <= :date_to)
GROUP BY f.product_id, f.marketplace_id, f.op_type;
