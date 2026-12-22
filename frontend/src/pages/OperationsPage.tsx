import { DeleteOutlined, PlusOutlined, RollbackOutlined } from "@ant-design/icons";
import { App, Button, Empty, Popconfirm, Select, Table, Tabs, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { errorText } from "../api/client";
import { useDeleteOperation, useMeta, usePurchases, useReturns, useSales } from "../api/hooks";
import type { OperationFilter, OperationKind } from "../api/hooks";
import type { Purchase, ReturnRow, Sale } from "../api/types";
import { LoadError, Loading, Margin, MarketplaceTag, signClass, sourceLabel } from "../components/common";
import { fullDate, marginText, money, periodText, quantity } from "../lib/format";
import { useIsMobile } from "../lib/useIsMobile";
import { usePeriod } from "../state/period";
import { useUi } from "../state/ui";

const TABS: { key: OperationKind; label: string }[] = [
  { key: "sales", label: "Продажи" },
  { key: "purchases", label: "Поступления" },
  { key: "returns", label: "Возвраты" },
];

const DELETE_TEXT: Record<OperationKind, { title: string; description: string; done: string }> = {
  sales: {
    title: "Удалить продажу?",
    description: "Вместе с ней удалятся её расходы и возвраты.",
    done: "Продажа удалена, показатели пересчитаны",
  },
  purchases: {
    title: "Удалить поступление?",
    description: "Себестоимость продаж этого товара пересчитается.",
    done: "Поступление удалено, показатели пересчитаны",
  },
  returns: {
    title: "Удалить возврат?",
    description: "Выручка и себестоимость продажи вернутся к прежним.",
    done: "Возврат удалён, показатели пересчитаны",
  },
};

function DeleteButton({ kind, id, compact }: { kind: OperationKind; id: number; compact?: boolean }) {
  const { message } = App.useApp();
  const remove = useDeleteOperation();
  const text = DELETE_TEXT[kind];
  return (
    <span onClick={(event) => event.stopPropagation()}>
      <Popconfirm
        title={text.title}
        description={text.description}
        okText="Удалить"
        cancelText="Отмена"
        okButtonProps={{ danger: true }}
        onConfirm={() =>
          remove.mutate(
            { kind, id },
            {
              onSuccess: () => message.success(text.done),
              onError: (error) => message.error(errorText(error), 6),
            },
          )
        }
      >
        {compact ? (
          <Button type="text" danger icon={<DeleteOutlined />} loading={remove.isPending} aria-label="Удалить" />
        ) : (
          <Button danger loading={remove.isPending}>
            Удалить
          </Button>
        )}
      </Popconfirm>
    </span>
  );
}

function List<T extends { id: number }>({
  query,
  columns,
  card,
  empty,
  onRowClick,
}: {
  query: { isPending: boolean; isError: boolean; error: unknown; data?: T[]; refetch: () => unknown };
  columns: ColumnsType<T>;
  card: (row: T) => ReactNode;
  empty: string;
  onRowClick?: (row: T) => void;
}) {
  const isMobile = useIsMobile();
  if (query.isPending) return <Loading rows={5} />;
  if (query.isError) return <LoadError error={query.error} onRetry={() => query.refetch()} />;
  const rows = query.data ?? [];
  if (rows.length === 0) return <Empty description={empty} style={{ padding: "32px 0" }} />;
  if (isMobile) return <div className="cards">{rows.map((row) => card(row))}</div>;
  return (
    <section className="panel panel-flush" style={{ paddingTop: 6 }}>
      <Table
        rowKey="id"
        size="middle"
        className={onRowClick ? "row-click" : ""}
        columns={columns}
        dataSource={rows}
        pagination={rows.length > 50 ? { pageSize: 50, showSizeChanger: false } : false}
        scroll={{ x: 900 }}
        onRow={onRowClick ? (row) => ({ onClick: () => onRowClick(row) }) : undefined}
      />
    </section>
  );
}

function SalesList({ filter }: { filter: OperationFilter }) {
  const { openSale, openForm } = useUi();
  const query = useSales(filter);
  const canReturn = (sale: Sale) => sale.quantity - sale.returned_quantity > 0;

  const columns: ColumnsType<Sale> = [
    { title: "Дата", render: (_, row) => <span className="num">{fullDate(row.date)}</span> },
    { title: "Товар", render: (_, row) => <b>{row.product}</b> },
    { title: "Площадка", render: (_, row) => <MarketplaceTag name={row.marketplace} /> },
    {
      title: "Кол-во",
      align: "right",
      render: (_, row) => (
        <span className="num">
          {quantity(row.quantity)}
          {row.returned_quantity > 0 && <span className="muted"> · возврат {row.returned_quantity}</span>}
        </span>
      ),
    },
    { title: "Цена", align: "right", render: (_, row) => <span className="num">{money(row.unit_price)}</span> },
    { title: "Выручка", align: "right", render: (_, row) => <span className="num">{money(row.revenue)}</span> },
    { title: "Себестоимость", align: "right", render: (_, row) => <span className="num">{money(row.cogs)}</span> },
    { title: "Расходы", align: "right", render: (_, row) => <span className="num">{money(row.expenses)}</span> },
    {
      title: "Прибыль",
      align: "right",
      render: (_, row) => <b className={`num ${signClass(row.profit)}`}>{money(row.profit)}</b>,
    },
    { title: "Маржа", align: "right", render: (_, row) => <Margin value={row.margin_pct} /> },
    {
      title: <span className="visually-hidden">Действия</span>,
      align: "right",
      width: 96,
      render: (_, row) => (
        <span onClick={(event) => event.stopPropagation()} style={{ whiteSpace: "nowrap" }}>
          <Tooltip title={canReturn(row) ? "Оформить возврат" : "Всё уже возвращено"}>
            <Button
              type="text"
              icon={<RollbackOutlined />}
              disabled={!canReturn(row)}
              aria-label="Оформить возврат"
              onClick={() => openForm({ kind: "return", sale: row })}
            />
          </Tooltip>
          <DeleteButton kind="sales" id={row.id} compact />
        </span>
      ),
    },
  ];

  return (
    <List
      query={query}
      columns={columns}
      empty="За этот период продаж нет"
      onRowClick={(row) => openSale(row.id)}
      card={(row) => (
        <button key={row.id} type="button" className="card card-button" onClick={() => openSale(row.id)}>
          <div className="card-top">
            <span className="card-title">
              {row.product} · {row.marketplace}
            </span>
            <span className={`card-value ${signClass(row.profit)}`}>{money(row.profit)}</span>
          </div>
          <div className="card-sub">
            {fullDate(row.date)} · {quantity(row.quantity)} × {money(row.unit_price)}
            {row.returned_quantity > 0 && ` · возврат ${row.returned_quantity}`} · маржа{" "}
            {marginText(row.margin_pct)}
          </div>
          <div className="card-stats">
            <div>
              <span>Выручка</span>
              <b>{money(row.revenue)}</b>
            </div>
            <div>
              <span>Себестоимость</span>
              <b>{money(row.cogs)}</b>
            </div>
            <div>
              <span>Расходы</span>
              <b>{money(row.expenses)}</b>
            </div>
          </div>
        </button>
      )}
    />
  );
}

function PurchasesList({ filter }: { filter: OperationFilter }) {
  const query = usePurchases(filter);
  const columns: ColumnsType<Purchase> = [
    { title: "Дата", render: (_, row) => <span className="num">{fullDate(row.date)}</span> },
    { title: "Товар", render: (_, row) => <b>{row.product}</b> },
    { title: "Кол-во", align: "right", render: (_, row) => <span className="num">{quantity(row.quantity)}</span> },
    { title: "Цена закупки", align: "right", render: (_, row) => <span className="num">{money(row.unit_cost)}</span> },
    { title: "Сумма", align: "right", render: (_, row) => <span className="num">{money(row.amount)}</span> },
    {
      title: "Осталось на складе",
      align: "right",
      render: (_, row) => (
        <span className={`num ${row.remaining === 0 ? "dim" : ""}`}>
          {row.remaining === 0 ? "продано полностью" : quantity(row.remaining)}
        </span>
      ),
    },
    { title: "Источник", render: (_, row) => <span className="muted">{sourceLabel(row.source)}</span> },
    {
      title: <span className="visually-hidden">Действия</span>,
      align: "right",
      width: 56,
      render: (_, row) => <DeleteButton kind="purchases" id={row.id} compact />,
    },
  ];
  return (
    <List
      query={query}
      columns={columns}
      empty="За этот период поступлений нет"
      card={(row) => (
        <div key={row.id} className="card">
          <div className="card-top">
            <span className="card-title">{row.product}</span>
            <span className="card-value">{money(row.amount)}</span>
          </div>
          <div className="card-sub">
            {fullDate(row.date)} · {quantity(row.quantity)} × {money(row.unit_cost)} ·{" "}
            {row.remaining === 0 ? "продано полностью" : `осталось ${quantity(row.remaining)}`}
          </div>
          <div className="card-actions">
            <DeleteButton kind="purchases" id={row.id} />
          </div>
        </div>
      )}
    />
  );
}

function ReturnsList({ filter }: { filter: OperationFilter }) {
  const { openSale } = useUi();
  const query = useReturns(filter);
  const columns: ColumnsType<ReturnRow> = [
    { title: "Дата", render: (_, row) => <span className="num">{fullDate(row.date)}</span> },
    { title: "Товар", render: (_, row) => <b>{row.product}</b> },
    { title: "Площадка", render: (_, row) => <MarketplaceTag name={row.marketplace} /> },
    { title: "Кол-во", align: "right", render: (_, row) => <span className="num">{quantity(row.quantity)}</span> },
    { title: "Уменьшение выручки", align: "right", render: (_, row) => <span className="num">{money(-row.refund)}</span> },
    {
      title: "Возврат себестоимости",
      align: "right",
      render: (_, row) => <span className="num">{money(-row.restored_cost)}</span>,
    },
    {
      title: "Продажа",
      render: (_, row) => (
        <button type="button" className="text-link" onClick={() => openSale(row.sale_id)}>
          от {fullDate(row.sale_date)}
        </button>
      ),
    },
    {
      title: <span className="visually-hidden">Действия</span>,
      align: "right",
      width: 56,
      render: (_, row) => <DeleteButton kind="returns" id={row.id} compact />,
    },
  ];
  return (
    <List
      query={query}
      columns={columns}
      empty="За этот период возвратов нет. Возврат оформляется из карточки продажи."
      card={(row) => (
        <div key={row.id} className="card">
          <div className="card-top">
            <span className="card-title">
              {row.product} · {row.marketplace}
            </span>
            <span className="card-value">{money(-row.refund)}</span>
          </div>
          <div className="card-sub">
            {fullDate(row.date)} · {quantity(row.quantity)} · себестоимость {money(-row.restored_cost)}
          </div>
          <div className="card-actions">
            <Button onClick={() => openSale(row.sale_id)}>Продажа от {fullDate(row.sale_date)}</Button>
            <DeleteButton kind="returns" id={row.id} />
          </div>
        </div>
      )}
    />
  );
}

export function OperationsPage() {
  const { from, to } = usePeriod();
  const { openForm } = useUi();
  const { data: meta } = useMeta();
  const [params, setParams] = useSearchParams();

  const tab = TABS.find((item) => item.key === params.get("tab"))?.key ?? "sales";
  const numberParam = (name: string) => {
    const value = Number(params.get(name));
    return Number.isInteger(value) && value > 0 ? value : undefined;
  };
  const productId = numberParam("product");
  const marketplaceId = numberParam("marketplace");

  const setParam = (name: string, value: string | number | undefined) =>
    setParams(
      (previous) => {
        const next = new URLSearchParams(previous);
        if (value === undefined) next.delete(name);
        else next.set(name, String(value));
        return next;
      },
      { replace: true },
    );

  const filter: OperationFilter = {
    from,
    to,
    productId,
    marketplaceId: tab === "purchases" ? undefined : marketplaceId,
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Операции</h1>
          <p>
            Поступления, продажи и возвраты {periodText(from, to)}. Новая операция сразу пересчитывает
            себестоимость и прибыль.
          </p>
        </div>
        <div className="actions">
          <Button icon={<PlusOutlined />} onClick={() => openForm({ kind: "purchase" })}>
            Поступление
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => openForm({ kind: "sale" })}>
            Продажа
          </Button>
        </div>
      </div>

      <Tabs
        activeKey={tab}
        onChange={(key) => setParam("tab", key === "sales" ? undefined : key)}
        items={TABS.map((item) => ({ key: item.key, label: item.label }))}
        tabBarExtraContent={undefined}
      />
      <div className="actions" style={{ margin: "4px 0 16px" }}>
        <Select
          allowClear
          placeholder="Все товары"
          aria-label="Товар"
          className="filter-select"
          value={productId}
          onChange={(value) => setParam("product", value)}
          options={meta?.products.map((item) => ({ value: item.id, label: item.name }))}
        />
        {tab !== "purchases" && (
          <Select
            allowClear
            placeholder="Все площадки"
            aria-label="Маркетплейс"
            className="filter-select"
            value={marketplaceId}
            onChange={(value) => setParam("marketplace", value)}
            options={meta?.marketplaces.map((item) => ({ value: item.id, label: item.name }))}
          />
        )}
      </div>

      {tab === "sales" && <SalesList filter={filter} />}
      {tab === "purchases" && <PurchasesList filter={filter} />}
      {tab === "returns" && <ReturnsList filter={filter} />}
    </>
  );
}
