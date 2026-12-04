-- Background jobs (spec section 3, Jobs): one row per job, which the polling
-- route reads, so a job's state is wherever any request can find it, and a
-- restart can mark what the previous process left unfinished as interrupted.
-- Only app_server reads and writes them; nobody may delete one.

create table app.jobs (
    id           uuid primary key,
    kind         text not null check (kind ~ '^[a-z][a-z0-9_]*$'),
    label        text,
    status       text not null check (status in ('queued', 'running', 'succeeded', 'failed', 'interrupted')),
    progress     integer not null default 0 check (progress >= 0),
    total        integer not null default 0 check (total >= 0),
    log          text[] not null default '{}',
    result       jsonb,
    error        text,
    error_id     text,
    started_by   text,
    created_at   timestamptz not null default now(),
    started_at   timestamptz,
    finished_at  timestamptz
);
create index jobs_unfinished_idx on app.jobs (kind) where status in ('queued', 'running');
comment on table app.jobs is
  'Background work: one row per job, read by GET /api/jobs/{id}. A restart marks unfinished rows interrupted.';
comment on column app.jobs.id is 'The job id; shown as 32 hex characters.';
comment on column app.jobs.kind is 'What the job does, e.g. notes_export.';
comment on column app.jobs.label is 'What the page shows for it.';
comment on column app.jobs.status is 'queued, running, succeeded, failed or interrupted.';
comment on column app.jobs.progress is 'Steps done.';
comment on column app.jobs.total is 'Steps in all, once known.';
comment on column app.jobs.log is 'The last 300 lines of its log.';
comment on column app.jobs.result is 'What it returned, as JSON, once it succeeded.';
comment on column app.jobs.error is 'What a failed or interrupted job shows: an error ID, never the exception''s text.';
comment on column app.jobs.error_id is 'The error ID Sentry filed the failure under.';
comment on column app.jobs.started_by is 'The email of whoever started it; null for a system job.';
comment on column app.jobs.created_at is 'When it was submitted.';
comment on column app.jobs.started_at is 'When it began running.';
comment on column app.jobs.finished_at is 'When it ended, whatever the outcome.';

grant select, insert, update on app.jobs to app_server;
