import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./notes", async (original) => ({
  ...(await original<typeof import("./notes")>()),
  getNote: vi.fn(),
  createNote: vi.fn(),
  updateNote: vi.fn(),
  deleteNote: vi.fn(),
}));

import { clearData } from "../../lib/useData";
import NoteEditor from "./NoteEditor";
import { createNote, deleteNote, getNote, NotYours, updateNote, type Note } from "./notes";

const NOTE: Note = { id: 9, title: "Plan", body: "first draft", created_by: "me", created_at: "", updated_by: "me",
                     updated_at: "" };

// The editor at `path`, with the list at / standing in for where it goes next.
function show(path: string) {
  const router = createMemoryRouter([
    { path: "/", element: <p>The list</p> },
    { path: "/notes/new", element: <NoteEditor /> },
    { path: "/notes/:id", element: <NoteEditor /> },
  ], { initialEntries: [path] });
  render(<RouterProvider router={router} />);
}

const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

afterEach(() => clearData());

describe("NoteEditor", () => {
  it("lets the author edit and save their note", async () => {
    vi.mocked(getNote).mockResolvedValue({ note: NOTE, mine: true });
    vi.mocked(updateNote).mockResolvedValue({ ...NOTE, title: "Plan B" });
    show("/notes/9");
    expect(await screen.findByLabelText("Title")).toHaveValue("Plan");
    type("Title", "Plan B");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.");
    expect(updateNote).toHaveBeenCalledWith(9, { title: "Plan B", body: "first draft" });
  });

  it("shows anyone else's note to read, with nothing to save or delete", async () => {
    vi.mocked(getNote).mockResolvedValue({ note: NOTE, mine: false });
    show("/notes/9");
    expect(await screen.findByRole("heading", { name: "Plan" })).toBeInTheDocument();
    expect(screen.getByText("first draft")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
  });

  it("writes a new note and goes back to the list", async () => {
    vi.mocked(createNote).mockResolvedValue(NOTE);
    show("/notes/new");
    type("Title", "Plan");
    type("Text", "first draft");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("The list")).toBeInTheDocument();
    expect(createNote).toHaveBeenCalledWith({ title: "Plan", body: "first draft" });
  });

  it("asks for a title before saving", async () => {
    show("/notes/new");
    type("Title", "   ");
    fireEvent.submit(screen.getByRole("button", { name: "Save" }).closest("form")!);
    expect(await screen.findByRole("alert")).toHaveTextContent("Give the note a title.");
    expect(createNote).not.toHaveBeenCalled();
  });

  it("says in plain words what the database refused, and keeps the text", async () => {
    vi.mocked(getNote).mockResolvedValue({ note: NOTE, mine: true });
    vi.mocked(updateNote).mockRejectedValue({ code: "23514",
      message: 'new row for relation "notes" violates check constraint "notes_title_check"' });
    show("/notes/9");
    type("Title", await screen.findByLabelText("Title").then(() => "Too long?"));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That title is not allowed. Check it and try again.");
    expect(screen.getByLabelText("Title")).toHaveValue("Too long?");
  });

  it("says so when the rules refuse a change, as for a note that changed hands", async () => {
    vi.mocked(getNote).mockResolvedValue({ note: NOTE, mine: true });
    vi.mocked(updateNote).mockRejectedValue(new NotYours());
    show("/notes/9");
    await screen.findByLabelText("Title");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have access to that.");
  });

  it("deletes the author's note only after they confirm, then goes back to the list", async () => {
    vi.mocked(getNote).mockResolvedValue({ note: NOTE, mine: true });
    vi.mocked(deleteNote).mockResolvedValue();
    show("/notes/9");
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(deleteNote).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Delete this note for good" }));
    expect(await screen.findByText("The list")).toBeInTheDocument();
    expect(deleteNote).toHaveBeenCalledWith(9);
  });

  it("says a note that is not there is not there", async () => {
    vi.mocked(getNote).mockResolvedValue(null);
    show("/notes/404");
    expect(await screen.findByRole("heading", { name: "That note is not here." })).toBeInTheDocument();
    show("/notes/not-a-number");
    await waitFor(() => expect(screen.getAllByRole("heading", { name: "That note is not here." })).toHaveLength(2));
  });
});
