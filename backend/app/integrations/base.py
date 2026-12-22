"""Общий контракт интеграций с площадками.

Адаптер площадки знает её методы и формат ответов и превращает их в нормализованные
записи. Всё, что дальше (сырой слой, идемпотентная загрузка, пересчёт себестоимости),
от площадки не зависит и живёт в sync.py. Новая площадка = новый адаптер.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol

# Отчётность площадок ведётся по московскому времени; перехода на летнее время нет.
MSK = timezone(timedelta(hours=3))


class Transport(Protocol):
    """Канал до API площадки. В прототипе ответы читаются из файлов, в рабочей
    системе здесь HTTP-клиент с авторизацией, повторами и соблюдением лимитов."""

    def request(self, path: str, params: dict[str, Any] | None = None) -> Any: ...


@dataclass(frozen=True)
class SaleRecord:
    external_id: str  # ключ продажи на площадке
    listing_external_id: str  # идентификатор товара на площадке
    date: str
    quantity: int
    unit_price: int  # копейки
    cancelled: bool
    payload: Any
    event_type: str = "sale"


@dataclass(frozen=True)
class ReturnRecord:
    external_id: str
    sale_external_id: str
    date: str
    quantity: int
    payload: Any
    event_type: str = "return"


@dataclass(frozen=True)
class FinanceRecord:
    external_id: str  # «<ключ продажи>:<вид операции>»
    sale_external_id: str
    op_type: str
    amount: int  # копейки
    payload: Any
    event_type: str = "finance"


@dataclass(frozen=True)
class RejectedRecord:
    """Запись, которую адаптер не смог разобрать: попадает в сырой слой с ошибкой."""

    event_type: str
    external_id: str
    reason: str
    payload: Any


Record = SaleRecord | ReturnRecord | FinanceRecord | RejectedRecord


class MarketplaceAdapter(Protocol):
    source: str

    def fetch(self, transport: Transport) -> list[Record]:
        """Записи в порядке применения: продажи, возвраты, финансовые операции."""
        ...


def to_kopecks(value: Any) -> int:
    """Сумма из ответа площадки (число или строка в рублях) → целые копейки."""
    return int((Decimal(str(value)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def utc_to_msk_date(timestamp: str) -> str:
    """«2026-12-04T21:40:12.530Z» → «2026-12-05»: дата операции по московскому времени."""
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(MSK).date().isoformat()
