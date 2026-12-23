import { useEffect, useState } from "react";
import episodes from "./episodes.json";
import { download } from "./results";
// Записи 05, 884ce89, play + replay. Управление воспроизведением без запросов к моделям.
const words: Record<string, string> = {
  north: "север",
  east: "восток",
  south: "юг",
  west: "запад",
  collect: "сбор",
  place: "доставка",
  wait: "ожидание",
};
export function World({ record }: { record?: (typeof episodes)[number] } = {}) {
  const [index, choose] = useState(0),
    [step, seek] = useState(0),
    [playing, play] = useState(false);
  const episode = record ?? episodes[index],
    { initial, actions, rules, result } = episode;
  const positions = initial.positions.slice(),
    resources = new Set(initial.resources.map(String)),
    inventory = [0, 0];
  const history = actions.slice(0, step);
  for (const a of history) {
    positions[a.agent - 1] = a.position;
    inventory[a.agent - 1] = a.inventory;
    if (a.action.type === "collect" && a.reason === "ok")
      resources.delete(String(a.position));
  }
  const finished = step === actions.length;
  useEffect(() => {
    if (!playing) return;
    if (finished) {
      play(false);
      return;
    }
    const timer = setTimeout(() => seek(step + 1), 500);
    return () => clearTimeout(timer);
  }, [step, playing, finished]);
  return (
    <>
      <h1>Мир · Демо</h1>
      <p>
        Два агента доставляют три ресурса на базу. Повтор записанного эпизода
        без вызовов моделей.
      </p>
      {!record && (
        <label>
          Эпизод
          <select
            value={index}
            onChange={(e) => {
              choose(+e.target.value);
              play(false);
              seek(0);
            }}
          >
            {episodes.map((a, i) => (
              <option key={i} value={i}>
                Seed {a.seed} · лимит {a.rules.limit}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="board" aria-hidden>
        {Array.from({ length: 144 }, (_, i) => {
          const cell = String([i % 12, Math.floor(i / 12)]),
            agent = positions.map(String).indexOf(cell);
          const icon =
            agent >= 0
              ? String(agent + 1)
              : initial.obstacles.map(String).includes(cell)
                ? "■"
                : resources.has(cell)
                  ? "◆"
                  : cell === String(rules.base)
                    ? "Б"
                    : "";
          return (
            <span
              key={i}
              className={agent >= 0 ? "agent" : icon === "◆" ? "resource" : ""}
            >
              {icon}
            </span>
          );
        })}
      </div>
      <small>■ препятствие　◆ ресурс　Б база (5,5)</small>
      <p role="status">
        Ход {step} · доставлено {history.at(-1)?.delivered ?? 0}/3{" "}
        {finished &&
          (result.status === "goal" ? "· Цель достигнута" : "· Лимит исчерпан")}
      </p>
      {positions.map((p, i) => (
        <small key={i}>
          Агент {i + 1} · ({String(p)}) · груз {inventory[i]}
        </small>
      ))}
      <input
        aria-label="Ход"
        type="range"
        min="0"
        max={actions.length}
        value={step}
        onChange={(e) => {
          play(false);
          seek(+e.target.value);
        }}
      />
      <button
        className="primary"
        onClick={() => {
          if (finished) seek(0);
          play(!playing);
        }}
      >
        {playing ? "Пауза" : finished ? "Повторить" : "Воспроизвести"}
      </button>
      <button disabled={finished || playing} onClick={() => seek(step + 1)}>
        Шаг
      </button>
      <button
        onClick={() => {
          play(false);
          seek(0);
        }}
      >
        Сначала
      </button>
      <button
        onClick={() =>
          download(new Blob([JSON.stringify(episode)]), "episode.json")
        }
      >
        Скачать журнал
      </button>
      <h2>Журнал</h2>
      {history.map(({ agent, action, reason }, i) => (
        <p key={i}>
          {i + 1}. Агент {agent} · {words[action.direction ?? action.type]}{" "}
          {reason === "occupied" && "· клетка занята, ход потрачен"}
        </p>
      ))}
    </>
  );
}
