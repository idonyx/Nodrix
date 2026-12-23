export type Session = {
  workspaceId: string;
  workspaces?: { id: string; name: string; role: string }[];
};
export function session(): Promise<Session> {
  return request("/session");
}
let workspace: Promise<string> | undefined;
export class HttpError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request(
  path: string,
  body?: unknown,
  key?: string,
  method = body ? "POST" : "GET",
) {
  const response = await fetch("/api/v1" + path, {
    method,
    headers: {
      ...(body ? { "Content-Type": "application/json" } : {}),
      ...(key ? { "Idempotency-Key": key } : {}),
    },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(15000),
  });
  if (response.status === 204) return null;
  if (response.ok && path.includes("/artifacts/")) return response.blob();
  const data = await response.json().catch(() => null);
  if (!response.ok || !data)
    throw new HttpError(
      response.status,
      data?.issues?.[0]?.message || data?.message || "Нет связи с платформой",
    );
  return data;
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
      return await request((await workspace) + path, body, key, method);
    } catch (e) {
      if (!(e instanceof HttpError) || e.status !== 401 || attempt) throw e;
      workspace = undefined;
    }
  }
}
export const message = (e: unknown) =>
  e instanceof HttpError ? e.message : "Нет связи с платформой";
