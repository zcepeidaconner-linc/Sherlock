import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../lib/monitoring", () => ({ reportError: vi.fn(() => "evt9") }));

import ScreenBoundary from "./ScreenBoundary";

function Broken(): never {
  throw new Error("password=hunter2");
}

describe("ScreenBoundary", () => {
  it("shows a plain message with the error ID instead of a blank app", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    render(<ScreenBoundary><Broken /></ScreenBoundary>);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("This screen hit a problem.");
    expect(alert).toHaveTextContent("Error ID: evt9");
    expect(alert).not.toHaveTextContent("hunter2");
  });
});
