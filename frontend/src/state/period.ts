import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

// Период хранится в адресе страницы (?from=…&to=…): ссылку можно переслать,
// а при переходе между разделами фильтр не сбрасывается.

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
// Те же границы, что проверяет API.
const MIN_DATE = "2000-01-01";
const MAX_DATE = "2100-12-31";

/** Дата из адреса. Адрес могли поправить руками: всё, что не является настоящей датой, отбрасывается. */
function readDate(value: string | null): string | undefined {
  if (!value || !ISO_DATE.test(value) || value < MIN_DATE || value > MAX_DATE) return undefined;
  // Несуществующий день (30 февраля) либо не разбирается, либо переезжает на следующий месяц.
  const parsed = new Date(`${value}T00:00:00Z`);
  const real = !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
  return real ? value : undefined;
}

export interface Period {
  from?: string;
  to?: string;
}

export function usePeriod() {
  const [params, setParams] = useSearchParams();
  const from = readDate(params.get("from"));
  const to = readDate(params.get("to"));

  const setPeriod = useCallback(
    (next: Period) => {
      setParams(
        (previous) => {
          const updated = new URLSearchParams(previous);
          for (const key of ["from", "to"] as const) {
            const value = next[key];
            if (value) updated.set(key, value);
            else updated.delete(key);
          }
          return updated;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  /** Строка запроса для ссылок на другие разделы — переносит только период. */
  const search = useMemo(() => {
    const query = new URLSearchParams();
    if (from) query.set("from", from);
    if (to) query.set("to", to);
    const text = query.toString();
    return text ? `?${text}` : "";
  }, [from, to]);

  return { from, to, setPeriod, search };
}
