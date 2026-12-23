import { test, expect } from "@playwright/test";

let sequence = 0;
function uniqueEmail(prefix: string) {
  sequence += 1;
  return `${prefix}-${Date.now()}-${process.pid}-${sequence}@example.test`;
}
const password = "CorrectHorse123";

async function register(
  page: import("@playwright/test").Page,
  options: { email?: string; name?: string; workspace?: string; password?: string } = {},
) {
  const email = options.email ?? uniqueEmail("ui");
  await page.goto("/app/register");
  await expect(
    page.getByRole("heading", { name: "Создайте рабочее пространство" }),
  ).toBeVisible();
  await page.getByLabel("Имя", { exact: true }).fill(options.name ?? "UI Owner");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page
    .getByLabel("Пароль · не короче 12 символов", { exact: true })
    .fill(options.password ?? password);
  if (options.workspace)
    await page
      .getByLabel("Название пространства · необязательно", { exact: true })
      .fill(options.workspace);
  await page.getByRole("button", { name: "Создать аккаунт" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("button", { name: "Запустить" })).toBeDisabled();
  return email;
}

test("публичный вход, запуск, выход и восстановление доступа", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const email = await register(page, { workspace: "UI Workspace" });

  // A real public run goes through cookie session + CSRF and the background worker.
  await page.getByText("Открыть пример").click();
  await expect(page.getByText("Сохранено")).toBeVisible();
  await page.getByRole("button", { name: "Запустить" }).click();
  await page.getByText("Начать", { exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Привет, мир!" }),
  ).toBeVisible();

  await page.goto("/app/settings");
  await expect(
    page.getByRole("heading", { name: "Рабочее пространство" }),
  ).toBeVisible();
  await expect(page.getByText(email).first()).toBeVisible();
  await expect(page.getByText("UI Workspace").first()).toBeVisible();
  await expect(page.getByText(/Обзор активности/)).toBeVisible();
  if (process.env.UPDATE_SCREENS)
    await page.screenshot({ path: "web/screens/1440-settings.png" });

  await page.getByRole("button", { name: "Выйти", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading", { name: "Вход в Nodrix" })).toBeVisible();

  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("button", { name: "Запустить" })).toBeDisabled();

  await page.goto("/app/forgot-password");
  await page.getByLabel("Email аккаунта").fill(email);
  await page.getByRole("button", { name: "Восстановить доступ" }).click();
  await expect(page.getByText(/Если аккаунт с таким email существует/)).toBeVisible();
  await page.getByRole("link", { name: "Открыть ссылку сброса" }).click();
  await expect(page.getByRole("heading", { name: "Новый пароль" })).toBeVisible();
  await page
    .getByLabel("Новый пароль · не короче 12 символов", { exact: true })
    .fill("NewCorrectHorse456");
  await page.getByLabel("Повторите пароль", { exact: true }).fill("NewCorrectHorse456");
  await page.getByRole("button", { name: "Сохранить новый пароль" }).click();
  await expect(page.getByText(/Пароль изменён/)).toBeVisible();
  await page.getByRole("link", { name: "Войти с новым паролем" }).click();
  await expect(page.getByRole("heading", { name: "Вход в Nodrix" })).toBeVisible();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill("NewCorrectHorse456");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("button", { name: "Запустить" })).toBeDisabled();
});

test("пространства, квоты и участники через интерфейс", async ({ page, browser }) => {
  const ownerEmail = await register(page, { workspace: "First UI" });
  const bobEmail = uniqueEmail("bob");
  const bobContext = await browser.newContext();
  const bobPage = await bobContext.newPage();
  await register(bobPage, { email: bobEmail, name: "Bob UI", workspace: "Bob UI Space" });
  await bobContext.close();

  await page.goto("/app/settings");
  await expect(page.getByText(ownerEmail).first()).toBeVisible();
  await page.getByLabel("Новое пространство", { exact: true }).fill("Second UI");
  await page.getByRole("button", { name: "Создать пространство" }).click();
  await expect(page).toHaveURL(/\/app\/settings$/);
  await expect(
    page.getByRole("heading", { name: /Пространство · Second UI/ }),
  ).toBeVisible();

  await page.getByLabel("Запусков в сутки").fill("7");
  await page.getByRole("button", { name: "Сохранить квоты" }).click();
  await expect(page.getByText("Квоты сохранены")).toBeVisible();
  await expect(page.getByLabel("Запусков в сутки")).toHaveValue("7");

  await page
    .getByLabel("Email зарегистрированного пользователя", { exact: true })
    .fill(bobEmail);
  await page.locator('select[name="role"]').selectOption("viewer");
  await page.getByRole("button", { name: "Добавить участника" }).click();
  await expect(page.getByText("Участник добавлен")).toBeVisible();
  await expect(page.getByText(bobEmail).first()).toBeVisible();
  await expect(page.getByLabel("Роль " + bobEmail)).toHaveValue("viewer");

  // The second workspace exists and can be selected without losing the first.
  await expect(page.getByText(/Second UI/).first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    await page.evaluate(() => window.innerWidth),
  );
});

for (const width of [360, 1440])
  test("вход без горизонтальной прокрутки " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 860 });
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Вход в Nodrix" })).toBeVisible();
    if (process.env.UPDATE_SCREENS)
      await page.screenshot({ path: "web/screens/" + width + "-login.png" });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    await page.goto("/app/register");
    await expect(
      page.getByRole("heading", { name: "Создайте рабочее пространство" }),
    ).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  });

test("публичная страница, robots и sitemap не открывают приватные разделы", async ({
  page,
  request,
}) => {
  await page.goto("/welcome");
  await expect(
    page.getByRole("heading", { name: /Соберите процесс/ }),
  ).toBeVisible();
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/welcome");
    await expect(
      page.getByRole("heading", { name: /Соберите процесс/ }),
    ).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    if (process.env.UPDATE_SCREENS)
      await page.screenshot({ path: "web/screens/" + width + "-landing.png", fullPage: true });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/welcome");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    "index, follow",
  );
  await expect(page.locator(".landing figure img")).toHaveCount(3);

  const robots = await request.get("/robots.txt");
  expect(robots.status()).toBe(200);
  const text = await robots.text();
  expect(text).toContain("Allow: /welcome");
  expect(text).toContain("Allow: /privacy");
  expect(text).toContain("Disallow: /app/");
  expect(text).toContain("Sitemap:");
  const sitemap = await request.get("/sitemap.xml");
  expect(sitemap.status()).toBe(200);
  const xml = await sitemap.text();
  expect(xml).toContain("/welcome</loc>");
  expect(xml).toContain("/privacy</loc>");
  expect(xml).not.toContain("/app/");

  await page.goto("/privacy");
  await expect(
    page.getByRole("heading", { name: "Данные и конфиденциальность" }),
  ).toBeVisible();
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    "index, follow",
  );
  const icon = await request.get("/favicon.svg");
  expect(icon.status()).toBe(200);
  const manifest = await request.get("/manifest.webmanifest");
  expect(manifest.status()).toBe(200);

  await page.goto("/");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    /noindex/,
  );
});
