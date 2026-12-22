"""Добавление и удаление операций с пересчётом показателей."""

import pytest

from app.services import operations, reports
from app.services.operations import OperationError

from .conftest import OZON, RUB, WB, A, B


def counts(conn):
    tables = ("purchase_lots", "sales", "returns", "finance_operations", "cost_movements")
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}


def test_new_sale_changes_totals(conn, tz):
    operations.add_sale(
        conn,
        date="2026-12-08",
        product_id=B,
        marketplace_id=WB,
        quantity=1,
        unit_price=1300 * RUB,
        expenses={"commission": 130 * RUB},
    )

    total = reports.dashboard(conn)["total"]

    # Было 1610; продажа добавила 1300 - 600 - 130 = 570.
    assert total["revenue"] == 8200 * RUB
    assert total["profit"] == 2180 * RUB


def test_backdated_purchase_reprices_existing_sales(conn, tz):
    operations.add_purchase(conn, date="2026-11-30", product_id=A, quantity=1, unit_cost=500 * RUB)

    report = reports.dashboard(conn)

    assert reports.sale_detail(conn, tz.ozon_a)["cogs"] == 1300 * RUB
    assert report["total"]["profit"] == 2110 * RUB
    assert report["stock"]["value"] == 3800 * RUB


def test_sale_above_stock_is_rejected_and_leaves_no_trace(conn, tz):
    before = counts(conn)

    with pytest.raises(OperationError, match="доступно 3"):
        operations.add_sale(
            conn,
            date="2026-12-08",
            product_id=B,
            marketplace_id=OZON,
            quantity=4,
            unit_price=1200 * RUB,
            expenses={"commission": 100 * RUB},
        )

    assert counts(conn) == before
    assert reports.dashboard(conn)["total"]["profit"] == 1610 * RUB


def test_backdated_sale_that_starves_later_sale_is_rejected(conn, tz):
    with pytest.raises(OperationError, match="06.12.2026"):
        operations.add_sale(
            conn,
            date="2026-12-04",
            product_id=A,
            marketplace_id=OZON,
            quantity=2,
            unit_price=1500 * RUB,
        )


def test_purchase_can_create_new_product(conn, tz):
    operations.add_purchase(
        conn, date="2026-12-08", new_product_name="Товар В", quantity=2, unit_cost=300 * RUB
    )

    stock = reports.stock(conn)

    assert {p["product"] for p in stock["products"]} == {"Товар А", "Товар Б", "Товар В"}
    assert stock["value"] == 3400 * RUB


def test_new_product_name_reuses_existing_product(conn, tz):
    operations.add_purchase(
        conn, date="2026-12-08", new_product_name="  товар а ", quantity=1, unit_cost=900 * RUB
    )

    assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 2


def test_purchase_needs_a_product(conn, tz):
    with pytest.raises(OperationError):
        operations.add_purchase(conn, date="2026-12-08", quantity=1, unit_cost=100 * RUB)


def test_unknown_expense_type_is_rejected(conn, tz):
    with pytest.raises(OperationError):
        operations.add_sale(
            conn,
            date="2026-12-08",
            product_id=B,
            marketplace_id=OZON,
            quantity=1,
            unit_price=1200 * RUB,
            expenses={"bribe": 100},
        )


def test_deleting_sale_removes_its_money_and_frees_stock(conn, tz):
    operations.delete_sale(conn, tz.wb_a)

    report = reports.dashboard(conn)

    assert report["total"]["revenue"] == 5400 * RUB
    assert report["total"]["expenses"] == 990 * RUB
    assert report["stock"]["quantity"] == 5


def test_deleting_purchase_that_sales_depend_on_is_rejected(conn, tz):
    before = counts(conn)

    # Без партии 03.12 (3 шт) на три проданные единицы товара А останется одна.
    with pytest.raises(OperationError, match="не хватит товара"):
        operations.delete_purchase(conn, tz.lots[1])

    assert counts(conn) == before


def test_deleting_consumed_purchase_reprices_sales_when_stock_suffices(conn, tz):
    # Партия 01.12 (1 шт по 800) уже списана, но партии 03.12 хватает на все продажи А.
    operations.delete_purchase(conn, tz.lots[0])

    report = reports.dashboard(conn)

    assert report["total"]["cogs"] == 4200 * RUB
    assert report["total"]["profit"] == 1410 * RUB
    assert report["stock"]["value"] == 1800 * RUB


def test_deleting_unused_purchase_works(conn, tz):
    lot = operations.add_purchase(
        conn, date="2026-12-09", product_id=B, quantity=10, unit_cost=1 * RUB
    )

    operations.delete_purchase(conn, lot)

    assert reports.stock(conn)["value"] == 2800 * RUB


def test_deleting_missing_operation_is_an_error(conn, tz):
    with pytest.raises(OperationError):
        operations.delete_sale(conn, 404)
