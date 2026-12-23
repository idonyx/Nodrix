import { useCallback, useEffect, useState } from "react";
import {
  api,
  HttpError,
  message,
  publicRequest,
  resetWorkspace,
  session,
  type Session,
} from "./api";
import { page, runQuery, Shell } from "./navigation";
import { World } from "./world";
import { Diff, download } from "./results";
import hello from "../contracts/fixtures/hello/succeeded.json";
import ok from "../contracts/fixtures/demo-pr/succeeded-ok.json";
import fix from "../contracts/fixtures/demo-pr/succeeded-fix.json";
type Doc = { id: string; name: string; status: string };
type Hit = { documentId: string; ordinal: number; text: string };
function Knowledge() {
  const [docs, list] = useState<Doc[]>([]),
    [hits, results] = useState<Hit[]>(),
    [notice, say] = useState(""),
    [busy, wait] = useState(false);
  async function refresh() {
    list((await api<{ items: Doc[] }>("/documents")).items);
    results(undefined);
  }
  async function act(work: () => Promise<string>) {
    wait(true);
    say("");
    try {
      say(await work());
    } catch (e) {
      say(message(e));
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    act(async () => {
      await refresh();
      return "";
    });
  }, []);
  return (
    <>
      <h1>Знания</h1>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const file = new FormData(e.currentTarget).get("file") as File;
          act(async () => {
            if (!/\.(md|txt)$/i.test(file.name) || file.size > 2097152)
              return "Выберите MD или TXT до 2 МиБ";
            let text;
            try {
              text = new TextDecoder("utf-8", { fatal: true }).decode(
                await file.arrayBuffer(),
              );
            } catch {
              return "Нужен файл UTF-8";
            }
            if (
              docs.some((d) => d.name === file.name) &&
              !confirm("Заменить содержимое и переиндексировать документ?")
            )
              return "Загрузка отменена";
            const doc = await api<Doc>("/documents", { name: file.name, text });
            await refresh();
            return docs.some((d) => d.id === doc.id && d.name !== file.name)
              ? "Этот текст уже есть в базе"
              : "Документ обработан";
          });
        }}
      >
        <label>
          Документ UTF-8 · до 2 МиБ
          <input required type="file" name="file" accept=".md,.txt" />
        </label>
        <button className="primary" disabled={busy}>
          Загрузить
        </button>
      </form>
      <p role="status">{busy ? "Обработка…" : notice}</p>
      {docs.length === 0 && !busy && (
        <p className="empty-state">
          Документов пока нет. Загрузите Markdown или TXT — поиск и ответы модели
          будут ссылаться на найденные фрагменты.
        </p>
      )}
      {docs.map((d) => (
        <div key={d.id} className={runQuery.get("id") === d.id ? "plus" : ""}>
          {d.name} · {d.status === "ready" ? "Готов" : d.status}
          <button
            disabled={busy}
            onClick={() =>
              confirm("Удалить " + d.name + "?") &&
              act(async () => {
                await api(
                  "/documents/" + encodeURIComponent(d.id),
                  undefined,
                  undefined,
                  "DELETE",
                );
                await refresh();
                return "Удалено";
              })
            }
          >
            Удалить
          </button>
        </div>
      ))}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const q = String(new FormData(e.currentTarget).get("q"));
          results(undefined);
          act(async () => {
            const data = await api<{ items: Hit[] }>(
              "/documents/search?query=" + encodeURIComponent(q),
            );
            results(data.items);
            return data.items.length ? "" : "Источников нет";
          });
        }}
      >
        <label>
          Поиск по документам
          <input name="q" required />
        </label>
        <button disabled={busy}>Найти</button>
      </form>
      {hits?.map((h) => (
        <blockquote key={h.documentId + h.ordinal}>
          {docs.find((d) => d.id === h.documentId)?.name} · фрагмент {h.ordinal}
          <pre>{h.text}</pre>
        </blockquote>
      ))}
    </>
  );
}

type ConnectionItem = {
  provider: string;
  available: boolean;
  mode: string;
  model?: string;
  endpoint?: string;
  allowExternal?: boolean;
  apiKeyConfigured?: boolean;
  reason?: string;
};
type ConnectionInfo = {
  items: ConnectionItem[];
  github?: {
    available: boolean;
    repository?: string | null;
    versionId?: string | null;
    reason?: string;
  };
  snapshots?: number;
  profile?: string;
};

