// Типы ответов API. Контракт описан в docs/api.md. Все суммы — целые копейки.

export interface Pnl {
  revenue: number;
  cogs: number;
  expenses: number;
  expenses_by_type: Record<string, number>;
  profit: number;
  margin_pct: number | null;
}

export interface MarketplacePnl extends Pnl {
  marketplace_id: number;
  marketplace: string;
  marketplace_code: string;
}

export interface ProductPnl extends Pnl {
  product_id: number;
  product: string;
  by_marketplace: MarketplacePnl[];
}

export interface ExpenseType {
  code: string;
  name: string;
}

export interface Dashboard {
  period: { from: string | null; to: string | null };
  total: Pnl;
  by_product: ProductPnl[];
  by_marketplace: MarketplacePnl[];
  expense_types: ExpenseType[];
  stock: {
    as_of: string | null;
    quantity: number;
    value: number;
    by_product: { product_id: number; product: string; quantity: number; value: number }[];
  };
}

export type Metric = "revenue" | "cogs" | "expenses" | "profit" | "stock_value";

export interface BreakdownRow {
  kind: "sale" | "return" | "cost" | "cost_return" | "expense" | "lot";
  date: string;
  product_id: number | null;
  product: string | null;
  marketplace_id: number | null;
  marketplace: string | null;
  sale_id: number | null;
  quantity: number | null;
  unit_amount: number | null;
  lot_date: string | null;
  op_type: string | null;
  op_type_name: string | null;
  amount: number;
}

export interface Breakdown {
  metric: Metric;
  period: { from: string | null; to: string | null };
  total: number;
  rows: BreakdownRow[];
}

export interface StockLot {
  lot_id: number;
  purchased_at: string;
  quantity: number;
  remaining: number;
  unit_cost: number;
  value: number;
}

export interface StockReport {
  as_of: string | null;
  quantity: number;
  value: number;
  products: {
    product_id: number;
    product: string;
    quantity: number;
    value: number;
    lots: StockLot[];
  }[];
}

export type Source = "manual" | "seed" | "ozon" | "wb";

export interface Purchase {
  id: number;
  date: string;
  product_id: number;
  product: string;
  quantity: number;
  unit_cost: number;
  amount: number;
  remaining: number;
  source: Source;
}

export interface Sale {
  id: number;
  date: string;
  product_id: number;
  product: string;
  marketplace_id: number;
  marketplace: string;
  marketplace_code: string;
  quantity: number;
  unit_price: number;
  returned_quantity: number;
  revenue: number;
  cogs: number;
  expenses: number;
  profit: number;
  margin_pct: number | null;
  source: Source;
}

export interface LotPart {
  lot_id: number;
  purchased_at: string;
  quantity: number;
  unit_cost: number;
  amount: number;
}

export interface SaleDetail extends Sale {
  lots: LotPart[];
  expense_items: { code: string; name: string; amount: number }[];
  returns: { id: number; date: string; quantity: number; refund: number; restored: LotPart[] }[];
}

export interface ReturnRow {
  id: number;
  date: string;
  sale_id: number;
  sale_date: string;
  product_id: number;
  product: string;
  marketplace_id: number;
  marketplace: string;
  marketplace_code: string;
  quantity: number;
  refund: number;
  restored_cost: number;
  source: Source;
}

export interface Meta {
  products: { id: number; sku: string; name: string }[];
  marketplaces: { id: number; code: string; name: string }[];
  expense_types: ExpenseType[];
  date_range: { min: string | null; max: string | null };
  scenarios: string[];
}

export interface SyncRun {
  id: number;
  source: string;
  scenario: string;
  started_at: string;
  finished_at: string | null;
  status: "running" | "ok" | "partial";
  fetched: number;
  inserted: number;
  updated: number;
  unchanged: number;
  failed: number;
}

export interface SyncError {
  id: number;
  sync_run_id: number;
  source: string;
  event_type: "sale" | "return" | "finance";
  external_id: string;
  error: string;
  received_at: string;
}

export interface SyncJournal {
  runs: SyncRun[];
  errors: SyncError[];
}

export interface PurchaseInput {
  date: string;
  quantity: number;
  unit_cost: number;
  product_id?: number;
  new_product_name?: string;
}

export interface SaleInput {
  date: string;
  product_id: number;
  marketplace_id: number;
  quantity: number;
  unit_price: number;
  expenses: Record<string, number>;
}

export interface ReturnInput {
  sale_id: number;
  date: string;
  quantity: number;
}
