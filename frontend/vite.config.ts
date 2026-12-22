import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// В разработке интерфейс отдаёт Vite, а запросы к /api уходят в локальный бэкенд.
export default defineConfig({
  plugins: [react()],
  build: {
    // Весь интерфейс — один файл: почти весь его вес — Ant Design, который нужен уже на первом экране,
    // поэтому деление на части ничего не ускорит. Порог предупреждения поднят под фактический размер.
    chunkSizeWarningLimit: 1500,
  },
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
