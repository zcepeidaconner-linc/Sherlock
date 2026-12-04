import { describe, expect, it } from "vitest";

import { posthogOptions, startAnalytics, track } from "./analytics";

describe("posthogOptions", () => {
  it("is off without a key, and then nothing is sent", async () => {
    expect(posthogOptions({})).toBeNull();
    await startAnalytics("a@example.org", {});
    expect(() => track("anything")).not.toThrow();
  });

  it("captures only what the app names: no autocapture, recordings, surveys or outside scripts", () => {
    expect(posthogOptions({ VITE_POSTHOG_KEY: "phc_test" })).toMatchObject({
      api_host: "https://us.i.posthog.com",
      autocapture: false,
      capture_pageview: false,
      disable_session_recording: true,
      disable_surveys: true,
      disable_external_dependency_loading: true,
    });
  });
});
