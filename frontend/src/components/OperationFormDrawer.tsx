import { Alert, App, Button, Drawer, Form, Input, InputNumber, Segmented, Select } from "antd";
import dayjs from "dayjs";
import { useEffect, useRef, useState } from "react";

import { errorText } from "../api/client";
import { useAddPurchase, useAddReturn, useAddSale, useMeta, useStock } from "../api/hooks";
import { fullDate, money, quantity, toKopecks } from "../lib/format";
import { useDrawerLayout } from "../lib/useDrawerLayout";
import type { FormTarget } from "../state/ui";
import { DateField } from "./DateField";
import { Loading } from "./common";

const NEW_PRODUCT = "new";
const required = (message: string) => [{ required: true, message }];
const today = () => dayjs().format("YYYY-MM-DD");

const moneyInput = {
  min: 0,
  max: 100_000_000,
  precision: 2,
  decimalSeparator: ",",
  controls: false,
  inputMode: "decimal",
  suffix: "₽",
} as const;

const quantityInput = {
  min: 1,
  max: 1_000_000,
  precision: 0,
  controls: false,
  inputMode: "numeric",
  suffix: "шт",
} as const;

function SubmitRow({ label, pending, onCancel }: { label: string; pending: boolean; onCancel: () => void }) {
  return (
    <div className="card-actions">
      <Button type="primary" htmlType="submit" loading={pending}>
        {label}
      </Button>
      <Button onClick={onCancel}>Отмена</Button>
    </div>
  );
}

function ServerError({ error }: { error: unknown }) {
  const box = useRef<HTMLDivElement>(null);
  // На телефоне объяснение отказа появляется у нижнего края панели — показываем его целиком.
  useEffect(() => {
    if (error) box.current?.scrollIntoView({ block: "nearest" });
  }, [error]);
  if (!error) return null;
  return (
    <div ref={box} style={{ paddingBottom: 16 }}>
      <Alert
        type="error"
        showIcon
        title="Операция не сохранена"
        description={errorText(error)}
      />
    </div>
  );
}

interface PurchaseValues {
  product: number | typeof NEW_PRODUCT;
  new_product_name?: string;
  date: string;
  quantity: number;
  unit_cost: number;
}

function PurchaseForm({ onClose }: { onClose: () => void }) {
  const { message } = App.useApp();
  const { data: meta } = useMeta();
  const add = useAddPurchase();
  const [form] = Form.useForm<PurchaseValues>();
  const product = Form.useWatch("product", form);
  const count = Form.useWatch("quantity", form);
  const cost = Form.useWatch("unit_cost", form);

  if (!meta) return <Loading />;

  return (
    <Form
      form={form}
      layout="vertical"
      requiredMark={false}
      initialValues={{ date: today(), quantity: 1 }}
      onFinish={(values) =>
        add.mutate(
          {
            date: values.date,
            quantity: values.quantity,
            unit_cost: toKopecks(values.unit_cost),
            ...(values.product === NEW_PRODUCT
              ? { new_product_name: values.new_product_name?.trim() }
              : { product_id: values.product }),
          },
          {
            onSuccess: () => {
              message.success("Поступление добавлено, показатели пересчитаны");
              onClose();
            },
          },
        )
      }
    >
      <Form.Item name="product" label="Товар" rules={required("Выберите товар")}>
        <Select
          placeholder="Выберите товар"
          options={[
            ...meta.products.map((item) => ({ value: item.id, label: item.name })),
            { value: NEW_PRODUCT, label: "Новый товар…" },
          ]}
        />
      </Form.Item>
      {product === NEW_PRODUCT && (
        <Form.Item
          name="new_product_name"
          label="Название нового товара"
          rules={[{ required: true, whitespace: true, message: "Введите название" }]}
        >
          <Input maxLength={80} placeholder="Например, Товар В" />
        </Form.Item>
      )}
      <Form.Item name="date" label="Дата поступления" rules={required("Укажите дату")}>
        <DateField allowClear={false} />
      </Form.Item>
      <div className="form-row">
        <Form.Item name="quantity" label="Количество" rules={required("Укажите количество")}>
          <InputNumber {...quantityInput} />
        </Form.Item>
        <Form.Item name="unit_cost" label="Цена закупки за штуку" rules={required("Укажите цену")}>
          <InputNumber {...moneyInput} />
        </Form.Item>
      </div>
      <div className="form-summary">
        Сумма поступления: <b className="num">{money(toKopecks((count ?? 0) * (cost ?? 0)))}</b>
        <div className="muted" style={{ fontSize: 13 }}>
          Поступление задним числом пересчитает себестоимость более поздних продаж.
        </div>
      </div>
      <ServerError error={add.error} />
      <SubmitRow label="Добавить поступление" pending={add.isPending} onCancel={onClose} />
    </Form>
  );
}

interface SaleValues {
  product_id: number;
  marketplace_id: number;
  date: string;
  quantity: number;
  unit_price: number;
  expenses: Record<string, number | null>;
}

