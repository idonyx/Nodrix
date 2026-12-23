// shortcut: до добавления SPA-маршрутов истории в FastAPI сохраняем путь после #.
export const routePath =
  import.meta.env.PROD && location.hash.startsWith("#/app/")
    ? location.hash.slice(1)
    : location.pathname;
export const link = (path: string) =>
  import.meta.env.PROD ? "/app#" + path : path;
export const runQuery = new URLSearchParams(
  location.search || routePath.split("?")[1],
);
import { useEffect, useRef, useState } from "react";
import { api, message, HttpError } from "./api";
import prInput from "../contracts/fixtures/demo-pr/input.json";
import type { Draft } from "./demo";

type Snapshot = {
  id: string;
  versionId: string;
  status: string;
  revision: number;
  result?: { text?: string };
  error?: { message: string };
  usage: unknown[];
  nodes: {
    nodeId: string;
    status: string;
    attempt: number;
    startedAt: string | null;
    finishedAt: string | null;
    output?: unknown;
    error?: { message: string };
  }[];
};
const labels: Record<string, string> = {
  queued: "В очереди",
  running: "Выполняется",
  succeeded: "Выполнено",
  failed: "Ошибка",
  cancelled: "Отменено",
  pending: "Ожидает",
  skipped: "Пропущено",
  retry_wait: "Ожидает повтора",
};
const label = (s: string) => labels[s] ?? s;
const time = (s: string | null) =>
  s ? new Date(s).toLocaleString("ru-RU") : "—";
type Workflow = { id: string; name: string };

export function Pages<T extends { id: string }>({
  path,
  render,
}: {
  path: string;
  render: (item: T) => React.ReactNode;
}) {
  const [items, set] = useState<T[]>([]);
  const [error, warn] = useState("");
  const [cursor, next] = useState<string | null>("");
  const [more, show] = useState<string | null>(null);
  useEffect(() => {
    if (cursor === null) return;
    let active = true;
    warn("");
    api<{ items: T[]; nextCursor: string | null }>(
      path +
        (cursor
          ? (path.includes("?") ? "&" : "?") +
            "cursor=" +
            encodeURIComponent(cursor)
          : ""),
    )
      .then((page) => {
        if (!active) return;
        set((old) => (cursor ? [...old, ...page.items] : page.items));
        show(page.nextCursor);
        next(null);
      })
      .catch((e) => {
        if (active) warn(message(e));
      });
    return () => {
      active = false;
    };
  }, [path, cursor]);
  return (
    <>
      {items.map((item) => (
        <div key={item.id}>{render(item)}</div>
      ))}
      {error ? (
        <p role="alert">{error}</p>
      ) : cursor !== null ? (
        "Загрузка…"
      ) : !items.length ? (
        "Записей нет"
      ) : (
        more && <button onClick={() => next(more)}>Ещё</button>
      )}
    </>
  );
}

export function Workflows() {
  return (
    <Pages<Workflow>
      path="/workflows"
      render={(w) => <a href={"/app/workflows/" + w.id}>{w.name}</a>}
    />
  );
}

export function Launch({
  publish,
  pr,
  versionId,
}: {
  pr?: boolean;
  publish?: () => Promise<string>;
  versionId?: string;
}) {
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const intent = useRef<{ body: string; key: string; version: string } | null>(
    null,
  );
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        if (busy) return;
        const data = new FormData(e.currentTarget);
        let input;
        try {
          input = JSON.parse(String(data.get("input")));
          if (!input || typeof input !== "object" || Array.isArray(input))
            throw Error();
        } catch {
          warn("Введите JSON-объект");
          return;
        }
        wait(true);
        warn("");
        try {
          const tokenLimit = Number(data.get("budget"));
          const body = JSON.stringify({ input, tokenLimit });
          if (intent.current?.body !== body)
            intent.current = {
              body,
              key: crypto.randomUUID(),
              version: versionId ?? (await publish!()),
            };
          const { version, key } = intent.current;
          const { runId } = await api<{ runId: string }>(
            "/runs",
            { versionId: version, input, tokenLimit },
            key,
          );
          location.assign(link("/app/runs/" + runId));
        } catch (e) {
          warn(message(e));
          wait(false);
        }
      }}
    >
      <h1>Запуск · Демо M0</h1>
      <p>
        Локальная платформа · доступность шагов проверит сервер. Вход
        сохраняется в истории.
      </p>
      <label>
        Вход (JSON)
        <textarea
          name="input"
          defaultValue={pr ? JSON.stringify(prInput, null, 2) : "{}"}
          aria-describedby="launchError"
        />
      </label>
      <label>
        Лимит токенов
        <input type="number" min="0" name="budget" defaultValue="0" required />
      </label>
      <p role="alert" id="launchError">
        {error}
      </p>
      <button className="primary" disabled={busy}>
        {busy ? "Отправка…" : "Начать"}
      </button>
    </form>
  );
}

