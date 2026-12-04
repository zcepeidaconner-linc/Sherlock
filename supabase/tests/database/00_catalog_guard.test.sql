-- The catalog guard (spec section 2, Tests). It reads the system catalogs, not
-- a list, so a table, view or function added later cannot get past it unseen.
-- Supabase's advisors do not examine the api schema; this does.
--
-- The checks that need it are functions inside this transaction, so the guard
-- first proves it catches deliberately broken objects (made inside a savepoint
-- and rolled back), then runs against the real schema.
begin;
create extension if not exists pgtap with schema extensions;
select plan(16);

-- ------------------------------------------------------------------ the checks

-- Does a rule expression require membership? Postgres deparses every rule into
-- a canonical form, in which the membership check reads exactly
-- ( SELECT app.is_member() AS is_member). It must be one of the terms joined by
-- AND at the top level: mentioning it is not enough, since
-- `(select app.is_member()) or true` mentions it and lets everyone through. An
-- absent expression (an insert rule has no USING) asks nothing, so it passes.
create function pg_temp.requires_membership(expr text) returns boolean
language plpgsql immutable as $$
declare
  membership constant text := '( SELECT app.is_member() AS is_member)';
  body text := btrim(expr);
  depth int;
  quoted boolean;
  ch text;
  start int := 1;
  closing int;
  terms text[] := '{}';
begin
  if expr is null then
    return true;
  end if;
  -- Drop parentheses that enclose the whole expression, one pair at a time.
  loop
    exit when body = membership or left(body, 1) <> '(';
    depth := 0; quoted := false; closing := 0;
    for i in 1 .. length(body) loop
      ch := substr(body, i, 1);
      if ch = '''' then quoted := not quoted;
      elsif not quoted and ch = '(' then depth := depth + 1;
      elsif not quoted and ch = ')' then depth := depth - 1;
        if depth = 0 then
          closing := i;
          exit;
        end if;
      end if;
    end loop;
    exit when closing < length(body);     -- the first ( closes early: not enclosing
    body := btrim(substr(body, 2, length(body) - 2));
  end loop;
  if body = membership then
    return true;
  end if;
  -- Split on AND outside parentheses and quotes; an OR there defeats the check.
  depth := 0; quoted := false;
  for i in 1 .. length(body) loop
    ch := substr(body, i, 1);
    if ch = '''' then quoted := not quoted;
    elsif not quoted and ch = '(' then depth := depth + 1;
    elsif not quoted and ch = ')' then depth := depth - 1;
    elsif not quoted and depth = 0 then
      if substr(body, i, 4) = ' OR ' then
        return false;
      elsif substr(body, i, 5) = ' AND ' then
        terms := terms || btrim(substr(body, start, i - start));
        start := i + 5;
      end if;
    end if;
  end loop;
  terms := terms || btrim(substr(body, start));
  return membership = any(terms);
end
$$;

-- Every rule on api tables and on storage.objects must require membership, in
-- its USING and in its WITH CHECK, each on its own.
create function pg_temp.rules_without_membership() returns setof text
language sql as $$
  select c.relname || '.' || p.polname
  from pg_policy p join pg_class c on c.oid = p.polrelid join pg_namespace n on n.oid = c.relnamespace
  where (n.nspname = 'api' or (n.nspname = 'storage' and c.relname = 'objects'))
    and not (pg_temp.requires_membership(pg_get_expr(p.polqual, p.polrelid))
             and pg_temp.requires_membership(pg_get_expr(p.polwithcheck, p.polrelid)))
$$;

-- Whatever anon may do to a table or view in api or app, or to any of its
-- columns: a grant on one column is a grant all the same.
create function pg_temp.anon_table_privileges() returns setof text
language sql as $$
  select c.relname || ' ' || g.privilege_type
  from pg_class c join pg_namespace n on n.oid = c.relnamespace,
       lateral (select 'select' as privilege_type where has_any_column_privilege('anon', c.oid, 'select')
                union all select 'insert' where has_any_column_privilege('anon', c.oid, 'insert')
                union all select 'update' where has_any_column_privilege('anon', c.oid, 'update')
                union all select 'delete' where has_table_privilege('anon', c.oid, 'delete')) g
  where n.nspname in ('api', 'app') and c.relkind in ('r', 'p', 'v', 'm', 'f')
$$;

-- Functions in api or app that run with their owner's rights without an empty
-- search_path, which a caller could otherwise steer to objects of its own.
create function pg_temp.definers_with_loose_search_path() returns setof text
language sql as $$
  select n.nspname || '.' || p.proname from pg_proc p join pg_namespace n on n.oid = p.pronamespace
  where n.nspname in ('api', 'app') and p.prosecdef
    and not coalesce(p.proconfig @> array['search_path=""'], false)
$$;

-- ------------------------------------------------------------------ the guard's own test

