"""Имитация API Ozon и Wildberries: идемпотентность, правки задним числом, ошибки."""

import copy

import pytest

from app.integrations.sync import run_sync
from app.integrations.transport import StaticTransport, load_scenario
from app.services import operations, reports, seed
from tests.conftest import RUB, A, B

OZON_POSTINGS = "/v3/posting/fbo/list"
OZON_ACCRUALS = "/v1/finance/accrual/postings"
OZON_RETURNS = "/v1/returns/list"
WB_SALES = "/api/v1/supplier/sales"
WB_REPORT = "/api/finance/v1/sales-reports/detailed"

OZON_A = "40512001-0101-1"
OZON_B = "40712002-0044-1"
WB_A = "wb-srid-0612-a-0001"


@pytest.fixture
def seeded(conn):
    seed.reset(conn)
    return conn


def totals(conn, **period):
    total = reports.dashboard(conn, **period)["total"]
    return (
        total["revenue"] // RUB,
        total["cogs"] // RUB,
        total["expenses"] // RUB,
        total["profit"] // RUB,
        total["margin_pct"],
    )


def changed(source, mutate):
    """Ответы площадки из базового сценария с правкой — как будто данные изменились."""
    responses = copy.deepcopy(load_scenario(source, "base"))
    mutate(responses)
    return StaticTransport(responses)


def last_raw(conn, event_type, external_id):
    return conn.execute(
        """
        SELECT status, error FROM raw_events
        WHERE event_type = ? AND external_id = ? ORDER BY id DESC LIMIT 1
        """,
        (event_type, external_id),
    ).fetchone()


def test_seed_gives_reference_figures_of_the_task(seeded):
    assert totals(seeded) == (6900, 4000, 1290, 1610, 23.33)
    assert reports.dashboard(seeded)["stock"]["value"] == 2800 * RUB
    assert [
        (s["date"], s["marketplace_code"], s["product"], s["quantity"])
        for s in reports.list_sales(seeded)
    ] == [
        ("2026-12-07", "ozon", "Товар Б", 2),
        ("2026-12-06", "wb", "Товар А", 1),
        ("2026-12-05", "ozon", "Товар А", 2),
    ]


def test_ozon_timestamps_are_converted_to_moscow_date(seeded):
    # Отправление принято в обработку 04.12 в 21:40 UTC — по Москве это уже 05.12.
    sale = seeded.execute(
        "SELECT sold_at FROM sales WHERE external_id = ?", (f"{OZON_A}:1570000001",)
    ).fetchone()

    assert sale["sold_at"] == "2026-12-05"


def test_repeated_sync_creates_no_duplicates(seeded):
    before = seeded.execute("SELECT COUNT(*) FROM raw_events").fetchone()[0]

    run = run_sync(seeded, "ozon")

    assert (run["inserted"], run["updated"], run["failed"]) == (0, 0, 0)
    assert run["unchanged"] == run["fetched"] == 8  # 2 продажи + 6 расходов
    assert run["status"] == "ok"
    assert totals(seeded) == (6900, 4000, 1290, 1610, 23.33)
    assert seeded.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 3
    assert seeded.execute("SELECT COUNT(*) FROM raw_events").fetchone()[0] == before


def test_backdated_correction_updates_figures_and_keeps_history(seeded):
    # Wildberries перевыпустил отчёт: комиссия продажи 06.12 стала 180 ₽ вместо 150 ₽.
    run = run_sync(seeded, "wb", scenario="correction")

    assert (run["inserted"], run["updated"], run["failed"]) == (0, 1, 0)
    assert totals(seeded) == (6900, 4000, 1320, 1580, 22.9)
    wb = next(
        m for m in reports.dashboard(seeded)["by_marketplace"] if m["marketplace_code"] == "wb"
    )
    assert (wb["profit"], wb["margin_pct"]) == (170 * RUB, 11.33)
    versions = seeded.execute(
        "SELECT COUNT(*) FROM raw_events WHERE external_id = ?", (f"{WB_A}:commission",)
    ).fetchone()[0]
    assert versions == 2


