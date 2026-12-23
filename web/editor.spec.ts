import { test, expect } from "@playwright/test";
import bad from "../contracts/fixtures/dsl/reference-request.json" with { type: "json" };
for (const width of [360, 1440])
  test("hello " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: width === 360 ? 800 : 900 });
    await page.goto("/");
    const press = (key: string) => page.keyboard.press(key);
    const button = (name: string) => page.getByRole("button", { name }).first();
    async function enter(name: string) {
      const target = button(name);
      await expect(target).toBeVisible();
      for (
        let i = 0;
        i < 40 &&
        !(await target.evaluate((el) => el === document.activeElement));
        i++
      )
        await press("Tab");
      await expect(target).toBeFocused();
      await press("Enter");
    }
    async function shot(view: string) {
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      if (process.env.UPDATE_SCREENS)
        await page.screenshot({
          path: "screens/" + width + "-" + view + ".png",
        });
    }
    await expect(button("Запустить")).toBeDisabled();
    await shot("empty");
    await enter("Добавить вход");
    await enter("Следующий шаг");
    await page.getByLabel("Текст", { exact: true }).fill("Проверка");
    await enter("Следующий шаг");
    await enter("Убрать связь");
    await page.getByLabel("Добавить родителя").selectOption("message");
    await press("Escape");
    await enter("DSL");
    const source = page.getByLabel("Исходник DSL");
    const good = await source.inputValue();
    expect(good).toContain("Проверка");
    await source.fill(bad.source);
    await enter("Строка 3");
    await expect(source).toBeFocused();
    await expect(button("Запустить")).toBeDisabled();
    await source.fill(good.replace("Проверка", "Готово из DSL!"));
    await enter("Применить");
    await shot("dsl");
    await press("Control+s");
    await expect(button("Сохранено")).toBeVisible();
    await page.reload();
    await expect(button("Запустить")).toBeEnabled();
    await page.waitForTimeout(300);
    await shot("editor");
    await enter("Запустить");
    await enter("Начать");
    await expect(
      page.getByRole("heading", { name: "Готово из DSL!" }),
    ).toBeVisible();
    await expect(page.locator(".runs summary").first()).toContainText(
      "Версия 1",
    );
    await shot("report");
    await page.reload();
    await expect(page.getByText("Выполнено", { exact: true })).toBeVisible();
    if (width === 360) await page.locator(".mobile summary").click();
    await page.getByRole("link", { name: "Запуски", exact: true }).click();
    await page.getByLabel("Статус").selectOption("succeeded");
    await expect(
      page.getByRole("link", { name: /Выполнено/ }).first(),
    ).toBeVisible();
  });
test("два окна", async ({ page, context }) => {
  await page.goto("/");
  await page.getByText("Открыть пример").click();
  await expect(page.getByText("Сохранено")).toBeVisible();
  const second = await context.newPage();
  await second.goto(page.url());
  await expect(second.getByText("Сохранено")).toBeVisible();
  await page.getByLabel("Название процесса").fill("Первая");
  await expect(page.getByText("Сохранено")).toBeVisible();
  await second.getByLabel("Название процесса").fill("Вторая");
  await second.getByText("Сохранить копию").click({ timeout: 4000 });
  await expect(second).not.toHaveURL(page.url());
  await page.reload();
  await expect(page.getByLabel("Название процесса")).toHaveValue("Первая");
});

test("ошибочный текст сохраняется отдельно от схемы", async ({ page }) => {
  await page.goto("/");
  await page.getByText("Открыть пример").click();
  await page.getByText("DSL", { exact: true }).click();
  const source = page.getByLabel("Исходник DSL");
  const good = await source.inputValue();
  await source.fill(good + "result -> message");
  await expect(page.getByText(/Цикл/i)).toBeVisible();
  await expect(page.getByText("Сохранено")).toBeVisible();
  await page.reload();
  await expect(source).toHaveValue(good + "result -> message");
  await expect(page.getByText("Схема", { exact: true })).toBeDisabled();
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByText("Вернуть рабочий текст").click();
  await expect(source).toHaveValue(good);
});

test("потерянный ответ, перезагрузка в процессе и повтор версии", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByText("Открыть пример").click();
  await page.getByRole("button", { name: "Запустить" }).click();
  await page.getByLabel("Вход (JSON)").fill('{"slow":true}');
  const keys: string[] = [];
  await page.route("**/api/v1/workspaces/*/runs", async (route) => {
    const req = route.request();
    if (req.method() !== "POST") return route.continue();
    keys.push(req.headers()["idempotency-key"]);
    if (keys.length === 1) {
      const res = await route.fetch();
      expect(res.status()).toBe(202);
      return route.abort();
    }
    return route.continue();
  });
  await page.getByText("Начать").click();
  await expect(page.getByText("Нет связи с платформой")).toBeVisible();
  await page.getByText("Начать").click();
  await expect(page.getByText("Выполняется", { exact: true })).toBeVisible();
  expect(keys[0]).toBeTruthy();
  expect(keys[0]).toBe(keys[1]);
  const url = page.url();
  await page.reload();
  await expect(page.getByText("Выполнено", { exact: true })).toBeVisible({
    timeout: 8000,
  });
  expect(page.url()).toBe(url);
  const summary = page.locator(".runs summary").first();
  await expect(summary).toContainText("Версия 1");
  const version = await summary.textContent();
  await page.getByText("Запустить снова по этой версии").click();
  await page.getByText("Начать").click();
  await expect(page).not.toHaveURL(url);
  await expect(summary).toHaveText(version!);
  await expect(page.getByText("Выполнено", { exact: true })).toBeVisible();
  expect(keys[2]).not.toBe(keys[1]);
});

test("отказ публикации не запускает демо и сохраняет правки", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByText("Открыть пример").click();
  await page.getByRole("button", { name: "DSL", exact: true }).click();
  const source = page.getByLabel("Исходник DSL");
  const changed = (await source.inputValue()).replace("мир!", "мир!!");
  await source.fill(changed);
  await page.getByText("Применить", { exact: true }).click();
  await page.route("**/workflows/*/versions", (route) =>
    route.fulfill({
      status: 503,
      json: { message: "Доступны только примеры M0" },
    }),
  );
  await page.getByRole("button", { name: "Запустить" }).click();
  await page.getByText("Начать").click();
  await expect(page.getByText("Доступны только примеры M0")).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "DSL", exact: true }).click();
  await expect(source).toHaveValue(changed);
});
