// The notes, newest first, 50 at a time, with a way to write one and to export
// them all as CSV.
import { useMemo, useState } from "react";
import { Link } from "react-router";

import { track } from "../../lib/analytics";
import { friendlyError } from "../../lib/errors";
import { useData } from "../../lib/useData";
import { exportNotes, listKey, listNotes } from "./notes";
import styles from "./notes.module.css";

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

export default function NotesList() {
  const [page, setPage] = useState(0);
  const { data, error, loading } = useData(listKey(page), () => listNotes(page));
  const failure = useMemo(() => (error === undefined ? null : friendlyError(error)), [error]);
  const [exporting, setExporting] = useState(false);
  const [exportFailure, setExportFailure] = useState<string | null>(null);

  async function download() {
    setExporting(true);
    setExportFailure(null);
    try {
      await exportNotes();
      track("notes_exported");
    } catch (failed) {
      setExportFailure(friendlyError(failed));
    } finally {
      setExporting(false);
    }
  }

  return (
    <section>
      <div className={styles.toolbar}>
        <h2>Notes</h2>
        <Link className={styles.button} to="/notes/new">New note</Link>
        <button type="button" className={styles.secondary} disabled={exporting} onClick={() => void download()}>
          {exporting ? "Exporting…" : "Export CSV"}
        </button>
      </div>
      {exportFailure && <p role="alert" className={styles.error}>{exportFailure}</p>}
      {failure && <p role="alert" className={styles.error}>{failure}</p>}
      {loading && !data && <p aria-busy="true">Loading the notes…</p>}
      {data && data.notes.length === 0 && (
        <p>{page === 0 ? "No notes yet: write the first one." : "There are no older notes."}</p>
      )}
      {data && data.notes.length > 0 && (
        <ul className={styles.list}>
          {data.notes.map((note) => (
            <li key={note.id}>
              <Link to={`/notes/${note.id}`}>{note.title}</Link>
              <span className={styles.meta}>{note.mine ? "Yours · " : ""}{when(note.updated_at)}</span>
            </li>
          ))}
        </ul>
      )}
      {(page > 0 || data?.more) && (
        <nav className={styles.pages} aria-label="Pages">
          <button type="button" className={styles.secondary} disabled={page === 0} onClick={() => setPage(page - 1)}>
            Newer
          </button>
          <button type="button" className={styles.secondary} disabled={!data?.more} onClick={() => setPage(page + 1)}>
            Older
          </button>
        </nav>
      )}
    </section>
  );
}
