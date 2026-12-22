"""Отчёты на данных ТЗ: эталонные цифры посчитаны вручную."""

import pytest

from app.services import reports

from .conftest import OZON, RUB, WB, A, B


def pnl(row):
    return (
        row["revenue"] // RUB,
        row["cogs"] // RUB,
        row["expenses"] // RUB,
        row["profit"] // RUB,
        row["margin_pct"],
    )


def test_totals(conn, tz):
    total = reports.dashboard(conn)["total"]

    assert pnl(total) == (6900, 4000, 1290, 1610, 23.33)


def test_expenses_by_type(conn, tz):
    by_type = reports.dashboard(conn)["total"]["expenses_by_type"]

    assert by_type == {"commission": 690 * RUB, "logistics": 270 * RUB, "advertising": 330 * RUB}


def test_by_product(conn, tz):
    rows = {row["product_id"]: row for row in reports.dashboard(conn)["by_product"]}

    assert pnl(rows[A]) == (4500, 2800, 850, 850, 18.89)
    assert pnl(rows[B]) == (2400, 1200, 440, 760, 31.67)


def test_by_marketplace(conn, tz):
    rows = {row["marketplace_id"]: row for row in reports.dashboard(conn)["by_marketplace"]}

    assert pnl(rows[OZON]) == (5400, 3000, 990, 1410, 26.11)
    assert pnl(rows[WB]) == (1500, 1000, 300, 200, 13.33)


def test_product_split_by_marketplace(conn, tz):
    product_a = next(r for r in reports.dashboard(conn)["by_product"] if r["product_id"] == A)
    split = {row["marketplace_id"]: row for row in product_a["by_marketplace"]}

    assert pnl(split[OZON]) == (3000, 1800, 550, 650, 21.67)
    assert pnl(split[WB]) == (1500, 1000, 300, 200, 13.33)


def test_stock_now(conn, tz):
    stock = reports.dashboard(conn)["stock"]
    by_product = {row["product_id"]: row for row in stock["by_product"]}

    assert (stock["quantity"], stock["value"]) == (4, 2800 * RUB)
    assert (by_product[A]["quantity"], by_product[A]["value"]) == (1, 1000 * RUB)
    assert (by_product[B]["quantity"], by_product[B]["value"]) == (3, 1800 * RUB)


def test_stock_as_of_date_before_sales(conn, tz):
    stock = reports.stock(conn, as_of="2026-12-04")

    assert (stock["quantity"], stock["value"]) == (9, 6800 * RUB)


def test_stock_lots_show_remaining_layers(conn, tz):
    product_a = next(p for p in reports.stock(conn)["products"] if p["product_id"] == A)

    assert [(lot["purchased_at"], lot["remaining"]) for lot in product_a["lots"]] == [
        ("2026-12-01", 0),
        ("2026-12-03", 1),
    ]


def test_period_filter_keeps_fifo_from_full_history(conn, tz):
    report = reports.dashboard(conn, date_from="2026-12-06", date_to="2026-12-07")

    # Продажа WB 06.12 стоит 1 000 ₽, а не 800 ₽: партию за 800 ₽ уже списала продажа 05.12.
    assert pnl(report["total"]) == (3900, 2200, 740, 960, 24.62)


def test_stock_is_reported_at_period_end(conn, tz):
    report = reports.dashboard(conn, date_from="2026-12-01", date_to="2026-12-05")

    # К концу 05.12 продано 2 шт. товара А: 800 + 3000 + 3000 - 1800 = 5000.
    assert report["stock"]["as_of"] == "2026-12-05"
    assert report["stock"]["value"] == 5000 * RUB


def test_empty_period_has_no_margin(conn, tz):
    total = reports.dashboard(conn, date_from="2026-11-01", date_to="2026-11-30")["total"]

    assert (total["revenue"], total["profit"], total["margin_pct"]) == (0, 0, None)


@pytest.mark.parametrize("metric", ["revenue", "cogs", "expenses", "profit", "stock_value"])
def test_breakdown_rows_sum_to_metric(conn, tz, metric):
    report = reports.dashboard(conn)
    expected = report["stock"]["value"] if metric == "stock_value" else report["total"][metric]

    breakdown = reports.breakdown(conn, metric)

    assert breakdown["total"] == expected
    assert sum(row["amount"] for row in breakdown["rows"]) == expected


def test_breakdown_can_be_narrowed_to_product_and_marketplace(conn, tz):
    breakdown = reports.breakdown(conn, "profit", product_id=A, marketplace_id=WB)

    assert breakdown["total"] == 200 * RUB
    assert sum(row["amount"] for row in breakdown["rows"]) == 200 * RUB


def test_cogs_breakdown_names_the_lots(conn, tz):
    rows = reports.breakdown(conn, "cogs", product_id=A, marketplace_id=OZON)["rows"]

    assert [(r["lot_date"], r["quantity"], r["unit_amount"]) for r in rows] == [
        ("2026-12-01", 1, 800 * RUB),
        ("2026-12-03", 1, 1000 * RUB),
    ]


def test_sales_list_has_per_sale_economics(conn, tz):
    sales = {sale["id"]: sale for sale in reports.list_sales(conn)}

    assert pnl(sales[tz.ozon_a]) == (3000, 1800, 550, 650, 21.67)
    assert pnl(sales[tz.wb_a]) == (1500, 1000, 300, 200, 13.33)
    assert pnl(sales[tz.ozon_b]) == (2400, 1200, 440, 760, 31.67)


def test_sales_list_filters(conn, tz):
    assert [s["id"] for s in reports.list_sales(conn, marketplace_id=WB)] == [tz.wb_a]
    assert [s["id"] for s in reports.list_sales(conn, product_id=B)] == [tz.ozon_b]
    assert [s["id"] for s in reports.list_sales(conn, date_to="2026-12-05")] == [tz.ozon_a]


def test_sale_detail_shows_fifo_lots(conn, tz):
    detail = reports.sale_detail(conn, tz.ozon_a)

    assert [(lot["purchased_at"], lot["quantity"], lot["unit_cost"]) for lot in detail["lots"]] == [
        ("2026-12-01", 1, 800 * RUB),
        ("2026-12-03", 1, 1000 * RUB),
    ]
    assert {e["code"]: e["amount"] for e in detail["expense_items"]} == {
        "commission": 300 * RUB,
        "logistics": 100 * RUB,
        "advertising": 150 * RUB,
    }
    assert detail["expenses"] == 550 * RUB
    assert detail["cogs"] == 1800 * RUB
    assert detail["profit"] == 650 * RUB


def test_purchases_list_shows_remaining(conn, tz):
    purchases = reports.list_purchases(conn)

    assert [(p["date"], p["quantity"], p["remaining"]) for p in purchases] == [
        ("2026-12-04", 5, 3),
        ("2026-12-03", 3, 1),
        ("2026-12-01", 1, 0),
    ]
