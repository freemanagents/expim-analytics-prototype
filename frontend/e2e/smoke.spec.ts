import { expect, test } from "@playwright/test";
import type { Locator, Page } from "@playwright/test";

// Эталонные цифры посчитаны вручную по данным из задания (см. README).
// \s в шаблонах совпадает с неразрывным пробелом между разрядами и перед знаком рубля.

const kpi = (page: Page, metric: string) => page.getByTestId(`kpi-${metric}`);

/** Пункт открытого выпадающего списка (видимая строка, а не её скрытый двойник для экранных читалок). */
const option = (page: Page, name: string) =>
  page.locator(".ant-select-item-option", { hasText: name });

/** Выбор значения в выпадающем списке формы: поле находится по подписи. */
async function choose(page: Page, scope: Locator, label: string, name: string) {
  await scope.locator(".ant-form-item", { hasText: label }).locator(".ant-select").click();
  await option(page, name).click();
}

/** Снимок экрана для просмотра глазами. Сначала даём закончиться анимациям панелей и списков. */
async function shot(page: Page, name: string, fullPage = false) {
  const project = test.info().project.name;
  await page.waitForTimeout(400);
  await page.screenshot({ path: `e2e/screenshots/${project}-${name}.png`, fullPage });
}

/** Ввод даты в поле формы; iso — ГГГГ-ММ-ДД. */
async function setDate(form: Locator, label: string, isMobile: boolean, iso: string) {
  const field = form.getByLabel(label);
  if (isMobile) {
    await field.fill(iso);
  } else {
    // Как человек: открыть календарь, заменить дату с клавиатуры, подтвердить.
    const [year, month, day] = iso.split("-");
    await field.click();
    await field.press("ControlOrMeta+a");
    await field.pressSequentially(`${day}.${month}.${year}`);
    await field.press("Enter");
    await expect(field).toHaveValue(`${day}.${month}.${year}`);
  }
}

/** Дата продажи в форме. Подсказка об остатке подтверждает, что форма приняла именно эту дату. */
async function setSaleDate(form: Locator, isMobile: boolean) {
  await setDate(form, "Дата продажи", isMobile, "2026-12-08");
  await expect(form.getByText(/На складе на 08\.12\.2026: 3\sшт/)).toBeVisible();
}

test.beforeEach(async ({ request }) => {
  const response = await request.post("/api/admin/reset");
  expect(response.ok()).toBeTruthy();
});

test("обзор отвечает на вопросы собственника", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error" || message.type() === "warning") problems.push(message.text());
  });
  page.on("pageerror", (error) => problems.push(error.message));

  await page.goto("/");
  await expect(kpi(page, "profit")).toContainText(/1\s610\s₽/);
  await expect(kpi(page, "profit")).toContainText(/23,33\s%/);
  await expect(kpi(page, "revenue")).toContainText(/6\s900\s₽/);
  await expect(kpi(page, "cogs")).toContainText(/4\s000\s₽/);
  await expect(kpi(page, "expenses")).toContainText(/1\s290\s₽/);
  await expect(kpi(page, "stock")).toContainText(/2\s800\s₽/);
  await expect(page.getByText("Какие товары приносят прибыль")).toBeVisible();
  await expect(page.getByText("Где самые высокие расходы")).toBeVisible();
  await shot(page, "overview-top");
  await shot(page, "overview", true);

  // Страница не шире экрана: на телефоне ничего не уезжает за край.
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  expect(problems).toEqual([]);
});