def test_scenario_can_be_rolled_back_by_base_sync(seeded):
    run_sync(seeded, "wb", scenario="correction")

    run = run_sync(seeded, "wb", scenario="base")

    assert run["updated"] == 1
    assert totals(seeded) == (6900, 4000, 1290, 1610, 23.33)


def test_unknown_listing_is_counted_and_does_not_stop_the_sync(seeded):
    def add_unknown(responses):
        posting = copy.deepcopy(responses[OZON_POSTINGS]["postings"][0])
        posting["posting_number"] = "49999999-0001-1"
        posting["products"][0]["sku"] = 1999999999
        responses[OZON_POSTINGS]["postings"].append(posting)

    run = run_sync(seeded, "ozon", transport=changed("ozon", add_unknown))

    assert (run["failed"], run["status"]) == (1, "partial")
    assert run["unchanged"] == 8
    assert totals(seeded) == (6900, 4000, 1290, 1610, 23.33)
    raw = last_raw(seeded, "sale", "49999999-0001-1:1999999999")
    assert raw["status"] == "error"
    assert "1999999999" in raw["error"]


def test_unknown_accrual_type_is_reported(seeded):
    def add_unknown_type(responses):
        responses[OZON_ACCRUALS]["posting_accruals"][0]["accruals"].append(
            {
                "accrual_date": "2026-12-05",
                "type_id": 777,
                "sku": 1570000001,
                "quantity": 2,
                "accrued": {"amount": "-10.00", "currency": "RUB"},
            }
        )

    run = run_sync(seeded, "ozon", transport=changed("ozon", add_unknown_type))

    assert (run["failed"], run["status"]) == (1, "partial")
    assert totals(seeded) == (6900, 4000, 1290, 1610, 23.33)
    assert "777" in last_raw(seeded, "finance", f"{OZON_A}:1570000001:type-777")["error"]


def test_cancelled_posting_leaves_reports_and_frees_stock(seeded):
    def cancel(responses):
        responses[OZON_POSTINGS]["postings"][0]["status"] = "cancelled"

    run = run_sync(seeded, "ozon", transport=changed("ozon", cancel))

    assert run["updated"] == 1
    # Продажа WB теперь списывает самую раннюю партию: 800 вместо 1000.
    # Расходы отменённой продажи остаются, пока площадка не сторнирует начисления.
    assert totals(seeded) == (3900, 2000, 1290, 610, 15.64)
    assert reports.dashboard(seeded)["stock"]["value"] == 4800 * RUB
    assert len(reports.list_sales(seeded)) == 2


def test_remapped_listing_moves_sale_and_recalculates_both_products(seeded):
    # Карточку Ozon по ошибке привязали к товару А, привязку исправили на товар Б.
    seeded.execute(
        "UPDATE product_listings SET product_id = ? WHERE external_id = '1570000001'", (B,)
    )

    run = run_sync(seeded, "ozon")

    assert (run["updated"], run["failed"]) == (1, 0)
    by_product = {p["product_id"]: p for p in reports.dashboard(seeded)["by_product"]}
    assert (by_product[A]["revenue"], by_product[A]["cogs"]) == (1500 * RUB, 800 * RUB)
    assert (by_product[B]["cogs"], by_product[B]["expenses"]) == (2400 * RUB, 990 * RUB)
    stock = {p["product_id"]: p["value"] for p in reports.stock(seeded)["products"]}
    assert stock == {A: 3000 * RUB, B: 600 * RUB}


def test_record_that_would_oversell_is_not_applied(seeded):
    def oversell(responses):
        responses[OZON_POSTINGS]["postings"][1]["products"][0]["quantity"] = 6

    run = run_sync(seeded, "ozon", transport=changed("ozon", oversell))

    assert (run["updated"], run["failed"], run["status"]) == (0, 1, "partial")
    assert totals(seeded) == (6900, 4000, 1290, 1610, 23.33)
    raw = last_raw(seeded, "sale", f"{OZON_B}:1570000002")
    assert raw["status"] == "error"
    assert "доступно 5" in raw["error"]


