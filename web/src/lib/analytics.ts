// Usage analytics in PostHog (spec section 4). Off unless VITE_POSTHOG_KEY was
// set at build time. Loaded only after sign-in, by dynamic import, so it is
// not part of the JavaScript the sign-in screen needs. It records page views
// (the path only, never the query) and the events the app names, under the
// signed-in email: no autocapture, no session recordings, no surveys, and no
// scripts fetched from PostHog's servers, which the CSP would refuse anyway.
import type { PostHog, PostHogConfig } from "posthog-js";

type Env = Pick<ImportMetaEnv, "VITE_POSTHOG_KEY">;

export function posthogOptions(env: Env): Partial<PostHogConfig> | null {
  if (!env.VITE_POSTHOG_KEY) return null;
  return {
    api_host: "https://us.i.posthog.com",
    autocapture: false,
    capture_pageview: false,
    capture_pageleave: false,
    disable_session_recording: true,
    disable_surveys: true,
    disable_external_dependency_loading: true,
    persistence: "localStorage",
    person_profiles: "identified_only",
  };
}

let client: PostHog | null = null;

export async function startAnalytics(email: string, env: Env = import.meta.env): Promise<void> {
  const options = posthogOptions(env);
  if (!options || !env.VITE_POSTHOG_KEY) return;
  const { default: posthog } = await import("posthog-js");
  posthog.init(env.VITE_POSTHOG_KEY, options);
  posthog.identify(email, { email });
  client = posthog;
}

export function trackPage(pathname: string): void {
  client?.capture("$pageview", { $pathname: pathname });
}

export function track(event: string, properties?: Record<string, string | number | boolean>): void {
  client?.capture(event, properties);
}

export function stopAnalytics(): void {
  client?.reset();
  client = null;
}
