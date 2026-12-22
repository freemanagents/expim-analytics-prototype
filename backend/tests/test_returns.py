"""Возвраты: уменьшают выручку и себестоимость, возвращают товар в партию."""

import pytest

from app.services import operations, reports
from app.services.operations import OperationError

from .conftest import RUB


def test_return_reduces_revenue_and_cost_and_restores_stock(conn, tz):
    operations.add_return(conn, sale_id=tz.ozon_a, date="2026-12-08", quantity=1)

    report = reports.dashboard(conn)

    assert report["total"]["revenue"] == 5400 * RUB
    assert report["total"]["cogs"] == 3000 * RUB
    assert report["total"]["expenses"] == 1290 * RUB
    assert report["total"]["profit"] == 1110 * RUB
    assert report["stock"]["value"] == 3800 * RUB


def test_return_lands_in_the_period_of_its_own_date(conn, tz):
    operations.add_return(conn, sale_id=tz.ozon_a, date="2026-12-08", quantity=1)

    total = reports.dashboard(conn, date_from="2026-12-08", date_to="2026-12-08")["total"]

    assert total["revenue"] == -1500 * RUB
    assert total["cogs"] == -1000 * RUB
    assert total["profit"] == -500 * RUB
    assert total["margin_pct"] is None


def test_sale_shows_returned_quantity(conn, tz):
    operations.add_return(conn, sale_id=tz.ozon_a, date="2026-12-08", quantity=1)

    detail = reports.sale_detail(conn, tz.ozon_a)

    assert detail["returned_quantity"] == 1
    assert detail["revenue"] == 1500 * RUB
    assert detail["cogs"] == 800 * RUB
    assert [(r["date"], r["quantity"]) for r in detail["returns"]] == [("2026-12-08", 1)]


def test_returns_list(conn, tz):
    operations.add_return(conn, sale_id=tz.ozon_a, date="2026-12-08", quantity=1)

    rows = reports.list_returns(conn)

    assert [(r["date"], r["quantity"], r["refund"], r["restored_cost"]) for r in rows] == [
        ("2026-12-08", 1, 1500 * RUB, 1000 * RUB)
    ]


def test_breakdown_still_sums_to_profit_with_a_return(conn, tz):
    operations.add_return(conn, sale_id=tz.ozon_a, date="2026-12-08", quantity=1)

    breakdown = reports.breakdown(conn, "profit")

    assert sum(row["amount"] for row in breakdown["rows"]) == 1110 * RUB


def test_return_above_sold_quantity_is_rejected(conn, tz):
    with pytest.raises(OperationError):
        operations.add_return(conn, sale_id=tz.wb_a, date="2026-12-08", quantity=2)

    assert conn.execute("SELECT COUNT(*) FROM returns").fetchone()[0] == 0


def test_return_before_sale_date_is_rejected(conn, tz):
    with pytest.raises(OperationError):
        operations.add_return(conn, sale_id=tz.ozon_a, date="2026-12-04", quantity=1)


def test_return_of_missing_sale_is_rejected(conn, tz):
    with pytest.raises(OperationError):
        operations.add_return(conn, sale_id=404, date="2026-12-08", quantity=1)


def test_deleting_return_brings_numbers_back(conn, tz):
    ret = operations.add_return(conn, sale_id=tz.ozon_a, date="2026-12-08", quantity=1)

    operations.delete_return(conn, ret)

    assert reports.dashboard(conn)["total"]["profit"] == 1610 * RUB
