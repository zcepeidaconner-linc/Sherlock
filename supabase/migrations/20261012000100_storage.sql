-- The private `files` bucket's rules (spec section 2, Storage). The bucket
-- itself, with its size limit and file types, is declared in
-- supabase/config.toml, from which Supabase's GitHub integration creates it.
--
--   read            any member
--   upload          a member, only under their own folder: <user id>/...
--   replace/delete  only the uploader

create policy files_select on storage.objects
  for select to authenticated
  using (bucket_id = 'files' and (select app.is_member()));

create policy files_insert on storage.objects
  for insert to authenticated
  with check (bucket_id = 'files'
              and (select app.is_member())
              and (storage.foldername(name))[1] = (select auth.uid())::text);

create policy files_update on storage.objects
  for update to authenticated
  using (bucket_id = 'files'
         and (select app.is_member())
         and owner_id = (select auth.uid())::text)
  with check (bucket_id = 'files'
              and (select app.is_member())
              and owner_id = (select auth.uid())::text
              and (storage.foldername(name))[1] = (select auth.uid())::text);

create policy files_delete on storage.objects
  for delete to authenticated
  using (bucket_id = 'files'
         and (select app.is_member())
         and owner_id = (select auth.uid())::text);
