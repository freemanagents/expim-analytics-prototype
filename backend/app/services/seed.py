"""Сброс демо-базы к данным из ТЗ.

Каталог и поступления читаются из seed/*.json, продажи и расходы приходят тем же путём,
что и в жизни, — через синхронизацию с (имитируемыми) API площадок. Файлы можно править
и проверять систему на своих данных: сброс перечитывает их заново.
"""

import json
import sqlite3
from pathlib import Path

from app.db import write_tx
from app.integrations.base import to_kopecks
from app.integrations.sync import ADAPTERS, run_sync
from app.services.operations import OperationError, add_purchase

SEED_DIR = Path(__file__).parent.parent / "seed"

# Порядок важен: сначала зависимые таблицы.
_DATA_TABLES = (
    "cost_movements",
    "finance_operations",
    "returns",
    "sales",
    "purchase_lots",
    "product_listings",
    "products",
    "raw_events",
    "sync_runs",
)


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        raise OperationError(f"Не удалось прочитать {path.name}: {err}") from err


def reset(conn: sqlite3.Connection, seed_dir: Path = SEED_DIR) -> None:
    """Очищает базу и наполняет её заново. Всё в одной транзакции: при ошибке в файлах
    база остаётся прежней."""
    catalog = _read(seed_dir / "catalog.json")
    purchases = _read(seed_dir / "purchases.json")

    with write_tx(conn):
        for table in _DATA_TABLES:
            conn.execute(f"DELETE FROM {table}")
        try:
            product_ids = _load_catalog(conn, catalog)
            for number, purchase in enumerate(purchases["purchases"], start=1):
                if purchase["sku"] not in product_ids:
                    raise OperationError(f"purchases.json: неизвестный товар {purchase['sku']}")
                add_purchase(
                    conn,
                    date=purchase["date"],
                    product_id=product_ids[purchase["sku"]],
                    quantity=int(purchase["quantity"]),
                    unit_cost=to_kopecks(purchase["unit_cost_rub"]),
                    source="seed",
                    external_id=f"seed-{number}",
                )
        except (KeyError, TypeError, ValueError, ArithmeticError, sqlite3.IntegrityError) as err:
            raise OperationError(
                f"Ошибка в файлах наполнения: {type(err).__name__}: {err}"
            ) from err
        for source in ADAPTERS:
            run_sync(conn, source)


def _load_catalog(conn: sqlite3.Connection, catalog: dict) -> dict[str, int]:
    marketplaces = {
        row["code"]: row["id"] for row in conn.execute("SELECT id, code FROM marketplaces")
    }
    product_ids: dict[str, int] = {}
    for product in catalog["products"]:
        product_id = conn.execute(
            "INSERT INTO products (sku, name) VALUES (?, ?)", (product["sku"], product["name"])
        ).lastrowid
        product_ids[product["sku"]] = product_id
        for code, external_id in product.get("listings", {}).items():
            conn.execute(
                """
                INSERT INTO product_listings (product_id, marketplace_id, external_id)
                VALUES (?, ?, ?)
                """,
                (product_id, marketplaces[code], str(external_id)),
            )
    return product_ids