function Report({ id }: { id: string }) {
  const [run, set] = useState<Snapshot>();
  const [error, warn] = useState("");
  const [version, show] = useState<{
    number: number;
    definition: Draft["definition"];
  }>();
  const [cancelError, failed] = useState("");
  const [busy, wait] = useState(false);
  const terminal = (s: string) =>
    ["failed", "succeeded", "cancelled"].includes(s);
  function apply(r: Snapshot) {
    set((prev) => (prev && prev.revision > r.revision ? prev : r));
  }
  useEffect(() => {
    let active = true,
      delay = 2000,
      timer: number;
    async function poll() {
      try {
        const r = await api<Snapshot>("/runs/" + id);
        if (!active) return;
        apply(r);
        warn("");
        delay = 2000;
        if (terminal(r.status)) return;
      } catch (e) {
        if (!active) return;
        warn(message(e));
        if (e instanceof HttpError && e.status === 404) return;
        delay = Math.min(delay * 2, 15000);
      }
      timer = window.setTimeout(poll, delay);
    }
    poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [id]);
  useEffect(() => {
    if (run?.versionId)
      api<typeof version>("/versions/" + run.versionId)
        .then(show)
        .catch((e) => failed(message(e)));
  }, [run?.versionId]);
  return (
    <>
      <h1>Отчёт · Демо M0</h1>
      {error && <p role="alert">{error}</p>}
      {run ? (
        <>
          <div aria-live="polite">
            <strong>{label(run.status)}</strong>
            {run.result?.text && <h2>{run.result.text}</h2>}
            {run.error && <p role="alert">{run.error.message}</p>}
          </div>
          <small>Запуск {id}</small>
          <details>
            <summary>
              Версия {version?.number} · {run.versionId}
            </summary>
            <pre>{JSON.stringify(version?.definition, null, 2)}</pre>
          </details>
          <p>
            Расход токенов ·{" "}
            {run.usage.length ? JSON.stringify(run.usage) : "нет записей"}
          </p>
          {run.nodes.map((n) => (
            <details key={n.nodeId}>
              <summary>
                {n.nodeId} · {label(n.status)} · попытка {n.attempt}
              </summary>
              {time(n.startedAt)} → {time(n.finishedAt)}
              {n.error && <p role="alert">{n.error.message}</p>}
              <pre>{JSON.stringify(n.output, null, 2)}</pre>
            </details>
          ))}
          {!terminal(run.status) ? (
            <button
              disabled={busy}
              onClick={async () => {
                wait(true);
                try {
                  apply(await api<Snapshot>("/runs/" + id + "/cancel", {}));
                } catch (e) {
                  failed(
                    e instanceof HttpError && [404, 405].includes(e.status)
                      ? "Отмена недоступна на сервере M0"
                      : message(e),
                  );
                } finally {
                  wait(false);
                }
              }}
            >
              Остановить
            </button>
          ) : (
            <details>
              <summary>Запустить снова по этой версии</summary>
              <Launch versionId={run.versionId} />
            </details>
          )}
          {cancelError && <p role="alert">{cancelError}</p>}
        </>
      ) : (
        !error && "Загрузка…"
      )}
    </>
  );
}

function History() {
  const [status, filter] = useState("");
  const [workflow, choose] = useState(runQuery.get("workflowId") || "");
  const params = new URLSearchParams();
  if (workflow) params.set("workflowId", workflow);
  if (status) params.set("status", status);
  const path = "/runs?" + params;
  return (
    <>
      <h1>История запусков</h1>
      <details>
        <summary>
          {workflow ? "Выбран процесс · " + workflow : "Все процессы"}
        </summary>
        <button onClick={() => choose("")}>Все процессы</button>
        <Pages<Workflow>
          path="/workflows"
          render={(w) => <button onClick={() => choose(w.id)}>{w.name}</button>}
        />
      </details>
      <label>
        Статус
        <select value={status} onChange={(e) => filter(e.target.value)}>
          <option value="">Все</option>
          {Object.keys(labels)
            .slice(0, 5)
            .map((s) => (
              <option key={s} value={s}>
                {label(s)}
              </option>
            ))}
        </select>
      </label>
      <Pages<Snapshot>
        key={path}
        path={path}
        render={(r) => (
          <a href={link("/app/runs/" + r.id)}>
            {label(r.status)} ·{" "}
            {time(r.nodes.find((n) => n.startedAt)?.startedAt ?? null)}
            <small>{r.id}</small>
          </a>
        )}
      />
    </>
  );
}
export function Runs({ id }: { id?: string }) {
  return (
    <div className="runs">
      <nav>
        <a href="/">Новый процесс</a>
        <a href={link("/app/workflows")}>Процессы</a>
        <a href={link("/app/runs")}>Запуски</a>
      </nav>
      {id ? <Report id={id} /> : <History />}
    </div>
  );
}
