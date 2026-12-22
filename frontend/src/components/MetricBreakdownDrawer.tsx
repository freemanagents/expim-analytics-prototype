import { Drawer, Empty } from "antd";

import { useBreakdown } from "../api/hooks";
import type { Breakdown, BreakdownRow, Metric } from "../api/types";
import { fullDate, money, periodText, plural, quantity, shortDate, signedMoney } from "../lib/format";
import { useDrawerLayout } from "../lib/useDrawerLayout";
import { usePeriod } from "../state/period";
import type { BreakdownTarget } from "../state/ui";
import { useUi } from "../state/ui";
import { LoadError, Loading } from "./common";

const TITLES: Record<Metric, string> = {
  revenue: "Из чего сложилась выручка",
  cogs: "Из чего сложилась себестоимость",
  expenses: "Из чего сложились расходы",
  profit: "Из чего сложилась прибыль",
  stock_value: "Из чего складываются деньги в остатках",
};

const RULES: Record<Metric, string> = {
  revenue: "Выручка = продажи − возвраты. Каждая строка — количество × цена продажи.",
  cogs: "Себестоимость по FIFO: продажа списывает товар из самых ранних партий. Возврат возвращает единицы в свои партии.",
  expenses: "Расходы маркетплейсов, отнесённые к продажам: комиссия, логистика, реклама.",
  profit: "Прибыль = выручка − себестоимость − расходы.",
  stock_value: "Остаток каждой партии × её закупочная цена. Уже проданные единицы списаны по FIFO.",
};

function describe(row: BreakdownRow): { main: string; sub: string } {
  const place = [row.product, row.marketplace].filter(Boolean).join(" · ");
  const calc =
    row.quantity !== null && row.unit_amount !== null
      ? `${quantity(Math.abs(row.quantity))} × ${money(row.unit_amount)}`
      : "";
  switch (row.kind) {
    case "sale":
      return { main: `Продажа · ${place}`, sub: calc };
    case "return":
      return { main: `Возврат · ${place}`, sub: calc };
    case "cost":
      return {
        main: `Себестоимость · ${place}`,
        sub: `${calc} — партия от ${row.lot_date ? fullDate(row.lot_date) : "—"}`,
      };
    case "cost_return":
      return {
        main: `Возврат на склад · ${place}`,
        sub: `${calc} — в партию от ${row.lot_date ? fullDate(row.lot_date) : "—"}`,
      };
    case "expense":
      return { main: `${row.op_type_name ?? "Расход"} · ${place}`, sub: "расход по продаже" };
    case "lot":
      return {
        main: `${row.product} · партия от ${row.lot_date ? fullDate(row.lot_date) : "—"}`,
        sub: `осталось ${calc}`,
      };
  }
}

function ProfitFormula({ data }: { data: Breakdown }) {
  const sum = (kinds: BreakdownRow["kind"][]) =>
    data.rows.filter((row) => kinds.includes(row.kind)).reduce((total, row) => total + row.amount, 0);
  const revenue = sum(["sale", "return"]);
  const cogs = -sum(["cost", "cost_return"]);
  const expenses = -sum(["expense"]);
  return (
    <div className="formula">
      <div className="num" style={{ whiteSpace: "normal" }}>
        {money(revenue)} − {money(cogs)} − {money(expenses)} = <b>{money(data.total)}</b>
      </div>
      <div className="muted">выручка − себестоимость − расходы</div>
    </div>
  );
}

function Body({ target }: { target: BreakdownTarget }) {
  const { from, to } = usePeriod();
  const { openSale } = useUi();
  const query = useBreakdown({ ...target, from, to });

  if (query.isPending) return <Loading rows={6} />;
  if (query.isError) return <LoadError error={query.error} onRetry={() => query.refetch()} />;

  const data = query.data;
  const when =
    target.metric === "stock_value" ? (to ? `на ${fullDate(to)}` : "на текущий момент") : periodText(from, to);
  const showSign = target.metric === "profit";

  return (
    <>
      <div className={`drawer-total ${showSign && data.total < 0 ? "negative" : ""}`} data-testid="breakdown-total">
        {money(data.total)}
      </div>
      <div className="drawer-scope">{[target.scope, when].filter(Boolean).join(" · ")}</div>
      {target.metric === "profit" ? (
        <ProfitFormula data={data} />
      ) : (
        <div className="formula">
          <div className="muted">{RULES[target.metric]}</div>
        </div>
      )}
      {target.metric === "profit" && <p className="muted" style={{ fontSize: 13 }}>{RULES.cogs}</p>}

      {data.rows.length === 0 ? (
        <Empty description="За этот период операций нет" style={{ marginTop: 32 }} />
      ) : (
        <>
          <h3 className="section-title">{plural(data.rows.length, ["строка", "строки", "строк"])}</h3>
          <div>
            {data.rows.map((row, index) => {
              const text = describe(row);
              const content = (
                <>
                  <span className="op-date">{shortDate(row.date)}</span>
                  <span className="op-body">
                    <span className="op-main">{text.main}</span>
                    <span className="op-sub">{text.sub}</span>
                  </span>
                  <span className="num">{showSign ? signedMoney(row.amount) : money(row.amount)}</span>
                </>
              );
              return row.sale_id !== null ? (
                <button
                  key={index}
                  type="button"
                  className="op-row"
                  title="Открыть продажу"
                  onClick={() => openSale(row.sale_id!)}
                >
                  {content}
                </button>
              ) : (
                <div key={index} className="op-row">
                  {content}
                </div>
              );
            })}
          </div>
          <div className="totals-line">
            <span>Сумма строк</span>
            <span className="num">{money(data.total)}</span>
          </div>
        </>
      )}
    </>
  );
}

export function MetricBreakdownDrawer({
  target,
  onClose,
}: {
  target: BreakdownTarget | null;
  onClose: () => void;
}) {
  const layout = useDrawerLayout(580);
  return (
    <Drawer
      open={target !== null}
      onClose={onClose}
      title={target ? TITLES[target.metric] : ""}
      destroyOnHidden
      {...layout}
    >
      {target && <Body target={target} />}
    </Drawer>
  );
}
