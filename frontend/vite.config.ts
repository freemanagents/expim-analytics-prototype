import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// В разработке интерфейс отдаёт Vite, а запросы к /api уходят в локальный бэкенд.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
