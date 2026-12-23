-- CineDNA account storage. Run once in the Supabase SQL editor.
-- One private row per signed-in user holding their watchlist and ratings.

create table if not exists public.libraries (
  user_id    uuid primary key references auth.users (id) on delete cascade,
  watchlist  jsonb not null default '[]'::jsonb,
  liked      jsonb not null default '[]'::jsonb,
  disliked   jsonb not null default '[]'::jsonb,
  updated_at timestamptz not null default now(),
  constraint watchlist_is_list check (jsonb_typeof(watchlist) = 'array' and jsonb_array_length(watchlist) <= 200),
  constraint liked_is_list     check (jsonb_typeof(liked) = 'array' and jsonb_array_length(liked) <= 60),
  constraint disliked_is_list  check (jsonb_typeof(disliked) = 'array' and jsonb_array_length(disliked) <= 60)
);

-- Row-level security: a user can only see and change their own row.
alter table public.libraries enable row level security;

drop policy if exists "Read own library" on public.libraries;
create policy "Read own library" on public.libraries
  for select using (auth.uid() = user_id);

drop policy if exists "Create own library" on public.libraries;
create policy "Create own library" on public.libraries
  for insert with check (auth.uid() = user_id);

drop policy if exists "Update own library" on public.libraries;
create policy "Update own library" on public.libraries
  for update using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "Delete own library" on public.libraries;
create policy "Delete own library" on public.libraries
  for delete using (auth.uid() = user_id);

-- Signed-in users reach the table through the Data API; anonymous visitors don't.
grant select, insert, update, delete on public.libraries to authenticated;
revoke all on public.libraries from anon;
