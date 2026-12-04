// Who is using the app, and what they may see (spec section 4).
//
//   checking      looking for a saved session, or asking the API about it
//   signed-out    the sign-in screen, with a notice when the API sent them back
//   mfa           enrol an authenticator app, or enter its code
//   ready         the app itself
//   unconfigured  this build names no Supabase project
//   unreachable   the API did not answer; the page offers to try again
//
// The API decides, not the page: after every sign-in the page asks GET /api/me,
// and the login's answer - 200, or 401 LOGIN_REQUIRED, 403 ACCOUNT_NOT_ALLOWED,
// 403 MFA_REQUIRED - is what the person sees next. Any later call refused the
// same way (api.ts) moves the gate too. Signing out forgets the cached data
// and stops analytics, so the next person on this browser starts clean.
//
// supabase-js announces SIGNED_IN again whenever the tab regains focus, so the
// API is asked again then. A member it still lets in changes nothing; one it
// cannot reach keeps the app on screen, with nothing typed lost - the next
// call that fails says so where it is made.
import { useCallback, useEffect, useRef, useState } from "react";

import { stopAnalytics, startAnalytics } from "../lib/analytics";
import { ApiError, getMe, refusalOf, setRefusalHandler, type RefusalCode } from "../lib/api";
import { setUser } from "../lib/monitoring";
import { supabase } from "../lib/supabase";
import { clearData } from "../lib/useData";

export type Gate =
  | { status: "checking" }
  | { status: "signed-out"; notice: string | null }
  | { status: "mfa"; mode: "enroll" | "challenge" }
  | { status: "ready"; email: string }
  | { status: "unconfigured" }
  | { status: "unreachable"; message: string };

export const NOTICE_KEY = "app.signin.notice";
export const SESSION_ENDED = "Your session has ended. Sign in again.";
export const SIGN_OUT_FAILED = "Signing out didn't work. Check your connection and try again.";

function keepNotice(text: string): void {
  try {
    sessionStorage.setItem(NOTICE_KEY, text);
  } catch {
    // Private mode: the notice is a nicety.
  }
}

export function takeNotice(): string | null {
  try {
    const text = sessionStorage.getItem(NOTICE_KEY);
    sessionStorage.removeItem(NOTICE_KEY);
    return text;
  } catch {
    return null;
  }
}

async function mfaMode(): Promise<"enroll" | "challenge"> {
  const { data } = await supabase!.auth.mfa.listFactors();
  return data?.totp.some((factor) => factor.status === "verified") ? "challenge" : "enroll";
}

export function useSession(): { gate: Gate; recheck: () => void; signOut: () => Promise<boolean> } {
  const [gate, setGate] = useState<Gate>(supabase ? { status: "checking" } : { status: "unconfigured" });
  // Whom monitoring and analytics were last told about.
  const announced = useRef<string | null>(null);

  // A failed re-check leaves the app, or the MFA screen someone may have just
  // scanned a QR code from, as it is: supabase-js asks again whenever the tab
  // regains focus. When the person is waiting for an answer - right after a
  // verified code, or after "Try again" - the failure is said.
  const unreachable = useCallback((message: string, waiting: boolean) => {
    setGate((current) => (!waiting && (current.status === "ready" || current.status === "mfa")
      ? current : { status: "unreachable", message }));
  }, []);

  const check = useCallback(async (waiting = false) => {
    if (!supabase) return;
    const { data } = await supabase.auth.getSession();
    if (!data.session) {
      setGate({ status: "signed-out", notice: takeNotice() });
      return;
    }
    try {
      const me = await getMe();
      const email = me.email ?? data.session.user.email ?? "";
      if (announced.current !== email) {
        announced.current = email;
        setUser(email);
        void startAnalytics(email);
      }
      setGate((current) => (current.status === "ready" && current.email === email
        ? current : { status: "ready", email }));
    } catch (error) {
      const refusal = refusalOf(error);
      if (refusal === "MFA_REQUIRED") {
        setGate({ status: "mfa", mode: await mfaMode() });
      } else if (refusal) {
        // LOGIN_REQUIRED and ACCOUNT_NOT_ALLOWED: the refusal handler signs out.
      } else if (error instanceof ApiError && error.status === 0) {
        unreachable(error.message, waiting);
      } else {
        unreachable("The app's server did not answer as expected. Try again.", waiting);
      }
    }
  }, [unreachable]);

  // False when it did not work: supabase-js keeps the session when it cannot
  // load it to sign out (offline, with a lapsed token), and the person must be
  // told rather than walk away still signed in.
  const signOut = useCallback(async () => {
    if (!supabase) return true;
    const { error } = await supabase.auth.signOut({ scope: "local" });
    return !error;
  }, []);

  useEffect(() => {
    if (!supabase) return;
    setRefusalHandler((code: RefusalCode, detail: string) => {
      if (code === "MFA_REQUIRED") {
        void mfaMode().then((mode) => setGate({ status: "mfa", mode }));
        return;
      }
      // The sign-in screen says why. The login words a refused account for
      // people; why a token was refused is technical, so that gets plain words.
      keepNotice(code === "ACCOUNT_NOT_ALLOWED" ? detail : SESSION_ENDED);
      // `local`: sign this browser out, not the person's other devices.
      void supabase!.auth.signOut({ scope: "local" });
    });
    const { data } = supabase.auth.onAuthStateChange((event) => {
      // Supabase's own calls must not run inside this callback; defer them.
      if (event === "SIGNED_OUT") {
        clearData();
        stopAnalytics();
        setUser(null);
        announced.current = null;
        setGate({ status: "signed-out", notice: takeNotice() });
      } else if (event === "INITIAL_SESSION" || event === "SIGNED_IN" || event === "MFA_CHALLENGE_VERIFIED") {
        setTimeout(() => void check(event === "MFA_CHALLENGE_VERIFIED"), 0);
      }
    });
    return () => data.subscription.unsubscribe();
  }, [check]);

  return { gate, recheck: () => void check(true), signOut };
}
