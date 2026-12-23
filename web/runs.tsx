import { World } from "./world";
import type episodes from "./episodes.json";
import { Shell, link, runQuery } from "./navigation";
import {
  Costs,
  Result,
  FileButton,
  safeJSON,
  type Artifact,
  type Usage,
  type Output,
} from "./results";
import { useEffect, useRef, useState } from "react";
import { api, message, HttpError } from "./api";
import prInput from "../contracts/fixtures/demo-pr/input.json";
import type { Draft } from "./demo";

type Snapshot = {
  id: string;
  versionId: string;
  status: string;
  revision: number;
  result?: Output;
  artifacts?: Artifact[];
  error?: { message: string; code?: string };
  usage: Usage[];
  nodes: {
    nodeId: string;
    status: string;
    attempt: number;
    startedAt: string | null;
    finishedAt: string | null;
    retryAt?: string | null;
    output?: Output;
    error?: { message: string; code?: string };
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
  graph,
  pr,
  versionId,
}: {
  graph?: Draft["definition"];
  pr?: boolean;
  publish?: () => Promise<string>;
  versionId?: string;
}) {
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const providers = Array.from(
    new Set(
      graph?.nodes
        .map((n) => n.config.provider)
        .filter((p) => p && p !== "demo"),
    ),
  );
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
          if (providers.length) {
            const connections = await api<{
              items: { provider: string; available: boolean }[];
            }>("/connections");
            for (const provider of providers)
              if (
                !connections.items.some(
                  (i) => i.available && i.provider === provider,
                )
              )
                throw new HttpError(503, "Недоступно подключение " + provider);
          }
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
      <h1>Запуск</h1>
      {providers.length > 0 && (
        <label>
          Получатели данных · {providers.join(", ")}
          <input type="checkbox" required />
          Разрешаю передачу входа и результатов шагов указанным моделям
        </label>
      )}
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
  const [attempts, record] = useState<Snapshot["nodes"]>([]);
  useEffect(() => {
    let active = true;
    if (run)
      api<{ items: Snapshot["nodes"] }>("/runs/" + id + "/attempts")
        .then((data) => {
          if (active) record(data.items);
        })
        .catch((e) => {
          if (active) failed(message(e));
        });
    return () => {
      active = false;
    };
  }, [run?.revision, id]);
  const [error, warn] = useState("");
  const [version, show] = useState<{
    number: number;
    definition: Draft["definition"];
  }>();
  const [freshness, check] = useState("Актуальность SHA не подтверждена");
  useEffect(() => {
    if (run?.result?.headSha && run.status === "succeeded")
      api<{ stale: boolean | null; currentHeadSha?: string }>(
        "/runs/" + id + "/report",
      )
        .then((data) => {
          if (data.stale !== null)
            check(
              data.stale
                ? "Отчёт устарел · текущий SHA " + data.currentHeadSha
                : "SHA актуален",
            );
        })
        .catch(() => check("Актуальность SHA не подтверждена"));
  }, [id, run?.result?.headSha, run?.status]);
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
      <h1>Отчёт</h1>
      {error && <p role="alert">{error}</p>}
      {run ? (
        <>
          <div aria-live="polite">
            <strong>{label(run.status)}</strong>
            {typeof run.result?.text === "string" && <h2>{run.result.text}</h2>}
            {run.result?.headSha && <p role="status">{freshness}</p>}
            {run.result && <Result data={run.result} />}
            {run.error?.code &&
              ["RUNNER_DENIED", "SANDBOX_UNAVAILABLE"].includes(
                run.error.code,
              ) && (
                <a href={link("/app/connections")}>
                  Проверка недоступна · Настройки среды
                </a>
              )}
            {run.error && <p role="alert">{run.error.message}</p>}
          </div>
          {version?.definition.nodes.some(
            (n) => n.config.profile === "demo" || n.config.provider === "demo",
          ) && <strong>Демо</strong>}
          <small>Запуск {id}</small>
          <details>
            <summary>
              Версия {version?.number} · {run.versionId}
            </summary>
            <pre>{safeJSON(version?.definition)}</pre>
          </details>
          {version?.definition.nodes
            .filter((n) => n.type === "world_action")
            .map((n) => {
              const record = run.nodes.find((s) => s.nodeId === n.id)
                ?.output as (typeof episodes)[number] | undefined;
              return record?.actions && <World key={n.id} record={record} />;
            })}
          <Costs usage={run.usage} />
          {run.artifacts?.map((a) => (
            <FileButton
              key={a.id}
              id={a.id}
              title={`Скачать · ${a.kind} · ${a.sizeBytes} байт`}
            />
          ))}
          <h3>Ход выполнения</h3>
          {run.nodes.map((n) => (
            <details className={"step " + n.status} key={n.nodeId}>
              <summary>
                {n.nodeId} · {label(n.status)}{" "}
                {n.attempt > 0 && "· попытка " + n.attempt}
                <small>
                  {version?.definition.edges
                    .filter((e) => e.to === n.nodeId)
                    .map(
                      (e) =>
                        e.from +
                        (e.when === undefined
                          ? ""
                          : e.when
                            ? " · Да"
                            : " · Нет"),
                    )
                    .join(", ")}
                </small>
              </summary>
              {time(n.startedAt)} → {time(n.finishedAt)}
              {n.retryAt && <p>Повтор · {time(n.retryAt)}</p>}
              {attempts
                .filter((a) => a.nodeId === n.nodeId)
                .map((a) => (
                  <details key={a.attempt}>
                    <summary>
                      Попытка {a.attempt} · {label(a.status)}
                    </summary>
                    {time(a.startedAt)} → {time(a.finishedAt)}{" "}
                    {a.error?.message}
                  </details>
                ))}
              {n.output &&
                version?.definition.nodes.find((step) => step.id === n.nodeId)
                  ?.type !== "input" && <Result data={n.output} />}
              {n.error && <p role="alert">{n.error.message}</p>}
              <pre>{safeJSON(n.output)}</pre>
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
              {version && (
                <Launch graph={version.definition} versionId={run.versionId} />
              )}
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
  return <Shell>{id ? <Report id={id} /> : <History />}</Shell>;
}
