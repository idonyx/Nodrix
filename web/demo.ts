import pr from "../contracts/fixtures/demo-pr/definition.json";
import fixture from "../contracts/fixtures/empty.json";
import hello from "../contracts/fixtures/hello/draft.json";

const empty = fixture.definition;
export const types = {
  input: "Вход",
  note: "Текст",
  report: "Отчёт",
  branch: "Условие",
  test: "Тесты",
  review: "Ревью",
};
export type Kind = keyof typeof types;
export type Step = {
  id: string;
  type: Kind;
  config: {
    text?: string;
    path?: string;
    op?: string;
    value?: unknown;
    expr?: unknown;
    profile?: string;
    provider?: string;
  };
  timeoutSec?: number;
  retry?: { maxAttempts?: number; baseSec?: number };
};
export type Graph = {
  schemaVersion: number;
  nodes: Step[];
  edges: { from: string; to: string; when?: boolean }[];
};
export type Draft = {
  name: string;
  definition: Graph;
  source: string;
  sourceDirty: boolean;
  layout: Record<string, { x: number; y: number }>;
};
export const blank: Draft = {
  name: "Новый процесс",
  definition: empty,
  source: "",
  sourceDirty: false,
  layout: {},
};
export const example: Draft = {
  ...blank,
  name: hello.name,
  definition: hello.definition as Graph,
  source: hello.source,
};

export const demoPR: Draft = {
  ...blank,
  name: "Проверка PR",
  definition: pr as Graph,
  source: format(pr as Graph),
  layout: Object.fromEntries(
    pr.nodes.map((n, i) => [
      n.id,
      {
        x: [200, 32, 368, 368, 212, 508, 200][i],
        y: [32, 170, 170, 308, 446, 446, 584][i],
      },
    ]),
  ),
};
function expression(tree: any): string {
  if ("path" in tree) return tree.path;
  if ("literal" in tree) return JSON.stringify(tree.literal);
  if (tree.op === "not") return "(not " + expression(tree.arg) + ")";
  return (
    "(" +
    expression(tree.left) +
    " " +
    tree.op +
    " " +
    expression(tree.right) +
    ")"
  );
}
export function format(g: Graph) {
  return [
    ...g.nodes.map(
      ({ id, type, config, ...options }) =>
        `node ${id} ${type} ${JSON.stringify(type === "branch" && g.edges.filter((e) => e.from === id).length === 2 ? {} : config)}` +
        (Object.keys(options).length ? " with " + JSON.stringify(options) : ""),
    ),
    ...g.edges
      .filter((e) => e.when === undefined)
      .map((e) => e.from + " -> " + e.to),
    ...g.nodes
      .filter((n) => n.type === "branch")
      .flatMap((n) => {
        const outgoing = g.edges.filter((e) => e.from === n.id);
        const yes = outgoing.find((e) => e.when)?.to,
          no = outgoing.find((e) => e.when === false)?.to;
        const condition = n.config.expr
          ? expression(n.config.expr)
          : n.config.path +
            " " +
            (n.config.op === "gt"
              ? ">"
              : n.config.op === "contains"
                ? "contains"
                : "==") +
            " " +
            JSON.stringify(n.config.value);
        return yes && no
          ? [`if ${n.id} (${condition}) -> ${yes} else ${no}`]
          : [];
      }),
  ]
    .map((s) => s + "\n")
    .join("");
}

export function validate(g: Graph) {
  const parents = new Map<string, string[]>();
  for (const n of g.nodes) parents.set(n.id, []);
  for (const { from, to } of g.edges) {
    const list = parents.get(to);
    if (!list || !parents.has(from)) return "Неизвестный шаг";
    if (list.includes(from)) return "Связь уже существует";
    if (g.nodes.find((n) => n.id === to)?.type === "input")
      return "У входа нет родителей";
    list.push(from);
  }
  while (parents.size) {
    const ready = [...parents].filter(([, ids]) =>
      ids.every((id) => !parents.has(id)),
    );
    if (!ready.length) return "Цикл в связях";
    ready.forEach(([id]) => parents.delete(id));
  }
}

export function chain(g: Graph) {
  if (!g.nodes.some((n) => n.type === "input"))
    return "Для запуска добавьте вход";
  if (!g.nodes.some((n) => n.type === "report")) return "Добавьте отчёт";
  if (
    g.nodes.some(
      (n) => n.type !== "input" && !g.edges.some((e) => e.to === n.id),
    )
  )
    return "Соедините шаги";
  for (const n of g.nodes.filter((n) => n.type === "branch")) {
    if (
      ![true, false].every((v) =>
        g.edges.some((e) => e.from === n.id && e.when === v),
      )
    )
      return "Соедините обе ветки условия";
  }
  return validate(g) ?? "";
}

const object = (o: any) => o && typeof o === "object" && !Array.isArray(o);
const integers = (o: any, keys: string[]) =>
  object(o) &&
  Object.keys(o).every(
    (k) =>
      keys.includes(k) &&
      Number.isSafeInteger(o[k]) &&
      o[k] >= (k === "baseSec" ? 0 : 1),
  );

// shortcut: только синтаксис hello до подключения /dsl/parse и /dsl/format.
export function parse(source: string) {
  const graph: Graph = { ...empty, nodes: [], edges: [] };
  const lines = source.split("\n");
  const edgeLines: number[] = [];
  let i = 0;
  const fail = (message: string, column = 1) => ({
    message,
    line: i + 1,
    column,
  });
  if (new TextEncoder().encode(source).length > 131072)
    return fail("Лимит 128 КиБ");
  for (; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) continue;
    const edge = line.match(/^([A-Za-z_]\w*)\s*->\s*([A-Za-z_]\w*)$/);
    if (edge) {
      edgeLines.push(i);
      graph.edges.push({ from: edge[1], to: edge[2] });
      continue;
    }
    const m = line.match(
      /^node\s+([A-Za-z_]\w*)\s+(input|note|report)\s+(\{.*?\})(?:\s+with\s+(\{.*\}))?$/,
    );
    if (!m)
      return fail("Ожидается node имя input|note|report {} или связь a -> b");
    const [, id, type, json, opts] = m;
    if (
      "node if else with and or not contains true false null"
        .split(" ")
        .includes(id) ||
      graph.nodes.some((n) => n.id === id)
    )
      return fail(
        "Занятое имя шага",
        lines[i].indexOf(id, lines[i].indexOf("node") + 4) + 1,
      );
    try {
      const config = JSON.parse(json);
      const { retry, ...rest } = JSON.parse(opts ?? "{}");
      if (
        !integers(rest, ["timeoutSec"]) ||
        (retry !== undefined && !integers(retry, ["maxAttempts", "baseSec"]))
      )
        return fail("Проверьте timeoutSec и retry");
      if (
        type === "note"
          ? typeof config.text !== "string" || Object.keys(config).length !== 1
          : Object.keys(config).length > 0
      )
        return fail(type === "note" ? "Нужна строка text" : "Ожидается {}");
      graph.nodes.push({
        id,
        type: type as Kind,
        config,
        ...rest,
        ...(retry ? { retry } : {}),
      });
    } catch {
      return fail("Ошибка JSON", lines[i].indexOf("{") + 1);
    }
  }
  for (const [j, e] of graph.edges.entries()) {
    i = edgeLines[j];
    for (const id of [e.from, e.to])
      if (!graph.nodes.some((n) => n.id === id))
        return fail("Нет шага " + id, lines[i].indexOf(id) + 1);
  }
  const error = validate(graph);
  return error ? fail(error) : graph;
}
