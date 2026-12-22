import dayjs from "dayjs";

import { useMeta } from "../api/hooks";
import { fullDate } from "../lib/format";
import { usePeriod } from "../state/period";
import { DateField } from "./DateField";

/** Общий фильтр периода. «7 дней» и «Месяц» отсчитываются от даты последней операции. */
export function PeriodFilter() {
  const { from, to, setPeriod } = usePeriod();
  const { data: meta } = useMeta();
  const last = meta?.date_range.max ?? undefined;

  const presets = [
    { key: "all", label: "Весь период", from: undefined as string | undefined, to: undefined as string | undefined },
    ...(last
      ? [
          { key: "7d", label: "7 дней", from: dayjs(last).subtract(6, "day").format("YYYY-MM-DD"), to: last },
          { key: "30d", label: "Месяц", from: dayjs(last).subtract(29, "day").format("YYYY-MM-DD"), to: last },
        ]
      : []),
  ];

  return (
    <div className="periodbar">
      <div className="periodbar-inner">
        <div className="chips" role="group" aria-label="Период">
          {presets.map((preset) => (
            <button
              key={preset.key}
              type="button"
              className="chip"
              aria-pressed={from === preset.from && to === preset.to}
              onClick={() => setPeriod({ from: preset.from, to: preset.to })}
            >
              {preset.label}
            </button>
          ))}
        </div>
        <div className="period-dates">
          <DateField
            value={from}
            placeholder="с даты"
            aria-label="Начало периода"
            onChange={(value) => setPeriod({ from: value, to: value && to && to < value ? value : to })}
          />
          <span className="muted">—</span>
          <DateField
            value={to}
            placeholder="по дату"
            aria-label="Конец периода"
            onChange={(value) => setPeriod({ from: value && from && from > value ? value : from, to: value })}
          />
        </div>
        {last && <span className="period-note">Последняя операция — {fullDate(last)}</span>}
      </div>
    </div>
  );
}