def test_failed_record_is_retried_and_applied_when_it_becomes_valid(seeded):
    def oversell(responses):
        responses[OZON_POSTINGS]["postings"][1]["products"][0]["quantity"] = 6

    run_sync(seeded, "ozon", transport=changed("ozon", oversell))
    operations.add_purchase(
        seeded, date="2026-12-02", product_id=B, quantity=1, unit_cost=600 * RUB
    )

    run = run_sync(seeded, "ozon", transport=changed("ozon", oversell))

    assert (run["updated"], run["failed"], run["status"]) == (1, 0, "ok")
    assert last_raw(seeded, "sale", f"{OZON_B}:1570000002")["status"] == "ok"


def test_wb_return_row_becomes_a_return(seeded):
    def add_return(responses):
        row = copy.deepcopy(responses[WB_SALES][0])
        row.update(saleID="R9900000002", date="2026-12-08T10:00:00")
        responses[WB_SALES].append(row)

    run = run_sync(seeded, "wb", transport=changed("wb", add_return))

    assert run["inserted"] == 1
    assert totals(seeded) == (5400, 3000, 1290, 1110, 20.56)
    assert [(r["date"], r["marketplace_code"]) for r in reports.list_returns(seeded)] == [
        ("2026-12-08", "wb")
    ]


def test_ozon_return_is_linked_to_its_posting(seeded):
    def add_return(responses):
        responses[OZON_RETURNS]["returns"].append(
            {
                "id": 1000015552,
                "posting_number": OZON_A,
                "type": "PartialReturn",
                "product": {"sku": 1570000001, "offer_id": "SKU-A", "quantity": 1},
                "logistic": {"return_date": "2026-12-08T06:15:48.998Z"},
            }
        )

    run_sync(seeded, "ozon", transport=changed("ozon", add_return))

    assert totals(seeded) == (5400, 3000, 1290, 1110, 20.56)
    detail = reports.sale_detail(
        seeded,
        seeded.execute("SELECT id FROM sales WHERE external_id LIKE ?", (f"{OZON_A}%",)).fetchone()[
            "id"
        ],
    )
    assert detail["returned_quantity"] == 1


def test_return_moved_to_another_sale_recalculates_both_products(seeded):
    def ozon_return(posting_number, sku):
        def add_return(responses):
            responses[OZON_RETURNS]["returns"].append(
                {
                    "id": 1000015552,
                    "posting_number": posting_number,
                    "type": "PartialReturn",
                    "product": {"sku": sku, "offer_id": "SKU", "quantity": 1},
                    "logistic": {"return_date": "2026-12-08T06:15:48.998Z"},
                }
            )

        return changed("ozon", add_return)

    run_sync(seeded, "ozon", transport=ozon_return(OZON_A, 1570000001))

    # Площадка исправила возврат: он относится к продаже товара Б, а не А.
    run = run_sync(seeded, "ozon", transport=ozon_return(OZON_B, 1570000002))

    assert (run["updated"], run["failed"]) == (1, 0)
    assert totals(seeded) == (5700, 3400, 1290, 1010, 17.72)
    stock = {p["product_id"]: p["value"] for p in reports.stock(seeded)["products"]}
    assert stock == {A: 1000 * RUB, B: 2400 * RUB}


def test_sale_deleted_by_hand_comes_back_with_its_expenses(seeded):
    sale_id = seeded.execute("SELECT id FROM sales WHERE source = 'wb'").fetchone()["id"]
    operations.delete_sale(seeded, sale_id)

    run = run_sync(seeded, "wb")

    assert run["inserted"] == 4  # продажа и три вида расходов
    assert totals(seeded) == (6900, 4000, 1290, 1610, 23.33)


def test_reset_restores_reference_data_after_manual_changes(seeded):
    operations.add_sale(
        seeded, date="2026-12-08", product_id=B, marketplace_id=2, quantity=1, unit_price=9 * RUB
    )
    run_sync(seeded, "wb", scenario="correction")

    seed.reset(seeded)

    assert totals(seeded) == (6900, 4000, 1290, 1610, 23.33)
    assert seeded.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 3
    assert seeded.execute("SELECT COUNT(*) FROM sync_runs").fetchone()[0] == 2


def test_unknown_source_or_scenario_is_rejected(seeded):
    with pytest.raises(operations.OperationError):
        run_sync(seeded, "amazon")
    with pytest.raises(operations.OperationError):
        run_sync(seeded, "wb", scenario="nope")
