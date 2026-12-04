import { describe, expect, it, vi } from "vitest";

vi.mock("./monitoring", () => ({ reportError: vi.fn(() => "evt123") }));

import { ApiError, UNREACHABLE } from "./api";
import { friendlyError } from "./errors";
import { reportError } from "./monitoring";

describe("friendlyError", () => {
  it("keeps the API's own words for an expected refusal", () => {
    expect(friendlyError(new ApiError(404, "No such job."))).toBe("No such job.");
  });

  it("shows the server's error ID for an unexpected API error", () => {
    expect(friendlyError(new ApiError(500, "Something went wrong. Error ID: abc", undefined, "abc")))
      .toBe("Something went wrong. Error ID: abc");
  });

  it("says the server could not be reached", () => {
    expect(friendlyError(new ApiError(0, UNREACHABLE))).toBe(UNREACHABLE);
    expect(friendlyError(new TypeError("Failed to fetch"))).toBe(UNREACHABLE);
  });

  it("knows each browser's words for a request that never arrived", () => {
    expect(friendlyError(new TypeError("Load failed"))).toBe(UNREACHABLE); // Safari
    expect(friendlyError(new TypeError("NetworkError when attempting to fetch resource."))).toBe(UNREACHABLE);
    // supabase-js hands a failed request back as an error with an empty code.
    expect(friendlyError({ code: "", message: "TypeError: Load failed", details: "" })).toBe(UNREACHABLE);
  });

  it("turns database refusals into sentences", () => {
    expect(friendlyError({ code: "42501", message: "new row violates row-level security policy" }))
      .toBe("You don't have access to that.");
    expect(friendlyError({ code: "23505", message: "duplicate key" })).toBe("That already exists.");
    expect(friendlyError({ code: "23514", message: 'new row for relation "notes" violates check constraint "notes_title_check"' }))
      .toBe("That title is not allowed. Check it and try again.");
    expect(friendlyError({ code: "PGRST303", message: "JWT expired" })).toBe("Your session has expired. Sign in again.");
  });

  it("reports anything else and gives its error ID, never its text", () => {
    const message = friendlyError(new Error("password=hunter2 at db.internal"));
    expect(message).toBe("Something went wrong. Error ID: evt123");
    expect(message).not.toContain("hunter2");
    expect(reportError).toHaveBeenCalled();
    // A TypeError from a bug is not a network failure.
    expect(friendlyError(new TypeError("Cannot read properties of undefined"))).toBe(
      "Something went wrong. Error ID: evt123");
  });
});
