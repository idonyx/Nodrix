import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { MarkerType, ReactFlow, Controls, Background } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import "./style.css";
import {
  blank,
  example,
  chain,
  format,
  parse,
  types,
  validate,
  type Draft,
  type Graph,
  type Kind,
  type Step,
} from "./demo";
import { api, HttpError, message } from "./api";
import { Launch, Runs, Workflows, routePath, link } from "./runs";
type RecordDraft = Draft & {
  id: string;
  revision: number;
  latestVersionId: string | null;
};
type Saved = { id: string; revision: number; draft: Draft };
const prefix = "hello:";
const icons = { input: "↳", note: "T", report: "▤" };
const position = (i: number) => ({ x: 48, y: 44 + i * 156 });
const initial = location.pathname.match(
  /^\/app\/workflows\/([\da-f-]{36})$/,
)?.[1];
function read(id: string) {
  return JSON.parse(localStorage.getItem(prefix + id) ?? "null");
}
function Editor() {
  const [loaded, load] = useState<Saved>();
  const [error, warn] = useState("");
  const legacy = initial ? read(initial)?.draft : undefined;
  useEffect(() => {
    if (!initial || legacy) return;
    api<RecordDraft>("/workflows/" + initial)
      .then(({ id, revision, latestVersionId, ...draft }) => {
        if (draft.definition.nodes.some((n) => !Object.hasOwn(types, n.type)))
          throw new HttpError(
            422,
            "Редактор M1 поддерживает только шаги hello",
          );
        load({ id, revision, draft });
      })
      .catch((e) => warn(message(e)));
  }, []);
  if (initial && !legacy && !loaded)
    return (
      <section role="status">
        {error || "Загрузка…"}
        <a href="/">Новый процесс</a>
      </section>
    );
  return <App loaded={loaded} legacy={legacy} />;
}
function App({ loaded, legacy }: { loaded?: Saved; legacy?: Draft }) {
  const [saved, setSaved] = useState(loaded);
  const latest = useRef(loaded);
  const queue = useRef(Promise.resolve());
  const [d, set] = useState<Draft>(loaded?.draft ?? legacy ?? blank);
  const [status, notify] = useState(
    loaded ? "Сохранено" : legacy ? "Перенос копии…" : "Черновик",
  );
  const [mode, show] = useState(
    d.sourceDirty ? "DSL" : innerWidth < 760 ? "Список" : "Схема",
  );
  const [selected, select] = useState("");
  const [panel, open] = useState("");
  const [query, search] = useState("");
  const [error, warn] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const editor = useRef<HTMLTextAreaElement>(null);
  const gutter = useRef<HTMLPreElement>(null);
  const past = useRef<Draft[]>([]),
    future = useRef<Draft[]>([]);
  const g = d.definition;
  const node = g.nodes.find((n) => n.id === selected);
  const ordered = chain(g);
  const reason = d.sourceDirty
    ? "Примените DSL или верните рабочий текст"
    : typeof ordered === "string"
      ? ordered
      : "";
  const dirty = d !== (saved?.draft ?? blank);
  const issue = d.sourceDirty ? parse(d.source) : null;
  function change(next: Draft) {
    past.current.push(d);
    if (past.current.length > 80) past.current.shift();
    future.current = [];
    set(next);
    notify("Сохраняю…");
    warn("");
  }
  function graph(definition: Graph) {
    change({
      ...d,
      definition,
      source: format(definition),
      sourceDirty: false,
    });
  }
  function undo(back = true) {
    const next = (back ? past : future).current.pop();
    if (next) {
      (back ? future : past).current.push(d);
      set(next);
      notify(
        next === saved?.draft
          ? "Сохранено"
          : !saved && next === blank
            ? "Черновик"
            : "Сохраняю…",
      );
      if (next.sourceDirty) show("DSL");
    }
  }
  function persist(copy = false) {
    const task = queue.current.then(async () => {
      const current = copy ? undefined : latest.current;
      if (current?.draft === d) {
        notify("Сохранено");
        return current;
      }
      const record = current
        ? await api<RecordDraft>(
            "/workflows/" + current.id,
            { ...d, revision: current.revision },
            undefined,
            "PUT",
          )
        : await api<RecordDraft>("/workflows", d);
      const result = { id: record.id, revision: record.revision, draft: d };
      latest.current = result;
      history.replaceState(null, "", "/app/workflows/" + result.id);
      setSaved(result);
      notify("Сохранено");
      return result;
    });
    queue.current = task.then(
      () => {},
      (e) =>
        notify(
          e instanceof HttpError && e.status === 409
            ? "Конфликт версий"
            : message(e),
        ),
    );
    return task;
  }
  function save(copy = false) {
    void persist(copy);
  }
  async function publish() {
    const { id, revision } = await persist();
    const version = await api<{ versionId: string }>(
      "/workflows/" + id + "/versions",
      { revision },
    );
    return version.versionId;
  }
  useEffect(() => {
    if (!dirty) return;
    const timer = setTimeout(() => save(), 700);
    function guard(e: BeforeUnloadEvent) {
      e.preventDefault();
      e.returnValue = true;
    }
    window.addEventListener("beforeunload", guard);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("beforeunload", guard);
    };
  }, [d, saved]);
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (!e.ctrlKey) return;
      if (e.code === "KeyS") {
        e.preventDefault();
        save();
      }
      if (
        !panel &&
        !(
          e.target instanceof HTMLInputElement ||
          e.target instanceof HTMLTextAreaElement
        ) &&
        e.code === "KeyZ"
      ) {
        e.preventDefault();
        undo(!e.shiftKey);
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  useEffect(() => {
    warn("");
    if (panel) dialog.current?.showModal();
    else dialog.current?.close();
  }, [panel]);
  function inspect(key: string) {
    select(key);
    open("edit");
  }
  function add(type: Kind, parent?: string) {
    const base = { input: "start", note: "message", report: "result" }[type];
    let key = base;
    for (let i = 2; g.nodes.some((n) => n.id === key); i++) key = base + i;
    const step = {
      id: key,
      type,
      config: type === "note" ? { text: "Привет, мир!" } : {},
    };
    graph({
      ...g,
      nodes: [...g.nodes, step],
      edges: parent ? [...g.edges, { from: parent, to: key }] : g.edges,
    });
    inspect(key);
  }
  function update(n: Step) {
    graph({ ...g, nodes: g.nodes.map((s) => (s.id === n.id ? n : s)) });
  }
  function move(n: Step, i: number, delta: number, dx = 0) {
    const p = d.layout[n.id] ?? position(i);
    change({
      ...d,
      layout: { ...d.layout, [n.id]: { x: p.x + dx, y: p.y + delta } },
    });
  }
  const card = (n: Step) => (
    <button
      className="card"
      aria-pressed={selected === n.id}
      onClick={() => inspect(n.id)}
    >
      <b>{icons[n.type]}</b>
      <span>
        {types[n.type]} · {n.id}
        <small>
          {n.config.text ??
            (n.type === "input" ? "Данные запуска" : "Итог процесса")}
        </small>
      </span>
    </button>
  );
  const palette = (
    <>
      <input
        aria-label="Поиск шага"
        placeholder="Поиск шага…"
        value={query}
        onChange={(e) => search(e.target.value)}
      />
      {(Object.keys(types) as Kind[])
        .filter((k) => types[k].toLowerCase().includes(query.toLowerCase()))
        .map((k) => (
          <button key={k} onClick={() => add(k)}>
            <b>{icons[k]}</b>
            {types[k]}
          </button>
        ))}
    </>
  );
  const canvas = (
    <div className="flow">
      <ReactFlow
        nodes={g.nodes.map((n, i) => ({
          id: n.id,
          position: d.layout[n.id] ?? position(i),
          data: { label: card(n) },
          selected: n.id === selected,
        }))}
        edges={g.edges.map((e) => ({
          id: e.from + "-" + e.to,
          source: e.from,
          target: e.to,
          markerEnd: { type: MarkerType.ArrowClosed, color: "#52637b" },
          style: { stroke: "#52637b", strokeWidth: 1.6 },
        }))}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        deleteKeyCode={null}
        onNodeDragStop={(_, n) =>
          change({ ...d, layout: { ...d.layout, [n.id]: n.position } })
        }
      >
        <Background gap={20} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
  const incoming = g.edges.filter((e) => e.to === selected);
  const adjacent = g.edges.filter(
    (e) => e.to === selected || e.from === selected,
  );
  return (
    <>
      <header>
        <button onClick={() => open("list")}>‹ Процессы</button>
        <input
          aria-label="Название процесса"
          value={d.name}
          onChange={(e) => change({ ...d, name: e.target.value })}
        />
        <button
          aria-live="polite"
          title="Сохранить (Ctrl+S)"
          onClick={() => save()}
        >
          {dirty && status === "Сохранено" ? "Сохраняю…" : status}
        </button>
        <nav>
          {["Список", "Схема", "DSL"].map((m) => (
            <button
              key={m}
              disabled={d.sourceDirty && m !== "DSL"}
              aria-pressed={mode === m}
              onClick={() => show(m)}
            >
              {m}
            </button>
          ))}
        </nav>
        <button
          className="primary"
          disabled={!!reason}
          onClick={() => open("run")}
        >
          ▷ Запустить
        </button>
      </header>
      {status === "Конфликт версий" && (
        <section role="alert">
          Процесс изменён в другом окне.{" "}
          <button onClick={() => save(true)}>Сохранить копию</button>
          <button
            onClick={() => window.open(location.href, "_blank", "noopener")}
          >
            Сравнить в новом окне
          </button>
        </section>
      )}
      <main>
        {mode !== "DSL" && (
          <aside>
            <strong>Добавить шаг</strong>
            {palette}
          </aside>
        )}
        {mode === "DSL" ? (
          <>
            <article>
              <div className="code">
                <pre ref={gutter} aria-hidden>
                  {d.source
                    .split("\n")
                    .map((_, i) => i + 1)
                    .join("\n")}
                </pre>
                <textarea
                  aria-label="Исходник DSL"
                  aria-invalid={!!issue && "message" in issue}
                  aria-describedby="issues"
                  ref={editor}
                  spellCheck={false}
                  wrap="off"
                  value={d.source}
                  onScroll={(e) =>
                    (gutter.current!.scrollTop = e.currentTarget.scrollTop)
                  }
                  onChange={(e) =>
                    change({ ...d, source: e.target.value, sourceDirty: true })
                  }
                />
              </div>
              <div id="issues" aria-live="polite">
                {issue && "message" in issue && (
                  <button
                    className="error"
                    onClick={() => {
                      const pos =
                        d.source
                          .split("\n")
                          .slice(0, issue.line - 1)
                          .join("\n").length +
                        (issue.line > 1 ? 1 : 0) +
                        issue.column -
                        1;
                      editor.current!.focus();
                      editor.current!.setSelectionRange(pos, pos);
                    }}
                  >
                    Строка {issue.line}, столбец {issue.column} ·{" "}
                    {issue.message}
                  </button>
                )}
              </div>
              <section>
                <button
                  className="primary"
                  disabled={!issue || "message" in issue}
                  onClick={() =>
                    issue &&
                    "nodes" in issue &&
                    change({ ...d, definition: issue, sourceDirty: false })
                  }
                >
                  Применить
                </button>
                <button
                  disabled={!d.sourceDirty}
                  onClick={() =>
                    confirm(
                      "Несохранённые в схеме изменения DSL будут потеряны. Продолжить?",
                    ) && graph(g)
                  }
                >
                  Вернуть рабочий текст
                </button>
              </section>
            </article>
            <div className="preview" inert={d.sourceDirty}>
              {canvas}
            </div>
          </>
        ) : !g.nodes.length ? (
          <div className="welcome">
            <div>
              <svg
                width="96"
                height="76"
                viewBox="0 0 96 76"
                fill="white"
                stroke="#214acc"
                strokeWidth="2"
              >
                <path d="M48 22V39H16V55M48 39H80V55" fill="none" />
                {[
                  [34, 2],
                  [2, 51],
                  [66, 51],
                ].map(([x, y]) => (
                  <rect key={x} x={x} y={y} width="28" height="22" rx="6" />
                ))}
              </svg>
              <h1>С чего начать?</h1>
              <button className="primary" onClick={() => add("input")}>
                ＋ Добавить вход
              </button>
              <button
                onClick={() => {
                  change({
                    ...example,
                    name: d.name === blank.name ? "hello" : d.name,
                  });
                  select("");
                }}
              >
                Открыть пример
              </button>
            </div>
          </div>
        ) : mode === "Схема" ? (
          canvas
        ) : (
          <ol>
            {g.nodes.map((n) => (
              <li key={n.id}>
                {card(n)}
                <small>
                  {g.edges
                    .filter((e) => e.from === n.id)
                    .map((e) => "→ " + e.to)
                    .join(" ")}
                </small>
              </li>
            ))}
          </ol>
        )}
      </main>
      <footer>
        <span>Шагов {g.nodes.length}</span>
        <button
          aria-label="Отменить"
          disabled={!past.current.length}
          onClick={() => undo()}
        >
          ↶
        </button>
        <button
          aria-label="Повторить"
          disabled={!future.current.length}
          onClick={() => undo(false)}
        >
          ↷
        </button>
        {mode !== "DSL" && (
          <button onClick={() => open("add")}>＋ Добавить шаг</button>
        )}
        <a href={link("/app/runs" + (saved ? "?workflowId=" + saved.id : ""))}>
          Запуски
        </a>
        <small role="status">{reason || "Готово к запуску"} · Демо</small>
      </footer>
      <dialog
        ref={dialog}
        className={panel === "edit" ? "inspector" : ""}
        onCancel={() => open("")}
        aria-label="Процесс"
      >
        <button className="close" aria-label="Закрыть" onClick={() => open("")}>
          ×
        </button>
        {panel === "list" && (
          <>
            <h1>Процессы</h1>
            <a href="/">＋ Новый процесс</a>
            <Workflows />{" "}
            {Object.keys(localStorage)
              .filter((k) => k.startsWith(prefix))
              .map((k) => (
                <a key={k} href={"/app/workflows/" + k.slice(prefix.length)}>
                  {read(k.slice(prefix.length)).draft.name || "Без названия"}
                </a>
              ))}
          </>
        )}
        {panel === "add" && (
          <>
            <h1>Добавить шаг</h1>
            {palette}
          </>
        )}
        {panel === "edit" && node && (
          <div key={selected}>
            <h1>
              {types[node.type]} · {selected}
            </h1>
            {node.type === "note" && (
              <label>
                Текст
                <textarea
                  aria-label="Текст"
                  value={node.config.text}
                  onChange={(e) =>
                    update({ ...node, config: { text: e.target.value } })
                  }
                />
              </label>
            )}
            {node.type !== "input" && (
              <>
                <label>
                  Добавить родителя
                  <select
                    value=""
                    aria-describedby="error"
                    onChange={(e) => {
                      const next = {
                        ...g,
                        edges: [
                          ...g.edges,
                          { from: e.target.value, to: selected },
                        ],
                      };
                      const problem = validate(next);
                      if (problem) warn(problem);
                      else graph(next);
                    }}
                  >
                    <option disabled value="">
                      Выберите шаг
                    </option>
                    {g.nodes
                      .filter(
                        (n) =>
                          n !== node && !incoming.some((e) => e.from === n.id),
                      )
                      .map((n) => (
                        <option key={n.id}>{n.id}</option>
                      ))}
                  </select>
                </label>
                {incoming.map((edge) => (
                  <button
                    key={edge.from}
                    onClick={() =>
                      graph({ ...g, edges: g.edges.filter((e) => e !== edge) })
                    }
                  >
                    × Убрать связь с {edge.from}
                  </button>
                ))}
              </>
            )}
            <p id="error" role="alert">
              {error}
            </p>
            {node.type !== "report" && (
              <button
                className="primary"
                onClick={() =>
                  add(node.type === "input" ? "note" : "report", selected)
                }
              >
                ＋ Следующий шаг · {node.type === "input" ? "Текст" : "Отчёт"}
              </button>
            )}
            {(["timeoutSec", "maxAttempts", "baseSec"] as const).map((k, i) => (
              <label key={k}>
                {["Таймаут, с", "Попытки", "Пауза, с"][i]}
                <input
                  type="number"
                  min={i === 2 ? 0 : 1}
                  value={
                    k === "timeoutSec"
                      ? (node.timeoutSec ?? 60)
                      : (node.retry?.[k] ?? (i === 1 ? 1 : 2))
                  }
                  onChange={(e) => {
                    const v = e.target.valueAsNumber;
                    if (Number.isSafeInteger(v) && e.target.validity.valid)
                      update(
                        k === "timeoutSec"
                          ? { ...node, timeoutSec: v }
                          : { ...node, retry: { ...node.retry, [k]: v } },
                      );
                  }}
                />
              </label>
            ))}
            <button onClick={() => move(node, g.nodes.indexOf(node), 0, -40)}>
              ← Левее
            </button>
            <button onClick={() => move(node, g.nodes.indexOf(node), 0, 40)}>
              → Правее
            </button>
            <button onClick={() => move(node, g.nodes.indexOf(node), -40)}>
              ↑ Выше
            </button>
            <button onClick={() => move(node, g.nodes.indexOf(node), 40)}>
              ↓ Ниже
            </button>
            <button
              className="error"
              onClick={() => {
                if (
                  confirm(
                    "Удалить шаг и связи (" +
                      adjacent.length +
                      ")? Отмена после удаления — Ctrl+Z.",
                  )
                ) {
                  graph({
                    ...g,
                    nodes: g.nodes.filter((n) => n !== node),
                    edges: g.edges.filter((e) => !adjacent.includes(e)),
                  });
                  open("");
                  select("");
                }
              }}
            >
              Удалить шаг
            </button>
          </div>
        )}
        {panel === "run" && <Launch publish={publish} />}
      </dialog>
    </>
  );
}
window.addEventListener("hashchange", () => location.reload());
const route = routePath
  .split("?")[0]
  .match(/^\/app\/runs(?:\/([\da-f-]{36}))?$/);
createRoot(document.getElementById("root")!).render(
  route ? (
    <Runs id={route[1]} />
  ) : routePath === "/app/workflows" ? (
    <div className="runs">
      <a href="/">Новый процесс</a>
      <a href={link("/app/runs")}>Запуски</a>
      <h1>Процессы</h1>
      <Workflows />
    </div>
  ) : (
    <Editor />
  ),
);
