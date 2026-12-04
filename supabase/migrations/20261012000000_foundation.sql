-- The foundation every table builds on (spec section 2): the two schemas, the
-- server's role, who counts as a member, and the sign-up hook.
--
-- Applied as postgres: locally by `supabase start` / `supabase db reset`, in
-- production by Supabase's GitHub integration. Like every migration, it is
-- never edited once merged; a change is a new file.

-- ------------------------------------------------------------------ schemas

create schema api;
create schema app;
comment on schema api is
  'The only schema the REST API exposes. Every table here has forced row-level security, and every rule calls app.is_member().';
comment on schema app is
  'Private, never exposed: who may be a member, the audit log, jobs, and the helper functions.';

-- Nobody but postgres may create objects in either, and anon may not even look.
revoke all on schema api, app from public;
grant usage on schema api to authenticated;
-- authenticated needs USAGE on app to call app.is_member() from a rule; it has
-- no grant on any table there.
grant usage on schema app to authenticated;

-- ------------------------------------------------------------------ hardening

-- Supabase ships public.rls_auto_enable() executable by everyone, which put it
-- on the REST API as /rest/v1/rpc/rls_auto_enable (LincProforma, migration 0002).
do $$
begin
  if to_regprocedure('public.rls_auto_enable()') is not null then
    revoke execute on function public.rls_auto_enable() from public, anon, authenticated;
  end if;
end
$$;

-- GraphQL is not used; its endpoint would describe the schema to anyone.
drop extension if exists pg_graphql;

-- ------------------------------------------------------------------ the server's role

-- FastAPI's own connection (DATABASE_URL). It can become `authenticated` for one
-- request, carrying that user's verified claims, and then the user's rules
-- apply; it inherits none of authenticated's rights while it is itself. It has
-- no password here: a person sets one in the SQL editor, and the local seed
-- sets a local-only one.
do $$
begin
  if not exists (select from pg_roles where rolname = 'app_server') then
    create role app_server login noinherit;
  end if;
end
$$;
grant authenticated to app_server with inherit false, set true;
grant usage on schema app to app_server;
comment on role app_server is
  'FastAPI''s connection. Switches to authenticated with a user''s claims for work done on their behalf; otherwise reads only the membership rules and app.jobs.';

-- ------------------------------------------------------------------ membership

