// The frame every screen sits in: the app's name, who is signed in, sign out.
// Each screen loads on demand, inside its own error boundary.
import { Suspense, useEffect, useState } from "react";
import { Link, Outlet, useLocation } from "react-router";

import { SIGN_OUT_FAILED } from "../auth/useSession";
import { trackPage } from "../lib/analytics";
import { APP_NAME } from "../lib/appName";
import ScreenBoundary from "./ScreenBoundary";
import styles from "./Shell.module.css";

export default function Shell({ email, onSignOut }: { email: string; onSignOut: () => Promise<boolean> }) {
  const { pathname } = useLocation();
  const [signOutFailed, setSignOutFailed] = useState(false);
  useEffect(() => trackPage(pathname), [pathname]);
  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <Link to="/" className={styles.name}>{APP_NAME}</Link>
        <span className={styles.user}>{email}</span>
        <button type="button" onClick={() => void onSignOut().then((ok) => setSignOutFailed(!ok))}>Sign out</button>
      </header>
      {signOutFailed && <p role="alert" className={styles.alert}>{SIGN_OUT_FAILED}</p>}
      <main className={styles.main}>
        <ScreenBoundary key={pathname}>
          <Suspense fallback={<p aria-busy="true">Loading…</p>}>
            <Outlet />
          </Suspense>
        </ScreenBoundary>
      </main>
    </div>
  );
}
