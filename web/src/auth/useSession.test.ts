import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fakeSupabase } from "../test/fakeSupabase";

const fake = vi.hoisted(() => ({ current: null as ReturnType<typeof import("../test/fakeSupabase").fakeSupabase> | null }));
vi.mock("../lib/supabase", () => ({
  get supabase() {
    return fake.current!.client;
  },
  accessToken: async () => fake.current!.session.access_token,
}));
vi.mock("../lib/monitoring", () => ({ setUser: vi.fn(), reportError: vi.fn(() => "") }));
vi.mock("../lib/analytics", () => ({ startAnalytics: vi.fn(async () => {}), stopAnalytics: vi.fn() }));

import { startAnalytics } from "../lib/analytics";
import { load, useData } from "../lib/useData";
import { NOTICE_KEY, useSession } from "./useSession";

function api(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
}

beforeEach(() => {
  fake.current = fakeSupabase();
  sessionStorage.clear();
});
afterEach(() => vi.unstubAllGlobals());

describe("useSession", () => {
  it("shows the sign-in screen when nobody is signed in", async () => {
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate).toEqual({ status: "signed-out", notice: null }));
  });

  it("lets a member in once the API says yes", async () => {
    fake.current!.signIn();
    api(200, { email: "member@example.org" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate).toEqual({ status: "ready", email: "member@example.org" }));
  });

  it("asks a member without MFA to enrol, or for a code once enrolled", async () => {
    fake.current!.signIn();
    api(403, { detail: "enter the code", code: "MFA_REQUIRED" });
    const first = renderHook(() => useSession());
    await waitFor(() => expect(first.result.current.gate).toEqual({ status: "mfa", mode: "enroll" }));
    first.unmount();

    fake.current!.client.auth.mfa.listFactors.mockResolvedValue({
      data: { totp: [{ id: "f1", status: "verified", factor_type: "totp" }], all: [] },
    });
    const second = renderHook(() => useSession());
    await waitFor(() => expect(second.result.current.gate).toEqual({ status: "mfa", mode: "challenge" }));
  });

  it("signs out an account that may not use the app, and says why", async () => {
    fake.current!.signIn();
    api(403, { detail: "x@elsewhere.com is not an account that may use this app", code: "ACCOUNT_NOT_ALLOWED" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate).toEqual({
      status: "signed-out", notice: "x@elsewhere.com is not an account that may use this app" }));
    expect(fake.current!.client.auth.signOut).toHaveBeenCalledWith({ scope: "local" });
    expect(sessionStorage.getItem(NOTICE_KEY)).toBeNull(); // the notice is shown once
  });

  it("sends a member whose session ended back to sign in, and says so in plain words", async () => {
    fake.current!.signIn();
    api(401, { detail: "sign-in token refused: DecodeError", code: "LOGIN_REQUIRED" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate).toEqual({
      status: "signed-out", notice: "Your session has ended. Sign in again." }));
    expect(fake.current!.client.auth.signOut).toHaveBeenCalledWith({ scope: "local" });
  });

  it("offers to try again when the API cannot be reached", async () => {
    fake.current!.signIn();
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    }));
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate.status).toBe("unreachable"));
  });

  it("forgets the cached data when the member signs out", async () => {
    fake.current!.signIn();
    api(200, { email: "member@example.org" });
    await load("notes", async () => ["private"]);
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate.status).toBe("ready"));
    await act(() => result.current.signOut());
    await waitFor(() => expect(result.current.gate.status).toBe("signed-out"));
    const pending = new Promise<string[]>(() => {});
    const { result: data } = renderHook(() => useData("notes", () => pending));
    expect(data.current.data).toBeUndefined();
  });

  // supabase-js announces SIGNED_IN again whenever the tab regains focus.
  it("keeps the app up when a re-check on returning to the tab cannot reach the API", async () => {
    fake.current!.signIn();
    api(200, { email: "member@example.org" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate.status).toBe("ready"));
    const offline = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    vi.stubGlobal("fetch", offline);
    act(() => fake.current!.emit("SIGNED_IN"));
    await waitFor(() => expect(offline).toHaveBeenCalled());
    await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
    expect(result.current.gate).toEqual({ status: "ready", email: "member@example.org" });
  });

  it("starts analytics once for a member, not on every re-check", async () => {
    fake.current!.signIn();
    api(200, { email: "member@example.org" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate.status).toBe("ready"));
    const before = result.current.gate;
    act(() => fake.current!.emit("SIGNED_IN"));
    await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
    expect(startAnalytics).toHaveBeenCalledTimes(1);
    expect(result.current.gate).toBe(before); // nothing re-renders the app
  });

  it("keeps everyone signed in when the login cannot check (503)", async () => {
    fake.current!.signIn();
    api(503, { detail: "could not verify the sign-in right now", code: "LOGIN_REQUIRED" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate.status).toBe("unreachable"));
    expect(fake.current!.client.auth.signOut).not.toHaveBeenCalled();
  });

  it("keeps the MFA screen when a re-check on returning to the tab cannot reach the API", async () => {
    // Someone scanning the QR code switches to their authenticator app and back.
    fake.current!.signIn();
    api(403, { detail: "enter the code", code: "MFA_REQUIRED" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate).toEqual({ status: "mfa", mode: "enroll" }));
    const offline = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    vi.stubGlobal("fetch", offline);
    act(() => fake.current!.emit("SIGNED_IN"));
    await waitFor(() => expect(offline).toHaveBeenCalled());
    await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
    expect(result.current.gate).toEqual({ status: "mfa", mode: "enroll" });
  });

  it("says the API cannot be reached when that happens right after the code is verified", async () => {
    fake.current!.signIn();
    api(403, { detail: "enter the code", code: "MFA_REQUIRED" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate.status).toBe("mfa"));
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    }));
    act(() => fake.current!.emit("MFA_CHALLENGE_VERIFIED"));
    await waitFor(() => expect(result.current.gate.status).toBe("unreachable"));
  });

  it("says when signing out did not work, and keeps the app as it is", async () => {
    // supabase-js keeps the session when it cannot load it to sign out.
    fake.current!.signIn();
    api(200, { email: "member@example.org" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate.status).toBe("ready"));
    fake.current!.client.auth.signOut.mockResolvedValueOnce({ error: { message: "Failed to fetch" } });
    let signedOut: boolean | undefined;
    await act(async () => {
      signedOut = await result.current.signOut();
    });
    expect(signedOut).toBe(false);
    expect(result.current.gate.status).toBe("ready");
  });

  it("asks the API again after MFA is verified", async () => {
    fake.current!.signIn();
    api(403, { detail: "enter the code", code: "MFA_REQUIRED" });
    const { result } = renderHook(() => useSession());
    await waitFor(() => expect(result.current.gate.status).toBe("mfa"));
    api(200, { email: "member@example.org" });
    act(() => fake.current!.emit("MFA_CHALLENGE_VERIFIED"));
    await waitFor(() => expect(result.current.gate).toEqual({ status: "ready", email: "member@example.org" }));
  });
});
