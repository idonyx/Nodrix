import { useState } from "react";
import { api, message } from "./api";
import { link } from "./navigation";

export function safeJSON(obj: unknown) {
  return JSON.stringify(
    obj,
    (key, value) =>
      /^(api[_-]?key|access[_-]?token|authorization|cookie|secret|password|token|private[_-]?key)$/i.test(
        key,
      )
        ? "•••"
        : value,
    2,
  );
}
export type Usage = {
  provider: string | null;
  model: string | null;
  inputTokens: number | null;
  outputTokens: number | null;
  status: string;
};
export function Costs({ usage }: { usage: Usage[] }) {
  return (
    <div>
      <h3>Расход токенов</h3>
      {!usage.length && <small>Нет записей</small>}
      {usage.map((u, i) => (
        <p key={i}>
          {u.provider} {u.model} ·{" "}
          {u.status === "measured"
            ? "Измерено"
            : u.status === "estimated"
              ? "Оценка"
              : "Расход неизвестен"}{" "}
          · вход {u.inputTokens ?? "—"}, выход {u.outputTokens ?? "—"}
        </p>
      ))}
    </div>
  );
}
export type Artifact = {
  id: string;
  kind: string;
  sizeBytes: number;
  sha256: string;
};
export function download(data: Blob, name: string) {
  const url = URL.createObjectURL(data);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
export function FileButton({ id, title }: { id: string; title: string }) {
  const [error, warn] = useState("");
  return (
    <>
      <button
        onClick={async () => {
          try {
            const data = await api<Blob>(
              "/artifacts/" + encodeURIComponent(id),
            );
            download(data, id + ".txt");
          } catch (e) {
            warn(message(e));
          }
        }}
      >
        {title}
      </button>
      {error && <p role="alert">{error}</p>}
    </>
  );
}
export function Diff({ text }: { text: string }) {
  return (
    <pre className="diff">
      {text.split("\n").map((line, i) => (
        <span
          key={i}
          className={
            line.startsWith("+")
              ? "plus"
              : line.startsWith("-")
                ? "minus"
                : line.startsWith("@@")
                  ? "hunk"
                  : ""
          }
        >
          {line + "\n"}
        </span>
      ))}
    </pre>
  );
}
type Finding = {
  file?: string;
  line?: number;
  message?: string;
  reason?: string;
};
type Source = {
  documentId?: string;
  name?: string;
  chunkId?: string;
  ordinal?: number;
  text?: string;
};
export type Output = {
  summary?: string;
  text?: string;
  sources?: Source[];
  passed?: boolean;
  mode?: string;
  logId?: string;
  baseSha?: string;
  headSha?: string;
  stale?: boolean;
  partial?: boolean;
  findings?: Finding[];
  omitted?: Finding[];
  diff?: string;
  patch?: string;
  patchId?: string;
  selected?: boolean;
};
export function Result({ data }: { data: Output }) {
  const diff = data.patch ?? data.diff;
  return (
    <>
      {typeof data.summary === "string" && <p>{data.summary}</p>}
      {typeof data.selected === "boolean" && (
        <p>Ветка · {data.selected ? "Да" : "Нет"}</p>
      )}
      {typeof data.passed === "boolean" && (
        <p>
          {data.mode === "demo" ? "Демо · " : ""}
          {data.passed ? "Тесты прошли" : "Тесты не прошли"}{" "}
          {data.logId && <FileButton id={data.logId} title="Скачать лог" />}
        </p>
      )}
      {data.baseSha && <small>Базовый SHA · {data.baseSha}</small>}
      {data.headSha && <small>SHA изменений · {data.headSha}</small>}
      {data.stale && <p role="alert">Отчёт устарел. Изменился SHA.</p>}
      {data.partial && <p role="alert">Частичный анализ. Пропущенные файлы</p>}
      {Array.isArray(data.omitted) &&
        data.omitted.map((o, i) => (
          <p key={i}>
            {o.file ?? "Список файлов"} ·{" "}
            {(
              {
                no_patch: "нет diff",
                byte_limit: "лимит размера",
                finding_limit: "лимит замечаний",
                possible_file_limit: "лимит файлов",
              } as Record<string, string>
            )[o.reason ?? ""] ?? o.reason}
          </p>
        ))}
      {Array.isArray(data.findings) &&
        data.findings.map((f, i) => (
          <blockquote key={i}>
            <strong>
              {f.file}
              {f.line ? " · строка " + f.line : ""}
            </strong>
            <p>{f.message}</p>
            {f.reason}
          </blockquote>
        ))}
      {typeof diff === "string" && (
        <details>
          <summary>Изменения по файлам</summary>
          <Diff text={diff} />
          {(data.patch || data.patchId) && (
            <button onClick={() => download(new Blob([diff]), "nodrix.patch")}>
              Скачать патч
            </button>
          )}
        </details>
      )}
      {Array.isArray(data.sources) &&
        (!data.sources.length ? (
          <small>Источников нет</small>
        ) : (
          data.sources.map((s, i) => (
            <details key={i}>
              <summary>
                {s.name ?? s.documentId} · фрагмент{" "}
                {s.ordinal ?? s.chunkId ?? i + 1}
              </summary>
              <p>{s.text}</p>
              {s.documentId && (
                <a
                  href={link(
                    "/app/knowledge?id=" + encodeURIComponent(s.documentId),
                  )}
                >
                  К документу
                </a>
              )}
            </details>
          ))
        ))}
    </>
  );
}
