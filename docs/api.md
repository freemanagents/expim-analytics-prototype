# HTTP-API прототипа

Интерфейс работает только через это API. Интерактивное описание доступно на запущенном приложении по адресу `/docs`.

## Общие правила

- **Деньги — целые копейки.** `150000` означает 1 500,00 ₽. Так в расчётах нет ошибок округления дробных чисел.
- **Даты — `ГГГГ-ММ-ДД`.** Период задаётся параметрами `from` и `to`, обе границы включительно. Если граница не указана, ограничения с этой стороны нет.
- **Маржинальность** (`margin_pct`) — проценты с двумя знаками; `null`, когда выручка за период нулевая или отрицательная.
- **Ошибки** приходят как `{"detail": "текст на русском"}`. Код `422` — операция отклонена (например, не хватает остатка), `404` — объект не найден.
- **Защита открытого демо.** Входа нет, поэтому объём данных ограничен: не больше 5 000 операций и товаров, 200 запусков синхронизации, сумма одной операции — до 1 млрд ₽ (итоги гарантированно не переполняют целое). Изменяющий запрос с другого сайта отклоняется с кодом `403`.
- Фильтр периода влияет только на то, какие операции попадают в отчёт. Себестоимость по FIFO всегда считается по всей истории товара.

## Отчёты

### `GET /api/dashboard?from&to`

Сводка для главного экрана.

```jsonc
{
  "period": {"from": null, "to": null},
  "total": {                      // блок «Pnl», повторяется во всех срезах
    "revenue": 690000,            // выручка за вычетом возвратов
    "cogs": 400000,               // себестоимость проданного по FIFO
    "expenses": 129000,
    "expenses_by_type": {"commission": 69000, "logistics": 27000, "advertising": 33000},
    "profit": 161000,             // revenue − cogs − expenses
    "margin_pct": 23.33           // profit / revenue × 100
  },
  "by_product": [
    {
      "product_id": 1, "product": "Товар А",
      /* …поля Pnl… */
      "by_marketplace": [
        {"marketplace_id": 1, "marketplace": "Ozon", "marketplace_code": "ozon" /* …поля Pnl… */}
      ]
    }
  ],
  "by_marketplace": [
    {"marketplace_id": 1, "marketplace": "Ozon", "marketplace_code": "ozon" /* …поля Pnl… */}
  ],
  "expense_types": [{"code": "commission", "name": "Комиссия"}],
  "stock": {
    "as_of": null,                // дата, на которую посчитан остаток (конец периода); null — на текущий момент
    "quantity": 4,
    "value": 280000,
    "by_product": [{"product_id": 1, "product": "Товар А", "quantity": 1, "value": 100000}]
  }
}
```

Срезы отсортированы по убыванию прибыли.

### `GET /api/metrics/{metric}/breakdown?from&to&product_id&marketplace_id&op_type`

Расшифровка показателя: операции, из которых он сложился. `metric` — `revenue`, `cogs`, `expenses`, `profit` или `stock_value`. Параметр `op_type` действует только для `expenses`.

```jsonc
{
  "metric": "cogs",
  "period": {"from": null, "to": null},
  "total": 400000,                // всегда равно сумме amount по строкам
  "rows": [
    {
      "kind": "cost",             // sale | return | cost | cost_return | expense | lot
      "date": "2026-12-05",
      "product_id": 1, "product": "Товар А",
      "marketplace_id": 1, "marketplace": "Ozon",
      "sale_id": 1,
      "quantity": 1,
      "unit_amount": 80000,       // цена продажи или себестоимость единицы
      "lot_date": "2026-12-01",   // для себестоимости и остатков — дата партии
      "op_type": null, "op_type_name": null,   // для расходов — вид расхода
      "amount": 80000
    }
  ]
}
```

В расшифровке прибыли выручка идёт с плюсом, себестоимость и расходы — с минусом. Для `stock_value` строки — партии с остатком на дату `to`.

### `GET /api/stock?as_of`

Остатки по товарам и партиям на дату.

```jsonc
{
  "as_of": null, "quantity": 4, "value": 280000,
  "products": [
    {
      "product_id": 1, "product": "Товар А", "quantity": 1, "value": 100000,
      "lots": [
        {"lot_id": 1, "purchased_at": "2026-12-01", "quantity": 1, "remaining": 0, "unit_cost": 80000, "value": 0}
      ]
    }
  ]
}
```

## Операции

| Метод | Назначение |
|---|---|
| `GET /api/purchases?from&to&product_id` | поступления: `id, date, product_id, product, quantity, unit_cost, amount, remaining, source` |
| `GET /api/sales?from&to&product_id&marketplace_id` | продажи: `id, date, product, marketplace, marketplace_code, quantity, unit_price, returned_quantity, revenue, cogs, expenses, profit, margin_pct, source` |
| `GET /api/sales/{id}` | продажа с детализацией: те же поля плюс `lots[]` (партии, из которых списана), `expense_items[]` (расходы по видам), `returns[]` (возвраты и восстановленные партии) |
| `GET /api/returns?from&to&product_id&marketplace_id` | возвраты: `id, date, sale_id, sale_date, product, marketplace, quantity, refund, restored_cost, source` |
| `POST /api/purchases` | `{date, quantity, unit_cost, product_id}` либо `{…, new_product_name}` — новый товар заводится вместе с поступлением |
| `POST /api/sales` | `{date, product_id, marketplace_id, quantity, unit_price, expenses: {commission, logistics, advertising}}` |
| `POST /api/returns` | `{sale_id, date, quantity}` |
| `DELETE /api/purchases/{id}`, `/api/sales/{id}`, `/api/returns/{id}` | удаление операции с пересчётом |

Создание возвращает `201 {"id": …}`, удаление — `204`. После любого изменения себестоимость затронутого товара пересчитывается целиком в той же транзакции.

Когда операция отклоняется (`422`):

- продажа больше остатка на свою дату: «Недостаточно остатка: на 08.12.2026 доступно 3 шт., а продаётся 4 шт.»;
- продажа задним числом, из-за которой товара не хватит более поздней продаже;
- удаление поступления, без которого не хватит товара уже проведённым продажам;
- возврат раньше даты продажи или больше, чем продано за вычетом уже возвращённого.

Поле `source` показывает происхождение операции: `manual` — введена в интерфейсе, `seed` — начальное наполнение, `ozon` / `wb` — загружена из API площадки.

## Интеграции и обслуживание

| Метод | Назначение |
|---|---|
| `POST /api/sync/{ozon\|wb}?scenario=base\|correction` | запуск синхронизации с имитацией API площадки; возвращает запись журнала |
| `GET /api/sync/runs` | `{runs: […], errors: […]}` — журнал запусков и записи, которые сейчас не применены |
| `POST /api/admin/reset` | сброс базы к данным из ТЗ (перечитывает `seed/*.json` и `mock_data/`) |
| `GET /api/meta` | справочники: `products`, `marketplaces`, `expense_types`, `date_range {min, max}`, `scenarios` |
| `GET /api/health` | проверка работоспособности |

Запись журнала синхронизации:

```jsonc
{
  "id": 3, "source": "wb", "scenario": "correction",
  "started_at": "2026-12-23 08:15:02", "finished_at": "2026-12-23 08:15:02",   // UTC
  "status": "ok",        // ok | partial (часть записей не применена)
  "fetched": 4,          // записей получено
  "inserted": 0,         // новых
  "updated": 1,          // изменившихся — площадка поправила данные задним числом
  "unchanged": 3,        // уже загруженных — повтор ничего не меняет
  "failed": 0            // не применённых; причина — в errors
}
```
