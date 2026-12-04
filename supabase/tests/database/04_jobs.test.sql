-- app.jobs: app_server reads and writes job rows; nobody else touches them,
-- and nobody deletes one.
begin;
create extension if not exists pgtap with schema extensions;
select plan(5);

select ok(has_table_privilege('app_server', 'app.jobs', 'select')
          and has_table_privilege('app_server', 'app.jobs', 'insert')
          and has_table_privilege('app_server', 'app.jobs', 'update'),
          'app_server reads, adds and updates job rows');
select ok(not has_table_privilege('app_server', 'app.jobs', 'delete'), 'app_server cannot delete a job row');
select ok(not has_any_column_privilege('authenticated', 'app.jobs', 'select')
          and not has_any_column_privilege('authenticated', 'app.jobs', 'insert'),
          'a signed-in user cannot read or write job rows directly');
select throws_ok($$insert into app.jobs (id, kind, status) values (gen_random_uuid(), 'Bad Kind', 'queued')$$,
                 '23514', null, 'a kind is a lower-case name');
select throws_ok($$insert into app.jobs (id, kind, status) values (gen_random_uuid(), 'export', 'paused')$$,
                 '23514', null, 'a status is one of the five');

select * from finish();
rollback;