function Connections() {
  const [sending, busy] = useState(false);
  const [items, set] = useState<ConnectionItem[]>([]);
  const [state, store] = useState<ConnectionInfo>();
  const [error, warn] = useState("");
  const [loaded, done] = useState(false);
  async function check() {
    warn("");
    done(false);
    try {
      const data = await api<ConnectionInfo>("/connections");
      store(data);
      set(data.items);
    } catch (e) {
      warn(message(e));
    } finally {
      done(true);
    }
  }
  useEffect(() => {
    void check();
  }, []);
  return (
    <>
      <h1>Подключения</h1>
      <p>
        Состояние доверенной серверной конфигурации. Ключи и секреты не
        передаются в браузер и не показываются в интерфейсе.
      </p>
      <button onClick={check} disabled={!loaded && !error}>
        Проверить доступность
      </button>
      <p role="status">
        {!loaded && !error ? "Проверяем конфигурацию…" : error}
      </p>
      {items.map((i) => (
        <section className="connection-card" key={i.provider}>
          <div>
            <strong>
              {i.provider} ·{" "}
              {i.mode === "demo"
                ? "Демо"
                : i.mode === "local"
                  ? "Локальный"
                  : "Внешний"}{" "}
              · {i.available ? "Доступно" : "Недоступно"}
            </strong>
            {i.model && <small>Модель: {i.model}</small>}
            {i.endpoint && <small>Endpoint: {i.endpoint}</small>}
            {i.provider !== "demo" && (
              <small>
                {i.allowExternal ? "Внешняя отправка разрешена" : "Только локально"}
                {i.apiKeyConfigured ? " · ключ настроен на сервере" : " · без ключа"}
              </small>
            )}
            {i.reason && <small>{i.reason}</small>}
          </div>
        </section>
      ))}
      <p>
        Запросы к моделям этим экраном не отправляются. Локальный сценарий
        работает без настроенных моделей.
      </p>
      <h2>GitHub · только чтение</h2>
      {state?.github ? (
        <p>
          {state.github.available
            ? `Подключён репозиторий ${state.github.repository ?? ""} · версия ${state.github.versionId ?? ""}`
            : state.github.reason ?? "Привязка PR-версии не готова"}
        </p>
      ) : loaded && !error ? (
        <p>GitHub не настроен. Импорт PR недоступен, запись в репозиторий не выполняется.</p>
      ) : (
        <p>Проверяем привязку GitHub…</p>
      )}
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (sending) return;
          busy(true);
          warn("");
          const number = Number(new FormData(e.currentTarget).get("number"));
          try {
            const response = await api<{ runId: string }>(
              "/pulls/" + number,
              {},
            );
            location.assign("/app/runs/" + response.runId);
          } catch (e) {
            warn(
              message(e).startsWith("GitHub")
                ? "GitHub недоступен. Проверьте конфигурацию сервера."
                : message(e),
            );
            busy(false);
          }
        }}
      >
        <label>
          Номер PR в разрешённом репозитории
          <input type="number" min="1" required name="number" />
        </label>
        <p>
          Сервер запросит изменения у GitHub и запустит анализ без записи в
          репозиторий.
        </p>
        <button disabled={sending}>Импортировать PR</button>
      </form>
      <h2>Среда выполнения</h2>
      <p>
        {state?.snapshots
          ? `Доверенных снимков для исправлений: ${state.snapshots}. `
          : ""}
        Проверка кода исполняется только в подтверждённой одноразовой VM. На
        текущем сервере среда может быть недоступна — тогда запуск вернёт явный
        отказ, а исходники не изменятся.
      </p>
    </>
  );
}

function Patches() {
  const [patch, set] = useState("");
  return (
    <>
      <h1>Патчи</h1>
      <p>
        Просмотр unified diff локально. Проверка недоступна без изолированной
        среды. Код не исполняется.
      </p>
      <label>
        Текст патча
        <textarea
          rows={6}
          value={patch}
          onChange={(e) => set(e.target.value)}
        />
      </label>
      {patch && (
        <>
          <button onClick={() => download(new Blob([patch]), "nodrix.patch")}>
            Скачать патч
          </button>
          {patch.split(/(?=^diff --git )/m).map((part, i) => (
            <details open key={i}>
              <summary>{part.split("\n")[0]}</summary>
              <Diff text={part} />
            </details>
          ))}
        </>
      )}
    </>
  );
}

