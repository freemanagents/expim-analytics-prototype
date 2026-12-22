"""Маршруты API. Контракт описан в docs/api.md."""

import datetime as dt
import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app import config
from app.api.schemas import MAX_DATE, MIN_DATE, PurchaseIn, ReturnIn, SaleIn
from app.db import connect
from app.integrations import sync
from app.integrations.transport import BASE_SCENARIO, available_scenarios
from app.services import operations, reports, seed
from app.services.operations import OperationError

router = APIRouter(prefix="/api")


def get_conn(request: Request) -> Iterator[sqlite3.Connection]:
    """Соединение на запрос: читатели не мешают друг другу (WAL), запись идёт по очереди."""
    conn = connect(request.app.state.db_path)
    try:
        yield conn
    finally:
        conn.close()


Conn = Annotated[sqlite3.Connection, Depends(get_conn)]
DateQuery = dt.date | None


class Period:
    """Общий фильтр периода: ?from=ГГГГ-ММ-ДД&to=ГГГГ-ММ-ДД, обе границы включительно."""

    def __init__(
        self,
        date_from: Annotated[DateQuery, Query(alias="from", ge=MIN_DATE, le=MAX_DATE)] = None,
        date_to: Annotated[DateQuery, Query(alias="to", ge=MIN_DATE, le=MAX_DATE)] = None,
    ):
        if date_from and date_to and date_to < date_from:
            raise OperationError("Конец периода раньше начала")
        self.date_from = date_from.isoformat() if date_from else None
        self.date_to = date_to.isoformat() if date_to else None


PeriodQuery = Annotated[Period, Depends()]


def _check_capacity(conn: sqlite3.Connection) -> None:
    count = conn.execute(
        """
        SELECT (SELECT COUNT(*) FROM purchase_lots)
             + (SELECT COUNT(*) FROM sales)
             + (SELECT COUNT(*) FROM returns)
             + (SELECT COUNT(*) FROM products)
        """
    ).fetchone()[0]
    if count >= config.MAX_OPERATIONS:
        raise OperationError(
            f"В демо-версии не больше {config.MAX_OPERATIONS} операций. "
            "Сбросьте демо-данные на вкладке «Интеграции»."
        )


# ---------- Справочники ----------


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/meta")
def meta(conn: Conn) -> dict:
    date_range = conn.execute(
        """
        SELECT MIN(d) AS min, MAX(d) AS max FROM (
            SELECT purchased_at AS d FROM purchase_lots
            UNION ALL SELECT sold_at FROM sales WHERE status = 'active'
            UNION ALL SELECT returned_at FROM returns WHERE status = 'active'
        )
        """
    ).fetchone()
    return {
        "products": [
            dict(row) for row in conn.execute("SELECT id, sku, name FROM products ORDER BY name")
        ],
        "marketplaces": [
            dict(row) for row in conn.execute("SELECT id, code, name FROM marketplaces ORDER BY id")
        ],
        "expense_types": [
            dict(row)
            for row in conn.execute(
                "SELECT code, name FROM finance_op_types WHERE kind = 'expense' ORDER BY sort_order"
            )
        ],
        "date_range": dict(date_range),
        "scenarios": available_scenarios(),
    }


# ---------- Отчёты ----------


@router.get("/dashboard")
def dashboard(conn: Conn, period: PeriodQuery) -> dict:
    return reports.dashboard(conn, period.date_from, period.date_to)


@router.get("/metrics/{metric}/breakdown")
def metric_breakdown(
    metric: str,
    conn: Conn,
    period: PeriodQuery,
    product_id: int | None = None,
    marketplace_id: int | None = None,
    op_type: str | None = None,
) -> dict:
    if metric not in reports.METRICS:
        raise HTTPException(status_code=404, detail="Неизвестный показатель")
    return reports.breakdown(
        conn,
        metric,
        date_from=period.date_from,
        date_to=period.date_to,
        product_id=product_id,
        marketplace_id=marketplace_id,
        op_type=op_type,
    )


