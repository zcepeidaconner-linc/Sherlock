// MFA with an authenticator app (TOTP). "enroll" shows a QR code to scan, then
// asks for the first code; "challenge" asks for the current code. Either way a
// verified code raises the session to aal2, Supabase announces
// MFA_CHALLENGE_VERIFIED, and the gate asks the API again (useSession.ts).
import { useEffect, useRef, useState, type FormEvent } from "react";

import { supabase } from "../lib/supabase";
import styles from "./auth.module.css";
import { SIGN_OUT_FAILED } from "./useSession";

type Mode = "enroll" | "challenge";
type Enrolment = { qrCode: string; secret: string };
type Prepared = { factorId: string | null; enrolment: Enrolment | null; error: string | null };
type Auth = NonNullable<typeof supabase>["auth"];

const WRONG_CODE = "That code didn't work. Codes change every 30 seconds: enter the one showing now.";
const ENROL_FAILED = "Setting up the authenticator app didn't work. Reload the page to try again.";

// The factor to verify: the member's verified one, or a new one to enrol.
async function prepare(auth: Auth, mode: Mode): Promise<Prepared> {
  const { data } = await auth.mfa.listFactors();
  if (mode === "challenge") {
    const verified = (data?.totp ?? []).find((factor) => factor.status === "verified");
    return { factorId: verified?.id ?? null, enrolment: null, error: null };
  }
  // An enrolment started earlier and never finished blocks a new one.
  for (const factor of data?.all ?? []) {
    if (factor.factor_type === "totp" && factor.status === "unverified") {
      await auth.mfa.unenroll({ factorId: factor.id });
    }
  }
  const enrolled = await auth.mfa.enroll({ factorType: "totp" });
  if (enrolled.error || !enrolled.data) return { factorId: null, enrolment: null, error: ENROL_FAILED };
  return {
    factorId: enrolled.data.id,
    enrolment: { qrCode: enrolled.data.totp.qr_code, secret: enrolled.data.totp.secret },
    error: null,
  };
}

export default function Mfa({ mode, onSignOut }: { mode: Mode; onSignOut: () => Promise<boolean> }) {
  const [factorId, setFactorId] = useState<string | null>(null);
  const [enrolment, setEnrolment] = useState<Enrolment | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Development runs every effect twice, and Supabase refuses a second
  // enrolment while the first is unfinished: both runs share one preparation.
  const preparing = useRef<{ mode: Mode; result: Promise<Prepared> } | null>(null);

  useEffect(() => {
    if (!supabase) return;
    if (preparing.current?.mode !== mode) {
      preparing.current = { mode, result: prepare(supabase.auth, mode) };
    }
    let cancelled = false;
    void preparing.current.result.then((prepared) => {
      if (cancelled) return;
      setFactorId(prepared.factorId);
      setEnrolment(prepared.enrolment);
      // Only its own failure: never clear one the person met meanwhile.
      if (prepared.error) setError(prepared.error);
    });
    return () => {
      cancelled = true;
    };
  }, [mode]);

  async function signOut() {
    if (!(await onSignOut())) setError(SIGN_OUT_FAILED);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!supabase || !factorId) return;
    setBusy(true);
    setError(null);
    const { error: failed } = await supabase.auth.mfa.challengeAndVerify({ factorId, code: code.trim() });
    setBusy(false);
    if (failed) setError(WRONG_CODE);
  }

  return (
    <main className={styles.card}>
      <h1 className={styles.title}>{mode === "enroll" ? "Set up your authenticator app" : "Enter your code"}</h1>
      {mode === "enroll" && enrolment && (
        <>
          <p>Scan this with an authenticator app, then enter the six-digit code it shows.</p>
          <img className={styles.qr} src={enrolment.qrCode} alt="QR code for your authenticator app" />
          <p className={styles.secret}>Or type this key into the app: <code>{enrolment.secret}</code></p>
        </>
      )}
      {mode === "challenge" && <p>Enter the six-digit code from your authenticator app.</p>}
      <form onSubmit={submit} className={styles.form}>
        <label>
          Code
          <input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6}
                 required value={code} onChange={(e) => setCode(e.target.value)} />
        </label>
        {error && <p role="alert" className={styles.error}>{error}</p>}
        <button type="submit" disabled={busy || !factorId}>{busy ? "Checking…" : "Continue"}</button>
      </form>
      <button type="button" className={styles.link} onClick={() => void signOut()}>Sign out</button>
    </main>
  );
}