type Overview = {
  workspaceId: string;
  name: string;
  role: string;
  profile: string;
  quota: {
    runsPerDay: number;
    concurrentRuns: number;
    maxTokenBudget: number;
    documentsBytes: number;
    retentionDays: number | null;
  };
  usage: {
    workflows: number;
    versions: number;
    runs: number;
    runsToday: number;
    activeRuns: number;
    failedRuns: number;
    documents: number;
    documentsBytes: number;
    artifacts: number;
    artifactsBytes: number;
    tokensUsed: number;
  };
};
type Member = { userId: string; email: string; name: string; role: string };
type LoginSession = {
  id: string;
  createdAt: string;
  expiresAt: string;
  userAgent: string;
  ip: string;
  current: boolean;
};
function size(value: number) {
  if (value < 1024) return value + " Б";
  if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " КiБ";
  return (value / (1024 * 1024)).toFixed(1) + " МиБ";
}
function Settings() {
  const [data, set] = useState<Session>();
  const [overview, see] = useState<Overview>();
  const [members, membersList] = useState<Member[]>([]);
  const [sessions, setSessions] = useState<LoginSession[]>([]);
  const [error, warn] = useState("");
  const [notice, tell] = useState("");
  const [busy, wait] = useState(false);
  const [workspaceName, name] = useState("");
  const [quota, quotas] = useState<Overview["quota"]>();
  const publicProfile = data?.profile === "public";
  const owner = data?.role === "owner";

  const load = useCallback(async () => {
    warn("");
    try {
      const current = await session();
      set(current);
      name(current.workspaceName ?? "");
      const o = await api<Overview>("/workspace/overview");
      see(o);
      quotas(o.quota);
      if (current.profile === "public") {
        const [m, s] = await Promise.all([
          api<{ items: Member[] }>("/workspace/members"),
          publicRequest<{ items: LoginSession[] }>("/auth/sessions"),
        ]);
        membersList(m.items);
        setSessions(s.items);
      }
    } catch (e) {
      warn(message(e));
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  async function act(work: () => Promise<string | void>) {
    if (busy) return;
    wait(true);
    warn("");
    tell("");
    try {
      const result = await work();
      if (typeof result === "string") tell(result);
      await load();
    } catch (e) {
      warn(message(e));
    } finally {
      wait(false);
    }
  }

  if (!data && error)
    return (
      <>
        <h1>Рабочее пространство</h1>
        <p role="alert">{error}</p>
        <button onClick={() => void load()}>Повторить</button>
      </>
    );
  if (!data || !overview)
    return (
      <>
        <h1>Рабочее пространство</h1>
        <p role="status">Загрузка настроек…</p>
      </>
    );
  const u = overview.usage;
  return (
    <>
      <h1>Рабочее пространство</h1>
      {error && <p role="alert">{error}</p>}
      <p role="status">{notice}</p>
      {publicProfile && data.user && (
        <p>
          Вы вошли как <strong>{data.user.name}</strong> · {data.user.email}
        </p>
      )}
      {!publicProfile && (
        <p>
          Локальный профиль: данные принадлежат владельцу этого компьютера.
          Публичный профиль с регистрацией включается только доверенной
          серверной конфигурацией.
        </p>
      )}
      <section className="panel" aria-labelledby="workspace-heading">
        <h2 id="workspace-heading">Пространство · {overview.name}</h2>
        <small>{data.workspaceId}</small>
        <p>
          Роль: <strong>{data.role}</strong>
        </p>
        {publicProfile && (
          <>
            <div className="workspace-list">
              {data.workspaces?.map((w) => (
                <div key={w.id} className={w.id === data.workspaceId ? "plus" : ""}>
                  <span>
                    {w.name} · {w.role} {w.id === data.workspaceId && "· активно"}
                  </span>
                  {w.id !== data.workspaceId && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        act(async () => {
                          await publicRequest("/auth/workspace", { workspaceId: w.id });
                          resetWorkspace();
                          location.assign("/app/settings");
                        })
                      }
                    >
                      Переключить
                    </button>
                  )}
                </div>
              ))}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget;
                void act(async () => {
                  await publicRequest("/auth/workspaces", {
                    name: String(new FormData(form).get("newWorkspace")),
                  });
                  resetWorkspace();
                  location.assign("/app/settings");
                });
              }}
            >
              <label>
                Новое пространство
                <input name="newWorkspace" required maxLength={120} placeholder="Название" />
              </label>
              <button disabled={busy}>Создать пространство</button>
            </form>
          </>
        )}
        {owner && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void act(async () => {
                await api(
                  "/workspace",
                  { name: workspaceName },
                  undefined,
                  "PATCH",
                );
                resetWorkspace();
                location.reload();
              });
            }}
          >
            <label>
              Название пространства
              <input
                value={workspaceName}
                onChange={(e) => name(e.target.value)}
                required
                maxLength={120}
              />
            </label>
            <button disabled={busy || workspaceName.trim() === overview.name}>
              Сохранить название
            </button>
          </form>
        )}
      </section>

      <section className="panel" aria-labelledby="usage-heading">
        <h2 id="usage-heading">Обзор активности</h2>
        <div className="metrics-grid">
          <div><strong>{u.workflows}</strong><small>процессов</small></div>
          <div><strong>{u.versions}</strong><small>версий</small></div>
          <div><strong>{u.runs}</strong><small>запусков</small></div>
          <div><strong>{u.runsToday}</strong><small>запусков сегодня</small></div>
          <div><strong>{u.activeRuns}</strong><small>в работе / очереди</small></div>
          <div><strong>{u.failedRuns}</strong><small>с ошибкой</small></div>
          <div><strong>{u.documents}</strong><small>документов · {size(u.documentsBytes)}</small></div>
          <div><strong>{u.tokensUsed}</strong><small>токенов списано</small></div>
        </div>
      </section>

      {quota && (
        <section className="panel" aria-labelledby="quota-heading">
          <h2 id="quota-heading">Квоты и хранение</h2>
          {!owner && <p>Изменять квоты может только владелец пространства.</p>}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!owner) return;
              void act(async () => {
                await api(
                  "/workspace/quotas",
                  {
                    runsPerDay: quota.runsPerDay,
                    concurrentRuns: quota.concurrentRuns,
                    maxTokenBudget: quota.maxTokenBudget,
                    documentsBytes: quota.documentsBytes,
                    retentionDays: quota.retentionDays,
                  },
                  undefined,
                  "PATCH",
                );
                return "Квоты сохранены";
              });
            }}
          >
            <label>
              Запусков в сутки
              <input
                type="number"
                min="1"
                disabled={!owner}
                value={quota.runsPerDay}
                onChange={(e) =>
                  quotas({ ...quota, runsPerDay: e.target.valueAsNumber || 1 })
                }
              />
            </label>
            <label>
              Одновременных запусков
              <input
                type="number"
                min="1"
                max="64"
                disabled={!owner}
                value={quota.concurrentRuns}
                onChange={(e) =>
                  quotas({ ...quota, concurrentRuns: e.target.valueAsNumber || 1 })
                }
              />
            </label>
            <label>
              Лимит токенов на запуск
              <input
                type="number"
                min="0"
                disabled={!owner}
                value={quota.maxTokenBudget}
                onChange={(e) =>
                  quotas({ ...quota, maxTokenBudget: e.target.valueAsNumber || 0 })
                }
              />
            </label>
            <label>
              Хранилище документов, байт
              <input
                type="number"
                min="1"
                disabled={!owner}
                value={quota.documentsBytes}
                onChange={(e) =>
                  quotas({ ...quota, documentsBytes: e.target.valueAsNumber || 1 })
                }
              />
            </label>
            <label>
              Срок хранения запусков, дней · пусто = бессрочно
              <input
                type="number"
                min="1"
                disabled={!owner}
                value={quota.retentionDays ?? ""}
                onChange={(e) =>
                  quotas({
                    ...quota,
                    retentionDays: e.target.value === "" ? null : e.target.valueAsNumber || 1,
                  })
                }
              />
            </label>
            {owner && (
              <button disabled={busy}>Сохранить квоты</button>
            )}
          </form>
        </section>
      )}

      {publicProfile && (
        <>
          <section className="panel" aria-labelledby="members-heading">
            <h2 id="members-heading">Участники</h2>
            {members.length === 0 ? (
              <p>Загрузка участников…</p>
            ) : (
              <div className="members">
                {members.map((m) => (
                  <div key={m.userId} className="member-row">
                    <span>
                      {m.name} · {m.email}
                    </span>
                    {owner ? (
                      <>
                        <select
                          aria-label={"Роль " + m.email}
                          value={m.role}
                          disabled={busy}
                          onChange={(e) =>
                            act(async () => {
                              await api(
                                "/workspace/members/" + m.userId,
                                { role: e.target.value },
                                undefined,
                                "PATCH",
                              );
                              return "Роль обновлена";
                            })
                          }
                        >
                          <option value="owner">owner</option>
                          <option value="editor">editor</option>
                          <option value="viewer">viewer</option>
                        </select>
                        <button
                          disabled={busy}
                          onClick={() =>
                            confirm("Удалить участника " + m.email + "?") &&
                            void act(async () => {
                              await api(
                                "/workspace/members/" + m.userId,
                                undefined,
                                undefined,
                                "DELETE",
                              );
                              return "Участник удалён";
                            })
                          }
                        >
                          Удалить
                        </button>
                      </>
                    ) : (
                      <strong>{m.role}</strong>
                    )}
                  </div>
                ))}
              </div>
            )}
            {owner && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  void act(async () => {
                    const fd = new FormData(form);
                    await api("/workspace/members", {
                      email: String(fd.get("email")),
                      role: String(fd.get("role")),
                    });
                    form.reset();
                    return "Участник добавлен";
                  });
                }}
              >
                <label>
                  Email зарегистрированного пользователя
                  <input name="email" type="email" required />
                </label>
                <label>
                  Роль
                  <select name="role" defaultValue="editor">
                    <option value="owner">owner</option>
                    <option value="editor">editor</option>
                    <option value="viewer">viewer</option>
                  </select>
                </label>
                <button disabled={busy}>Добавить участника</button>
              </form>
            )}
            <p>
              Роли: owner управляет участниками и квотами, editor создаёт и
              запускает процессы, viewer только читает результаты.
            </p>
          </section>

          <section className="panel" aria-labelledby="security-heading">
            <h2 id="security-heading">Безопасность аккаунта</h2>
            <h3>Активные сессии</h3>
            {sessions.length === 0 ? (
              <p>Активных сессий не найдено.</p>
            ) : (
              sessions.map((s) => (
                <div key={s.id} className="member-row">
                  <span>
                    {new Date(s.createdAt).toLocaleString("ru-RU")} ·{" "}
                    {s.userAgent || "без user-agent"} {s.current && "· текущая"}
                  </span>
                  {!s.current && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        void act(async () => {
                          await publicRequest("/auth/sessions/" + s.id, undefined, "DELETE");
                          return "Сессия отозвана";
                        })
                      }
                    >
                      Отозвать
                    </button>
                  )}
                </div>
              ))
            )}
            <h3>Сменить пароль</h3>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget;
                void act(async () => {
                  const fd = new FormData(form);
                  if (fd.get("newPassword") !== fd.get("confirmPassword")) {
                    throw new HttpError(422, "Пароли не совпадают");
                  }
                  await publicRequest("/auth/password", {
                    currentPassword: String(fd.get("currentPassword")),
                    newPassword: String(fd.get("newPassword")),
                  });
                  form.reset();
                  return "Пароль изменён, другие сессии отозваны";
                });
              }}
            >
              <label>
                Текущий пароль
                <input name="currentPassword" type="password" autoComplete="current-password" required />
              </label>
              <label>
                Новый пароль · от 12 символов
                <input name="newPassword" type="password" autoComplete="new-password" minLength={12} required />
              </label>
              <label>
                Повторите новый пароль
                <input name="confirmPassword" type="password" autoComplete="new-password" minLength={12} required />
              </label>
              <button disabled={busy}>Сменить пароль</button>
            </form>
            <div className="danger-actions">
              <button
                disabled={busy}
                onClick={() =>
                  act(async () => {
                    await publicRequest("/auth/logout", {});
                    resetWorkspace();
                    location.assign("/");
                  })
                }
              >
                Выйти
              </button>
              <button
                disabled={busy}
                onClick={() => {
                  if (
                    confirm(
                      "Выйти на всех устройствах? Потребуется войти заново.",
                    )
                  )
                    void act(async () => {
                      await publicRequest("/auth/logout-all", {});
                      resetWorkspace();
                      location.assign("/");
                    });
                }}
              >
                Выйти на всех устройствах
              </button>
            </div>
          </section>
        </>
      )}
    </>
  );
}

