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
  llm: "Модель",
  retrieve: "Поиск знаний",
  tool: "Инструмент",
  world_action: "Мир",
  pr_diff: "Изменения PR",
  propose_patch: "Создать патч",
  apply_patch_test: "Проверить патч",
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
    seed?: number;
    limit?: number;
    name?: string;
    arguments?: { query?: string };
    tools?: string[];
    query?: string;
    instruction?: string;
    handoff?: boolean;
    baseSha?: string;
    task?: string;
    files?: string[];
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
