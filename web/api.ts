export type SessionWorkspace = { id: string; name: string; role: string };
export type SessionUser = { id: string; email: string; name: string };
export type Session = {
  workspaceId: string;
  role?: string;
  profile?: "local" | "public" | "tokens" | string;
  workspaceName?: string;
  user?: SessionUser;
  workspaces?: SessionWorkspace[];
  csrfToken?: string | null;
};
export function session(): Promise<Session> {
  return send("/api/v1/session");
}
let workspace: Promise<string> | undefined;
export function resetWorkspace() {
  workspace = undefined;
}
export class HttpError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

function event(status: number) {
  if (status === 401 && typeof window !== "undefined")
    window.dispatchEvent(new Event("nodrix-auth-expired"));
}

function cookie(name: string) {
  if (typeof document === "undefined") return "";
  const prefix = name + "=";
  const item = document.cookie
    .split("; ")
    .find((part) => part.startsWith(prefix));
  if (!item) return "";
  try {
    return decodeURIComponent(item.slice(prefix.length));
  } catch {
    return item.slice(prefix.length);
  }
}

async function send<T>(
  url: string,
  body?: unknown,
  key?: string,
  method = body !== undefined ? "POST" : "GET",
): Promise<T> {
  const mutation = !["GET", "HEAD", "OPTIONS"].includes(method);
  const csrf = mutation ? cookie("nodrix_csrf") : "";
  let response: Response;
  try {
    response = await fetch(url, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(key ? { "Idempotency-Key": key } : {}),
        ...(csrf ? { "X-CSRF-Token": csrf } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(15000),
    });
  } catch {
    throw new HttpError(0, "Нет связи с платформой");
  }
  if (response.status === 204) return null as T;
  if (response.ok && url.includes("/artifacts/")) return response.blob() as Promise<T>;
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    event(response.status);
    throw new HttpError(
      response.status,
      data?.issues?.[0]?.message || data?.message || "Нет связи с платформой",
    );
  }
  return data;
}

export async function publicRequest<T>(
  path: string,
  body?: unknown,
  method?: string,
): Promise<T> {
  return send<T>("/api/v1" + path, body, undefined, method);
}

export async function api<T>(
  path: string,
  body?: unknown,
  key?: string,
  method?: string,
): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    workspace ??= session()
      .then((s) => {
        if (!s.workspaceId) throw new HttpError(401, "Требуется вход");
        return "/workspaces/" + encodeURIComponent(s.workspaceId);
      })
      .catch((e) => {
        workspace = undefined;
        throw e;
      });
    try {
      return await send<T>("/api/v1" + (await workspace) + path, body, key, method);
    } catch (e) {
      if (!(e instanceof HttpError) || e.status !== 401 || attempt) throw e;
      workspace = undefined;
    }
  }
}
export const message = (e: unknown) =>
  e instanceof HttpError ? e.message : "Нет связи с платформой";
