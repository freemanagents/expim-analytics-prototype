"""Отчёты: сводка, срезы, остатки, списки операций и расшифровка показателей.

Формулы:
    прибыль = выручка − себестоимость − расходы
    маржинальность = прибыль / выручка × 100 % (при выручке ≤ 0 не определена)
Выручка считается за вычетом возвратов. Все суммы — целые копейки.
"""

import sqlite3

from app.db import load_sql

METRICS = ("revenue", "cogs", "expenses", "profit", "stock_value")


def _margin(profit: int, revenue: int) -> float | None:
    return round(profit / revenue * 100, 2) if revenue > 0 else None


def _expense_types(conn: sqlite3.Connection) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT code, name FROM finance_op_types WHERE kind = 'expense' ORDER BY sort_order"
        )
    ]


def _pnl(revenue: int, cogs: int, expenses_by_type: dict[str, int]) -> dict:
    expenses = sum(expenses_by_type.values())
    profit = revenue - cogs - expenses
    return {
        "revenue": revenue,
        "cogs": cogs,
        "expenses": expenses,
        "expenses_by_type": expenses_by_type,
        "profit": profit,
        "margin_pct": _margin(profit, revenue),
    }


def _sum_cells(cells: list[dict], type_codes: list[str]) -> dict:
    return _pnl(
        sum(cell["revenue"] for cell in cells),
        sum(cell["cogs"] for cell in cells),
        {code: sum(cell["expenses_by_type"][code] for cell in cells) for code in type_codes},
    )


def _pnl_cells(conn: sqlite3.Connection, date_from: str | None, date_to: str | None) -> list[dict]:
    """Строки «товар × площадка» с выручкой, себестоимостью и расходами по видам."""
    params = {"date_from": date_from, "date_to": date_to}
    type_codes = [t["code"] for t in _expense_types(conn)]

    by_type: dict[tuple[int, int], dict[str, int]] = {}
    for row in conn.execute(load_sql("expenses_by_type.sql"), params):
        key = (row["product_id"], row["marketplace_id"])
        by_type.setdefault(key, {})[row["op_type"]] = row["amount"]

    cells = []
    for row in conn.execute(load_sql("report_pnl.sql"), params):
        expenses = by_type.get((row["product_id"], row["marketplace_id"]), {})
        cells.append(
            {
                "product_id": row["product_id"],
                "product": row["product"],
                "marketplace_id": row["marketplace_id"],
                "marketplace": row["marketplace"],
                "marketplace_code": row["marketplace_code"],
                **_pnl(
                    row["revenue"],
                    row["cogs"],
                    {code: expenses.get(code, 0) for code in type_codes},
                ),
            }
        )
    return cells


def dashboard(
    conn: sqlite3.Connection, date_from: str | None = None, date_to: str | None = None
) -> dict:
    """Сводка для руководителя: итоги, срезы по товарам и площадкам, остатки."""
    types = _expense_types(conn)
    type_codes = [t["code"] for t in types]
    cells = _pnl_cells(conn, date_from, date_to)

    by_product: dict[int, dict] = {}
    by_marketplace: dict[int, dict] = {}
    for cell in cells:
        by_product.setdefault(
            cell["product_id"],
            {"product_id": cell["product_id"], "product": cell["product"], "cells": []},
        )["cells"].append(cell)
        by_marketplace.setdefault(
            cell["marketplace_id"],
            {
                "marketplace_id": cell["marketplace_id"],
                "marketplace": cell["marketplace"],
                "marketplace_code": cell["marketplace_code"],
                "cells": [],
            },
        )["cells"].append(cell)

    def collapse(group: dict, keep_split: bool) -> dict:
        group_cells = group.pop("cells")
        result = {**group, **_sum_cells(group_cells, type_codes)}
        if keep_split:
            result["by_marketplace"] = [
                {k: v for k, v in cell.items() if k not in ("product_id", "product")}
                for cell in sorted(group_cells, key=lambda c: -c["profit"])
            ]
        return result

    stock_report = stock(conn, as_of=date_to)
    return {
        "period": {"from": date_from, "to": date_to},
        "total": _sum_cells(cells, type_codes),
        "by_product": sorted(
            (collapse(group, keep_split=True) for group in by_product.values()),
            key=lambda row: -row["profit"],
        ),
        "by_marketplace": sorted(
            (collapse(group, keep_split=False) for group in by_marketplace.values()),
            key=lambda row: -row["profit"],
        ),
        "expense_types": types,
        "stock": {
            "as_of": stock_report["as_of"],
            "quantity": stock_report["quantity"],
            "value": stock_report["value"],
            "by_product": [
                {k: p[k] for k in ("product_id", "product", "quantity", "value")}
                for p in stock_report["products"]
            ],
        },
    }


