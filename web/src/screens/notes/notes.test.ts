import { beforeEach, describe, expect, it, vi } from "vitest";

// A stand-in for supabase-js's query builder: every call is recorded, and the
// chain resolves to whatever the test says the table answered.
const answer = vi.hoisted(() => ({ current: { data: null as unknown, error: null as unknown } }));
const calls = vi.hoisted(() => [] as [string, unknown[]][]);
vi.mock("../../lib/supabase", () => {
  const chain: Record<string, unknown> = {};
  for (const name of ["from", "select", "order", "range", "eq", "insert", "update", "delete", "single", "maybeSingle"]) {
    chain[name] = (...args: unknown[]) => {
      calls.push([name, args]);
      return chain;
    };
  }
  chain.then = (resolve: (value: unknown) => void) => resolve(answer.current);
  return {
    supabase: {
      from: chain.from,
      auth: { getSession: async () => ({ data: { session: { user: { id: "me" } } } }) },
    },
  };
});
vi.mock("../../lib/api", () => ({
  apiDownload: vi.fn(async () => ({ blob: new Blob(["csv"]), filename: "notes-2026-10-14.csv" })),
}));
vi.mock("../../lib/download", () => ({ saveFile: vi.fn() }));

import { saveFile } from "../../lib/download";
import { createNote, deleteNote, exportNotes, getNote, listNotes, NotYours, PAGE_SIZE, updateNote } from "./notes";

function table(data: unknown, error: unknown = null) {
  answer.current = { data, error };
}

const row = (id: number, created_by = "me") =>
  ({ id, title: `Note ${id}`, body: "", created_by, created_at: "", updated_at: "2026-10-14T09:00:00Z", updated_by: created_by });

beforeEach(() => {
  calls.length = 0;
});

describe("listNotes", () => {
  it("asks for one page, newest first, and one row more to know whether there is another", async () => {
    table(Array.from({ length: PAGE_SIZE + 1 }, (_, i) => row(i)));
    const page = await listNotes(2);
    expect(calls).toContainEqual(["range", [100, 150]]);
    expect(calls).toContainEqual(["order", ["created_at", { ascending: false }]]);
    expect(page.notes).toHaveLength(PAGE_SIZE);
    expect(page.more).toBe(true);
  });

  it("marks the member's own notes, and says when it is the last page", async () => {
    table([row(1, "me"), row(2, "someone else")]);
    const page = await listNotes(0);
    expect(page.notes.map((n) => [n.id, n.mine])).toEqual([[1, true], [2, false]]);
    expect(page.more).toBe(false);
  });

  it("throws what the database refused", async () => {
    table(null, { code: "42501", message: "permission denied" });
    await expect(listNotes(0)).rejects.toMatchObject({ code: "42501" });
  });
});

describe("one note", () => {
  it("is null when it is not there", async () => {
    table(null);
    expect(await getNote(9)).toBeNull();
  });

  it("says whether it is the member's own", async () => {
    table(row(9, "someone else"));
    expect(await getNote(9)).toMatchObject({ note: { id: 9 }, mine: false });
  });

  it("is saved with its title trimmed", async () => {
    table(row(1));
    await createNote({ title: "  Plan  ", body: "x" });
    expect(calls).toContainEqual(["insert", [{ title: "Plan", body: "x" }]]);
  });

  it("cannot be changed or deleted by anyone but its author: the rules match no row", async () => {
    table(null);
    await expect(updateNote(9, { title: "x", body: "" })).rejects.toBeInstanceOf(NotYours);
    table([]);
    await expect(deleteNote(9)).rejects.toBeInstanceOf(NotYours);
  });
});

describe("exportNotes", () => {
  it("saves the CSV under the name the API gives it", async () => {
    await exportNotes();
    expect(saveFile).toHaveBeenCalledWith(expect.any(Blob), "notes-2026-10-14.csv");
  });
});
