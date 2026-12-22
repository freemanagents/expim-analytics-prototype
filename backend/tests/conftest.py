"""Общие фикстуры: временная база и данные из ТЗ."""

from types import SimpleNamespace

import pytest

from app.db import connect, init_db
from app.services import operations

RUB = 100
A, B = 1, 2  # товары
OZON, WB = 1, 2  # площадки (заданы в schema.sql)


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "test.db"
    init_db(path)
    connection = connect(path)
    connection.execute(
        "INSERT INTO products (id, sku, name) VALUES (?, ?, ?), (?, ?, ?)",
        (A, "SKU-A", "Товар А", B, "SKU-B", "Товар Б"),
    )
    yield connection
    connection.close()


@pytest.fixture
def tz(conn):
    """Три таблицы тестовых данных из ТЗ: поступления, продажи, расходы."""
    lots = [
        operations.add_purchase(
            conn, date="2026-12-01", product_id=A, quantity=1, unit_cost=800 * RUB
        ),
        operations.add_purchase(
            conn, date="2026-12-03", product_id=A, quantity=3, unit_cost=1000 * RUB
        ),
        operations.add_purchase(
            conn, date="2026-12-04", product_id=B, quantity=5, unit_cost=600 * RUB
        ),
    ]
    sales = [
        operations.add_sale(
            conn,
            date="2026-12-05",
            product_id=A,
            marketplace_id=OZON,
            quantity=2,
            unit_price=1500 * RUB,
            expenses={"commission": 300 * RUB, "logistics": 100 * RUB, "advertising": 150 * RUB},
        ),
        operations.add_sale(
            conn,
            date="2026-12-06",
            product_id=A,
            marketplace_id=WB,
            quantity=1,
            unit_price=1500 * RUB,
            expenses={"commission": 150 * RUB, "logistics": 50 * RUB, "advertising": 100 * RUB},
        ),
        operations.add_sale(
            conn,
            date="2026-12-07",
            product_id=B,
            marketplace_id=OZON,
            quantity=2,
            unit_price=1200 * RUB,
            expenses={"commission": 240 * RUB, "logistics": 120 * RUB, "advertising": 80 * RUB},
        ),
    ]
    return SimpleNamespace(lots=lots, sales=sales, ozon_a=sales[0], wb_a=sales[1], ozon_b=sales[2])
