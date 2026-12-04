-- The rule pattern, stamping and the audit trail, on a table that exists only
-- inside this test's transaction; then events, and the audit log's own guard.
begin;
create extension if not exists pgtap with schema extensions;
select plan(21);

insert into app.allowed_email_domains (domain) values ('members.test');
update app.membership set mfa_required = true;
insert into app.audit_event_kinds (kind) values ('test_event');

select test_helpers.create_user('alice@members.test', '00000000-0000-0000-0000-0000000000a1');
select test_helpers.create_user('bob@members.test', '00000000-0000-0000-0000-0000000000b0');
select test_helpers.create_user('mallory@outsider.invalid', '00000000-0000-0000-0000-0000000000c0');

create table api.probe (
    id          bigint generated always as identity primary key,
    title       text not null,
    created_by  uuid not null,
    created_at  timestamptz not null,
    updated_by  uuid not null,
    updated_at  timestamptz not null
);
alter table api.probe enable row level security;
alter table api.probe force row level security;
create policy probe_select on api.probe for select to authenticated using ((select app.is_member()));
create policy probe_insert on api.probe for insert to authenticated with check ((select app.is_member()));
create policy probe_update on api.probe for update to authenticated
  using ((select app.is_member()) and created_by = (select auth.uid()))
  with check ((select app.is_member()) and created_by = (select auth.uid()));
create policy probe_delete on api.probe for delete to authenticated
  using ((select app.is_member()) and created_by = (select auth.uid()));
grant select, insert, update, delete on api.probe to authenticated;
create trigger probe_stamp before insert or update on api.probe
  for each row execute function app.stamp();
create trigger probe_audit after insert or update or delete on api.probe
  for each row execute function app.audit_row();

-- stamping and the rules
select test_helpers.act_as('00000000-0000-0000-0000-0000000000a1');
insert into api.probe (title, created_by) values ('first', '00000000-0000-0000-0000-0000000000b0');
select is((select created_by from api.probe), '00000000-0000-0000-0000-0000000000a1'::uuid,
          'created_by comes from the token, whatever the client sends');
update api.probe set title = 'renamed', created_by = '00000000-0000-0000-0000-0000000000b0';
select is((select created_by::text || ' ' || title from api.probe),
          '00000000-0000-0000-0000-0000000000a1 renamed',
          'an update keeps created_by and changes the rest');

select test_helpers.act_as('00000000-0000-0000-0000-0000000000b0');
select is((select count(*) from api.probe), 1::bigint, 'another member reads the row');
update api.probe set title = 'hijacked';
select is((select title from api.probe), 'renamed', 'another member cannot update it');
delete from api.probe;
select is((select count(*) from api.probe), 1::bigint, 'another member cannot delete it');

select test_helpers.act_as('00000000-0000-0000-0000-0000000000a1', 'aal1');
select is((select count(*) from api.probe), 0::bigint, 'the author without MFA reads nothing');

select test_helpers.act_as('00000000-0000-0000-0000-0000000000c0');
select is((select count(*) from api.probe), 0::bigint, 'an outside domain reads nothing');
select throws_ok($$insert into api.probe (title) values ('x')$$, '42501', null,
                 'an outside domain cannot insert');

select test_helpers.act_as_anon();
select throws_ok('select count(*) from api.probe', '42501', null, 'anon cannot read the table at all');

select test_helpers.act_as('00000000-0000-0000-0000-0000000000a1');
select throws_ok('select count(*) from app.audit_log', '42501', null, 'a member cannot read the audit log');

-- events
select test_helpers.act_as('00000000-0000-0000-0000-0000000000c0');
select throws_ok($$select app.log_event('test_event', 'x')$$, '42501', null,
                 'a non-member cannot record an event');
select test_helpers.act_as('00000000-0000-0000-0000-0000000000a1');
select throws_ok($$select app.log_event('no_such_event', 'x')$$, '22023', null,
                 'an event not in app.audit_event_kinds is refused');
select lives_ok($$select app.log_event('test_event', 'subject-1')$$, 'a member records a known event');

-- the audit log
select test_helpers.act_as_postgres();
select is((select array_agg(action order by id) from app.audit_log where subject_table = 'api.probe'),
          array['INSERT', 'UPDATE'], 'the insert and the update are in the audit log');
select is((select actor_email from app.audit_log where subject_table = 'api.probe' and action = 'UPDATE'),
          'alice@members.test', 'the audit row names the actor');
-- now() is the transaction's start, so updated_at does not change inside one
-- transaction; what matters is that title is named and created_by is not.
select ok((select 'title' = any(changed) and not 'created_by' = any(changed) and details = '{}'
            from app.audit_log where subject_table = 'api.probe' and action = 'UPDATE'),
          'the audit row names the changed columns, not their values');
select is((select actor_email || ' ' || action || ' ' || subject_id from app.audit_log where action = 'test_event'),
          'alice@members.test test_event subject-1', 'the event names its actor from the token');
select ok(not has_table_privilege('app_server', 'app.audit_log', 'select'),
          'app_server cannot read the audit log');
select throws_ok('update app.audit_log set actor_email = null', '42501', null,
                 'the audit log cannot be updated, even by its owner');
select throws_ok('delete from app.audit_log', '42501', null,
                 'the audit log cannot be deleted from, even by its owner');
select throws_ok('truncate app.audit_log', '42501', null,
                 'the audit log cannot be truncated, even by its owner');

select * from finish();
rollback;