function SaleForm({ onClose }: { onClose: () => void }) {
  const { message } = App.useApp();
  const { data: meta } = useMeta();
  const add = useAddSale();
  const [form] = Form.useForm<SaleValues>();
  const productId = Form.useWatch("product_id", form);
  const date = Form.useWatch("date", form);
  const count = Form.useWatch("quantity", form);
  const price = Form.useWatch("unit_price", form);
  const expenses = Form.useWatch("expenses", form);
  const stock = useStock(date);

  if (!meta) return <Loading />;

  const available = stock.data?.products.find((item) => item.product_id === productId)?.quantity;
  const revenue = toKopecks((count ?? 0) * (price ?? 0));
  const expensesTotal = Object.values(expenses ?? {}).reduce<number>(
    (total, value) => total + toKopecks(value),
    0,
  );

  return (
    <Form
      form={form}
      layout="vertical"
      requiredMark={false}
      initialValues={{ date: today(), quantity: 1, marketplace_id: meta.marketplaces[0]?.id }}
      onFinish={(values) =>
        add.mutate(
          {
            date: values.date,
            product_id: values.product_id,
            marketplace_id: values.marketplace_id,
            quantity: values.quantity,
            unit_price: toKopecks(values.unit_price),
            expenses: Object.fromEntries(
              Object.entries(values.expenses ?? {})
                .map(([code, value]) => [code, toKopecks(value)] as const)
                .filter(([, value]) => value > 0),
            ),
          },
          {
            onSuccess: () => {
              message.success("Продажа добавлена, показатели пересчитаны");
              onClose();
            },
          },
        )
      }
    >
      <Form.Item name="product_id" label="Товар" rules={required("Выберите товар")}>
        <Select
          placeholder="Выберите товар"
          options={meta.products.map((item) => ({ value: item.id, label: item.name }))}
        />
      </Form.Item>
      <Form.Item name="marketplace_id" label="Маркетплейс" rules={required("Выберите маркетплейс")}>
        <Segmented
          block
          options={meta.marketplaces.map((item) => ({ value: item.id, label: item.name }))}
        />
      </Form.Item>
      <Form.Item
        name="date"
        label="Дата продажи"
        rules={required("Укажите дату")}
        extra={
          productId !== undefined && date && available !== undefined
            ? `На складе на ${fullDate(date)}: ${quantity(available)}`
            : undefined
        }
      >
        <DateField allowClear={false} />
      </Form.Item>
      <div className="form-row">
        <Form.Item name="quantity" label="Количество" rules={required("Укажите количество")}>
          <InputNumber {...quantityInput} />
        </Form.Item>
        <Form.Item name="unit_price" label="Цена продажи за штуку" rules={required("Укажите цену")}>
          <InputNumber {...moneyInput} />
        </Form.Item>
      </div>
      <div className="form-row form-row-3">
        {meta.expense_types.map((type) => (
          <Form.Item key={type.code} name={["expenses", type.code]} label={type.name}>
            <InputNumber {...moneyInput} placeholder="0" />
          </Form.Item>
        ))}
      </div>
      <div className="form-summary">
        Выручка <b className="num">{money(revenue)}</b>, расходы{" "}
        <b className="num">{money(expensesTotal)}</b>
        <div className="muted" style={{ fontSize: 13 }}>
          Расходы указываются на всю продажу. Себестоимость система посчитает сама по FIFO.
        </div>
      </div>
      <ServerError error={add.error} />
      <SubmitRow label="Добавить продажу" pending={add.isPending} onCancel={onClose} />
    </Form>
  );
}

type ReturnTarget = Extract<FormTarget, { kind: "return" }>;

function ReturnForm({ sale, onClose }: { sale: ReturnTarget["sale"]; onClose: () => void }) {
  const { message } = App.useApp();
  const add = useAddReturn();
  const left = sale.quantity - sale.returned_quantity;
  const [form] = Form.useForm<{ date: string; quantity: number }>();
  const count = Form.useWatch("quantity", form);

  return (
    <Form
      form={form}
      layout="vertical"
      requiredMark={false}
      initialValues={{ date: today() < sale.date ? sale.date : today(), quantity: 1 }}
      onFinish={(values) =>
        add.mutate(
          { sale_id: sale.id, date: values.date, quantity: values.quantity },
          {
            onSuccess: () => {
              message.success("Возврат оформлен, показатели пересчитаны");
              onClose();
            },
          },
        )
      }
    >
      <div className="form-summary">
        <b>
          {sale.product} · {sale.marketplace}
        </b>
        <div className="muted">
          Продажа от {fullDate(sale.date)}: {quantity(sale.quantity)} × {money(sale.unit_price)}. Можно
          вернуть ещё {quantity(left)}.
        </div>
      </div>
      <div className="form-row">
        <Form.Item name="date" label="Дата возврата" rules={required("Укажите дату")}>
          <DateField allowClear={false} />
        </Form.Item>
        <Form.Item name="quantity" label="Количество" rules={required("Укажите количество")}>
          <InputNumber {...quantityInput} max={left} />
        </Form.Item>
      </div>
      <div className="form-summary">
        Выручка уменьшится на <b className="num">{money((count ?? 0) * sale.unit_price)}</b>
        <div className="muted" style={{ fontSize: 13 }}>
          Товар вернётся на склад в свои партии, себестоимость уменьшится. Расходы маркетплейса по
          продаже остаются.
        </div>
      </div>
      <ServerError error={add.error} />
      <SubmitRow label="Оформить возврат" pending={add.isPending} onCancel={onClose} />
    </Form>
  );
}

const TITLES: Record<FormTarget["kind"], string> = {
  purchase: "Новое поступление",
  sale: "Новая продажа",
  return: "Возврат",
};

export function OperationFormDrawer({ target, onClose }: { target: FormTarget | null; onClose: () => void }) {
  const layout = useDrawerLayout(480);
  // Заголовок сохраняется на время анимации закрытия, когда target уже сброшен.
  const [lastKind, setLastKind] = useState<FormTarget["kind"]>("purchase");
  if (target && target.kind !== lastKind) setLastKind(target.kind);

  return (
    <Drawer open={target !== null} onClose={onClose} title={TITLES[lastKind]} destroyOnHidden {...layout}>
      {target?.kind === "purchase" && <PurchaseForm onClose={onClose} />}
      {target?.kind === "sale" && <SaleForm onClose={onClose} />}
      {target?.kind === "return" && <ReturnForm sale={target.sale} onClose={onClose} />}
    </Drawer>
  );
}
