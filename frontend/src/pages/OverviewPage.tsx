import { Empty, Segmented, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useDashboard } from "../api/hooks";
import type { Dashboard, MarketplacePnl, Metric, Pnl, ProductPnl } from "../api/types";
import { ExpensesChart } from "../components/ExpensesChart";
import type { ExpenseGroup } from "../components/ExpensesChart";
import { LoadError, Loading, Margin, MarketplaceTag, NumButton, Panel, signClass } from "../components/common";
import { fullDate, marginText, money, periodText, quantity, shareText } from "../lib/format";
import { useIsMobile } from "../lib/useIsMobile";
import { usePeriod } from "../state/period";
import type { BreakdownTarget } from "../state/ui";
import { useUi } from "../state/ui";

const METRIC_LABELS: Record<"revenue" | "cogs" | "expenses" | "profit", string> = {
  revenue: "Выручка",
  cogs: "Себестоимость",
  expenses: "Расходы",
  profit: "Прибыль",
};

/** Отчёт о прибыли одной строкой: Выручка − Себестоимость − Расходы = Прибыль. */
function Statement({ data }: { data: Dashboard }) {
  const { from, to } = usePeriod();
  const { openBreakdown } = useUi();
  const { total } = data;
  const splitVisible = total.revenue > 0 && total.profit >= 0;

  const term = (metric: "revenue" | "cogs" | "expenses", note: string, subtracted = false) => (
    <button
      type="button"
      className={subtracted ? "term term-minus" : "term"}
      data-testid={`kpi-${metric}`}
      onClick={() => openBreakdown({ metric })}
    >
      <span className="term-label">{METRIC_LABELS[metric]}</span>
      <span className="term-value">{money(total[metric])}</span>
      <span className="term-note">{note}</span>
    </button>
  );

  return (
    <section className="panel statement">
      <div className="statement-head">
        <h1>Сколько заработала компания</h1>
        <span className="muted">{periodText(from, to)}</span>
      </div>
      <div className="equation">
        {term("revenue", "продажи за вычетом возвратов")}
        <span className="op" aria-hidden>
          −
        </span>
        {term("cogs", "закупочная цена проданного, FIFO", true)}
        <span className="op" aria-hidden>
          −
        </span>
        {term("expenses", `${shareText(total.expenses, total.revenue)} выручки уходит площадкам`, true)}
        <span className="op" aria-hidden>
          =
        </span>
        <button
          type="button"
          className="term term-result"
          data-testid="kpi-profit"
          onClick={() => openBreakdown({ metric: "profit" })}
        >
          <span className="term-label">Прибыль</span>
          <span className={`term-value ${signClass(total.profit)}`}>{money(total.profit)}</span>
          <span className="term-note">маржинальность {marginText(total.margin_pct)}</span>
        </button>
      </div>
      {splitVisible && (
        <div className="split">
          <div className="split-bar" aria-hidden>
            <span className="split-cogs" style={{ flex: total.cogs }} />
            <span className="split-expenses" style={{ flex: total.expenses }} />
            <span className="split-profit" style={{ flex: total.profit }} />
          </div>
          <div className="split-legend">
            <span>
              <i className="split-cogs" />
              себестоимость {shareText(total.cogs, total.revenue)}
            </span>
            <span>
              <i className="split-expenses" />
              расходы {shareText(total.expenses, total.revenue)}
            </span>
            <span>
              <i className="split-profit" />
              прибыль {shareText(total.profit, total.revenue)}
            </span>
          </div>
        </div>
      )}
    </section>
  );
}

function stockDateText(asOf: string | null): string {
  return asOf ? `на ${fullDate(asOf)}` : "на текущий момент";
}

function StockTile({ data }: { data: Dashboard }) {
  const { openBreakdown } = useUi();
  const { stock } = data;
  return (
    <button
      type="button"
      className="panel stock-tile"
      data-testid="kpi-stock"
      onClick={() => openBreakdown({ metric: "stock_value" })}
    >
      <span className="term-label">Деньги в остатках</span>
      <span className="term-value">{money(stock.value)}</span>
      <span className="term-note">
        {quantity(stock.quantity)} на складе {stockDateText(stock.as_of)}
      </span>
      <span className="stock-tile-foot">По закупочным ценам оставшихся партий</span>
    </button>
  );
}

type PnlRow = (ProductPnl | MarketplacePnl) & {
  key: string;
  name: string;
  target: Omit<BreakdownTarget, "metric">;
  children?: PnlRow[];
  isChild?: boolean;
};

