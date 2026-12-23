import { useEffect, useState } from "react";
import { api, message, session, type Session } from "./api";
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
function Connections() {
  const [sending, busy] = useState(false);
  const [items, set] = useState<
      { provider: string; available: boolean; mode: string }[]
    >([]),
    [error, warn] = useState("");
  async function check() {
    warn("");
    set([]);
    try {
      set((await api<{ items: typeof items }>("/connections")).items);
    } catch (e) {
      warn(message(e));
    }
  }
  useEffect(() => {
    check();
  }, []);
  return (
    <>
      <h1>Подключения</h1>
      <button onClick={check}>Проверить доступность</button>
      <p role="status">{error}</p>
      {items.map((i) => (
        <div key={i.provider}>
          {i.provider} ·{" "}
          {i.mode === "demo"
            ? "Демо"
            : i.mode === "local"
              ? "Локальный"
              : "Внешний"}{" "}
          · {i.available ? "Доступно" : "Недоступно"}
        </div>
      ))}
      <p>
        Проверяется конфигурация сервера. Запросы к моделям не отправляются.
      </p>
      <h2>GitHub</h2>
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
      <h2>Среда выполнения</h2>Нет подтверждения доступности VM. Проверка кода
      недоступна.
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
function Settings() {
  const [data, set] = useState<Session>(),
    [error, warn] = useState("");
  useEffect(() => {
    session()
      .then(set)
      .catch((e) => warn(message(e)));
  }, []);
  return (
    <>
      <h1>Рабочее пространство</h1>
      <p role="status">{error}</p>
      {data && (
        <>
          {data.workspaces?.map((w) => (
            <p key={w.id}>
              {w.name} · {w.role} {w.id === data.workspaceId && "· активно"}
            </p>
          )) ?? <p>Локальный владелец</p>}
          <small>{data.workspaceId}</small>
          <p>
            Вход в облачный аккаунт и переключение пространств требуют серверной
            авторизации.
          </p>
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