def stock(
    conn: sqlite3.Connection, as_of: str | None = None, product_id: int | None = None
) -> dict:
    """Остатки по товарам и партиям на дату (None — на текущий момент)."""
    products: dict[int, dict] = {}
    for row in conn.execute(
        load_sql("stock_as_of.sql"), {"as_of": as_of, "product_id": product_id}
    ):
        product = products.setdefault(
            row["product_id"],
            {
                "product_id": row["product_id"],
                "product": row["product"],
                "quantity": 0,
                "value": 0,
                "lots": [],
            },
        )
        value = row["remaining"] * row["unit_cost"]
        product["quantity"] += row["remaining"]
        product["value"] += value
        product["lots"].append(
            {
                "lot_id": row["lot_id"],
                "purchased_at": row["purchased_at"],
                "quantity": row["quantity"],
                "remaining": row["remaining"],
                "unit_cost": row["unit_cost"],
                "value": value,
            }
        )
    rows = list(products.values())
    return {
        "as_of": as_of,
        "quantity": sum(p["quantity"] for p in rows),
        "value": sum(p["value"] for p in rows),
        "products": rows,
    }


# ---------- Списки операций ----------

_SALE_SELECT = """
    SELECT
        s.id, s.sold_at AS date, s.product_id, p.name AS product,
        s.marketplace_id, mp.name AS marketplace, mp.code AS marketplace_code,
        s.quantity, s.unit_price, s.source,
        COALESCE((
            SELECT SUM(r.quantity) FROM returns r
            WHERE r.sale_id = s.id AND r.status = 'active'
        ), 0) AS returned_quantity,
        COALESCE((
            SELECT SUM(m.quantity * m.unit_cost) FROM cost_movements m WHERE m.sale_id = s.id
        ), 0) AS cogs,
        COALESCE((
            SELECT SUM(f.amount) FROM finance_operations f
            JOIN finance_op_types t ON t.code = f.op_type
            WHERE f.sale_id = s.id AND f.status = 'active' AND t.kind = 'expense'
        ), 0) AS expenses
    FROM sales s
    JOIN products p ON p.id = s.product_id
    JOIN marketplaces mp ON mp.id = s.marketplace_id
    WHERE s.status = 'active'
"""


def _sale_row(row: sqlite3.Row) -> dict:
    """Экономика одной продажи за всё время, за вычетом её возвратов."""
    sale = dict(row)
    sale["revenue"] = (sale["quantity"] - sale["returned_quantity"]) * sale["unit_price"]
    sale["profit"] = sale["revenue"] - sale["cogs"] - sale["expenses"]
    sale["margin_pct"] = _margin(sale["profit"], sale["revenue"])
    return sale


def list_sales(
    conn: sqlite3.Connection,
    date_from: str | None = None,
    date_to: str | None = None,
    product_id: int | None = None,
    marketplace_id: int | None = None,
) -> list[dict]:
    query = (
        _SALE_SELECT
        + """
          AND (:date_from IS NULL OR s.sold_at >= :date_from)
          AND (:date_to IS NULL OR s.sold_at <= :date_to)
          AND (:product_id IS NULL OR s.product_id = :product_id)
          AND (:marketplace_id IS NULL OR s.marketplace_id = :marketplace_id)
        ORDER BY s.sold_at DESC, s.id DESC
        """
    )
    params = {
        "date_from": date_from,
        "date_to": date_to,
        "product_id": product_id,
        "marketplace_id": marketplace_id,
    }
    return [_sale_row(row) for row in conn.execute(query, params)]


