// Error reporting to Sentry (spec section 5), loaded after the first paint by
// lib/monitoring.ts so it is not part of the sign-in screen's JavaScript.
// Off unless VITE_SENTRY_DSN was set at build time. What goes: unexpected
// errors, with the signed-in email, and 20% of page loads as performance
// traces. What never goes: session replays (they would capture the data on
// screen), and nothing Sentry could collect on its own - no user details,
// cookies, headers, bodies, query values or stack-frame variables.
import * as Sentry from "@sentry/react";

type Env = Pick<ImportMetaEnv, "VITE_SENTRY_DSN" | "VITE_SENTRY_RELEASE"> & { MODE: string };

export function sentryOptions(env: Env): Sentry.BrowserOptions | null {
  if (!env.VITE_SENTRY_DSN) return null;
  return {
    dsn: env.VITE_SENTRY_DSN,
    environment: env.MODE,
    release: env.VITE_SENTRY_RELEASE || undefined,
    tracesSampleRate: 0.2,
    replaysSessionSampleRate: 0,
    replaysOnErrorSampleRate: 0,
    dataCollection: {
      userInfo: false,
      cookies: false,
      httpHeaders: false,
      httpBodies: [],
      urlQueryParams: false,
      stackFrameVariables: false,
    },
  };
}

export function initSentry(env: Env = import.meta.env): boolean {
  const options = sentryOptions(env);
  if (!options) return false;
  Sentry.init({ ...options, integrations: [Sentry.browserTracingIntegration()] });
  return true;
}

export function setSentryUser(email: string | null): void {
  Sentry.setUser(email ? { email } : null);
}

// Report an error; return the ID Sentry files it under ("" while Sentry is off).
export function reportError(error: unknown): string {
  return Sentry.captureException(error) ?? "";
}
