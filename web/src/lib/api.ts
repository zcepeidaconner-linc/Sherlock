// Calls to the API's own routes (/api/...), with the signed-in member's token.
//
// The token is read fresh for every call: supabase-js renews it in the
// background, so a copy kept here would go stale within the hour.
//
// The login answers before any route does, with a code the page acts on
// (server/api/core/login.py):
//   401 LOGIN_REQUIRED       the session lapsed or was revoked: sign in again
//   403 ACCOUNT_NOT_ALLOWED  not an account that may use the app
//   403 MFA_REQUIRED         signed in, but not past MFA this session
// Each is handed to the refusal handler (auth/useSession.ts) as well as thrown.
// Only on those statuses: a 503 from the login means it could not check, which
// says nothing about the session, and must never sign anyone out.
import { accessToken } from "./supabase";
import type { components } from "./api.types";

export type Me = components["schemas"]["Me"];
export type RefusalCode = "LOGIN_REQUIRED" | "ACCOUNT_NOT_ALLOWED" | "MFA_REQUIRED";

const REFUSALS: Readonly<Record<RefusalCode, number>> = {
  LOGIN_REQUIRED: 401,
  ACCOUNT_NOT_ALLOWED: 403,
  MFA_REQUIRED: 403,
};

// The login's refusal code, when this failure is one.
export function refusalOf(error: unknown): RefusalCode | null {
  if (!(error instanceof ApiError) || !error.code || !(error.code in REFUSALS)) return null;
  const code = error.code as RefusalCode;
  return REFUSALS[code] === error.status ? code : null;
}
export const UNREACHABLE = "The app cannot reach its server. Check your connection and try again.";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly code?: string,
    readonly errorId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

let onRefused: (code: RefusalCode, detail: string) => void = () => {};

export function setRefusalHandler(handler: (code: RefusalCode, detail: string) => void): void {
  onRefused = handler;
}

// The response, once it is a success; otherwise the ApiError it answered with.
async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const token = await accessToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  if (res.ok) return res;
  let body: { detail?: unknown; code?: unknown; error_id?: unknown } = {};
  try {
    body = await res.json();
  } catch {
    // Not JSON: the status will have to do.
  }
  const detail = typeof body.detail === "string" ? body.detail : `The server answered ${res.status}.`;
  const code = typeof body.code === "string" ? body.code : undefined;
  const error = new ApiError(res.status, detail, code, typeof body.error_id === "string" ? body.error_id : undefined);
  const refusal = refusalOf(error);
  if (refusal) onRefused(refusal, detail);
  throw error;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await request(path, init);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

// A file the API sends as an attachment, such as the notes export, with the
// name its Content-Disposition gives it.
export async function apiDownload(path: string): Promise<{ blob: Blob; filename: string }> {
  const res = await request(path);
  const filename = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "download";
  return { blob: await res.blob(), filename };
}

export const getMe = (): Promise<Me> => apiFetch<Me>("/api/me");