def sale_detail(conn: sqlite3.Connection, sale_id: int) -> dict | None:
    """Детализация расчёта продажи: из каких партий списана, расходы, возвраты."""
    row = conn.execute(_SALE_SELECT + " AND s.id = ?", (sale_id,)).fetchone()
    if row is None:
        return None
    sale = _sale_row(row)

    movements = conn.execute(
        """
        SELECT m.lot_id, l.purchased_at, m.quantity, m.unit_cost, m.return_id, m.moved_at
        FROM cost_movements m
        JOIN purchase_lots l ON l.id = m.lot_id
        WHERE m.sale_id = ?
        ORDER BY m.id
        """,
        (sale_id,),
    ).fetchall()
    sale["lots"] = [
        {
            "lot_id": m["lot_id"],
            "purchased_at": m["purchased_at"],
            "quantity": m["quantity"],
            "unit_cost": m["unit_cost"],
            "amount": m["quantity"] * m["unit_cost"],
        }
        for m in movements
        if m["return_id"] is None
    ]
    sale["expense_items"] = [
        dict(e)
        for e in conn.execute(
            """
            SELECT t.code, t.name, SUM(f.amount) AS amount
            FROM finance_operations f
            JOIN finance_op_types t ON t.code = f.op_type
            WHERE f.sale_id = ? AND f.status = 'active' AND t.kind = 'expense'
            GROUP BY t.code, t.name
            ORDER BY t.sort_order
            """,
            (sale_id,),
        )
    ]
    sale["returns"] = [
        {
            "id": r["id"],
            "date": r["returned_at"],
            "quantity": r["quantity"],
            "refund": r["quantity"] * sale["unit_price"],
            "restored": [
                {
                    "lot_id": m["lot_id"],
                    "purchased_at": m["purchased_at"],
                    "quantity": -m["quantity"],
                    "unit_cost": m["unit_cost"],
                    "amount": -m["quantity"] * m["unit_cost"],
                }
                for m in movements
                if m["return_id"] == r["id"]
            ],
        }
        for r in conn.execute(
            """
            SELECT id, returned_at, quantity FROM returns
            WHERE sale_id = ? AND status = 'active'
            ORDER BY returned_at, id
            """,
            (sale_id,),
        )
    ]
    return sale


def list_purchases(
    conn: sqlite3.Connection,
    date_from: str | None = None,
    date_to: str | None = None,
    product_id: int | None = None,
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT
            l.id, l.purchased_at AS date, l.product_id, p.name AS product,
            l.quantity, l.unit_cost, l.quantity * l.unit_cost AS amount, l.source,
            l.quantity - COALESCE((
                SELECT SUM(m.quantity) FROM cost_movements m WHERE m.lot_id = l.id
            ), 0) AS remaining
        FROM purchase_lots l
        JOIN products p ON p.id = l.product_id
        WHERE (:date_from IS NULL OR l.purchased_at >= :date_from)
          AND (:date_to IS NULL OR l.purchased_at <= :date_to)
          AND (:product_id IS NULL OR l.product_id = :product_id)
        ORDER BY l.purchased_at DESC, l.id DESC
        """,
        {"date_from": date_from, "date_to": date_to, "product_id": product_id},
    )
    return [dict(row) for row in rows]


def list_returns(
    conn: sqlite3.Connection,
    date_from: str | None = None,
    date_to: str | None = None,
    product_id: int | None = None,
    marketplace_id: int | None = None,
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT
            r.id, r.returned_at AS date, r.sale_id, s.sold_at AS sale_date,
            s.product_id, p.name AS product,
            s.marketplace_id, mp.name AS marketplace, mp.code AS marketplace_code,
            r.quantity, r.quantity * s.unit_price AS refund, r.source,
            COALESCE((
                SELECT -SUM(m.quantity * m.unit_cost) FROM cost_movements m
                WHERE m.return_id = r.id
            ), 0) AS restored_cost
        FROM returns r
        JOIN sales s ON s.id = r.sale_id
        JOIN products p ON p.id = s.product_id
        JOIN marketplaces mp ON mp.id = s.marketplace_id
        WHERE r.status = 'active' AND s.status = 'active'
          AND (:date_from IS NULL OR r.returned_at >= :date_from)
          AND (:date_to IS NULL OR r.returned_at <= :date_to)
          AND (:product_id IS NULL OR s.product_id = :product_id)
          AND (:marketplace_id IS NULL OR s.marketplace_id = :marketplace_id)
        ORDER BY r.returned_at DESC, r.id DESC
        """,
        {
            "date_from": date_from,
            "date_to": date_to,
            "product_id": product_id,
            "marketplace_id": marketplace_id,
        },
    )
    return [dict(row) for row in rows]