@router.get("/stock")
def stock(conn: Conn, as_of: Annotated[DateQuery, Query(ge=MIN_DATE, le=MAX_DATE)] = None) -> dict:
    return reports.stock(conn, as_of=as_of.isoformat() if as_of else None)


# ---------- Операции ----------


@router.get("/purchases")
def list_purchases(conn: Conn, period: PeriodQuery, product_id: int | None = None) -> list[dict]:
    return reports.list_purchases(conn, period.date_from, period.date_to, product_id)


@router.post("/purchases", status_code=201)
def create_purchase(body: PurchaseIn, conn: Conn) -> dict:
    _check_capacity(conn)
    lot_id = operations.add_purchase(
        conn,
        date=body.date.isoformat(),
        quantity=body.quantity,
        unit_cost=body.unit_cost,
        product_id=body.product_id,
        new_product_name=body.new_product_name,
    )
    return {"id": lot_id}


@router.delete("/purchases/{lot_id}", status_code=204)
def delete_purchase(lot_id: int, conn: Conn) -> Response:
    operations.delete_purchase(conn, lot_id)
    return Response(status_code=204)


@router.get("/sales")
def list_sales(
    conn: Conn,
    period: PeriodQuery,
    product_id: int | None = None,
    marketplace_id: int | None = None,
) -> list[dict]:
    return reports.list_sales(conn, period.date_from, period.date_to, product_id, marketplace_id)


@router.get("/sales/{sale_id}")
def sale_detail(sale_id: int, conn: Conn) -> dict:
    detail = reports.sale_detail(conn, sale_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Продажа не найдена")
    return detail


@router.post("/sales", status_code=201)
def create_sale(body: SaleIn, conn: Conn) -> dict:
    _check_capacity(conn)
    sale_id = operations.add_sale(
        conn,
        date=body.date.isoformat(),
        product_id=body.product_id,
        marketplace_id=body.marketplace_id,
        quantity=body.quantity,
        unit_price=body.unit_price,
        expenses=body.expenses,
    )
    return {"id": sale_id}


@router.delete("/sales/{sale_id}", status_code=204)
def delete_sale(sale_id: int, conn: Conn) -> Response:
    operations.delete_sale(conn, sale_id)
    return Response(status_code=204)


@router.get("/returns")
def list_returns(
    conn: Conn,
    period: PeriodQuery,
    product_id: int | None = None,
    marketplace_id: int | None = None,
) -> list[dict]:
    return reports.list_returns(conn, period.date_from, period.date_to, product_id, marketplace_id)


@router.post("/returns", status_code=201)
def create_return(body: ReturnIn, conn: Conn) -> dict:
    _check_capacity(conn)
    return_id = operations.add_return(
        conn, sale_id=body.sale_id, date=body.date.isoformat(), quantity=body.quantity
    )
    return {"id": return_id}


@router.delete("/returns/{return_id}", status_code=204)
def delete_return(return_id: int, conn: Conn) -> Response:
    operations.delete_return(conn, return_id)
    return Response(status_code=204)


# ---------- Интеграции и обслуживание ----------


@router.post("/sync/{source}")
def run_sync(source: str, conn: Conn, scenario: str = BASE_SCENARIO) -> dict:
    if conn.execute("SELECT COUNT(*) FROM sync_runs").fetchone()[0] >= config.MAX_SYNC_RUNS:
        raise OperationError(
            f"В демо-версии не больше {config.MAX_SYNC_RUNS} запусков синхронизации. "
            "Сбросьте демо-данные."
        )
    return sync.run_sync(conn, source, scenario=scenario)


@router.get("/sync/runs")
def sync_journal(conn: Conn) -> dict:
    return {"runs": sync.list_runs(conn), "errors": sync.list_errors(conn)}


@router.post("/admin/reset")
def reset(conn: Conn) -> dict:
    seed.reset(conn)
    return {"status": "ok"}
