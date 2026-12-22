"""Адаптер Wildberries API.

Форматы ответов сверены со спецификацией Wildberries API (декабрь 2026):
    GET  /api/v1/supplier/sales                   — продажи и возвраты (statistics-api);
    POST /api/finance/v1/sales-reports/detailed   — детализация отчёта реализации
                                                    (finance-api, пришла на смену
                                                    /api/v5/supplier/reportDetailByPeriod).

Особенности площадки: одна строка продаж = одна единица товара; возврат — строка с
saleID на «R»; продажу, возврат и строки отчёта связывает srid. Ежедневные отчёты
предварительные, еженедельный может прийти с другими суммами — отсюда правки задним числом.

Упрощение прототипа: удержание за продвижение привязано к продаже (srid), как в ТЗ.
В жизни реклама списывается по кампаниям и её нужно распределять по продажам.
"""

from typing import Any

from app.integrations.base import (
    FinanceRecord,
    Record,
    RejectedRecord,
    ReturnRecord,
    SaleRecord,
    Transport,
    to_kopecks,
)

SALES = "/api/v1/supplier/sales"
REPORT = "/api/finance/v1/sales-reports/detailed"
SYNC_FROM = "2026-01-01T00:00:00"  # в рабочей системе — метка последней успешной загрузки

# Поле строки отчёта → вид нашей финансовой операции.
REPORT_FIELDS = {"ppvzSalesCommission": "commission", "deliveryService": "logistics"}
PROMOTION_MARK = "продвижение"


class WildberriesAdapter:
    source = "wb"

    def fetch(self, transport: Transport) -> list[Record]:
        return [*self._sales_and_returns(transport), *self._finance(transport)]

    def _sales_and_returns(self, transport: Transport) -> list[Record]:
        sales: list[Record] = []
        returns: list[Record] = []
        date_from = SYNC_FROM
        while True:
            rows = transport.request(SALES, {"dateFrom": date_from, "flag": 0})
            if not rows:
                break
            for row in rows:
                if str(row["saleID"]).startswith("R"):
                    returns.append(
                        ReturnRecord(
                            external_id=row["saleID"],
                            sale_external_id=row["srid"],
                            date=row["date"][:10],  # время уже московское
                            quantity=1,
                            payload=row,
                        )
                    )
                else:
                    sales.append(
                        SaleRecord(
                            external_id=row["srid"],
                            listing_external_id=str(row["nmId"]),
                            date=row["date"][:10],
                            quantity=1,
                            # Цена продавца с его скидкой; скидку WB (spp) площадка берёт на себя.
                            unit_price=to_kopecks(row["priceWithDisc"]),
                            cancelled=False,
                            payload=row,
                        )
                    )
            # Следующая страница — с момента последнего изменения в текущей.
            date_from = rows[-1]["lastChangeDate"]
        return [*sales, *returns]

    def _finance(self, transport: Transport) -> list[Record]:
        grouped: dict[tuple[str, str], list[dict]] = {}
        rejected: list[Record] = []
        rrd_id = 0
        while True:
            rows = transport.request(REPORT, {"rrdId": rrd_id, "limit": 100000})
            if not rows:
                break
            for row in rows:
                for op_type in self._row_op_types(row, rejected):
                    grouped.setdefault((row["srid"], op_type), []).append(row)
            rrd_id = rows[-1]["rrdId"]

        amount_field = {**{v: k for k, v in REPORT_FIELDS.items()}, "advertising": "deduction"}
        records: list[Record] = [
            FinanceRecord(
                external_id=f"{srid}:{op_type}",
                sale_external_id=srid,
                op_type=op_type,
                amount=sum(to_kopecks(row[amount_field[op_type]]) for row in rows),
                payload=rows,
            )
            for (srid, op_type), rows in grouped.items()
        ]
        return [*records, *rejected]

    @staticmethod
    def _row_op_types(row: dict[str, Any], rejected: list[Record]) -> list[str]:
        """Какие виды расходов несёт строка отчёта."""
        op_types = [
            op_type for field, op_type in REPORT_FIELDS.items() if to_kopecks(row.get(field, 0))
        ]
        if to_kopecks(row.get("deduction", 0)):
            if PROMOTION_MARK in str(row.get("bonusTypeName", "")).lower():
                op_types.append("advertising")
            else:
                rejected.append(
                    RejectedRecord(
                        event_type="finance",
                        external_id=f"{row['srid']}:rrd-{row['rrdId']}",
                        reason="Неизвестное удержание WB: "
                        + (row.get("bonusTypeName") or "без названия"),
                        payload=row,
                    )
                )
        return op_types
