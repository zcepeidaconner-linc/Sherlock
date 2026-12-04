-- The files bucket's rules. Deleting through SQL is not tried: Supabase's own
-- trigger on storage.objects refuses direct deletes, whoever asks.
begin;
create extension if not exists pgtap with schema extensions;
select plan(6);

insert into app.allowed_email_domains (domain) values ('members.test');
update app.membership set mfa_required = true;

select test_helpers.create_user('alice@members.test', '00000000-0000-0000-0000-0000000000a1');
select test_helpers.create_user('bob@members.test', '00000000-0000-0000-0000-0000000000b0');
select test_helpers.create_user('mallory@outsider.invalid', '00000000-0000-0000-0000-0000000000c0');

select ok(exists (select 1 from storage.buckets where id = 'files' and not public), 'the files bucket is private');

select test_helpers.act_as('00000000-0000-0000-0000-0000000000a1');
select lives_ok($$insert into storage.objects (bucket_id, name, owner_id)
                  values ('files', '00000000-0000-0000-0000-0000000000a1/report.pdf',
                          '00000000-0000-0000-0000-0000000000a1')$$,
                'a member uploads into their own folder');
select throws_ok($$insert into storage.objects (bucket_id, name, owner_id)
                   values ('files', '00000000-0000-0000-0000-0000000000b0/planted.pdf',
                           '00000000-0000-0000-0000-0000000000a1')$$, '42501', null,
                 'a member cannot upload into someone else''s folder');

select test_helpers.act_as('00000000-0000-0000-0000-0000000000b0');
select is((select count(*) from storage.objects where bucket_id = 'files'), 1::bigint,
          'another member reads the file');
update storage.objects set name = name || '.x' where bucket_id = 'files';
select is((select name from storage.objects where bucket_id = 'files'),
          '00000000-0000-0000-0000-0000000000a1/report.pdf', 'another member cannot replace it');

select test_helpers.act_as('00000000-0000-0000-0000-0000000000c0');
select is((select count(*) from storage.objects where bucket_id = 'files'), 0::bigint,
          'an outside domain sees no file');

select * from finish();
rollback;
