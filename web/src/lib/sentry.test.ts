import { describe, expect, it } from "vitest";

import { sentryOptions } from "./sentry";

describe("sentryOptions", () => {
  it("is off without a DSN", () => {
    expect(sentryOptions({ MODE: "production" })).toBeNull();
  });

  it("traces a fifth of page loads, records no replays, and collects nothing personal", () => {
    const options = sentryOptions({ MODE: "production", VITE_SENTRY_DSN: "https://k@o1.ingest.us.sentry.io/1",
                                    VITE_SENTRY_RELEASE: "abc123" });
    expect(options).toMatchObject({ environment: "production", release: "abc123", tracesSampleRate: 0.2,
                                    replaysSessionSampleRate: 0, replaysOnErrorSampleRate: 0 });
    expect(options?.dataCollection).toEqual({ userInfo: false, cookies: false, httpHeaders: false,
                                              httpBodies: [], urlQueryParams: false, stackFrameVariables: false });
  });
});
