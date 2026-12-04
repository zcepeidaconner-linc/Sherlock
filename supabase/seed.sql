-- Local only. `supabase start` and `supabase db reset` run this after the
-- migrations; the hosted project never runs seed files.

-- The password the local API and the Python tests connect with as app_server.
-- Production's is set by a person in the SQL editor.
alter role app_server with password 'app-server-local-only';

-- Helpers for the pgTAP tests in supabase/tests: make users and act as them.
create schema test_helpers;
comment on schema test_helpers is 'Local only (seed.sql): helpers for the pgTAP tests.';
grant usage on schema test_helpers to anon, authenticated, app_server;

create function test_helpers.create_user(email text, user_id uuid default gen_random_uuid())
returns uuid
language plpgsql set search_path = ''
as $$
begin
  insert into auth.users (id, instance_id, aud, role, email, encrypted_password,
                          email_confirmed_at, created_at, updated_at,
                          raw_app_meta_data, raw_user_meta_data, is_anonymous)
  values (user_id, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated',
          email, '', now(), now(), now(), '{}', '{}', false);
  return user_id;
end
$$;

-- Become `authenticated` with this user's claims until the transaction ends or
-- the next act_as call. aal is the session's assurance level: aal2 after MFA.
create function test_helpers.act_as(user_id uuid, aal text default 'aal2') returns void
language plpgsql set search_path = ''
as $$
declare
  claims jsonb;
begin
  perform set_config('role', 'postgres', true);
  select jsonb_build_object('sub', u.id, 'email', u.email, 'role', 'authenticated',
                            'aud', 'authenticated', 'aal', aal, 'is_anonymous', false)
    into claims from auth.users u where u.id = user_id;
  perform set_config('request.jwt.claims', claims::text, true);
  perform set_config('request.jwt.claim.sub', user_id::text, true);
  perform set_config('role', 'authenticated', true);
end
$$;

create function test_helpers.act_as_anon() returns void
language plpgsql set search_path = ''
as $$
begin
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', '{"role": "anon"}', true);
  perform set_config('request.jwt.claim.sub', '', true);
  perform set_config('role', 'anon', true);
end
$$;

create function test_helpers.act_as_postgres() returns void
language plpgsql set search_path = ''
as $$
begin
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', '', true);
  perform set_config('request.jwt.claim.sub', '', true);
end
$$;

grant execute on all functions in schema test_helpers to anon, authenticated, app_server;
