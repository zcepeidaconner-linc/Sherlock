// A stand-in for the Supabase client's auth, for tests: every method is a mock,
// and emit() plays the events supabase-js announces.
import { vi } from "vitest";

type Listener = (event: string, session: unknown) => void;

export function fakeSupabase() {
  let listener: Listener | null = null;
  const session = { access_token: "token-abc", user: { email: "member@example.org" } };
  const auth = {
    getSession: vi.fn(async () => ({ data: { session: null as typeof session | null } })),
    signInWithPassword: vi.fn(async () => ({ error: null as { status: number } | null })),
    signOut: vi.fn(async (): Promise<{ error: { message: string } | null }> => {
      listener?.("SIGNED_OUT", null);
      return { error: null };
    }),
    onAuthStateChange: vi.fn((callback: Listener) => {
      listener = callback;
      queueMicrotask(() => callback("INITIAL_SESSION", null));
      return { data: { subscription: { unsubscribe: vi.fn() } } };
    }),
    mfa: {
      listFactors: vi.fn(async () => ({ data: { totp: [] as Factor[], all: [] as Factor[] } })),
      enroll: vi.fn(async () => ({
        data: { id: "factor-new", totp: { qr_code: "data:image/svg+xml;utf-8,<svg/>", secret: "SECRETKEY" } },
        error: null,
      })),
      unenroll: vi.fn(async () => ({ error: null })),
      challengeAndVerify: vi.fn(async () => ({ error: null as { message: string } | null })),
    },
  };
  return {
    client: { auth },
    session,
    signIn: () => auth.getSession.mockResolvedValue({ data: { session } }),
    emit: (event: string) => listener?.(event, null),
  };
}

export type Factor = { id: string; status: "verified" | "unverified"; factor_type: string };
