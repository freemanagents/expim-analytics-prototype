"""Загрузка данных площадки: сырой слой → идемпотентное применение → пересчёт FIFO.

Правила:
* Запись опознаётся по паре (площадка, внешний ключ). Повторная загрузка той же записи
  ничего не меняет; запись с другим содержимым обновляет операцию — так подхватываются
  правки площадки за прошлый период.
* Каждая запись применяется в своей точке сохранения. Если её применить нельзя
  (неизвестный товар, не хватает остатка, неизвестный вид начисления), откатывается
  только она: остальные загружаются, а эта остаётся в сыром слое с причиной и попадает
  в счётчик ошибок запуска.
* После изменения продажи или возврата себестоимость товара пересчитывается целиком,
  поэтому правка задним числом переоценивает и более поздние продажи.
"""

import hashlib
import json
import sqlite3
from collections import Counter

from app.db import write_tx
from app.domain.fifo import InsufficientStock, InvalidReturn
from app.integrations.base import (
    FinanceRecord,
    MarketplaceAdapter,
    Record,
    RejectedRecord,
    ReturnRecord,
    SaleRecord,
    Transport,
)
from app.integrations.ozon import OzonAdapter
from app.integrations.transport import BASE_SCENARIO, StaticTransport, load_scenario
from app.integrations.wb import WildberriesAdapter
from app.services.operations import OperationError, describe_shortage
from app.services.recalc import recalc_product

ADAPTERS: dict[str, MarketplaceAdapter] = {
    adapter.source: adapter for adapter in (OzonAdapter(), WildberriesAdapter())
}


class RecordRejected(Exception):
    """Запись площадки нельзя применить. Текст попадает в сырой слой и в журнал."""


def run_sync(
    conn: sqlite3.Connection,
    source: str,
    scenario: str = BASE_SCENARIO,
    transport: Transport | None = None,
) -> dict:
    """Один запуск синхронизации площадки. Возвращает строку журнала sync_runs."""
    adapter = ADAPTERS.get(source)
    if adapter is None:
        raise OperationError(f"Неизвестная площадка: {source}")
    if transport is None:
        try:
            transport = StaticTransport(load_scenario(source, scenario))
        except ValueError as err:
            raise OperationError(str(err)) from err

    # Сеть — до транзакции: блокировка записи не держится, пока отвечает площадка.
    try:
        records = adapter.fetch(transport)
    except (KeyError, TypeError, ValueError, ArithmeticError) as err:
        raise OperationError(
            f"Ответ площадки {source} не разобран: {type(err).__name__}: {err}"
        ) from err

    with write_tx(conn):
        marketplace_id = conn.execute(
            "SELECT id FROM marketplaces WHERE code = ?", (source,)
        ).fetchone()["id"]
        run_id = conn.execute(
            "INSERT INTO sync_runs (source, scenario) VALUES (?, ?)", (source, scenario)
        ).lastrowid

        counters: Counter[str] = Counter()
        for record in records:
            counters[_process(conn, run_id, source, marketplace_id, record)] += 1

        conn.execute(
            """
            UPDATE sync_runs
            SET finished_at = CURRENT_TIMESTAMP, status = ?, fetched = ?,
                inserted = ?, updated = ?, unchanged = ?, failed = ?
            WHERE id = ?
            """,
            (
                "partial" if counters["failed"] else "ok",
                len(records),
                counters["inserted"],
                counters["updated"],
                counters["unchanged"],
                counters["failed"],
                run_id,
            ),
        )
        return dict(conn.execute("SELECT * FROM sync_runs WHERE id = ?", (run_id,)).fetchone())


def list_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute("SELECT * FROM sync_runs ORDER BY id DESC LIMIT ?", (limit,))
    return [dict(row) for row in rows]


