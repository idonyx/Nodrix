import { test, expect } from "@playwright/test";
for (const width of [360, 1440])
  test("Разделы " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 820 });
    for (const section of [
      "connections",
      "settings",
      "patches",
      "about",
      "world",
    ]) {
      await page.goto("/app/" + section);
      await expect(page.locator("h1")).toBeVisible();
      if (section === "connections")
        await expect(page.getByText(/demo · Демо/)).toBeVisible();
      if (section === "patches") {
        await page.locator("textarea").fill("--- a\n+++ b\n+hello");
        await expect(page.locator(".plus").last()).toContainText("hello");
      }
      if (section === "about") {
        await page.getByText("Показать успешные тесты").click();
        await expect(page.getByText("Тесты прошли")).toBeVisible();
      }
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
    }
    for (let i = 0; i < 4; i++)
      await page.getByText("Шаг", { exact: true }).click();
    await expect(page.getByText(/клетка занята/)).toBeVisible();
    if (process.env.UPDATE_SCREENS)
      await page.screenshot({ path: "screens/" + width + "-world.png" });
    await page.getByLabel("Ход", { exact: true }).press("End");
    await expect(page.getByText(/Цель достигнута/)).toBeVisible();
    await page.getByLabel("Эпизод").selectOption("1");
    await page.getByLabel("Ход", { exact: true }).press("End");
    await expect(page.getByText(/Лимит исчерпан/)).toBeVisible();
  });
test("Индекс и удаление", async ({ page }) => {
  await page.goto("/app/knowledge");
  await page.locator("input[type=file]").setInputFiles({
    name: "notes.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("Nodrix"),
  });
  await page.getByText("Загрузить").click();
  await expect(page.getByText("Документ обработан")).toBeVisible();
  await page.getByLabel("Поиск по документам").fill("Nodrix");
  await page.getByText("Найти").click();
  await expect(page.locator("blockquote")).toContainText("Nodrix");
  page.on("dialog", (d) => d.accept());
  await page.getByText("Удалить").click();
  await expect(page.getByText("Удалено")).toBeVisible();
  await page.getByText("Найти").click();
  await expect(page.getByText("Источников нет")).toBeVisible();
});
for (const passed of [true, false])
  test("Ветка PR " + passed, async ({ page }) => {
    await page.goto("/");
    await page.getByText("Демо · Проверка PR").click();
    await page.getByRole("button", { name: "Запустить" }).click();
    await page
      .locator("textarea[name=input]")
      .fill(JSON.stringify({ passed, diff: "- return 1\n+ return 2" }));
    await page.getByText("Начать").click();
    await expect(
      page.getByRole("heading", {
        name: passed ? "Тесты прошли" : "Нужна проверка",
      }),
    ).toBeVisible();
    await expect(page.locator(".step.skipped")).toContainText(
      passed ? "fix" : "ok",
    );
  });
test("Отмена", async ({ page }) => {
  await page.goto("/");
  await page.getByText("Открыть пример").click();
  await page.getByRole("button", { name: "Запустить" }).click();
  await page.locator("textarea[name=input]").fill('{"slow":true}');
  await page.getByText("Начать").click();
  await page.getByText("Остановить").click();
  await expect(page.getByText("Отменено", { exact: true })).toBeVisible();
});
test("Мир сервера", async ({ page }) => {
  await page.goto("/");
  await page.getByText("DSL", { exact: true }).click();
  await page
    .getByLabel("Исходник DSL")
    .fill(
      'node start input {}\nnode sim world_action {"seed":123,"limit":6}\nnode end report {}\nstart -> sim\nsim -> end',
    );
  await page.getByText("Применить", { exact: true }).click();
  await page.getByRole("button", { name: "Запустить" }).click();
  await page.getByText("Начать").click();
  await page.getByLabel("Ход", { exact: true }).press("End", { timeout: 8000 });
  await expect(page.getByText(/Лимит исчерпан/)).toBeVisible();
});
test("Нет передачи без согласия и подключения", async ({ page }) => {
  let runs = 0;
  await page.route("**/workspaces/*/runs", (route) => {
    runs++;
    return route.abort();
  });
  await page.goto("/");
  await page.getByText("DSL", { exact: true }).click();
  await page
    .getByLabel("Исходник DSL")
    .fill(
      'node start input {}\nnode model llm {"provider":"openai","query":"Test"}\nnode end report {}\nstart -> model\nmodel -> end',
    );
  await page.getByText("Применить", { exact: true }).click();
  await page.getByRole("button", { name: "Запустить" }).click();
  await page.getByText("Начать").click();
  await expect(page.getByRole("checkbox")).not.toBeChecked();
  await page.getByRole("checkbox").check();
  await page.getByText("Начать").click();
  await expect(page.getByText(/Недоступно подключение openai/)).toBeVisible();
  expect(runs).toBe(0);
});

test("Отключённый GitHub", async ({ page }) => {
  await page.goto("/app/connections");
  await page.getByLabel(/Номер PR/).fill("12");
  await page.getByText("Импортировать PR").click();
  await expect(page.getByText(/GitHub недоступен/)).toBeVisible();
});
