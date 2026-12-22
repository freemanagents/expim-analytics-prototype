// Тонкая обёртка над fetch: единый разбор ошибок API ({"detail": "текст"}).

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

type Params = Record<string, string | number | null | undefined>;

function withQuery(path: string, params?: Params): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== null && value !== "") query.set(key, String(value));
  }
  const text = query.toString();
  return `/api${path}${text ? `?${text}` : ""}`;
}

async function request<T>(method: string, path: string, params?: Params, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(withQuery(path, params), {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Нет связи с сервером. Проверьте соединение и повторите.");
  }
  if (response.status === 204) return undefined as T;
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? (payload as { detail: unknown }).detail
        : null;
    throw new ApiError(
      response.status,
      typeof detail === "string" ? detail : `Сервер ответил ошибкой ${response.status}`,
    );
  }
  return payload as T;
}

export const api = {
  get: <T>(path: string, params?: Params) => request<T>("GET", path, params),
  post: <T>(path: string, body?: unknown, params?: Params) => request<T>("POST", path, params, body),
  delete: (path: string) => request<void>("DELETE", path),
};

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Неизвестная ошибка";
}
