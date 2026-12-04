// The sign-in gate, then the signed-in app (Routes.tsx), which loads on demand.
import { lazy, Suspense } from "react";

import Mfa from "./auth/Mfa";
import SignIn from "./auth/SignIn";
import { useSession } from "./auth/useSession";
import { screenOrWait } from "./lib/staleChunk";

const Routes = lazy(() => import("./Routes").then(screenOrWait));

const loading = <p aria-busy="true" style={{ padding: "var(--space-6)" }}>Loading…</p>;

export default function App() {
  const { gate, recheck, signOut } = useSession();
  switch (gate.status) {
    case "checking":
      return loading;
    case "unconfigured":
      return <p role="alert" style={{ padding: "var(--space-6)" }}>
        This build does not name a Supabase project: VITE_SUPABASE_URL and
        VITE_SUPABASE_PUBLISHABLE_KEY were not set when it was built.
      </p>;
    case "unreachable":
      return <section role="alert" style={{ padding: "var(--space-6)" }}>
        <p>{gate.message}</p>
        <button type="button" onClick={recheck}>Try again</button>
      </section>;
    case "signed-out":
      return <SignIn notice={gate.notice} />;
    case "mfa":
      return <Mfa mode={gate.mode} onSignOut={signOut} />;
    case "ready":
      return <Suspense fallback={loading}><Routes email={gate.email} onSignOut={signOut} /></Suspense>;
  }
}
