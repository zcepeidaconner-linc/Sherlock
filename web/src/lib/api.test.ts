import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./supabase", () => ({ supabase: null, accessToken: vi.fn(async () => "token-abc") }));

import { ApiError, apiDownload, apiFetch, getMe, setRefusalHandler, UNREACHABLE } from "./api";

function respond(status: number, body: unknown) {
  return vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

describe("apiFetch", () => {
  const refused = vi.fn();
  beforeEach(() => setRefusalHandler(refused));
  afterEach(() => {
    vi.unstubAllGlobals();
    refused.mockReset();
  });

  it("sends the member's token and returns the JSON", async () => {
    const fetch = respond(200, { email: "a@example.org" });
    vi.stubGlobal("fetch", fetch);
    expect(await getMe()).toEqual({ email: "a@example.org" });
    const [path, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(path).toBe("/api/me");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer token-abc");
  });

  it("hands each refusal code to the handler and throws it", async () => {
    for (const [status, code] of [[401, "LOGIN_REQUIRED"], [403, "ACCOUNT_NOT_ALLOWED"], [403, "MFA_REQUIRED"]] as const) {
      vi.stubGlobal("fetch", respond(status, { detail: `refused: ${code}`, code }));
      const error = await apiFetch("/api/me").catch((e: unknown) => e);
      expect(error).toBeInstanceOf(ApiError);
      expect((error as ApiError).code).toBe(code);
      expect(refused).toHaveBeenLastCalledWith(code, `refused: ${code}`);
    }
  });

  it("does not treat any other 401, such as Cloudflare's, as a refusal", async () => {
    vi.stubGlobal("fetch", respond(401, { detail: "no Cloudflare Access token on the request" }));
    await expect(apiFetch("/api/me")).rejects.toThrow("no Cloudflare Access token");
    expect(refused).not.toHaveBeenCalled();
  });

  it("does not take a login that could not check (503) for a refusal, whatever code it carries", async () => {
    vi.stubGlobal("fetch", respond(503, { detail: "could not reach Supabase to check the sign-in", code: "LOGIN_REQUIRED" }));
    const error = (await apiFetch("/api/me").catch((e: unknown) => e)) as ApiError;
    expect(error.status).toBe(503);
    expect(refused).not.toHaveBeenCalled();
  });

  it("keeps the error ID of an unexpected failure", async () => {
    vi.stubGlobal("fetch", respond(500, { detail: "Something went wrong. Error ID: abc", error_id: "abc" }));
    const error = (await apiFetch("/api/x").catch((e: unknown) => e)) as ApiError;
    expect([error.status, error.errorId]).toEqual([500, "abc"]);
  });

  it("says plainly when the server cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    }));
    await expect(apiFetch("/api/me")).rejects.toThrow(UNREACHABLE);
  });

  it("survives a reply that is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>Bad gateway</html>", { status: 502 })));
    await expect(apiFetch("/api/me")).rejects.toThrow("The server answered 502.");
  });
});

describe("apiDownload", () => {
  const refused = vi.fn();
  beforeEach(() => setRefusalHandler(refused));
  afterEach(() => {
    vi.unstubAllGlobals();
    refused.mockReset();
  });

  it("returns the file and the name the server gives it, sending the member's token", async () => {
    const fetch = vi.fn(async () => new Response("id,title\r\n", {
      headers: { "Content-Type": "text/csv", "Content-Disposition": 'attachment; filename="notes-2026-10-14.csv"' },
    }));
    vi.stubGlobal("fetch", fetch);
    const { blob, filename } = await apiDownload("/api/notes/export");
    expect(filename).toBe("notes-2026-10-14.csv");
    expect(await blob.text()).toBe("id,title\r\n");
    const [, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer token-abc");
  });

  it("is refused like any other call", async () => {
    vi.stubGlobal("fetch", respond(403, { detail: "enter the code", code: "MFA_REQUIRED" }));
    await expect(apiDownload("/api/notes/export")).rejects.toThrow("enter the code");
    expect(refused).toHaveBeenCalledWith("MFA_REQUIRED", "enter the code");
  });
});