function ProfitCell({ row, max, onClick }: { row: Pnl; max: number; onClick: () => void }) {
  return (
    <span className="profit-cell">
      <NumButton value={row.profit} label="Прибыль" className={signClass(row.profit)} onClick={onClick} />
      <span className="profit-track" aria-hidden>
        <span
          className={row.profit < 0 ? "loss" : ""}
          style={{ width: max > 0 ? `${Math.max((Math.abs(row.profit) / max) * 100, 2)}%` : 0 }}
        />
      </span>
    </span>
  );
}

/** Таблица «срез × показатели»; каждая цифра открывает расшифровку именно этого среза. */
function PnlTable({ rows, firstColumn }: { rows: PnlRow[]; firstColumn: string }) {
  const { openBreakdown } = useUi();
  const isMobile = useIsMobile();
  const max = Math.max(...rows.map((row) => Math.abs(row.profit)), 0);
  const open = (row: PnlRow, metric: Metric) => openBreakdown({ metric, ...row.target });

  if (rows.length === 0) return <Empty description="За этот период продаж нет" />;

  if (isMobile) {
    return (
      <div className="cards">
        {rows.map((row) => (
          <div key={row.key} className="card">
            <div className="card-top">
              <span className="card-title">{row.name}</span>
              <NumButton
                value={row.profit}
                label={`Прибыль, ${row.name}`}
                className={`card-value ${signClass(row.profit)}`}
                onClick={() => open(row, "profit")}
              />
            </div>
            <div className="card-sub">прибыль · маржинальность {marginText(row.margin_pct)}</div>
            <div className="card-stats">
              {(["revenue", "cogs", "expenses"] as const).map((metric) => (
                <button key={metric} type="button" onClick={() => open(row, metric)}>
                  <span>{METRIC_LABELS[metric]}</span>
                  <b>{money(row[metric])}</b>
                </button>
              ))}
            </div>
            {row.children && row.children.length > 0 && (
              <div className="card-lines">
                {row.children.map((child) => (
                  <div key={child.key}>
                    <span className="muted">{child.name}</span>
                    <span>
                      <NumButton
                        value={child.profit}
                        label={`Прибыль, ${row.name}, ${child.name}`}
                        className={signClass(child.profit)}
                        onClick={() => open(child, "profit")}
                      />
                      <span className="muted"> · {marginText(child.margin_pct)}</span>
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    );
  }

  const numeric = (metric: "revenue" | "cogs" | "expenses") => ({
    title: METRIC_LABELS[metric],
    align: "right" as const,
    render: (_: unknown, row: PnlRow) => (
      <NumButton
        value={row[metric]}
        label={`${METRIC_LABELS[metric]}, ${row.name}`}
        onClick={() => open(row, metric)}
      />
    ),
  });
  const columns: ColumnsType<PnlRow> = [
    {
      title: firstColumn,
      render: (_, row) => (row.isChild ? <MarketplaceTag name={row.name} /> : <b>{row.name}</b>),
    },
    numeric("revenue"),
    numeric("cogs"),
    numeric("expenses"),
    {
      title: "Прибыль",
      align: "right",
      render: (_, row) => <ProfitCell row={row} max={max} onClick={() => open(row, "profit")} />,
    },
    { title: "Маржа", align: "right", render: (_, row) => <Margin value={row.margin_pct} /> },
  ];

  return (
    <Table
      rowKey="key"
      size="middle"
      columns={columns}
      dataSource={rows}
      pagination={false}
      scroll={{ x: 620 }}
      rowClassName={(row) => (row.isChild ? "row-sub" : "")}
      expandable={{ defaultExpandAllRows: true }}
    />
  );
}

function productRows(data: Dashboard): PnlRow[] {
  return data.by_product.map((product) => ({
    ...product,
    key: `p${product.product_id}`,
    name: product.product,
    target: { productId: product.product_id, scope: product.product },
    children: product.by_marketplace.map((cell) => ({
      ...cell,
      key: `p${product.product_id}m${cell.marketplace_id}`,
      name: cell.marketplace,
      isChild: true,
      target: {
        productId: product.product_id,
        marketplaceId: cell.marketplace_id,
        scope: `${product.product} · ${cell.marketplace}`,
      },
    })),
  }));
}

function marketplaceRows(data: Dashboard): PnlRow[] {
  return data.by_marketplace.map((cell) => ({
    ...cell,
    key: `m${cell.marketplace_id}`,
    name: cell.marketplace,
    target: { marketplaceId: cell.marketplace_id, scope: cell.marketplace },
  }));
}

type ExpenseView = "marketplace" | "product";

function ExpensesPanel({ data }: { data: Dashboard }) {
  const { openBreakdown } = useUi();
  const [view, setView] = useState<ExpenseView>("marketplace");
  const source = view === "marketplace" ? marketplaceRows(data) : productRows(data);
  const groups: (ExpenseGroup & { target: PnlRow["target"]; revenue: number })[] = source
    .map((row) => ({
      key: row.key,
      label: row.name,
      values: row.expenses_by_type,
      total: row.expenses,
      revenue: row.revenue,
      target: row.target,
    }))
    .sort((a, b) => b.total - a.total);

  const totals = data.total.expenses_by_type;
  const topType = [...data.expense_types].sort((a, b) => (totals[b.code] ?? 0) - (totals[a.code] ?? 0))[0];
  const topGroup = groups[0];

  return (
    <Panel
      title="Где самые высокие расходы"
      aside={
        <Segmented<ExpenseView>
          size="small"
          value={view}
          onChange={setView}
          options={[
            { value: "marketplace", label: "По площадкам" },
            { value: "product", label: "По товарам" },
          ]}
        />
      }
    >
      {data.total.expenses <= 0 ? (
        <Empty description="За этот период расходов нет" />
      ) : (
        <>
          <ExpensesChart
            groups={groups}
            types={data.expense_types}
            totals={totals}
            onSelect={({ group, type }) => {
              const target = groups.find((item) => item.key === group?.key)?.target;
              openBreakdown({
                metric: "expenses",
                productId: target?.productId,
                marketplaceId: target?.marketplaceId,
                opType: type?.code,
                scope: [type?.name, target?.scope].filter(Boolean).join(" · ") || undefined,
              });
            }}
          />
          {topType && topGroup && (
            <p className="insight">
              Больше всего уходит на статью «<strong>{topType.name.toLowerCase()}</strong>» —{" "}
              <span className="num">{money(totals[topType.code] ?? 0)}</span>,{" "}
              {shareText(totals[topType.code] ?? 0, data.total.expenses)} всех расходов.{" "}
              {view === "marketplace" ? "Самая затратная площадка" : "Самый затратный товар"} —{" "}
              <strong>{topGroup.label}</strong>: <span className="num">{money(topGroup.total)}</span>
              {topGroup.revenue > 0 && <>, это {shareText(topGroup.total, topGroup.revenue)} выручки среза</>}.
            </p>
          )}
        </>
      )}
    </Panel>
  );
}

function StockPanel({ data }: { data: Dashboard }) {
  const { openBreakdown } = useUi();
  const { search } = usePeriod();
  const { stock } = data;
  return (
    <Panel
      title="Сколько денег в остатках"
      aside={<span className="muted">{stockDateText(stock.as_of)}</span>}
    >
      {stock.by_product.length === 0 ? (
        <Empty description="Товара на складе нет" />
      ) : (
        <>
          <ul className="rows">
            {stock.by_product.map((item) => (
              <li key={item.product_id}>
                <span>
                  <b>{item.product}</b>
                  <span className="sub">{quantity(item.quantity)}</span>
                </span>
                <NumButton
                  value={item.value}
                  label={`Остатки, ${item.product}`}
                  onClick={() =>
                    openBreakdown({ metric: "stock_value", productId: item.product_id, scope: item.product })
                  }
                />
              </li>
            ))}
          </ul>
          <div className="rows-total">
            <span>Всего {quantity(stock.quantity)}</span>
            <span className="num">{money(stock.value)}</span>
          </div>
        </>
      )}
      <p className="panel-note" style={{ marginTop: 12 }}>
        <Link className="text-link" to={{ pathname: "/stock", search }}>
          Остатки по партиям
        </Link>
      </p>
    </Panel>
  );
}

export function OverviewPage() {
  const { from, to } = usePeriod();
  const query = useDashboard({ from, to });

  if (query.isPending) return <Loading rows={8} />;
  if (query.isError) return <LoadError error={query.error} onRetry={() => query.refetch()} />;
  const data = query.data;

  return (
    <>
      <div className="statement-row">
        <Statement data={data} />
        <StockTile data={data} />
      </div>
      <p className="hint">Нажмите на любую сумму — откроются операции, из которых она сложилась.</p>
      <div className="grid-2">
        <div className="stack">
          <Panel title="Какие товары приносят прибыль" flush>
            <PnlTable rows={productRows(data)} firstColumn="Товар" />
          </Panel>
          <Panel title="На каких площадках зарабатываем" flush>
            <PnlTable rows={marketplaceRows(data)} firstColumn="Маркетплейс" />
          </Panel>
        </div>
        <div className="stack">
          <ExpensesPanel data={data} />
          <StockPanel data={data} />
        </div>
      </div>
    </>
  );
}
