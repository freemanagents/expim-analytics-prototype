import { defineConfig, devices } from "@playwright/test";

// Сквозная проверка идёт по собранному интерфейсу, который отдаёт сам бэкенд, —
// так же, как в контейнере. Перед запуском нужен `npm run build`.
const PORT = 8010;

export default defineConfig({
  testDir: "./e2e",
  // Тесты меняют общую базу, поэтому выполняются по одному.
  workers: 1,
  timeout: 20_000,
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    {
      name: "mobile",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 375, height: 812 },
        isMobile: true,
        hasTouch: true,
        deviceScaleFactor: 2,
      },
    },
  ],
  webServer: {
    command: `uv run uvicorn app.main:app --host 127.0.0.1 --port ${PORT}`,
    cwd: "../backend",
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: !process.env.CI,
    env: { EXPIM_DB_PATH: "data/e2e.db" },
    timeout: 60_000,
  },
});
