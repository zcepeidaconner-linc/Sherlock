import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./notes", async (original) => ({
  ...(await original<typeof import("./notes")>()),
  listNotes: vi.fn(),
  exportNotes: vi.fn(async () => {}),
}));
vi.mock("../../lib/analytics", () => ({ track: vi.fn() }));

import { track } from "../../lib/analytics";
import { clearData } from "../../lib/useData";
import NotesList from "./NotesList";
import { exportNotes, listNotes } from "./notes";

const note = (id: number, mine = false) => ({ id, title: `Note ${id}`, updated_at: "2026-10-14T09:00:00Z", mine });

function show() {
  const router = createMemoryRouter([{ path: "/", element: <NotesList /> }], { initialEntries: ["/"] });
  render(<RouterProvider router={router} />);
}

afterEach(() => clearData());

describe("NotesList", () => {
  it("lists the notes newest first, each a link, the member's own marked", async () => {
    vi.mocked(listNotes).mockResolvedValue({ notes: [note(2, true), note(1)], more: false });
    show();
    const links = await screen.findAllByRole("link", { name: /^Note / });
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/notes/2", "/notes/1"]);
    expect(screen.getByText(/^Yours ·/)).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Pages" })).toBeNull();
  });

  it("pages through older notes 50 at a time", async () => {
    vi.mocked(listNotes).mockImplementation(async (page) => ({ notes: [note(100 - page)], more: page === 0 }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Older" }));
    expect(await screen.findByRole("link", { name: "Note 99" })).toBeInTheDocument();
    expect(listNotes).toHaveBeenLastCalledWith(1);
    expect(screen.getByRole("button", { name: "Older" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Newer" }));
    expect(await screen.findByRole("link", { name: "Note 100" })).toBeInTheDocument();
  });

  it("invites the first note when there are none", async () => {
    vi.mocked(listNotes).mockResolvedValue({ notes: [], more: false });
    show();
    expect(await screen.findByText("No notes yet: write the first one.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "New note" })).toHaveAttribute("href", "/notes/new");
  });

  it("says plainly when the notes cannot be read", async () => {
    vi.mocked(listNotes).mockRejectedValue({ code: "42501", message: "permission denied for table notes" });
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have access to that.");
  });

  it("exports the notes, and says so when it does not work", async () => {
    vi.mocked(listNotes).mockResolvedValue({ notes: [note(1)], more: false });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(exportNotes).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(track).toHaveBeenCalledWith("notes_exported"));

    vi.mocked(exportNotes).mockRejectedValueOnce(new TypeError("Failed to fetch"));
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The app cannot reach its server.");
  });
});