test("показатель раскрывается до операций", async ({ page }) => {
  await page.goto("/");
  await kpi(page, "profit").click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("Из чего сложилась прибыль")).toBeVisible();
  await expect(drawer.getByTestId("breakdown-total")).toHaveText(/1\s610\s₽/);
  // 3 продажи + 4 списания партий + 9 расходов
  await expect(drawer.getByText(/16\sстрок/)).toBeVisible();
  await shot(page, "breakdown");

  // Из строки расшифровки открывается продажа с партиями FIFO.
  await drawer.getByRole("button", { name: /Продажа · Товар А · Ozon/ }).click();
  const sale = page.getByRole("dialog").filter({ hasText: "Себестоимость по FIFO" });
  await expect(sale.getByText(/из партии от 01\.12\.2026/)).toBeVisible();
  await expect(sale.getByText(/из партии от 03\.12\.2026/)).toBeVisible();
  await shot(page, "sale-detail");
});

test("фильтр периода пересчитывает показатели", async ({ page }) => {
  await page.goto("/?from=2026-12-06&to=2026-12-07");
  await expect(kpi(page, "profit")).toContainText(/960\s₽/);
  await expect(kpi(page, "profit")).toContainText(/24,62\s%/);
  await expect(kpi(page, "revenue")).toContainText(/3\s900\s₽/);

  // Остатки считаются на конец периода: до продаж на складе было товара на 6 800 ₽.
  await page.goto("/?to=2026-12-04");
  await expect(kpi(page, "stock")).toContainText(/6\s800\s₽/);

  await page.goto("/");
  await page.getByRole("button", { name: "7 дней" }).click();
  await expect(page).toHaveURL(/from=2026-12-01&to=2026-12-07/);
  await expect(kpi(page, "profit")).toContainText(/1\s610\s₽/);
});

test("невозможная дата в адресе не ломает экран", async ({ page }) => {
  // Ссылку могли поправить руками или обрезать: такой границы периода просто нет.
  await page.goto("/?from=2026-13-45&to=1999-01-01");
  await expect(kpi(page, "profit")).toContainText(/1\s610\s₽/);

  await page.goto("/?from=2026-02-30");
  await expect(kpi(page, "profit")).toContainText(/1\s610\s₽/);
});

test("новая продажа сразу меняет показатели, сброс возвращает исходные", async ({ page, isMobile }) => {
  await page.goto("/operations");
  await shot(page, "operations", true);
  await page.getByRole("button", { name: /Продажа$/ }).click();
  const form = page.getByRole("dialog");

  await choose(page, form, "Товар", "Товар Б");
  await setSaleDate(form, isMobile);
  await form.getByLabel("Цена продажи за штуку").fill("1300");
  await form.getByLabel("Комиссия").fill("130");
  await shot(page, "sale-form");
  await form.getByRole("button", { name: "Добавить продажу" }).click();
  await expect(page.getByText("Продажа добавлена, показатели пересчитаны")).toBeVisible();
  // Продажа записана той датой, которую ввели, а не сегодняшней.
  await expect(page.getByRole("main").getByText(/08\.12\.2026/).first()).toBeVisible();

  await page.goto("/");
  await expect(kpi(page, "revenue")).toContainText(/8\s200\s₽/);
  await expect(kpi(page, "cogs")).toContainText(/4\s600\s₽/);
  await expect(kpi(page, "profit")).toContainText(/2\s180\s₽/);

  await page.goto("/integrations");
  await page.getByRole("button", { name: "Сбросить демо-данные" }).click();
  await page.getByRole("button", { name: "Сбросить", exact: true }).click();
  await expect(page.getByText("Данные сброшены к исходным")).toBeVisible();
  await page.goto("/");
  await expect(kpi(page, "profit")).toContainText(/1\s610\s₽/);
});

