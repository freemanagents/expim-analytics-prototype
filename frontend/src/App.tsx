import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntApp, Button, ConfigProvider, Result } from "antd";
import ruRU from "antd/locale/ru_RU";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import { ApiError } from "./api/client";
import { AppLayout } from "./layout/AppLayout";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { OperationsPage } from "./pages/OperationsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { StockPage } from "./pages/StockPage";
import { UiProvider } from "./state/ui";
import { theme } from "./theme";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Отказы «не найдено» и «некорректный запрос» повторять бессмысленно; сбой сети — один раз.
      retry: (failures, error) =>
        !(error instanceof ApiError && error.status >= 400 && error.status < 500) && failures < 1,
      staleTime: 5_000,
    },
  },
});

function NotFound() {
  return (
    <Result
      status="404"
      title="Такой страницы нет"
      extra={
        <Link to="/">
          <Button type="primary">Открыть обзор</Button>
        </Link>
      }
    />
  );
}

export function App() {
  return (
    <ConfigProvider locale={ruRU} theme={theme}>
      <AntApp>
        <QueryClientProvider client={queryClient}>
          <BrowserRouter>
            <UiProvider>
              <Routes>
                <Route element={<AppLayout />}>
                  <Route index element={<OverviewPage />} />
                  <Route path="operations" element={<OperationsPage />} />
                  <Route path="stock" element={<StockPage />} />
                  <Route path="integrations" element={<IntegrationsPage />} />
                  <Route path="*" element={<NotFound />} />
                </Route>
              </Routes>
            </UiProvider>
          </BrowserRouter>
        </QueryClientProvider>
      </AntApp>
    </ConfigProvider>
  );
}
