import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeSupabase } from "../test/fakeSupabase";

const fake = vi.hoisted(() => ({ current: null as ReturnType<typeof import("../test/fakeSupabase").fakeSupabase> | null }));
vi.mock("../lib/supabase", () => ({
  get supabase() {
    return fake.current!.client;
  },
}));

import SignIn from "./SignIn";

beforeEach(() => {
  fake.current = fakeSupabase();
});

function fill(email: string, password: string) {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("SignIn", () => {
  it("shows why the person was sent back here", () => {
    render(<SignIn notice="your session has expired - sign in again" />);
    expect(screen.getByRole("status")).toHaveTextContent("your session has expired");
  });

  it("signs in with the trimmed email", async () => {
    render(<SignIn notice={null} />);
    fill("  member@example.org ", "correct horse");
    await waitFor(() => expect(fake.current!.client.auth.signInWithPassword)
      .toHaveBeenCalledWith({ email: "member@example.org", password: "correct horse" }));
  });

  it("says plainly when the email and password do not match", async () => {
    fake.current!.client.auth.signInWithPassword.mockResolvedValue({ error: { status: 400 } });
    render(<SignIn notice={null} />);
    fill("member@example.org", "wrong");
    expect(await screen.findByRole("alert")).toHaveTextContent("That email and password don't match an account.");
  });

  it("offers no way to sign up", () => {
    render(<SignIn notice={null} />);
    expect(screen.queryByText(/sign up|create an account|register/i)).toBeNull();
  });
});