def list_errors(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    """Записи, которые сейчас не применены: последняя версия записи — с ошибкой."""
    rows = conn.execute(
        """
        SELECT e.id, e.sync_run_id, e.source, e.event_type, e.external_id, e.error, e.received_at
        FROM raw_events e
        WHERE e.status = 'error'
          AND e.id = (
              SELECT MAX(last.id) FROM raw_events last
              WHERE last.source = e.source
                AND last.event_type = e.event_type
                AND last.external_id = e.external_id
          )
        ORDER BY e.id DESC
        LIMIT ?
        """,
        (limit,),
    )
    return [dict(row) for row in rows]


def _process(
    conn: sqlite3.Connection, run_id: int, source: str, marketplace_id: int, record: Record
) -> str:
    """Применяет одну запись и фиксирует её в сыром слое. Возвращает исход для счётчика."""
    error = None
    try:
        with write_tx(conn):  # точка сохранения: неудачная запись откатывается одна
            if isinstance(record, RejectedRecord):
                raise RecordRejected(record.reason)
            if isinstance(record, SaleRecord):
                outcome = _apply_sale(conn, source, marketplace_id, record)
            elif isinstance(record, ReturnRecord):
                outcome = _apply_return(conn, source, record)
            else:
                outcome = _apply_finance(conn, source, marketplace_id, record)
    except RecordRejected as err:
        outcome, error = "failed", str(err)

    _log_raw(conn, run_id, source, record, error)
    return outcome


def _log_raw(
    conn: sqlite3.Connection, run_id: int, source: str, record: Record, error: str | None
) -> None:
    """Добавляет версию записи в сырой слой, если изменилось содержимое или исход."""
    payload = json.dumps(record.payload, ensure_ascii=False, sort_keys=True)
    payload_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    status = "error" if error else "ok"
    last = conn.execute(
        """
        SELECT payload_hash, status, error FROM raw_events
        WHERE source = ? AND event_type = ? AND external_id = ?
        ORDER BY id DESC LIMIT 1
        """,
        (source, record.event_type, record.external_id),
    ).fetchone()
    if last and (last["payload_hash"], last["status"], last["error"]) == (
        payload_hash,
        status,
        error,
    ):
        return
    conn.execute(
        """
        INSERT INTO raw_events
            (sync_run_id, source, event_type, external_id, payload, payload_hash, status, error)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            source,
            record.event_type,
            record.external_id,
            payload,
            payload_hash,
            status,
            error,
        ),
    )


def _recalc(conn: sqlite3.Connection, product_ids: set[int], sale_id: int | None = None) -> None:
    try:
        for product_id in sorted(product_ids):
            recalc_product(conn, product_id)
    except InsufficientStock as err:
        raise RecordRejected(describe_shortage(err, sale_id)) from err
    except InvalidReturn as err:
        raise RecordRejected(f"Возврат невозможен: {err.reason}") from err


def _find_sale(conn: sqlite3.Connection, source: str, external_id: str) -> sqlite3.Row:
    sale = conn.execute(
        "SELECT * FROM sales WHERE source = ? AND external_id = ?", (source, external_id)
    ).fetchone()
    if sale is None:
        raise RecordRejected(f"Продажа {external_id} не загружена")
    return sale


def _apply_sale(
    conn: sqlite3.Connection, source: str, marketplace_id: int, record: SaleRecord
) -> str:
    listing = conn.execute(
        "SELECT id, product_id FROM product_listings WHERE marketplace_id = ? AND external_id = ?",
        (marketplace_id, record.listing_external_id),
    ).fetchone()
    if listing is None:
        raise RecordRejected(
            f"Неизвестный идентификатор товара на площадке: {record.listing_external_id}. "
            "Добавьте карточку в каталог и повторите синхронизацию."
        )
    if record.quantity <= 0 or record.unit_price < 0:
        raise RecordRejected("Некорректное количество или цена")

    new = {
        "product_id": listing["product_id"],
        "listing_id": listing["id"],
        "sold_at": record.date,
        "quantity": record.quantity,
        "unit_price": record.unit_price,
        "status": "cancelled" if record.cancelled else "active",
    }
    existing = conn.execute(
        "SELECT * FROM sales WHERE source = ? AND external_id = ?", (source, record.external_id)
    ).fetchone()

    if existing is None:
        sale_id = conn.execute(
            """
            INSERT INTO sales
                (product_id, marketplace_id, listing_id, sold_at, quantity, unit_price,
                 status, source, external_id)
            VALUES (:product_id, :marketplace_id, :listing_id, :sold_at, :quantity, :unit_price,
                    :status, :source, :external_id)
            """,
            {
                **new,
                "marketplace_id": marketplace_id,
                "source": source,
                "external_id": record.external_id,
            },
        ).lastrowid
        _recalc(conn, {new["product_id"]}, sale_id)
        return "inserted"

    if all(existing[field] == value for field, value in new.items()):
        return "unchanged"

    conn.execute(
        """
        UPDATE sales
        SET product_id = :product_id, listing_id = :listing_id, sold_at = :sold_at,
            quantity = :quantity, unit_price = :unit_price, status = :status
        WHERE id = :id
        """,
        {**new, "id": existing["id"]},
    )
    # Расходы продажи следуют за ней: та же дата и тот же товар.
    conn.execute(
        "UPDATE finance_operations SET occurred_at = ?, product_id = ? WHERE sale_id = ?",
        (new["sold_at"], new["product_id"], existing["id"]),
    )
    # Если запись сменила товар, пересчитываются оба: и прежний, и новый.
    _recalc(conn, {existing["product_id"], new["product_id"]}, existing["id"])
    return "updated"


def _apply_return(conn: sqlite3.Connection, source: str, record: ReturnRecord) -> str:
    sale = _find_sale(conn, source, record.sale_external_id)
    if record.quantity <= 0:
        raise RecordRejected("Некорректное количество")
    new = {"sale_id": sale["id"], "returned_at": record.date, "quantity": record.quantity}
    existing = conn.execute(
        "SELECT * FROM returns WHERE source = ? AND external_id = ?", (source, record.external_id)
    ).fetchone()
    affected = {sale["product_id"]}

    if existing is None:
        conn.execute(
            """
            INSERT INTO returns (sale_id, returned_at, quantity, source, external_id)
            VALUES (:sale_id, :returned_at, :quantity, :source, :external_id)
            """,
            {**new, "source": source, "external_id": record.external_id},
        )
        outcome = "inserted"
    elif all(existing[field] == value for field, value in new.items()):
        return "unchanged"
    else:
        conn.execute(
            """
            UPDATE returns SET sale_id = :sale_id, returned_at = :returned_at, quantity = :quantity
            WHERE id = :id
            """,
            {**new, "id": existing["id"]},
        )
        # Возврат мог перейти к продаже другого товара — тогда пересчитываются оба.
        previous_sale = conn.execute(
            "SELECT product_id FROM sales WHERE id = ?", (existing["sale_id"],)
        ).fetchone()
        affected.add(previous_sale["product_id"])
        outcome = "updated"
    _recalc(conn, affected)
    return outcome


def _apply_finance(
    conn: sqlite3.Connection, source: str, marketplace_id: int, record: FinanceRecord
) -> str:
    sale = _find_sale(conn, source, record.sale_external_id)
    if record.amount < 0:
        raise RecordRejected("Расход с обратным знаком: ожидалось удержание, пришло начисление")
    new = {
        "op_type": record.op_type,
        "amount": record.amount,
        # По условию ТЗ расходы относятся к продаже, поэтому датируются её днём.
        "occurred_at": sale["sold_at"],
        "marketplace_id": marketplace_id,
        "product_id": sale["product_id"],
        "sale_id": sale["id"],
    }
    existing = conn.execute(
        "SELECT * FROM finance_operations WHERE source = ? AND external_id = ?",
        (source, record.external_id),
    ).fetchone()

    if existing is None:
        conn.execute(
            """
            INSERT INTO finance_operations
                (op_type, amount, occurred_at, marketplace_id, product_id, sale_id,
                 source, external_id)
            VALUES (:op_type, :amount, :occurred_at, :marketplace_id, :product_id, :sale_id,
                    :source, :external_id)
            """,
            {**new, "source": source, "external_id": record.external_id},
        )
        return "inserted"
    if all(existing[field] == value for field, value in new.items()):
        return "unchanged"
    conn.execute(
        """
        UPDATE finance_operations
        SET op_type = :op_type, amount = :amount, occurred_at = :occurred_at,
            marketplace_id = :marketplace_id, product_id = :product_id, sale_id = :sale_id
        WHERE id = :id
        """,
        {**new, "id": existing["id"]},
    )
    return "updated"
