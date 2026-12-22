import { App, Button, Drawer, Popconfirm } from "antd";

import { errorText } from "../api/client";
import { useDeleteOperation, useSaleDetail } from "../api/hooks";
import type { SaleDetail } from "../api/types";
import { fullDate, marginText, money, quantity } from "../lib/format";
import { useDrawerLayout } from "../lib/useDrawerLayout";
import { useUi } from "../state/ui";
import { LoadError, Loading, signClass, sourceLabel } from "./common";

function Line({ main, sub, amount }: { main: string; sub?: string; amount: number }) {
  return (
    <div className="op-row">
      <span className="op-body">
        <span className="op-main">{main}</span>
        {sub && <span className="op-sub">{sub}</span>}
      </span>
      <span className="num">{money(amount)}</span>
    </div>
  );
}

function Detail({ sale, onClose }: { sale: SaleDetail; onClose: () => void }) {
  const { message } = App.useApp();
  const { openForm } = useUi();
  const remove = useDeleteOperation();
  const canReturn = sale.quantity - sale.returned_quantity > 0;

  return (
    <>
      <div className={`drawer-total ${signClass(sale.profit)}`}>{money(sale.profit)}</div>
      <div className="drawer-scope">
        прибыль · маржинальность {marginText(sale.margin_pct)} · {sourceLabel(sale.source)}
      </div>
      <div className="formula">
        <div className="num" style={{ whiteSpace: "normal" }}>
          {money(sale.revenue)} − {money(sale.cogs)} − {money(sale.expenses)} = <b>{money(sale.profit)}</b>
        </div>
        <div className="muted">выручка − себестоимость − расходы</div>
      </div>

      <h3 className="section-title">Выручка</h3>
      <Line
        main={`${quantity(sale.quantity)} × ${money(sale.unit_price)}`}
        sub={`продано ${fullDate(sale.date)}`}
        amount={sale.quantity * sale.unit_price}
      />
      {sale.returns.map((item) => (
        <Line
          key={item.id}
          main={`Возврат ${quantity(item.quantity)} × ${money(sale.unit_price)}`}
          sub={`возвращено ${fullDate(item.date)}`}
          amount={-item.refund}
        />
      ))}
      <div className="totals-line">
        <span>Итого выручка</span>
        <span className="num">{money(sale.revenue)}</span>
      </div>

      <h3 className="section-title">Себестоимость по FIFO</h3>
      {sale.lots.map((lot) => (
        <Line
          key={lot.lot_id}
          main={`${quantity(lot.quantity)} × ${money(lot.unit_cost)}`}
          sub={`из партии от ${fullDate(lot.purchased_at)}`}
          amount={lot.amount}
        />
      ))}
      {sale.returns.flatMap((item) =>
        item.restored.map((lot) => (
          <Line
            key={`${item.id}-${lot.lot_id}`}
            main={`Возврат ${quantity(lot.quantity)} × ${money(lot.unit_cost)}`}
            sub={`вернулось в партию от ${fullDate(lot.purchased_at)}`}
            amount={-lot.amount}
          />
        )),
      )}
      <div className="totals-line">
        <span>Итого себестоимость</span>
        <span className="num">{money(sale.cogs)}</span>
      </div>

      <h3 className="section-title">Расходы маркетплейса</h3>
      {sale.expense_items.length === 0 && <p className="muted">Расходов по этой продаже нет.</p>}
      {sale.expense_items.map((item) => (
        <Line key={item.code} main={item.name} amount={item.amount} />
      ))}
      <div className="totals-line">
        <span>Итого расходы</span>
        <span className="num">{money(sale.expenses)}</span>
      </div>

      <div className="card-actions" style={{ marginTop: 28 }}>
        <Button
          disabled={!canReturn}
          onClick={() => {
            onClose();
            openForm({ kind: "return", sale });
          }}
        >
          Оформить возврат
        </Button>
        <Popconfirm
          title="Удалить продажу?"
          description="Вместе с ней удалятся её расходы и возвраты. Показатели пересчитаются."
          okText="Удалить"
          cancelText="Отмена"
          okButtonProps={{ danger: true }}
          onConfirm={() =>
            remove.mutate(
              { kind: "sales", id: sale.id },
              {
                onSuccess: () => {
                  message.success("Продажа удалена, показатели пересчитаны");
                  onClose();
                },
                onError: (error) => message.error(errorText(error)),
              },
            )
          }
        >
          <Button danger loading={remove.isPending}>
            Удалить продажу
          </Button>
        </Popconfirm>
      </div>
    </>
  );
}

export function SaleDetailDrawer({ saleId, onClose }: { saleId: number | null; onClose: () => void }) {
  const layout = useDrawerLayout(520);
  const query = useSaleDetail(saleId);
  const sale = query.data;
  const title = sale
    ? `${sale.product} · ${sale.marketplace} · ${fullDate(sale.date)}`
    : "Продажа";

  return (
    <Drawer open={saleId !== null} onClose={onClose} title={title} destroyOnHidden {...layout}>
      {saleId !== null &&
        (query.isPending ? (
          <Loading rows={6} />
        ) : query.isError ? (
          <LoadError error={query.error} onRetry={() => query.refetch()} />
        ) : (
          <Detail sale={query.data} onClose={onClose} />
        ))}
    </Drawer>
  );
}
