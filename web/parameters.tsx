import type { Step } from "./demo";
export const defaults = {
  llm: { provider: "local", query: "Что известно о проекте?" },
  retrieve: { query: "Nodrix" },
  tool: { name: "search_knowledge", arguments: { query: "Nodrix" } },
  world_action: { seed: 42, limit: 100 },
  pr_diff: {},
  apply_patch_test: { profile: "vm" },
  propose_patch: { provider: "local", baseSha: "", task: "", files: [] },
};
export function Parameters({
  node,
  update,
}: {
  node: Step;
  update: (s: Step) => void;
}) {
  const c = node.config;
  function patch(fields: Step["config"]) {
    update({ ...node, config: { ...c, ...fields } });
  }
  return (
    <>
      {c.provider && (
        <label>
          Подключение
          <select
            value={c.provider}
            onChange={(e) => patch({ provider: e.target.value })}
          >
            {node.type === "review" && <option value="demo">Демо</option>}
            <option value="local">Локальная модель</option>
            <option value="openai">Внешняя модель OpenAI</option>
          </select>
        </label>
      )}
      {node.type === "world_action" && (
        <>
          {(["seed", "limit"] as const).map((k) => (
            <label key={k}>
              {k === "seed" ? "Seed" : "Лимит ходов"}
              <input
                type="number"
                min={k === "seed" ? 0 : 1}
                max={k === "seed" ? 4294967295 : 100}
                value={c[k] ?? 100}
                onChange={(e) => {
                  if (e.target.validity.valid)
                    patch({ [k]: Number(e.target.value) });
                }}
              />
            </label>
          ))}
        </>
      )}
      {node.type === "tool" && (
        <label>
          Инструмент
          <select
            value={c.name}
            onChange={(e) =>
              patch({
                name: e.target.value,
                arguments:
                  e.target.value === "read_diff" ? {} : { query: "Nodrix" },
              })
            }
          >
            <option value="search_knowledge">Поиск знаний</option>
            <option value="read_diff">Чтение diff</option>
          </select>
        </label>
      )}
      {(c.query !== undefined || c.arguments?.query !== undefined) && (
        <label>
          Запрос
          <textarea
            maxLength={4096}
            value={c.query ?? c.arguments?.query}
            onChange={(e) =>
              patch(
                c.arguments
                  ? { arguments: { query: e.target.value } }
                  : { query: e.target.value },
              )
            }
          />
        </label>
      )}
      {node.type === "llm" && (
        <>
          <label>
            Инструменты
            <select
              value={c.tools?.join(",") ?? ""}
              onChange={(e) =>
                patch({
                  tools: e.target.value ? e.target.value.split(",") : undefined,
                })
              }
            >
              <option value="">Без инструментов</option>
              <option value="search_knowledge">Поиск знаний</option>
              <option value="read_diff">Чтение diff</option>
              <option value="search_knowledge,read_diff">Оба</option>
            </select>
          </label>
          <label>
            Инструкция шага · необязательно
            <textarea
              maxLength={4000}
              value={c.instruction ?? ""}
              placeholder="Например: отвечай кратко и укажи риски"
              onChange={(e) =>
                patch({ instruction: e.target.value || undefined })
              }
            />
          </label>
          <label>
            <input
              type="checkbox"
              checked={c.handoff === true}
              style={{ width: "auto", display: "inline-block", marginRight: 8 }}
              onChange={(e) =>
                patch({ handoff: e.target.checked ? true : undefined })
              }
            />
            Передать результат предыдущих шагов следующему агенту
          </label>
        </>
      )}
      {node.type === "propose_patch" && (
        <>
          <label>
            Базовый SHA
            <input
              value={c.baseSha}
              onChange={(e) => patch({ baseSha: e.target.value })}
            />
          </label>
          <label>
            Задача
            <textarea
              maxLength={4096}
              value={c.task}
              onChange={(e) => patch({ task: e.target.value })}
            />
          </label>
          <label>
            Файлы по одному на строку
            <textarea
              value={c.files?.join("\n")}
              onChange={(e) => patch({ files: e.target.value.split("\n") })}
            />
          </label>
        </>
      )}
      {node.type === "pr_diff" && (
        <p>Для чтения нужен закреплённый на сервере PR.</p>
      )}
      {node.type === "apply_patch_test" && (
        <p>Проверка только в одноразовой VM. Без неё выполнение недоступно.</p>
      )}
    </>
  );
}