test("поступление задним числом переоценивает более поздние продажи", async ({ page, isMobile }) => {
  await page.goto("/operations");
  await page.getByRole("button", { name: /Поступление$/ }).click();
  const form = page.getByRole("dialog");

  await choose(page, form, "Товар", "Товар А");
  await setDate(form, "Дата поступления", isMobile, "2026-11-30");
  await form.getByLabel("Цена закупки за штуку").fill("500");
  await form.getByRole("button", { name: "Добавить поступление" }).click();
  await expect(page.getByText("Поступление добавлено, показатели пересчитаны")).toBeVisible();

  // Партия по 500 ₽ встала первой в очереди FIFO: продажа 05.12 стоит 1 300 ₽ вместо 1 800 ₽.
  await page.goto("/");
  await expect(kpi(page, "revenue")).toContainText(/6\s900\s₽/);
  await expect(kpi(page, "cogs")).toContainText(/3\s500\s₽/);
  await expect(kpi(page, "profit")).toContainText(/2\s110\s₽/);
  await expect(kpi(page, "profit")).toContainText(/30,58\s%/);
  await expect(kpi(page, "stock")).toContainText(/3\s800\s₽/);
});

test("возврат оформляется из карточки продажи и уменьшает выручку и себестоимость", async ({ page, isMobile }) => {
  await page.goto("/");
  await kpi(page, "revenue").click();
  await page.getByRole("dialog").getByRole("button", { name: /Продажа · Товар А · Ozon/ }).click();
  await page.getByRole("button", { name: "Оформить возврат" }).click();
  const form = page.getByRole("dialog").filter({ hasText: "Дата возврата" });

  await setDate(form, "Дата возврата", isMobile, "2026-12-08");
  await shot(page, "return-form");
  await form.getByRole("button", { name: "Оформить возврат" }).click();
  await expect(page.getByText("Возврат оформлен, показатели пересчитаны")).toBeVisible();

  await page.goto("/");
  await expect(kpi(page, "revenue")).toContainText(/5\s400\s₽/);
  await expect(kpi(page, "cogs")).toContainText(/3\s000\s₽/);
  await expect(kpi(page, "profit")).toContainText(/1\s110\s₽/);
  await expect(kpi(page, "profit")).toContainText(/20,56\s%/);
  // Вернувшаяся единица снова на складе: 2 шт товара А по 1 000 ₽ и 3 шт товара Б по 600 ₽.
  await expect(kpi(page, "stock")).toContainText(/3\s800\s₽/);
});

test("продажа сверх остатка отклоняется с понятным объяснением", async ({ page, isMobile }) => {
  await page.goto("/operations");
  await page.getByRole("button", { name: /Продажа$/ }).click();
  const form = page.getByRole("dialog");
  await choose(page, form, "Товар", "Товар Б");
  await setSaleDate(form, isMobile);
  await form.getByLabel("Количество").fill("4");
  await form.getByLabel("Цена продажи за штуку").fill("1300");
  await form.getByRole("button", { name: "Добавить продажу" }).click();
  await expect(form.getByText(/Недостаточно остатка: на 08\.12\.2026/)).toBeVisible();
  await shot(page, "sale-rejected");
});

test("повторная синхронизация не создаёт дублей, корректировка меняет прошлое", async ({ page }) => {
  await page.goto("/integrations");
  await page.getByRole("button", { name: "Синхронизировать Ozon" }).click();
  await expect(page.getByTestId("sync-result-ozon")).toContainText("новых 0, изменено 0, без изменений 8");

  await page.getByTestId("scenario-wb").click();
  await option(page, "Корректировка задним числом").click();
  await page.getByRole("button", { name: "Синхронизировать Wildberries" }).click();
  await expect(page.getByTestId("sync-result-wb")).toContainText("новых 0, изменено 1, без изменений 3");
  await shot(page, "integrations");

  await page.goto("/");
  await expect(kpi(page, "expenses")).toContainText(/1\s320\s₽/);
  await expect(kpi(page, "profit")).toContainText(/1\s580\s₽/);
});

test("остатки показаны по партиям", async ({ page }) => {
  await page.goto("/stock");
  await expect(page.getByRole("heading", { name: "Остатки" })).toBeVisible();
  await expect(page.getByText(/4\sшт на сумму/)).toBeVisible();
  await shot(page, "stock", true);
});