savepoint broken;
create table api.guard_probe (id int primary key, secret text);
alter table api.guard_probe enable row level security;
alter table api.guard_probe force row level security;
create policy guard_probe_or on api.guard_probe for select to authenticated
  using ((select app.is_member()) or true);
create policy guard_probe_ignored on api.guard_probe for insert to authenticated
  with check (true);
create policy guard_probe_half on api.guard_probe for update to authenticated
  using ((select app.is_member())) with check (true);
grant select (secret) on api.guard_probe to anon;
-- A table written exactly as README.md's "Adding a table" says: none of its
-- rules may be flagged.
create table api.guard_ok (id int primary key, created_by uuid not null);
alter table api.guard_ok enable row level security;
alter table api.guard_ok force row level security;
create policy guard_ok_select on api.guard_ok for select to authenticated
  using ((select app.is_member()));
create policy guard_ok_insert on api.guard_ok for insert to authenticated
  with check ((select app.is_member()));
create policy guard_ok_update on api.guard_ok for update to authenticated
  using ((select app.is_member()) and created_by = (select auth.uid()))
  with check ((select app.is_member()) and created_by = (select auth.uid()));
create policy guard_ok_delete on api.guard_ok for delete to authenticated
  using ((select app.is_member()) and created_by = (select auth.uid()));
create function app.guard_probe_definer() returns int
language sql security definer set search_path = public as $$ select 1 $$;
revoke execute on function app.guard_probe_definer() from public;

select set_eq('select * from pg_temp.rules_without_membership()',
              array['guard_probe.guard_probe_or', 'guard_probe.guard_probe_ignored',
                    'guard_probe.guard_probe_half'],
              'the guard catches a rule that ORs around membership, leaves it out, or drops it from WITH CHECK, and passes the README''s pattern');
select set_eq('select * from pg_temp.anon_table_privileges()', array['guard_probe select'],
              'the guard catches a column grant to anon');
select set_eq('select * from pg_temp.definers_with_loose_search_path()', array['app.guard_probe_definer'],
              'the guard catches an owner''s-rights function without an empty search_path');
rollback to savepoint broken;

-- ------------------------------------------------------------------ the real schema

select is_empty($$
  select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
  where n.nspname = 'api' and c.relkind in ('r', 'p')
    and not (c.relrowsecurity and c.relforcerowsecurity)
$$, 'every table in api has row-level security enabled and forced');

select is_empty($$
  select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
  where n.nspname = 'api' and c.relkind in ('r', 'p')
    and not exists (select 1 from pg_policy p where p.polrelid = c.oid)
$$, 'every table in api has at least one rule');

select is_empty('select * from pg_temp.rules_without_membership()',
                'every rule on api tables and on storage.objects requires app.is_member()');

select is_empty($$
  select c.relname || '.' || p.polname
  from pg_policy p join pg_class c on c.oid = p.polrelid join pg_namespace n on n.oid = c.relnamespace
  where (n.nspname = 'api' or (n.nspname = 'storage' and c.relname = 'objects'))
    and p.polroles <> array[(select oid from pg_roles where rolname = 'authenticated')]
$$, 'every rule applies to authenticated only');

select ok(not has_schema_privilege('anon', 'api', 'usage') and not has_schema_privilege('anon', 'app', 'usage'),
          'anon may not use the api or app schema');

select is_empty('select * from pg_temp.anon_table_privileges()',
                'anon has no privilege on any table, view or column in api or app');

select is_empty($$
  select p.proname from pg_proc p join pg_namespace n on n.oid = p.pronamespace
  where n.nspname in ('api', 'app') and has_function_privilege('anon', p.oid, 'execute')
$$, 'anon may execute no function in api or app');

select is_empty($$
  select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
  where n.nspname = 'api' and c.relkind in ('v', 'm')
    and not coalesce('security_invoker=true' = any(c.reloptions)
                     or 'security_invoker=on' = any(c.reloptions), false)
$$, 'every view in api runs with the caller''s rights');

select is_empty($$
  select p.proname from pg_proc p join pg_namespace n on n.oid = p.pronamespace
  where n.nspname = 'api' and p.prosecdef
$$, 'no function in api runs with its owner''s rights');

select is_empty($$
  select n.nspname || '.' || p.proname from pg_proc p join pg_namespace n on n.oid = p.pronamespace
  where n.nspname in ('api', 'app')
    and not exists (select 1 from unnest(coalesce(p.proconfig, '{}')) s where s like 'search_path=%')
$$, 'every function in api and app fixes its search_path');

select is_empty('select * from pg_temp.definers_with_loose_search_path()',
                'every owner''s-rights function in api and app sets an empty search_path');

select is_empty($$
  select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
  where n.nspname = 'public' and c.relkind in ('r', 'p', 'v', 'm', 'f', 'S')
$$, 'public holds no table, view or sequence');

select hasnt_extension('pg_graphql', 'GraphQL is not installed');

select * from finish();
rollback;
