import { createContext, useCallback, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";

import type { Metric, Sale } from "../api/types";
import { MetricBreakdownDrawer } from "../components/MetricBreakdownDrawer";
import { OperationFormDrawer } from "../components/OperationFormDrawer";
import { SaleDetailDrawer } from "../components/SaleDetailDrawer";

// Панели расшифровок и формы открываются с любого экрана, поэтому их состояние общее.

export interface BreakdownTarget {
  metric: Metric;
  productId?: number;
  marketplaceId?: number;
  opType?: string;
  /** Подпись среза для заголовка: «Товар А · Ozon», «Комиссия» и т. п. */
  scope?: string;
}

export type FormTarget =
  | { kind: "purchase" }
  | { kind: "sale" }
  | { kind: "return"; sale: Pick<Sale, "id" | "date" | "product" | "marketplace" | "quantity" | "returned_quantity" | "unit_price"> };

interface Ui {
  openBreakdown: (target: BreakdownTarget) => void;
  openSale: (saleId: number) => void;
  openForm: (target: FormTarget) => void;
}

const UiContext = createContext<Ui | null>(null);

export function UiProvider({ children }: { children: ReactNode }) {
  const [breakdown, setBreakdown] = useState<BreakdownTarget | null>(null);
  const [saleId, setSaleId] = useState<number | null>(null);
  const [form, setForm] = useState<FormTarget | null>(null);

  const openBreakdown = useCallback((target: BreakdownTarget) => setBreakdown(target), []);
  const openSale = useCallback((id: number) => setSaleId(id), []);
  const openForm = useCallback((target: FormTarget) => setForm(target), []);
  const ui = useMemo(() => ({ openBreakdown, openSale, openForm }), [openBreakdown, openSale, openForm]);

  return (
    <UiContext.Provider value={ui}>
      {children}
      <MetricBreakdownDrawer target={breakdown} onClose={() => setBreakdown(null)} />
      <SaleDetailDrawer saleId={saleId} onClose={() => setSaleId(null)} />
      <OperationFormDrawer target={form} onClose={() => setForm(null)} />
    </UiContext.Provider>
  );
}

export function useUi(): Ui {
  const ui = useContext(UiContext);
  if (!ui) throw new Error("useUi вызывается вне UiProvider");
  return ui;
}
