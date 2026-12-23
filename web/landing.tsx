import { useEffect } from "react";
import editorShot from "./screens/1440-editor.png";
import reportShot from "./screens/1440-report.png";
import worldShot from "./screens/1440-world.png";

export function Landing({ authenticated = false }: { authenticated?: boolean }) {
  useEffect(() => {
    document.title = "Nodrix · визуальный конструктор AI-процессов";
    let meta = document.querySelector<HTMLMetaElement>('meta[name="robots"]');
    if (!meta) {
      meta = document.createElement("meta");
      meta.name = "robots";
      document.head.appendChild(meta);
    }
    meta.content = "index, follow";
    const description = document.querySelector<HTMLMetaElement>(
      'meta[name="description"]',
    );
    if (description)
      description.content =
        "Nodrix — визуальная платформа для сборки и запуска AI-процессов: собственный DAG-движок, DSL, знания, GitHub-ревью, отчёты о попытках и расходах.";
    const restore = meta.content;
    return () => {
      meta!.content = "noindex";
      void restore;
    };
  }, []);
  return (
    <div className="landing">
      <header className="landing-nav">
        <a className="auth-brand" href="/welcome">
          Nodrix
        </a>
        <nav aria-label="Разделы публичной страницы">
          <a href="#features">Возможности</a>
          <a href="#how">Как устроено</a>
          <a href="#data">Данные и модели</a>
          {authenticated ? (
            <a className="primary" href="/">
              Открыть редактор
            </a>
          ) : (
            <>
              <a href="/app/login">Войти</a>
              <a className="primary" href="/app/register">
                Начать
              </a>
            </>
          )}
        </nav>
      </header>
      <main className="landing-main">
        <section className="landing-hero" aria-labelledby="hero-title">
          <div>
            <p className="eyebrow">AI-процессы без магии</p>
            <h1 id="hero-title">
              Соберите процесс. Запустите версию. Разберите каждую попытку.
            </h1>
            <p className="lead">
              Nodrix — публичная платформа для визуальной сборки и исполнения
              AI-процессов. Соедините шаги на холсте или опишите граф в DSL,
              подключите знания и модель, а затем посмотрите результат по
              веткам, попыткам и токенам.
            </p>
            <div className="landing-actions">
              {authenticated ? (
                <>
                  <a className="primary" href="/">
                    Открыть редактор
                  </a>
                  <a href="/app/settings">Настройки пространства</a>
                </>
              ) : (
                <>
                  <a className="primary" href="/app/register">
                    Создать пространство
                  </a>
                  <a href="/app/login">У меня есть аккаунт</a>
                </>
              )}
            </div>
            <ul className="landing-points">
              <li>Собственный планировщик DAG и язык процессов</li>
              <li>Изолированные пространства, роли и квоты</li>
              <li>MD/TXT-источники со ссылками на фрагменты</li>
              <li>PR-ревью только на чтение и патчи без записи в GitHub</li>
            </ul>
          </div>
          <figure>
            <img
              src={editorShot}
              width="1440"
              height="900"
              alt="Редактор Nodrix: холст процесса, параметры шага и история версий"
            />
            <figcaption>
              Редактор процесса: холст, DSL, история версий и запуск одной
              кнопкой.
            </figcaption>
          </figure>
        </section>

        <section id="features" className="landing-section" aria-labelledby="features-title">
          <h2 id="features-title">Что уже работает</h2>
          <div className="landing-grid">
            <article>
              <h3>Холст и DSL</h3>
              <p>
                Пустой черновик, добавление узлов и связей с клавиатуры,
                двустороннее преобразование графа и текста, диагностика с
                номером строки. Версия неизменяема, черновик защищён от
                одновременной перезаписи.
              </p>
            </article>
            <article>
              <h3>DAG-движок</h3>
              <p>
                Ветвление, join, повтор с паузой, отмена, поздние ответы,
                восстановление после перезапуска. Независимые шаги
                действительно выполняются параллельно.
              </p>
            </article>
            <article>
              <h3>Модели и знания</h3>
              <p>
                Локальная модель и OpenAI-совместимый endpoint, ограничение
                контекста, общий бюджет запуска, резервирование до вызова и
                явный учёт неизвестного расхода. Загрузка UTF-8 MD/TXT и
                ссылки на конкретные фрагменты.
              </p>
            </article>
            <article>
              <h3>GitHub и патчи</h3>
              <p>
                Подписанные webhook-события, повторная доставка без дублей,
                статический и LLM-анализ diff, проверка свежести SHA.
                Предложенный патч можно скачать даже без VM.
              </p>
            </article>
            <article>
              <h3>Публичный SaaS-контур</h3>
              <p>
                Регистрация, вход, HttpOnly-сессии, CSRF, восстановление
                пароля, отзыв сессий, несколько пространств, роли
                owner/editor/viewer, изоляция объектов и аудит.
              </p>
            </article>
            <article>
              <h3>Эксплуатация</h3>
              <p>
                Квоты на запуски, конкурентность и документы, срок хранения,
                очистка истории, health/ready-пробы и метрики Prometheus.
                Секреты остаются в серверном окружении.
              </p>
            </article>
          </div>
        </section>

        <section id="how" className="landing-section">
          <div className="landing-split">
            <div>
              <h2>Как устроено</h2>
              <p>
                Решения приняты отдельным чистым планировщиком. Он вычисляет
                готовые узлы, пропуски и финал по снимку графа. Платформа
                атомарно записывает попытки и outbox, а исполнители получают
                только конкретную попытку с ограниченными входами.
              </p>
              <p>
                Модели, поиск знаний, GitHub и проверка патча подключаются
                через доверенные порты. Узел не может сам выбрать чужой
                документ, снимок или ключ: права и область данных проверяются
                до вызова.
              </p>
              <p>
                Локальный профиль использует SQLite и встроенный пул потоков.
                Публичный профиль добавляет аккаунты и пространства; переход на
                PostgreSQL/Redis/Celery остаётся отдельным эксплуатационным
                уровнем и не подменяет планировщик.
              </p>
            </div>
            <figure>
              <img
                src={reportShot}
                width="1440"
                height="900"
                alt="Отчёт о запуске Nodrix: результат, ветки, попытки и расходы"
              />
              <figcaption>
                Отчёт: результат, пропущенные ветки, попытки и расход токенов.
              </figcaption>
            </figure>
          </div>
        </section>

        <section id="data" className="landing-section">
          <div className="landing-split reverse">
            <figure>
              <img
                src={worldShot}
                width="1440"
                height="900"
                alt="Страница воспроизведения мира Nodrix с клеточной картой и журналом"
              />
              <figcaption>
                Мир: воспроизводимый эпизод по журналу, без повторного вызова
                модели.
              </figcaption>
            </figure>
            <div>
              <h2>Данные и внешние модели</h2>
              <p>
                Рабочие пространства изолированы. Объекты проверяются на
                принадлежность пространству не только по пути, но и по ID.
                Пароли хранятся только как salted PBKDF2-хеши, токены сессий —
                как SHA-256-дайджесты.
              </p>
              <p>
                Внешний endpoint требует явного разрешения в доверенной
                конфигурации. В окне запуска пользователь отдельно подтверждает
                передачу данных указанным моделям. Без модели и разрешения
                внешний шаг не отправляет запрос.
              </p>
              <p>
                Ключи моделей, SMTP и GitHub задаются именами переменных
                окружения и не возвращаются клиенту. Документы и результаты
                можно удалить, а срок хранения запусков настраивается
                владельцем пространства.
              </p>
              <p>
                Проверка кода выполняется только в подтверждённой одноразовой
                изолированной среде. В локальной демонстрации такая среда
                недоступна — сервер обязан вернуть явный отказ.
              </p>
              <p>
                <a href="/app/about">Подробнее о прототипе</a>
              </p>
            </div>
          </div>
        </section>
      </main>
      <footer className="landing-footer">
        <span>Nodrix · визуальная оркестрация AI-процессов</span>
        <span>
          <a href="/app/login">Войти</a> · <a href="/app/register">Регистрация</a>
        </span>
      </footer>
    </div>
  );
}