# ---------- Расшифровка показателей ----------


def _row(kind: str, date: str, amount: int, source: sqlite3.Row, **extra) -> dict:
    keys = source.keys()
    return {
        "kind": kind,
        "date": date,
        "product_id": source["product_id"],
        "product": source["product"],
        "marketplace_id": source["marketplace_id"] if "marketplace_id" in keys else None,
        "marketplace": source["marketplace"] if "marketplace" in keys else None,
        "sale_id": source["sale_id"] if "sale_id" in keys else None,
        "quantity": None,
        "unit_amount": None,
        "lot_date": None,
        "op_type": None,
        "op_type_name": None,
        "amount": amount,
        **extra,
    }


_FILTER = """
      AND (:date_from IS NULL OR {date} >= :date_from)
      AND (:date_to IS NULL OR {date} <= :date_to)
      AND (:product_id IS NULL OR s.product_id = :product_id)
      AND (:marketplace_id IS NULL OR s.marketplace_id = :marketplace_id)
"""

_SALE_JOINS = """
    JOIN products p ON p.id = s.product_id
    JOIN marketplaces mp ON mp.id = s.marketplace_id
"""


def _revenue_rows(conn: sqlite3.Connection, params: dict) -> list[dict]:
    rows = []
    for r in conn.execute(
        f"""
        SELECT s.id AS sale_id, s.sold_at, s.product_id, p.name AS product,
               s.marketplace_id, mp.name AS marketplace, s.quantity, s.unit_price
        FROM sales s {_SALE_JOINS}
        WHERE s.status = 'active' {_FILTER.format(date="s.sold_at")}
        """,
        params,
    ):
        rows.append(
            _row(
                "sale",
                r["sold_at"],
                r["quantity"] * r["unit_price"],
                r,
                quantity=r["quantity"],
                unit_amount=r["unit_price"],
            )
        )
    for r in conn.execute(
        f"""
        SELECT s.id AS sale_id, r.returned_at, s.product_id, p.name AS product,
               s.marketplace_id, mp.name AS marketplace, r.quantity, s.unit_price
        FROM returns r
        JOIN sales s ON s.id = r.sale_id {_SALE_JOINS}
        WHERE r.status = 'active' AND s.status = 'active' {_FILTER.format(date="r.returned_at")}
        """,
        params,
    ):
        rows.append(
            _row(
                "return",
                r["returned_at"],
                -r["quantity"] * r["unit_price"],
                r,
                quantity=r["quantity"],
                unit_amount=r["unit_price"],
            )
        )
    return rows


def _cogs_rows(conn: sqlite3.Connection, params: dict) -> list[dict]:
    rows = []
    for r in conn.execute(
        f"""
        SELECT s.id AS sale_id, m.moved_at, s.product_id, p.name AS product,
               s.marketplace_id, mp.name AS marketplace,
               m.quantity, m.unit_cost, m.return_id, l.purchased_at
        FROM cost_movements m
        JOIN sales s ON s.id = m.sale_id {_SALE_JOINS}
        JOIN purchase_lots l ON l.id = m.lot_id
        WHERE 1 = 1 {_FILTER.format(date="m.moved_at")}
        ORDER BY m.moved_at, l.purchased_at, m.id
        """,
        params,
    ):
        rows.append(
            _row(
                "cost" if r["return_id"] is None else "cost_return",
                r["moved_at"],
                r["quantity"] * r["unit_cost"],
                r,
                quantity=abs(r["quantity"]),
                unit_amount=r["unit_cost"],
                lot_date=r["purchased_at"],
            )
        )
    return rows


