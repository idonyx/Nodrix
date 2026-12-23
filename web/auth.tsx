import { useEffect, useState } from "react";
import { message, publicRequest, resetWorkspace } from "./api";

type Mode = "login" | "register" | "forgot" | "reset";

const titles: Record<Mode, string> = {
  login: "Вход в Nodrix",
  register: "Создайте рабочее пространство",
  forgot: "Восстановление доступа",
  reset: "Новый пароль",
};

function tokenFromUrl() {
  const fromSearch = new URLSearchParams(location.search).get("token");
  if (fromSearch) return fromSearch;
  const hash = location.hash;
  const query = hash.includes("?") ? hash.slice(hash.indexOf("?") + 1) : "";
  return new URLSearchParams(query).get("token") ?? "";
}

export function AuthScreen({ mode }: { mode: Mode }) {
  const [busy, setBusy] = useState(false);
  const [error, warn] = useState("");
  const [sent, tell] = useState<{
    text: string;
    resetUrl?: string;
  }>();
  const [done, finish] = useState(false);
  const token = tokenFromUrl();
  useEffect(() => {
    document.title = titles[mode] + " · Nodrix";
    warn("");
    tell(undefined);
    finish(false);
  }, [mode]);

  async function act(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    warn("");
    try {
      await work();
    } catch (e) {
      warn(message(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="auth-title">
        <a className="auth-brand" href="/">
          Nodrix
        </a>
        <p className="eyebrow">
          Визуальный конструктор AI-процессов
        </p>
        <h1 id="auth-title">{titles[mode]}</h1>
        {mode === "login" && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              void act(async () => {
                await publicRequest("/auth/login", {
                  email: String(data.get("email")),
                  password: String(data.get("password")),
                });
                resetWorkspace();
                location.assign("/");
              });
            }}
          >
            <label>
              Email
              <input name="email" type="email" autoComplete="email" required autoFocus />
            </label>
            <label>
              Пароль
              <input
                name="password"
                type="password"
                autoComplete="current-password"
                required
                minLength={12}
              />
            </label>
            {error && <p role="alert">{error}</p>}
            <button className="primary" disabled={busy}>
              {busy ? "Проверяем…" : "Войти"}
            </button>
          </form>
        )}
        {mode === "register" && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              void act(async () => {
                await publicRequest("/auth/register", {
                  name: String(data.get("name")),
                  email: String(data.get("email")),
                  password: String(data.get("password")),
                  workspaceName: String(data.get("workspaceName") || "") || undefined,
                });
                resetWorkspace();
                location.assign("/");
              });
            }}
          >
            <label>
              Имя
              <input name="name" autoComplete="name" required maxLength={120} autoFocus />
            </label>
            <label>
              Email
              <input name="email" type="email" autoComplete="email" required />
            </label>
            <label>
              Пароль · не короче 12 символов
              <input
                name="password"
                type="password"
                autoComplete="new-password"
                required
                minLength={12}
                maxLength={256}
                aria-describedby="password-hint"
              />
            </label>
            <small id="password-hint">Используйте буквы и цифры без пробелов по краям.</small>
            <label>
              Название пространства · необязательно
              <input name="workspaceName" maxLength={120} placeholder="Например, «Моя команда»" />
            </label>
            {error && <p role="alert">{error}</p>}
            <button className="primary" disabled={busy}>
              {busy ? "Создаём…" : "Создать аккаунт"}
            </button>
          </form>
        )}
        {mode === "forgot" && (
          <>
            {sent ? (
              <div role="status">
                <p>{sent.text}</p>
                {sent.resetUrl && (
                  <p>
                    <a href={sent.resetUrl}>Открыть ссылку сброса</a>
                    <br />
                    <small>
                      Ссылка показана только потому, что сервер работает в явном
                      отладочном режиме доставки.
                    </small>
                  </p>
                )}
              </div>
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  void act(async () => {
                    const result = await publicRequest<{
                      status: string;
                      resetUrl?: string;
                    }>("/auth/forgot", { email: String(data.get("email")) });
                    tell({
                      text: "Если аккаунт с таким email существует, мы отправили письмо со ссылкой для смены пароля.",
                      resetUrl: result.resetUrl,
                    });
                  });
                }}
              >
                <label>
                  Email аккаунта
                  <input name="email" type="email" autoComplete="email" required autoFocus />
                </label>
                {error && <p role="alert">{error}</p>}
                <button className="primary" disabled={busy}>
                  {busy ? "Отправляем…" : "Восстановить доступ"}
                </button>
              </form>
            )}
          </>
        )}
        {mode === "reset" && (
          <>
            {done ? (
              <div role="status">
                <p>Пароль изменён. Все прежние сессии отозваны.</p>
                <a href="/app/login">Войти с новым паролем</a>
              </div>
            ) : token ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  const password = String(data.get("password"));
                  if (password !== String(data.get("confirm"))) {
                    warn("Пароли не совпадают");
                    return;
                  }
                  void act(async () => {
                    await publicRequest("/auth/reset", { token, password });
                    finish(true);
                  });
                }}
              >
                <label>
                  Новый пароль · не короче 12 символов
                  <input
                    name="password"
                    type="password"
                    autoComplete="new-password"
                    minLength={12}
                    maxLength={256}
                    required
                    autoFocus
                  />
                </label>
                <label>
                  Повторите пароль
                  <input
                    name="confirm"
                    type="password"
                    autoComplete="new-password"
                    minLength={12}
                    maxLength={256}
                    required
                  />
                </label>
                {error && <p role="alert">{error}</p>}
                <button className="primary" disabled={busy}>
                  {busy ? "Сохраняем…" : "Сохранить новый пароль"}
                </button>
              </form>
            ) : (
              <div role="alert">
                <p>В ссылке нет токена восстановления. Запросите новое письмо.</p>
                <a href="/app/forgot-password">Запросить восстановление</a>
              </div>
            )}
          </>
        )}
        <nav className="auth-links" aria-label="Переходы между экранами входа">
          {mode !== "login" && <a href="/app/login">У меня уже есть аккаунт</a>}
          {mode !== "register" && <a href="/app/register">Создать аккаунт</a>}
          {mode !== "forgot" && mode !== "reset" && (
            <a href="/app/forgot-password">Забыли пароль?</a>
          )}
        </nav>
      </section>
      <aside className="auth-aside" aria-label="О продукте">
        <span className="auth-logo" aria-hidden>
          N
        </span>
        <h2>Процессы, которые можно понять и повторить.</h2>
        <ul>
          <li>Соберите DAG на холсте или в DSL.</li>
          <li>Подключите модели, знания и GitHub-ревью.</li>
          <li>Разберите каждую попытку, ветку и расход токенов.</li>
        </ul>
        <small>Рабочие пространства изолированы. Секреты остаются на сервере.</small>
      </aside>
    </main>
  );
}
