import { useEffect } from "react";
export const routePath = location.hash.startsWith("#/app/")
  ? location.hash.slice(1)
  : location.pathname;
export const page = routePath.split("?")[0];
export const runQuery = new URLSearchParams(
  location.search || routePath.split("?")[1],
);
// shortcut: FastAPI отдаёт HTML только для редактора и списка, пока остальные ссылки открываем через /app.
export const link = (path: string) =>
  import.meta.env.PROD &&
  !path.startsWith("/app/workflows") &&
  !path.startsWith("/app/runs")
    ? "/app#" + path
    : path;
export const sections: Record<string, string> = {
  workflows: "Процессы",
  runs: "Запуски",
  knowledge: "Знания",
  connections: "Подключения",
  world: "Мир",
  patches: "Патчи",
  settings: "Пространство",
  about: "О Nodrix",
};
export function Navigation() {
  return (
    <nav aria-label="Разделы Nodrix">
      <a className="brand" href="/">
        Nodrix
      </a>
      {Object.entries(sections).map(([id, title]) => (
        <a
          key={id}
          href={link("/app/" + id)}
          aria-current={page.split("/")[2] === id ? "page" : undefined}
        >
          {title}
        </a>
      ))}
    </nav>
  );
}
export function Shell({ children }: { children: React.ReactNode }) {
  const title = page.startsWith("/app/runs/")
    ? "Отчёт"
    : (sections[page.split("/")[2]] ?? "Раздел не найден");
  useEffect(() => {
    document.title = title + " · Nodrix";
  }, [title]);
  return (
    <div className="shell">
      <div className="desktop">
        <Navigation />
      </div>
      <details className="mobile">
        <summary>☰　Nodrix · {title}</summary>
        <Navigation />
      </details>
      <div className="runs">{children}</div>
    </div>
  );
}
