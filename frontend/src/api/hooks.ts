import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./client";
import type {
  Breakdown,
  Dashboard,
  Meta,
  Metric,
  Purchase,
  PurchaseInput,
  ReturnInput,
  ReturnRow,
  Sale,
  SaleDetail,
  SaleInput,
  StockReport,
  SyncJournal,
  SyncRun,
} from "./types";

export interface PeriodParams {
  from?: string;
  to?: string;
}

export interface OperationFilter extends PeriodParams {
  productId?: number;
  marketplaceId?: number;
}

export interface BreakdownParams extends OperationFilter {
  metric: Metric;
  opType?: string;
}

export const useMeta = () =>
  useQuery({ queryKey: ["meta"], queryFn: () => api.get<Meta>("/meta") });

export const useDashboard = (period: PeriodParams) =>
  useQuery({
    queryKey: ["dashboard", period.from, period.to],
    queryFn: () => api.get<Dashboard>("/dashboard", { from: period.from, to: period.to }),
  });

export const useBreakdown = (params: BreakdownParams | null) =>
  useQuery({
    queryKey: ["breakdown", params],
    enabled: params !== null,
    queryFn: () =>
      api.get<Breakdown>(`/metrics/${params!.metric}/breakdown`, {
        from: params!.from,
        to: params!.to,
        product_id: params!.productId,
        marketplace_id: params!.marketplaceId,
        op_type: params!.opType,
      }),
  });

export const useStock = (asOf?: string) =>
  useQuery({
    queryKey: ["stock", asOf],
    queryFn: () => api.get<StockReport>("/stock", { as_of: asOf }),
  });

export const usePurchases = (filter: OperationFilter) =>
  useQuery({
    queryKey: ["purchases", filter],
    queryFn: () =>
      api.get<Purchase[]>("/purchases", {
        from: filter.from,
        to: filter.to,
        product_id: filter.productId,
      }),
  });

const operationParams = (filter: OperationFilter) => ({
  from: filter.from,
  to: filter.to,
  product_id: filter.productId,
  marketplace_id: filter.marketplaceId,
});

export const useSales = (filter: OperationFilter) =>
  useQuery({
    queryKey: ["sales", filter],
    queryFn: () => api.get<Sale[]>("/sales", operationParams(filter)),
  });

export const useSaleDetail = (saleId: number | null) =>
  useQuery({
    queryKey: ["sale", saleId],
    enabled: saleId !== null,
    queryFn: () => api.get<SaleDetail>(`/sales/${saleId}`),
  });

export const useReturns = (filter: OperationFilter) =>
  useQuery({
    queryKey: ["returns", filter],
    queryFn: () => api.get<ReturnRow[]>("/returns", operationParams(filter)),
  });

export const useSyncJournal = () =>
  useQuery({ queryKey: ["sync-journal"], queryFn: () => api.get<SyncJournal>("/sync/runs") });

/** Любое изменение данных меняет себестоимость и итоги, поэтому обновляются все запросы. */
function useWrite<TInput, TResult>(write: (input: TInput) => Promise<TResult>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: write,
    onSuccess: () => queryClient.invalidateQueries(),
  });
}

export const useAddPurchase = () =>
  useWrite((input: PurchaseInput) => api.post<{ id: number }>("/purchases", input));

export const useAddSale = () =>
  useWrite((input: SaleInput) => api.post<{ id: number }>("/sales", input));

export const useAddReturn = () =>
  useWrite((input: ReturnInput) => api.post<{ id: number }>("/returns", input));

export type OperationKind = "purchases" | "sales" | "returns";

export const useDeleteOperation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ kind, id }: { kind: OperationKind; id: number }) => api.delete(`/${kind}/${id}`),
    // Карточку только что удалённой продажи не перезапрашиваем: её больше нет.
    onSuccess: (_result, { kind, id }) =>
      queryClient.invalidateQueries({
        predicate: (query) =>
          !(kind === "sales" && query.queryKey[0] === "sale" && query.queryKey[1] === id),
      }),
  });
};

export const useRunSync = () =>
  useWrite(({ source, scenario }: { source: string; scenario: string }) =>
    api.post<SyncRun>(`/sync/${source}`, undefined, { scenario }),
  );

export const useResetDemo = () =>
  useWrite(() => api.post<{ status: string }>("/admin/reset"));
