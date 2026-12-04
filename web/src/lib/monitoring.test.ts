import { describe, expect, it, vi } from "vitest";

vi.mock("./sentry", () => ({ initSentry: vi.fn(), reportError: vi.fn(() => "evt42"), setSentryUser: vi.fn() }));

describe("monitoring", () => {
  it("reports once Sentry has loaded, and waits for it before", async () => {
    const monitoring = await import("./monitoring");
    const sentry = await import("./sentry");
    expect(monitoring.reportError(new Error("early"))).toBe("");
    await monitoring.startMonitoring();
    expect(sentry.initSentry).toHaveBeenCalledTimes(1);
    expect(sentry.reportError).toHaveBeenCalledTimes(1); // the early one, once loaded
    expect(monitoring.reportError(new Error("later"))).toBe("evt42");
  });
});
