import { fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { describe, expect, it } from "vitest";

import Shell from "./Shell";

describe("Shell", () => {
  it("says when signing out did not work, so nobody walks away signed in", async () => {
    const router = createMemoryRouter([{ path: "/", element: <Shell email="member@example.org" onSignOut={async () => false} /> }]);
    render(<RouterProvider router={router} />);
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Signing out didn't work.");
  });
});
