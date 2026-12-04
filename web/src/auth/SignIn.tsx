// Email and password. There is no sign-up: an administrator makes accounts.
import { useState, type FormEvent } from "react";

import { APP_NAME } from "../lib/appName";
import { supabase } from "../lib/supabase";
import styles from "./auth.module.css";

export default function SignIn({ notice }: { notice: string | null }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!supabase) return;
    setBusy(true);
    setError(null);
    const { error: failed } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
    setBusy(false);
    if (failed) {
      setError(failed.status === 400 ? "That email and password don't match an account."
        : "Signing in didn't work just now. Try again in a moment.");
    }
  }

  return (
    <main className={styles.card}>
      <h1 className={styles.title}>{APP_NAME}</h1>
      {notice && <p role="status" className={styles.notice}>{notice}</p>}
      <form onSubmit={submit} className={styles.form}>
        <label>
          Email
          <input type="email" autoComplete="username" required value={email}
                 onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Password
          <input type="password" autoComplete="current-password" required value={password}
                 onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <p role="alert" className={styles.error}>{error}</p>}
        <button type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
    </main>
  );
}
