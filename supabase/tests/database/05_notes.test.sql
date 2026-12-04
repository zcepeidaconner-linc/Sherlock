-- The notes table (spec section 5): who reads it, who changes it, what the
-- audit trail keeps, and the limits on its text. The catalog guard
-- (00_catalog_guard.test.sql) checks its rules' shape with every other table.
begin;
create extension if not exists pgtap with schema extensions;
select plan(20);

insert into app.allowed_email_domains (domain) values ('members.test');
update app.membership set mfa_required = true;

select test_helpers.create_user('alice@members.test', '00000000-0000-0000-0000-0000000000a1');
select test_helpers.create_user('bob@members.test', '00000000-0000-0000-0000-0000000000b0');
select test_helpers.create_user('mallory@outsider.invalid', '00000000-0000-0000-0000-0000000000c0');

-- a member writes, and authorship comes from the token
select test_helpers.act_as('00000000-0000-0000-0000-0000000000a1');
insert into api.notes (title, body, created_by) values ('Alice''s', 'first', '00000000-0000-0000-0000-0000000000b0');
select is((select created_by from api.notes where title = 'Alice''s'), '00000000-0000-0000-0000-0000000000a1'::uuid,
          'created_by comes from the token, whatever the client sends');
update api.notes set created_by = '00000000-0000-0000-0000-0000000000b0' where title = 'Alice''s';
select is((select created_by from api.notes where title = 'Alice''s'), '00000000-0000-0000-0000-0000000000a1'::uuid,
          'an update cannot hand the note to someone else');
select is((select body from api.notes where title = 'Alice''s'), 'first', 'the author reads their note');

select test_helpers.act_as('00000000-0000-0000-0000-0000000000b0');
insert into api.notes (title) values ('Bob''s');
select is((select count(*) from api.notes), 2::bigint, 'a member reads every note');
select is((select body from api.notes where title = 'Bob''s'), '', 'the body defaults to empty');
update api.notes set body = 'changed by bob' where title = 'Alice''s';
select is((select body from api.notes where title = 'Alice''s'), 'first', 'a member cannot change another''s note');
delete from api.notes where title = 'Alice''s';
select is((select count(*) from api.notes where title = 'Alice''s'), 1::bigint, 'a member cannot delete another''s note');
update api.notes set body = 'edited' where title = 'Bob''s';
select is((select body from api.notes where title = 'Bob''s'), 'edited', 'the author changes their own note');

-- who reads nothing
select test_helpers.act_as('00000000-0000-0000-0000-0000000000a1', 'aal1');
select is((select count(*) from api.notes), 0::bigint, 'a member without MFA reads nothing');
select throws_ok($$insert into api.notes (title) values ('x')$$, '42501', null,
                 'a member without MFA cannot write');
select test_helpers.act_as('00000000-0000-0000-0000-0000000000c0');
select is((select count(*) from api.notes), 0::bigint, 'an outside domain reads nothing');
select throws_ok($$insert into api.notes (title) values ('x')$$, '42501', null,
                 'an outside domain cannot write');
select test_helpers.act_as_anon();
select throws_ok('select count(*) from api.notes', '42501', null, 'anon cannot read the table at all');

-- the limits on the text
select test_helpers.act_as('00000000-0000-0000-0000-0000000000a1');
select throws_ok($$insert into api.notes (title) values ('')$$, '23514', null, 'an empty title is refused');
select throws_ok($$insert into api.notes (title) values ('   ')$$, '23514', null, 'a title of spaces is refused');
select throws_ok(format('insert into api.notes (title) values (%L)', repeat('t', 201)), '23514', null,
                 'a title over 200 characters is refused');
select lives_ok(format('insert into api.notes (title, body) values (%L, %L)', repeat('t', 200), repeat('b', 20000)),
                'a 200-character title and a 20,000-character body are accepted');
select throws_ok(format('insert into api.notes (title, body) values (%L, %L)', 'long', repeat('b', 20001)), '23514', null,
                 'a body over 20,000 characters is refused');

-- the audit trail
select test_helpers.act_as_postgres();
select ok((select 'body' = any(changed) and details = '{}' from app.audit_log
            where subject_table = 'api.notes' and action = 'UPDATE' and actor_email = 'bob@members.test'),
          'an edit is audited with the changed columns, never the text');
select ok(exists (select from app.audit_event_kinds where kind = 'notes_exported'),
          'app.log_event accepts notes_exported');

select * from finish();
rollback;
