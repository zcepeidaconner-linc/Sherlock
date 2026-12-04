// The notes table, as the screens read and write it: through the typed client,
// under the table's rules (supabase/migrations/20261014000000_notes.sql), so
// what a member may change is decided by the database, not by the screen. The
// API adds only what needs a server: the CSV export.
import { apiDownload } from "../../lib/api";
import type { Tables } from "../../lib/database.types";
import { saveFile } from "../../lib/download";
import { supabase } from "../../lib/supabase";

export type Note = Tables<{ schema: "api" }, "notes">;
export type NoteSummary = Pick<Note, "id" | "title" | "updated_at"> & { mine: boolean };
export type NoteFields = { title: string; body: string };

export const PAGE_SIZE = 50;
export const TITLE_MAX = 200;
export const BODY_MAX = 20_000;

// useData keys: a page of the list, and one note.
export const listKey = (page: number) => `notes:${page}`;
export const noteKey = (id: number) => `note:${id}`;

// What the rules refused without an error: an update or delete that matched no
// row the member may change. friendlyError reads its code as "no access".
export class NotYours extends Error {
  readonly code = "42501";
  constructor() {
    super("Only a note's author can change it.");
  }
}

function client() {
  if (!supabase) throw new Error("This build names no Supabase project.");
  return supabase;
}

async function myId(): Promise<string | undefined> {
  const { data } = await client().auth.getSession();
  return data.session?.user.id;
}

const trimmed = ({ title, body }: NoteFields): NoteFields => ({ title: title.trim(), body });

// A page of the list, newest first. One row more than a page is asked for, to
// know whether there is another.
export async function listNotes(page: number): Promise<{ notes: NoteSummary[]; more: boolean }> {
  const from = page * PAGE_SIZE;
  const [{ data, error }, me] = await Promise.all([
    client().from("notes").select("id, title, updated_at, created_by")
      .order("created_at", { ascending: false }).order("id", { ascending: false })
      .range(from, from + PAGE_SIZE),
    myId(),
  ]);
  if (error) throw error;
  const notes = data.slice(0, PAGE_SIZE).map(({ created_by, ...note }) => ({ ...note, mine: created_by === me }));
  return { notes, more: data.length > PAGE_SIZE };
}

// One note, or null when there is none with that id (or it was deleted).
export async function getNote(id: number): Promise<{ note: Note; mine: boolean } | null> {
  const [{ data, error }, me] = await Promise.all([
    client().from("notes").select("*").eq("id", id).maybeSingle(),
    myId(),
  ]);
  if (error) throw error;
  return data ? { note: data, mine: data.created_by === me } : null;
}

export async function createNote(fields: NoteFields): Promise<Note> {
  const { data, error } = await client().from("notes").insert(trimmed(fields)).select().single();
  if (error) throw error;
  return data;
}

export async function updateNote(id: number, fields: NoteFields): Promise<Note> {
  const { data, error } = await client().from("notes").update(trimmed(fields)).eq("id", id).select().maybeSingle();
  if (error) throw error;
  if (!data) throw new NotYours();
  return data;
}

export async function deleteNote(id: number): Promise<void> {
  const { data, error } = await client().from("notes").delete().eq("id", id).select("id");
  if (error) throw error;
  if (!data.length) throw new NotYours();
}

// The CSV of every note, saved by the browser.
export async function exportNotes(): Promise<void> {
  const { blob, filename } = await apiDownload("/api/notes/export");
  saveFile(blob, filename);
}
