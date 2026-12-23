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
      await page.screenshot({ path: "screens/" + width + "-" + view + ".png" });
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
    await source.fill(good.replace("Проверка", "Готово!"));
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
      page.getByRole("dialog").getByRole("heading", { name: "Готово!" }),
    ).toBeVisible();
    await shot("report");
    await press("Escape");
    await expect(button("Запустить")).toBeFocused();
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
  await expect(page.getByText(/Цикл в связях/)).toBeVisible();
  await expect(page.getByText("Сохранено")).toBeVisible();
  await page.reload();
  await expect(source).toHaveValue(good + "result -> message");
  await expect(page.getByText("Схема", { exact: true })).toBeDisabled();
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByText("Вернуть рабочий текст").click();
  await expect(source).toHaveValue(good);
});
