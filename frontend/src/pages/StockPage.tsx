import { Empty, Table } from "antd";
import type { ColumnsType } from "antd/es/table";

import { useStock } from "../api/hooks";
import type { StockLot } from "../api/types";
import { LoadError, Loading, NumButton, Panel } from "../components/common";
import { fullDate, money, quantity } from "../lib/format";
import { useIsMobile } from "../lib/useIsMobile";
import { usePeriod } from "../state/period";
import { useUi } from "../state/ui";

function Fill({ lot }: { lot: StockLot }) {
  return (
    <span className="lot-fill" aria-hidden>
      <i style={{ width: `${(lot.remaining / lot.quantity) * 100}%` }} />
    </span>
  );
}

const columns: ColumnsType<StockLot> = [
  { title: "Партия от", render: (_, lot) => <span className="num">{fullDate(lot.purchased_at)}</span> },
  { title: "Поступило", align: "right", render: (_, lot) => <span className="num">{quantity(lot.quantity)}</span> },
  {
    title: "Осталось",
    align: "right",
    render: (_, lot) => (
      <span className="num" style={{ display: "inline-flex", flexDirection: "column", alignItems: "flex-end" }}>
        {lot.remaining === 0 ? "продано" : quantity(lot.remaining)}
        <Fill lot={lot} />
      </span>
    ),
  },
  { title: "Цена закупки", align: "right", render: (_, lot) => <span className="num">{money(lot.unit_cost)}</span> },
  { title: "Стоимость остатка", align: "right", render: (_, lot) => <span className="num">{money(lot.value)}</span> },
];

export function StockPage() {
  const { to } = usePeriod();
  const { openBreakdown } = useUi();
  const isMobile = useIsMobile();
  const query = useStock(to);

  if (query.isPending) return <Loading rows={8} />;
  if (query.isError) return <LoadError error={query.error} onRetry={() => query.refetch()} />;
  const stock = query.data;
  const when = stock.as_of ? `на ${fullDate(stock.as_of)} (конец выбранного периода)` : "на текущий момент";

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Остатки</h1>
          <p>
            На складе {quantity(stock.quantity)} на сумму <b className="num">{money(stock.value)}</b> {when}.
            Товар списывается из самых ранних партий (FIFO), поэтому остаток оценивается по ценам
            оставшихся партий.
          </p>
        </div>
      </div>

      {stock.products.length === 0 && <Empty description="Поступлений на эту дату ещё не было" />}

      <div className="stack">
        {stock.products.map((product) => (
          <Panel
            key={product.product_id}
            title={product.product}
            flush
            aside={
              <span>
                <span className="muted">{quantity(product.quantity)} · </span>
                <NumButton
                  value={product.value}
                  label={`Остатки, ${product.product}`}
                  onClick={() =>
                    openBreakdown({
                      metric: "stock_value",
                      productId: product.product_id,
                      scope: product.product,
                    })
                  }
                />
              </span>
            }
          >
            {isMobile ? (
              <ul className="rows">
                {product.lots.map((lot) => (
                  <li key={lot.lot_id} className={lot.remaining === 0 ? "dim" : ""}>
                    <span>
                      <b>Партия от {fullDate(lot.purchased_at)}</b>
                      <span className="sub">
                        поступило {quantity(lot.quantity)} × {money(lot.unit_cost)}
                      </span>
                    </span>
                    <span className="right num">
                      {money(lot.value)}
                      <span className="sub">{lot.remaining === 0 ? "продано" : `осталось ${quantity(lot.remaining)}`}</span>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <Table
                rowKey="lot_id"
                size="middle"
                columns={columns}
                dataSource={product.lots}
                pagination={false}
                rowClassName={(lot) => (lot.remaining === 0 ? "dim" : "")}
              />
            )}
          </Panel>
        ))}
      </div>
    </>
  );
}
