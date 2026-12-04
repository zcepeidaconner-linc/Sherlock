// One note: its author edits or deletes it; anyone else reads it. The rules
// decide (only the author's update or delete matches a row); this screen only
// shows what they allow.
import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { friendlyError } from "../../lib/errors";
import { invalidate, optimistic, useData } from "../../lib/useData";
import {
  BODY_MAX, createNote, deleteNote, getNote, listKey, noteKey, TITLE_MAX, updateNote, type Note,
} from "./notes";
import styles from "./notes.module.css";

export default function NoteEditor() {
  const { id } = useParams();
  if (id === undefined) return <NoteForm />;
  const number = Number(id);
  return Number.isSafeInteger(number) && number > 0 ? <ExistingNote id={number} /> : <Missing />;
}

function Missing() {
  return (
    <section>
      <h2>That note is not here.</h2>
      <p>It may have been deleted. <Link to="/">Back to the notes</Link></p>
    </section>
  );
}

function ExistingNote({ id }: { id: number }) {
  const { data, error, loading } = useData(noteKey(id), () => getNote(id));
  const failure = useMemo(() => (error === undefined ? null : friendlyError(error)), [error]);
  if (data === null) return <Missing />;
  if (!data) {
    return failure ? <p role="alert" className={styles.error}>{failure}</p>
      : loading ? <p aria-busy="true">Loading the note…</p> : null;
  }
  if (!data.mine) {
    return (
      <article>
        <h2>{data.note.title}</h2>
        <p className={styles.body}>{data.note.body}</p>
        <p className={styles.saved}>Only its author can change this note. <Link to="/">Back to the notes</Link></p>
      </article>
    );
  }
  return <NoteForm note={data.note} />;
}

type Loaded = { note: Note; mine: boolean } | null;

function NoteForm({ note }: { note?: Note }) {
  const navigate = useNavigate();
  const [title, setTitle] = useState(note?.title ?? "");
  const [body, setBody] = useState(note?.body ?? "");
  const [message, setMessage] = useState<{ text: string; failed: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!title.trim()) {
      setMessage({ text: "Give the note a title.", failed: true });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      if (!note) {
        await createNote({ title, body });
        invalidate(listKey(0));
        navigate("/");
        return;
      }
      // The saved text shows at once; it goes back if the save is refused.
      await optimistic<Loaded, Note>(noteKey(note.id),
        (current) => (current ? { ...current, note: { ...current.note, title: title.trim(), body } } : null),
        () => updateNote(note.id, { title, body }));
      invalidate(listKey(0));
      setMessage({ text: "Saved.", failed: false });
    } catch (failed) {
      setMessage({ text: friendlyError(failed), failed: true });
    }
    setBusy(false);
  }

  async function remove() {
    if (!note) return;
    setBusy(true);
    try {
      await deleteNote(note.id);
      invalidate(listKey(0));
      invalidate(noteKey(note.id));
      navigate("/");
    } catch (failed) {
      setMessage({ text: friendlyError(failed), failed: true });
      setConfirming(false);
      setBusy(false);
    }
  }

  return (
    <form className={styles.form} onSubmit={(event) => void save(event)}>
      <h2>{note ? "Edit note" : "New note"}</h2>
      <label>
        Title
        <input value={title} maxLength={TITLE_MAX} required onChange={(e) => setTitle(e.target.value)} />
      </label>
      <label>
        Text
        <textarea value={body} maxLength={BODY_MAX} onChange={(e) => setBody(e.target.value)} />
      </label>
      {message && (
        <p role={message.failed ? "alert" : "status"} className={message.failed ? styles.error : styles.saved}>
          {message.text}
        </p>
      )}
      <div className={styles.actions}>
        <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save"}</button>
        <Link to="/">Back to the notes</Link>
        {note && !confirming && (
          <button type="button" className={styles.secondary} disabled={busy} onClick={() => setConfirming(true)}>
            Delete
          </button>
        )}
        {note && confirming && (
          <button type="button" className={styles.danger} disabled={busy} onClick={() => void remove()}>
            Delete this note for good
          </button>
        )}
      </div>
    </form>
  );
}
