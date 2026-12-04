-- The example feature (spec section 5): notes. Every member reads every note;
-- only its author changes or deletes it. A feature's own table follows this
-- file: the table and its checks, its indexes, forced row-level security with
-- every rule calling app.is_member(), its grants, stamping and the audit
-- trail, all in one migration.

create table api.notes (
    id          bigint generated always as identity primary key,
    -- Blank or spaces only is no title: the page trims, and so does this.
    title       text not null check (btrim(title) <> '' and char_length(title) <= 200),
    body        text not null default '' check (char_length(body) <= 20000),
    -- Set by app.stamp() whatever is sent. The defaults only spare a client
    -- from sending them: the generated types then leave them optional.
    created_by  uuid not null default auth.uid(),
    created_at  timestamptz not null default now(),
    updated_by  uuid not null default auth.uid(),
    updated_at  timestamptz not null default now()
);
-- The list shows the newest first, 50 at a time; the author's own notes are
-- found by created_by.
create index notes_created_at_idx on api.notes (created_at desc);
create index notes_created_by_idx on api.notes (created_by);

comment on table api.notes is
  'The example feature: short notes every member reads and only their author changes.';
comment on column api.notes.id is 'Surrogate key.';
comment on column api.notes.title is 'One line, 1 to 200 characters, not blank.';
comment on column api.notes.body is 'The text, at most 20,000 characters.';
comment on column api.notes.created_by is 'auth.uid() of the author, set by app.stamp(); whatever the client sends is replaced.';
comment on column api.notes.created_at is 'When it was created, set by app.stamp().';
comment on column api.notes.updated_by is 'auth.uid() of whoever saved it last, set by app.stamp().';
comment on column api.notes.updated_at is 'When it was saved last, set by app.stamp().';

alter table api.notes enable row level security;
alter table api.notes force row level security;
create policy notes_select on api.notes for select to authenticated
  using ((select app.is_member()));
create policy notes_insert on api.notes for insert to authenticated
  with check ((select app.is_member()));
create policy notes_update on api.notes for update to authenticated
  using ((select app.is_member()) and created_by = (select auth.uid()))
  with check ((select app.is_member()) and created_by = (select auth.uid()));
create policy notes_delete on api.notes for delete to authenticated
  using ((select app.is_member()) and created_by = (select auth.uid()));
grant select, insert, update, delete on api.notes to authenticated;

create trigger notes_stamp before insert or update on api.notes
  for each row execute function app.stamp();
-- Changed column names only, never the text: a note can hold anything.
create trigger notes_audit after insert or update or delete on api.notes
  for each row execute function app.audit_row();

-- GET /api/notes/export records itself (server/api/notes/service.py).
insert into app.audit_event_kinds (kind) values ('notes_exported');
