-- Who counts as a member, what app_server may do on its own, and the sign-up
-- hook. The test sets its own membership rules inside its transaction, so it
-- passes whatever domains and MFA setting this project chose.
begin;
create extension if not exists pgtap with schema extensions;
select plan(19);

insert into app.allowed_email_domains (domain) values ('members.test');
update app.membership set mfa_required = true;

select test_helpers.create_user('member@members.test',        '00000000-0000-0000-0000-00000000000a');
select test_helpers.create_user('Shouty@MEMBERS.TEST',        '00000000-0000-0000-0000-00000000000b');
select test_helpers.create_user('outsider@outsider.invalid',  '00000000-0000-0000-0000-00000000000c');
select test_helpers.create_user('sub@mail.members.test',      '00000000-0000-0000-0000-00000000000d');
select test_helpers.create_user('trick@members.test.invalid', '00000000-0000-0000-0000-00000000000e');

-- membership
select test_helpers.act_as('00000000-0000-0000-0000-00000000000a', 'aal2');
select ok(app.is_member(), 'a member with an allowed domain who passed MFA is a member');
select test_helpers.act_as('00000000-0000-0000-0000-00000000000b', 'aal2');
select ok(app.is_member(), 'the domain is compared in lower case');
select test_helpers.act_as('00000000-0000-0000-0000-00000000000a', 'aal1');
select ok(not app.is_member(), 'without MFA, while MFA is required, nobody is a member');
select test_helpers.act_as('00000000-0000-0000-0000-00000000000c', 'aal2');
select ok(not app.is_member(), 'an email outside the allowed domains is not a member');
-- Review Focus 2
select test_helpers.act_as('00000000-0000-0000-0000-00000000000d', 'aal2');
select ok(not app.is_member(), 'a subdomain of an allowed domain is not allowed');
select test_helpers.act_as('00000000-0000-0000-0000-00000000000e', 'aal2');
select ok(not app.is_member(), 'an allowed domain inside a longer one is not allowed');
select set_config('request.jwt.claims',
  '{"sub": "00000000-0000-0000-0000-00000000000a", "email": "member@members.test", "aal": "aal2", "is_anonymous": true}', true);
select ok(not app.is_member(), 'an anonymous session is not a member');
select throws_ok('select count(*) from app.allowed_email_domains', '42501', null,
                 'a signed-in user cannot read the membership tables');

select test_helpers.act_as_anon();
select throws_ok('select app.is_member()', '42501', null, 'anon cannot even call app.is_member()');

-- Review Focus 3
select test_helpers.act_as_postgres();
delete from app.allowed_email_domains where domain = 'members.test';
select test_helpers.act_as('00000000-0000-0000-0000-00000000000a', 'aal2');
select ok(not app.is_member(), 'removing a domain cuts its members off at once');
select test_helpers.act_as_postgres();
insert into app.allowed_email_domains (domain) values ('members.test');
update app.membership set mfa_required = false;
select test_helpers.act_as('00000000-0000-0000-0000-00000000000a', 'aal1');
select ok(app.is_member(), 'with MFA not required, a member without MFA is a member');

-- app_server on its own
select test_helpers.act_as_postgres();
select ok(pg_has_role('app_server', 'authenticated', 'SET'), 'app_server may become authenticated');
select ok(not pg_has_role('app_server', 'authenticated', 'USAGE'),
          'app_server does not inherit authenticated''s rights');
select ok(has_table_privilege('app_server', 'app.allowed_email_domains', 'select')
          and has_table_privilege('app_server', 'app.membership', 'select'),
          'app_server reads the membership rules');
select is_empty($$
  select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
  where n.nspname = 'api' and has_table_privilege('app_server', c.oid, 'select')
$$, 'app_server, as itself, can read no table in api');

-- the sign-up hook
select is(app.before_user_created('{"user": {"email": "new@members.test"}}'), '{}'::jsonb,
          'the hook lets an allowed domain through');
select is(app.before_user_created('{"user": {"email": "new@outsider.invalid"}}') -> 'error' ->> 'http_code', '403',
          'the hook refuses any other domain');
select is(app.before_user_created('{"user": {"email": "new@mail.members.test"}}') -> 'error' ->> 'http_code', '403',
          'the hook refuses a subdomain of an allowed domain');
select is(app.before_user_created('{"user": {"phone": "+15555550100"}}') -> 'error' ->> 'http_code', '403',
          'the hook refuses an account with no email');

select * from finish();
rollback;