def _expense_rows(conn: sqlite3.Connection, params: dict) -> list[dict]:
    rows = []
    for r in conn.execute(
        """
        SELECT f.sale_id, f.occurred_at, f.product_id, p.name AS product,
               f.marketplace_id, mp.name AS marketplace, f.amount, t.code, t.name AS type_name
        FROM finance_operations f
        JOIN finance_op_types t ON t.code = f.op_type
        JOIN products p ON p.id = f.product_id
        JOIN marketplaces mp ON mp.id = f.marketplace_id
        WHERE f.status = 'active' AND t.kind = 'expense'
          AND (:date_from IS NULL OR f.occurred_at >= :date_from)
          AND (:date_to IS NULL OR f.occurred_at <= :date_to)
          AND (:product_id IS NULL OR f.product_id = :product_id)
          AND (:marketplace_id IS NULL OR f.marketplace_id = :marketplace_id)
        ORDER BY f.occurred_at, t.sort_order, f.id
        """,
        params,
    ):
        rows.append(
            _row(
                "expense",
                r["occurred_at"],
                r["amount"],
                r,
                op_type=r["code"],
                op_type_name=r["type_name"],
            )
        )
    return rows


def _stock_rows(conn: sqlite3.Connection, params: dict) -> list[dict]:
    report = stock(conn, as_of=params["date_to"], product_id=params["product_id"])
    return [
        {
            "kind": "lot",
            "date": lot["purchased_at"],
            "product_id": product["product_id"],
            "product": product["product"],
            "marketplace_id": None,
            "marketplace": None,
            "sale_id": None,
            "quantity": lot["remaining"],
            "unit_amount": lot["unit_cost"],
            "lot_date": lot["purchased_at"],
            "op_type": None,
            "op_type_name": None,
            "amount": lot["value"],
        }
        for product in report["products"]
        for lot in product["lots"]
        if lot["remaining"] > 0
    ]


_KIND_ORDER = {"sale": 0, "return": 1, "cost": 2, "cost_return": 3, "expense": 4, "lot": 5}


def breakdown(
    conn: sqlite3.Connection,
    metric: str,
    date_from: str | None = None,
    date_to: str | None = None,
    product_id: int | None = None,
    marketplace_id: int | None = None,
    op_type: str | None = None,
) -> dict:
    """Операции, из которых сложился показатель. Сумма строк равна показателю.

    В расшифровке прибыли выручка идёт с плюсом, себестоимость и расходы — с минусом.
    Остатки не зависят от площадки: товар лежит в общем пуле.
    """
    if metric not in METRICS:
        raise ValueError(f"Неизвестный показатель: {metric}")
    params = {
        "date_from": date_from,
        "date_to": date_to,
        "product_id": product_id,
        "marketplace_id": marketplace_id,
    }

    if metric == "revenue":
        rows = _revenue_rows(conn, params)
    elif metric == "cogs":
        rows = _cogs_rows(conn, params)
    elif metric == "expenses":
        rows = _expense_rows(conn, params)
        if op_type is not None:  # расшифровка одного вида расходов
            rows = [row for row in rows if row["op_type"] == op_type]
    elif metric == "stock_value":
        rows = _stock_rows(conn, params)
    else:
        costs = _cogs_rows(conn, params) + _expense_rows(conn, params)
        rows = _revenue_rows(conn, params) + [{**row, "amount": -row["amount"]} for row in costs]

    # Сортировка устойчивая: внутри одной даты и вида строки сохраняют порядок запроса.
    rows.sort(key=lambda row: (row["date"], _KIND_ORDER[row["kind"]]))
    return {
        "metric": metric,
        "period": {"from": date_from, "to": date_to},
        "total": sum(row["amount"] for row in rows),
        "rows": rows,
    }
