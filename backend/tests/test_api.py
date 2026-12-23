"""HTTP-API: контракт, который использует интерфейс."""

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import create_app
from tests.conftest import RUB


@pytest.fixture
def static_dir(tmp_path):
    root = tmp_path / "static"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<html>приложение</html>", encoding="utf-8")
    (root / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    return root


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "data" / "api.db"


@pytest.fixture
def client(db_path, static_dir):
    with TestClient(create_app(db_path=db_path, static_dir=static_dir)) as test_client:
        yield test_client


def total(client, **params):
    body = client.get("/api/dashboard", params=params).json()["total"]
    return (
        body["revenue"] // RUB,
        body["cogs"] // RUB,
        body["expenses"] // RUB,
        body["profit"] // RUB,
        body["margin_pct"],
    )


def sale_id(client, marketplace_code, product):
    return next(
        s["id"]
        for s in client.get("/api/sales").json()
        if s["marketplace_code"] == marketplace_code and s["product"] == product
    )


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_empty_database_is_seeded_with_task_data(client):
    assert total(client) == (6900, 4000, 1290, 1610, 23.33)


def test_meta_describes_catalog_and_date_range(client):
    meta = client.get("/api/meta").json()

    assert [p["name"] for p in meta["products"]] == ["Товар А", "Товар Б"]
    assert [m["code"] for m in meta["marketplaces"]] == ["ozon", "wb"]
    assert [t["code"] for t in meta["expense_types"]] == ["commission", "logistics", "advertising"]
    assert meta["date_range"] == {"min": "2026-12-01", "max": "2026-12-07"}
    assert meta["scenarios"] == ["base", "correction"]


def test_dashboard_period_filter(client):
    assert total(client, **{"from": "2026-12-06", "to": "2026-12-07"}) == (
        3900,
        2200,
        740,
        960,
        24.62,
    )


def test_stock_is_reported_as_of_period_end(client):
    stock = client.get("/api/dashboard", params={"to": "2026-12-04"}).json()["stock"]

    assert (stock["as_of"], stock["quantity"], stock["value"]) == ("2026-12-04", 9, 6800 * RUB)
    assert client.get("/api/stock", params={"as_of": "2026-12-05"}).json()["value"] == 5000 * RUB


def test_bad_period_is_rejected(client):
    assert client.get("/api/dashboard", params={"from": "вчера"}).status_code == 422
    response = client.get("/api/dashboard", params={"from": "2026-12-07", "to": "2026-12-01"})
    assert response.status_code == 422
    assert "раньше" in response.json()["detail"]


def test_adding_sale_recalculates_dashboard(client):
    response = client.post(
        "/api/sales",
        json={
            "date": "2026-12-08",
            "product_id": 2,
            "marketplace_id": 1,
            "quantity": 1,
            "unit_price": 1300 * RUB,
            "expenses": {"commission": 130 * RUB},
        },
    )

    assert response.status_code == 201
    assert total(client) == (8200, 4600, 1420, 2180, 26.59)


def test_sale_above_stock_is_rejected_with_readable_message(client):
    response = client.post(
        "/api/sales",
        json={
            "date": "2026-12-08",
            "product_id": 2,
            "marketplace_id": 2,
            "quantity": 4,
            "unit_price": 1000 * RUB,
        },
    )

    assert response.status_code == 422
    assert "доступно 3" in response.json()["detail"]
    assert total(client) == (6900, 4000, 1290, 1610, 23.33)


def test_backdated_purchase_reprices_sales(client):
    response = client.post(
        "/api/purchases",
        json={"date": "2026-11-30", "product_id": 1, "quantity": 1, "unit_cost": 500 * RUB},
    )

    assert response.status_code == 201
    assert total(client) == (6900, 3500, 1290, 2110, 30.58)
    detail = client.get(f"/api/sales/{sale_id(client, 'ozon', 'Товар А')}").json()
    assert detail["cogs"] == 1300 * RUB


def test_purchase_can_create_new_product(client):
    response = client.post(
        "/api/purchases",
        json={
            "date": "2026-12-08",
            "new_product_name": "Товар В",
            "quantity": 2,
            "unit_cost": 300 * RUB,
        },
    )

    assert response.status_code == 201
    assert "Товар В" in [p["name"] for p in client.get("/api/meta").json()["products"]]
    assert client.get("/api/stock").json()["value"] == 3400 * RUB


@pytest.mark.parametrize(
    "payload",
    [
        {"date": "2026-12-08", "quantity": 1, "unit_cost": 100},
        {
            "date": "2026-12-08",
            "quantity": 1,
            "unit_cost": 100,
            "product_id": 1,
            "new_product_name": "Товар В",
        },
        {"date": "2026-12-08", "quantity": 0, "unit_cost": 100, "product_id": 1},
        {"date": "2026-12-08", "quantity": 1, "unit_cost": -5, "product_id": 1},
        {"date": "1812-12-08", "quantity": 1, "unit_cost": 100, "product_id": 1},
    ],
)
def test_invalid_purchase_is_rejected(client, payload):
    response = client.post("/api/purchases", json=payload)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_return_and_its_deletion(client):
    created = client.post(
        "/api/returns",
        json={"sale_id": sale_id(client, "ozon", "Товар А"), "date": "2026-12-08", "quantity": 1},
    )

    assert created.status_code == 201
    assert total(client) == (5400, 3000, 1290, 1110, 20.56)
    assert [r["quantity"] for r in client.get("/api/returns").json()] == [1]

    assert client.delete(f"/api/returns/{created.json()['id']}").status_code == 204
    assert total(client) == (6900, 4000, 1290, 1610, 23.33)


def test_deleting_sale_and_missing_sale(client):
    target = sale_id(client, "wb", "Товар А")

    assert client.delete(f"/api/sales/{target}").status_code == 204
    assert total(client)[0] == 5400
    assert client.delete(f"/api/sales/{target}").status_code == 404
    assert client.get(f"/api/sales/{target}").status_code == 404


def test_deleting_purchase_that_sales_need_is_rejected(client):
    lot = next(p for p in client.get("/api/purchases").json() if p["date"] == "2026-12-04")

    response = client.delete(f"/api/purchases/{lot['id']}")

    assert response.status_code == 422
    assert "не хватит товара" in response.json()["detail"]


def test_lists_accept_filters(client):
    sales = client.get("/api/sales", params={"marketplace_id": 1, "from": "2026-12-06"}).json()
    purchases = client.get("/api/purchases", params={"product_id": 1}).json()

    assert [s["date"] for s in sales] == ["2026-12-07"]
    assert [p["date"] for p in purchases] == ["2026-12-03", "2026-12-01"]


@pytest.mark.parametrize("metric", ["revenue", "cogs", "expenses", "profit", "stock_value"])
def test_breakdown_rows_sum_to_dashboard_figure(client, metric):
    dashboard = client.get("/api/dashboard").json()
    expected = (
        dashboard["stock"]["value"] if metric == "stock_value" else dashboard["total"][metric]
    )

    body = client.get(f"/api/metrics/{metric}/breakdown").json()

    assert body["total"] == expected == sum(row["amount"] for row in body["rows"])


def test_breakdown_filters_by_marketplace_and_expense_type(client):
    body = client.get(
        "/api/metrics/expenses/breakdown", params={"marketplace_id": 1, "op_type": "commission"}
    ).json()

    assert body["total"] == 540 * RUB
    assert {row["op_type"] for row in body["rows"]} == {"commission"}


def test_unknown_metric_is_not_found(client):
    assert client.get("/api/metrics/ebitda/breakdown").status_code == 404


def test_sync_scenario_and_journal(client):
    run = client.post("/api/sync/wb", params={"scenario": "correction"}).json()

    assert (run["updated"], run["failed"], run["status"]) == (1, 0, "ok")
    assert total(client) == (6900, 4000, 1320, 1580, 22.9)
    journal = client.get("/api/sync/runs").json()
    assert journal["runs"][0]["scenario"] == "correction"
    assert journal["errors"] == []
    assert client.post("/api/sync/amazon").status_code == 422


def test_reset_restores_task_data(client):
    client.post("/api/sync/wb", params={"scenario": "correction"})
    client.post(
        "/api/purchases",
        json={"date": "2026-11-30", "product_id": 1, "quantity": 1, "unit_cost": 500 * RUB},
    )

    assert client.post("/api/admin/reset").status_code == 200
    assert total(client) == (6900, 4000, 1290, 1610, 23.33)


def test_operations_limit_protects_public_demo(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_OPERATIONS", 6)

    response = client.post(
        "/api/purchases",
        json={"date": "2026-12-08", "product_id": 1, "quantity": 1, "unit_cost": 100},
    )

    assert response.status_code == 422
    assert "Сбросьте" in response.json()["detail"]


def test_existing_database_is_not_reseeded_on_restart(db_path, static_dir):
    purchase = {"date": "2026-11-30", "product_id": 1, "quantity": 1, "unit_cost": 500 * RUB}
    with TestClient(create_app(db_path=db_path, static_dir=static_dir)) as first:
        first.post("/api/purchases", json=purchase)

    with TestClient(create_app(db_path=db_path, static_dir=static_dir)) as second:
        assert total(second) == (6900, 3500, 1290, 2110, 30.58)


def test_frontend_routes_fall_back_to_index(client):
    assert "приложение" in client.get("/operations").text
    assert "приложение" in client.get("/").text
    assert client.get("/assets/app.js").text == "console.log(1)"
    assert client.get("/assets/missing.js").status_code == 404


def test_unknown_api_path_is_json_404_not_index(client):
    response = client.get("/api/nope")

    assert response.status_code == 404
    assert "приложение" not in response.text


# ---------- Защита открытого демо ----------


def test_huge_operation_total_is_rejected(client):
    # Без предела сумма по операциям переполнила бы 64-битное целое в SUM,
    # и отчёты перестали бы открываться.
    response = client.post(
        "/api/purchases",
        json={
            "date": "2026-12-08",
            "product_id": 1,
            "quantity": 1_000_000,
            "unit_cost": 100_000_000_00,
        },
    )

    assert response.status_code == 422
    assert "1 млрд" in response.json()["detail"]


def test_products_count_towards_the_limit(client, monkeypatch):
    # Иначе цикл «поступление с новым товаром → удаление» раздувал бы каталог без предела.
    monkeypatch.setattr(config, "MAX_OPERATIONS", 9)  # в базе 3 партии, 3 продажи, 2 товара
    new_product = {
        "date": "2026-12-08",
        "new_product_name": "Товар В",
        "quantity": 1,
        "unit_cost": 100,
    }
    lot_id = client.post("/api/purchases", json=new_product).json()["id"]
    client.delete(f"/api/purchases/{lot_id}")

    response = client.post("/api/purchases", json={**new_product, "new_product_name": "Товар Г"})

    assert response.status_code == 422


def test_sync_runs_are_limited(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_SYNC_RUNS", 2)  # два запуска сделало наполнение

    response = client.post("/api/sync/wb")

    assert response.status_code == 422
    assert "Сбросьте" in response.json()["detail"]


def test_cross_site_write_is_blocked(client):
    blocked = client.post("/api/admin/reset", headers={"Sec-Fetch-Site": "cross-site"})
    foreign = client.post("/api/admin/reset", headers={"Origin": "https://evil.example"})
    same_origin = client.post(
        "/api/admin/reset",
        headers={"Sec-Fetch-Site": "same-origin", "Origin": "http://testserver"},
    )

    assert (blocked.status_code, foreign.status_code, same_origin.status_code) == (403, 403, 200)


def test_cross_site_read_is_allowed(client):
    assert client.get("/api/health", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200


def test_head_request_for_a_page_is_answered(client):
    assert client.head("/").status_code == 200
    assert client.head("/operations").status_code == 200


def test_path_with_null_byte_is_not_a_server_error(client):
    assert client.get("/%00").status_code == 404
    assert client.get("/assets/a%00b.js").status_code == 404
