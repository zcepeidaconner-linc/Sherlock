import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeSupabase } from "../test/fakeSupabase";

const fake = vi.hoisted(() => ({ current: null as ReturnType<typeof import("../test/fakeSupabase").fakeSupabase> | null }));
vi.mock("../lib/supabase", () => ({
  get supabase() {
    return fake.current!.client;
  },
}));

import Mfa from "./Mfa";

beforeEach(() => {
  fake.current = fakeSupabase();
});

function enter(code: string) {
  fireEvent.change(screen.getByLabelText("Code"), { target: { value: code } });
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
}

describe("Mfa", () => {
  it("enrols: shows the QR code and the key, after clearing an unfinished enrolment", async () => {
    const mfa = fake.current!.client.auth.mfa;
    mfa.listFactors.mockResolvedValue({ data: { totp: [], all: [{ id: "old", status: "unverified", factor_type: "totp" }] } });
    render(<Mfa mode="enroll" onSignOut={async () => true} />);
    const qr = await screen.findByAltText("QR code for your authenticator app");
    expect(qr).toHaveAttribute("src", "data:image/svg+xml;utf-8,<svg/>");
    expect(screen.getByText("SECRETKEY")).toBeInTheDocument();
    expect(mfa.unenroll).toHaveBeenCalledWith({ factorId: "old" });
    enter("123456");
    await waitFor(() => expect(mfa.challengeAndVerify).toHaveBeenCalledWith({ factorId: "factor-new", code: "123456" }));
  });

  // Development runs every effect twice. Supabase refuses a second enrolment
  // while the first is unfinished (mfa_factor_name_conflict).
  it("starts one enrolment even when React runs the effect twice", async () => {
    const mfa = fake.current!.client.auth.mfa;
    render(<StrictMode><Mfa mode="enroll" onSignOut={async () => true} /></StrictMode>);
    await screen.findByAltText("QR code for your authenticator app");
    expect(mfa.enroll).toHaveBeenCalledTimes(1);
  });

  it("asks an enrolled member for the code of their verified factor", async () => {
    const mfa = fake.current!.client.auth.mfa;
    mfa.listFactors.mockResolvedValue({ data: { totp: [{ id: "f1", status: "verified", factor_type: "totp" }], all: [] } });
    render(<Mfa mode="challenge" onSignOut={async () => true} />);
    await waitFor(() => expect(screen.getByRole("button", { name: "Continue" })).toBeEnabled());
    enter("654321");
    await waitFor(() => expect(mfa.challengeAndVerify).toHaveBeenCalledWith({ factorId: "f1", code: "654321" }));
    expect(mfa.enroll).not.toHaveBeenCalled();
  });

  it("says a wrong code did not work", async () => {
    const mfa = fake.current!.client.auth.mfa;
    mfa.listFactors.mockResolvedValue({ data: { totp: [{ id: "f1", status: "verified", factor_type: "totp" }], all: [] } });
    mfa.challengeAndVerify.mockResolvedValue({ error: { message: "Invalid TOTP code entered" } });
    render(<Mfa mode="challenge" onSignOut={async () => true} />);
    await waitFor(() => expect(screen.getByRole("button", { name: "Continue" })).toBeEnabled());
    enter("000000");
    expect(await screen.findByRole("alert")).toHaveTextContent("That code didn't work.");
  });

  it("says when signing out did not work", async () => {
    render(<Mfa mode="challenge" onSignOut={async () => false} />);
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Signing out didn't work.");
  });
});