function About() {
  const [passed, set] = useState(false),
    sample = passed ? ok : fix;
  return (
    <>
      <h1>Nodrix</h1>
      <p>
        Соберите процесс на холсте или опишите его в DSL. Сравните результат
        запуска с исходной версией.
      </p>
      <h2>Первый процесс</h2>
      <p>Вход → Текст → Отчёт</p>
      <blockquote>{hello.result.text}</blockquote>
      <a href="/">Открыть редактор</a>
      <h2>Проверка PR · Демо</h2>
      <button aria-pressed={passed} onClick={() => set(!passed)}>
        {passed ? "Показать сбой тестов" : "Показать успешные тесты"}
      </button>
      <p>{sample.result.summary}</p>
      <strong>{sample.result.text}</strong>
      {sample.nodes.map((n) => (
        <div key={n.nodeId} className={"step " + n.status}>
          {n.nodeId} · {n.status === "skipped" ? "Пропущено" : "Выполнено"}
        </div>
      ))}
    </>
  );
}
const screens: Record<string, () => React.ReactNode> = {
  knowledge: Knowledge,
  connections: Connections,
  patches: Patches,
  settings: Settings,
  world: World,
  about: About,
};
export function Section() {
  const View = screens[page.split("/")[2]];
  return <Shell>{View ? <View /> : "Раздел недоступен"}</Shell>;
}
