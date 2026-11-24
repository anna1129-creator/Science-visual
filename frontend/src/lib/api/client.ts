export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

/** 서버 오류(code + params). 화면이 번역한다. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    public params: Record<string, unknown> = {},
  ) {
    super(code);
  }
}

/** 서버 detail → ApiError. FastAPI 검증 오류(배열)는 validation 으로. */
export function toApiError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail) && "code" in detail) {
    const d = detail as { code: string; params?: Record<string, unknown> };
    return new ApiError(status, d.code, d.params ?? {});
  }
  if (Array.isArray(detail)) {
    const first = detail[0] as { loc?: unknown[]; msg?: string } | undefined;
    return new ApiError(status, "validation", { field: first?.loc?.slice(1).join(".") ?? "", message: first?.msg ?? "" });
  }
  return new ApiError(status, "unknown", { status });
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(0, "network", { url: API_URL });
  }
  if (!res.ok) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      body = null;
    }
    throw toApiError(res.status, body);
  }
  return res;
}

/** JSON 요청. */
export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await send(path, init);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** JSON 본문을 보내는 요청. */
export function sendJson<T>(path: string, method: string, body: unknown): Promise<T> {
  return request<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

/** 파일 하나 올리기. */
export function upload<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  return request<T>(path, { method: "POST", body: form });
}

/** 이진 응답. */
export async function binary(path: string): Promise<{ buffer: ArrayBuffer; headers: Headers }> {
  const res = await send(path);
  return { buffer: await res.arrayBuffer(), headers: res.headers };
}

/** 내려받기 주소. */
export function url(path: string): string {
  return `${API_URL}${path}`;
}
