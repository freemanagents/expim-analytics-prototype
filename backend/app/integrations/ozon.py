"""Адаптер Ozon Seller API.

Форматы ответов сверены со спецификацией Ozon Seller API (декабрь 2026):
    POST /v3/posting/fbo/list          — отправления (продажи и отмены);
    POST /v1/returns/list              — возвраты;
    POST /v1/finance/accrual/postings  — начисления по отправлениям.
Старые методы /v2/posting/fbo/list и /v3/finance/transaction/list отключены в 2026 году.

Упрощения прототипа: только схема FBO; идентификаторы видов начислений условные
(в рабочей системе берутся из /v1/finance/accrual/types и настраиваются в справочнике);
реклама привязана к отправлению, как в ТЗ, хотя в жизни её нужно распределять.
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
    utc_to_msk_date,
)

POSTINGS = "/v3/posting/fbo/list"
RETURNS = "/v1/returns/list"
ACCRUALS = "/v1/finance/accrual/postings"

# Вид начисления Ozon → вид нашей финансовой операции. None — начисление выручки:
# её берём из отправлений, вторым источником не дублируем.
ACCRUAL_TYPES: dict[int, str | None] = {
    101: None,
    201: "commission",
    301: "logistics",
    401: "advertising",
}
ACCRUALS_BATCH = 200  # предел posting_numbers в одном запросе


def sale_key(posting_number: str, sku: Any) -> str:
    """В одном отправлении может быть несколько товаров, поэтому ключ — пара."""
    return f"{posting_number}:{sku}"


class OzonAdapter:
    source = "ozon"

    def fetch(self, transport: Transport) -> list[Record]:
        sales, posting_numbers = self._sales(transport)
        returns = self._returns(transport)
        finance = self._finance(transport, posting_numbers)
        return [*sales, *returns, *finance]

    def _sales(self, transport: Transport) -> tuple[list[Record], list[str]]:
        records: list[Record] = []
        posting_numbers: list[str] = []
        cursor = ""
        while True:
            page = transport.request(POSTINGS, {"cursor": cursor, "limit": 100})
            if not page:
                break
            for posting in page["postings"]:
                posting_numbers.append(posting["posting_number"])
                for product in posting["products"]:
                    records.append(
                        SaleRecord(
                            external_id=sale_key(posting["posting_number"], product["sku"]),
                            listing_external_id=str(product["sku"]),
                            date=utc_to_msk_date(posting["in_process_at"]),
                            quantity=int(product["quantity"]),
                            unit_price=to_kopecks(product["price"]["amount"]),
                            cancelled=posting["status"] == "cancelled",
                            payload={**posting, "products": [product]},
                        )
                    )
            if not page.get("has_next"):
                break
            cursor = page["cursor"]
        return records, posting_numbers

    def _returns(self, transport: Transport) -> list[Record]:
        records: list[Record] = []
        last_id = 0
        while True:
            page = transport.request(RETURNS, {"last_id": last_id, "limit": 500})
            if not page:
                break
            for item in page["returns"]:
                product = item["product"]
                records.append(
                    ReturnRecord(
                        external_id=str(item["id"]),
                        sale_external_id=sale_key(item["posting_number"], product["sku"]),
                        date=utc_to_msk_date(item["logistic"]["return_date"]),
                        quantity=int(product["quantity"]),
                        payload=item,
                    )
                )
                last_id = item["id"]
            if not page.get("has_next"):
                break
        return records

    def _finance(self, transport: Transport, posting_numbers: list[str]) -> list[Record]:
        # Несколько начислений одного вида по одной продаже складываются в одну операцию.
        grouped: dict[tuple[str, str], list[dict]] = {}
        rejected: list[Record] = []
        for start in range(0, len(posting_numbers), ACCRUALS_BATCH):
            batch = posting_numbers[start : start + ACCRUALS_BATCH]
            page = transport.request(ACCRUALS, {"posting_numbers": batch})
            for posting in (page or {}).get("posting_accruals", []):
                for accrual in posting["accruals"]:
                    key = sale_key(posting["posting_number"], accrual["sku"])
                    type_id = accrual["type_id"]
                    if type_id not in ACCRUAL_TYPES:
                        rejected.append(
                            RejectedRecord(
                                event_type="finance",
                                external_id=f"{key}:type-{type_id}",
                                reason=f"Неизвестный вид начисления Ozon: {type_id}",
                                payload=accrual,
                            )
                        )
                        continue
                    op_type = ACCRUAL_TYPES[type_id]
                    if op_type is not None:
                        grouped.setdefault((key, op_type), []).append(accrual)

        records: list[Record] = [
            FinanceRecord(
                external_id=f"{key}:{op_type}",
                sale_external_id=key,
                op_type=op_type,
                # Удержания приходят со знаком минус, расход храним положительным.
                amount=-sum(to_kopecks(a["accrued"]["amount"]) for a in accruals),
                payload=accruals,
            )
            for (key, op_type), accruals in grouped.items()
        ]
        return [*records, *rejected]
