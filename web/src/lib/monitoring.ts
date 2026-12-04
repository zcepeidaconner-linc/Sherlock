// The app's handle on Sentry (lib/sentry.ts), which loads by dynamic import once
// the first screen is up, keeping it out of the sign-in screen's JavaScript.
// Until it has loaded, a report waits for it, and the message the person sees
// carries no error ID; after that, every report returns its ID at once.
type SentryModule = typeof import("./sentry");

let sentry: SentryModule | null = null;
let loading: Promise<SentryModule | null> | null = null;

export function startMonitoring(): Promise<SentryModule | null> {
  loading ??= import("./sentry").then(
    (module) => {
      module.initSentry();
      sentry = module;
      return module;
    },
    () => null, // the monitoring must never take the app down with it
  );
  return loading;
}

export function reportError(error: unknown): string {
  if (sentry) return sentry.reportError(error);
  void startMonitoring().then((module) => module?.reportError(error));
  return "";
}

export function setUser(email: string | null): void {
  void startMonitoring().then((module) => module?.setSentryUser(email));
}
