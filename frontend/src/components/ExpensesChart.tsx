import { Tooltip } from "antd";

import type { ExpenseType } from "../api/types";
import { money, shareText } from "../lib/format";
import { palette } from "../theme";

export interface ExpenseGroup {
  key: string;
  label: string;
  values: Record<string, number>;
  total: number;
}

interface Props {
  groups: ExpenseGroup[];
  types: ExpenseType[];
  /** Итоги по видам расходов за весь срез — показываются в легенде. */
  totals: Record<string, number>;
  onSelect: (selection: { group?: ExpenseGroup; type?: ExpenseType }) => void;
}

/** Цвет закреплён за видом расхода по его месту в справочнике и не зависит от того, что на экране. */
function colorOf(index: number): string {
  return palette.series[index] ?? "#8A96A6";
}

/**
 * Горизонтальные составные полосы: строка — площадка или товар, сегмент — вид расхода.
 * Сегменты — кнопки: нажатие открывает операции, из которых сложилась сумма.
 */
export function ExpensesChart({ groups, types, totals, onSelect }: Props) {
  const max = Math.max(...groups.map((group) => group.total), 0);
  const grand = Object.values(totals).reduce((sum, value) => sum + value, 0);

  return (
    <div>
      <div className="legend">
        {types.map((type, index) => (
          <button
            key={type.code}
            type="button"
            className="legend-item"
            onClick={() => onSelect({ type })}
            aria-label={`${type.name}: ${money(totals[type.code] ?? 0)}. Показать операции`}
          >
            <i style={{ background: colorOf(index) }} />
            <span>{type.name}</span>
            <b>{money(totals[type.code] ?? 0)}</b>
            <span className="muted">{shareText(totals[type.code] ?? 0, grand)}</span>
          </button>
        ))}
      </div>
      <div className="bars">
        {groups.map((group) => (
          <Row key={group.key} group={group} types={types} max={max} onSelect={onSelect} />
        ))}
      </div>
    </div>
  );
}

function Row({
  group,
  types,
  max,
  onSelect,
}: {
  group: ExpenseGroup;
  types: ExpenseType[];
  max: number;
  onSelect: Props["onSelect"];
}) {
  return (
    <>
      <span className="bar-label">{group.label}</span>
      <div className="bar-track">
        <div className="bar-fill" style={{ width: max > 0 ? `${(group.total / max) * 100}%` : 0 }}>
          {types.map((type, index) => {
            const value = group.values[type.code] ?? 0;
            if (value <= 0) return null;
            const text = `${type.name} · ${group.label}: ${money(value)} (${shareText(value, group.total)})`;
            return (
              <Tooltip key={type.code} title={text}>
                <button
                  type="button"
                  className="bar-seg"
                  style={{ flex: `${value} 1 0`, background: colorOf(index) }}
                  aria-label={`${text}. Показать операции`}
                  onClick={() => onSelect({ group, type })}
                />
              </Tooltip>
            );
          })}
        </div>
      </div>
      <button
        type="button"
        className="num-link"
        aria-label={`Расходы, ${group.label}: ${money(group.total)}. Показать операции`}
        onClick={() => onSelect({ group })}
      >
        {money(group.total)}
      </button>
    </>
  );
}