create table app.allowed_email_domains (
    domain  text primary key
            check (domain = lower(domain)
                   and domain ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$')
);
comment on table app.allowed_email_domains is
  'Email domains whose accounts are members. Read by app.is_member(), the sign-up hook and the API (cached 60 s). Change it with a new migration.';
comment on column app.allowed_email_domains.domain is 'Lower case, without the @, e.g. example.org.';

create table app.membership (
    only_row      boolean primary key default true check (only_row),
    mfa_required  boolean not null
);
comment on table app.membership is 'One row: the membership rules that are not domains.';
comment on column app.membership.only_row is 'Always true; keeps the table to one row.';
comment on column app.membership.mfa_required is
  'When true, a member''s session must have passed MFA (aal2) for any rule to let it through.';

-- The answers given to Copier when this project was made.
insert into app.allowed_email_domains (domain) values
  ('linchousing.org');
insert into app.membership (mfa_required) values (true);

grant select on app.allowed_email_domains, app.membership to app_server;

create function app.email_domain(email text) returns text
language sql immutable set search_path = ''
as $$ select lower(substring(email from '@([^@]+)$')) $$;
comment on function app.email_domain(text) is
  'The part of an email address after its last @, in lower case; null when there is none.';

create function app.is_member() returns boolean
language sql stable security definer set search_path = ''
as $$
  select coalesce(
    auth.uid() is not null
    and not coalesce((auth.jwt() ->> 'is_anonymous')::boolean, false)
    and exists (select 1 from app.allowed_email_domains d
                where d.domain = app.email_domain(auth.jwt() ->> 'email'))
    and (not (select m.mfa_required from app.membership m)
         or auth.jwt() ->> 'aal' = 'aal2'),
    false)
$$;
comment on function app.is_member() is
  'True for a signed-in, non-anonymous user whose email domain is allowed and who has passed MFA when it is required. Every rule calls it as (select app.is_member()), which Postgres runs once per statement.';
revoke execute on function app.email_domain(text) from public;
revoke execute on function app.is_member() from public;
grant execute on function app.is_member() to authenticated;

-- ------------------------------------------------------------------ sign-up hook

-- Registered in supabase/config.toml as the Before User Created hook: an
-- account whose email domain is not allowed is never created through sign-up.
-- Accounts an administrator creates skip the hook; app.is_member() refuses them.
create function app.before_user_created(event jsonb) returns jsonb
language plpgsql stable set search_path = ''
as $$
begin
  if exists (select 1 from app.allowed_email_domains d
             where d.domain = app.email_domain(event -> 'user' ->> 'email')) then
    return '{}'::jsonb;
  end if;
  return jsonb_build_object('error', jsonb_build_object(
    'http_code', 403,
    'message', 'This email address cannot have an account here.'));
end
$$;
comment on function app.before_user_created(jsonb) is
  'Before User Created Auth hook: refuses any account whose email domain is not in app.allowed_email_domains.';
revoke execute on function app.before_user_created(jsonb) from public, anon, authenticated;
grant usage on schema app to supabase_auth_admin;
grant execute on function app.before_user_created(jsonb) to supabase_auth_admin;
grant execute on function app.email_domain(text) to supabase_auth_admin;
grant select on app.allowed_email_domains to supabase_auth_admin;

-- ------------------------------------------------------------------ stamping

-- Who made a row and who last changed it, from the token. Whatever a client
-- sends for these columns is overwritten.
create function app.stamp() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if tg_op = 'INSERT' then
    new.created_by := auth.uid();
    new.created_at := now();
  else
    new.created_by := old.created_by;
    new.created_at := old.created_at;
  end if;
  new.updated_by := auth.uid();
  new.updated_at := now();
  return new;
end
$$;
comment on function app.stamp() is
  'Before insert or update: sets created_by/created_at once and updated_by/updated_at every time, from auth.uid() and now().';
revoke execute on function app.stamp() from public;

-- ------------------------------------------------------------------ audit

create table app.audit_log (
    id             bigint generated always as identity primary key,
    at             timestamptz not null default now(),
    actor_id       uuid,
    actor_email    text,
    action         text not null,
    subject_table  text,
    subject_id     text,
    changed        text[] not null default '{}',
    details        jsonb not null default '{}'
);
create index audit_log_at_idx on app.audit_log (at desc);
comment on table app.audit_log is
  'What was done and by whom. Written only by app.audit_row() and app.log_event(); a trigger refuses every update, delete and truncate.';
comment on column app.audit_log.id is 'Surrogate key; also the order things happened in.';
comment on column app.audit_log.at is 'When it happened.';
comment on column app.audit_log.actor_id is 'auth.uid() of whoever did it; null for work with no user.';
comment on column app.audit_log.actor_email is 'Their email, from the token.';
comment on column app.audit_log.action is 'INSERT, UPDATE or DELETE for a row change; otherwise an event from app.audit_event_kinds.';
comment on column app.audit_log.subject_table is 'schema.table of the changed row; null for an event.';
comment on column app.audit_log.subject_id is 'The changed row''s id, or what an event was about.';
comment on column app.audit_log.changed is 'The columns an insert set or an update changed. Never their values.';
comment on column app.audit_log.details is 'Old and new values, only for a table whose audit trigger passes with_values.';

create table app.audit_event_kinds (
    kind  text primary key check (kind ~ '^[a-z][a-z0-9_]*$')
);
comment on table app.audit_event_kinds is
  'The events app.log_event() accepts. A feature adds its events with a migration.';
comment on column app.audit_event_kinds.kind is 'The event''s name, e.g. notes_exported.';

create function app.refuse_change() returns trigger
language plpgsql set search_path = ''
as $$
begin
  raise exception '% is append-only', tg_table_schema || '.' || tg_table_name
    using errcode = '42501';
end
$$;
comment on function app.refuse_change() is 'Raises for any update, delete or truncate of the table it guards.';
revoke execute on function app.refuse_change() from public;

create trigger audit_log_append_only
  before update or delete on app.audit_log
  for each row execute function app.refuse_change();
create trigger audit_log_no_truncate
  before truncate on app.audit_log
  for each statement execute function app.refuse_change();

-- After insert, update or delete on an audited table. Pass 'with_values' as the
-- trigger's argument to keep old and new values in details; by default only
-- the changed column names are kept, so sensitive fields stay out of the log.
create function app.audit_row() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  old_row jsonb := case when tg_op in ('UPDATE', 'DELETE') then to_jsonb(old) end;
  new_row jsonb := case when tg_op in ('INSERT', 'UPDATE') then to_jsonb(new) end;
  cols    text[];
begin
  if tg_op = 'UPDATE' then
    select coalesce(array_agg(n.key order by n.key), '{}') into cols
    from jsonb_each(new_row) n
    where n.value is distinct from old_row -> n.key;
  elsif tg_op = 'INSERT' then
    select coalesce(array_agg(k order by k), '{}') into cols from jsonb_object_keys(new_row) k;
  else
    cols := '{}';
  end if;
  insert into app.audit_log (actor_id, actor_email, action, subject_table, subject_id, changed, details)
  values (auth.uid(), auth.jwt() ->> 'email', tg_op, tg_table_schema || '.' || tg_table_name,
          coalesce(new_row, old_row) ->> 'id', cols,
          case when tg_nargs > 0 and tg_argv[0] = 'with_values'
               then jsonb_build_object('old', old_row, 'new', new_row)
               else '{}'::jsonb end);
  return null;
end
$$;
comment on function app.audit_row() is
  'After insert, update or delete: one app.audit_log row with the actor, the operation, the row id and the changed column names.';
revoke execute on function app.audit_row() from public;

create function app.log_event(event text, subject text) returns void
language plpgsql security definer set search_path = ''
as $$
begin
  if not app.is_member() then
    raise exception 'only members may record events' using errcode = '42501';
  end if;
  if not exists (select 1 from app.audit_event_kinds k where k.kind = event) then
    raise exception 'unknown audit event %', event using errcode = '22023';
  end if;
  insert into app.audit_log (actor_id, actor_email, action, subject_id)
  values (auth.uid(), auth.jwt() ->> 'email', event, subject);
end
$$;
comment on function app.log_event(text, text) is
  'Records an event that is not a row change, such as an export. The event must be in app.audit_event_kinds; the actor comes from the token.';
revoke execute on function app.log_event(text, text) from public;
grant execute on function app.log_event(text, text) to authenticated;
