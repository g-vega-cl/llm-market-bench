-- Research ingest: run receipts, raw source material, and a metadata slot on the news corpus.
--
-- The hot table keeps what every LLM reads (brief + claims). Full source text lives in
-- intraday_news_raw, append-only on (source_id_hash, content_hash) so an edited thread keeps
-- the version a claim was based on. Both new tables are service-role only: raw text carries
-- scraped usernames and must never be publicly readable.

alter table public.intraday_market_news
  add column if not exists metadata jsonb not null default '{}'::jsonb;

create table if not exists public.research_runs (
  run_id             text primary key,
  slot               text not null,
  topic              text not null,
  status             text not null,
  started_at         timestamptz not null,
  finished_at        timestamptz,
  claim_count        integer not null default 0,
  duplicate_suppressed integer not null default 0,
  raw_count          integer not null default 0,
  source_status      jsonb not null default '{}'::jsonb,
  plan               jsonb not null default '{}'::jsonb,
  error              text,
  created_at         timestamptz not null default now()
);

create index if not exists idx_research_runs_started_at
  on public.research_runs (started_at desc);

create table if not exists public.intraday_news_raw (
  id              uuid primary key default gen_random_uuid(),
  source_id_hash  text not null,
  content_hash    text not null,
  source          text not null,
  url             text,
  author          text,
  body            text not null,
  metadata        jsonb not null default '{}'::jsonb,
  run_id          text references public.research_runs (run_id) on delete set null,
  fetched_at      timestamptz not null default now(),
  created_at      timestamptz not null default now(),
  constraint intraday_news_raw_version_key unique (source_id_hash, content_hash)
);

create index if not exists idx_intraday_news_raw_source_hash
  on public.intraday_news_raw (source_id_hash);
create index if not exists idx_intraday_news_raw_run_id
  on public.intraday_news_raw (run_id);
create index if not exists idx_intraday_news_raw_fetched_at
  on public.intraday_news_raw (fetched_at desc);

alter table public.research_runs enable row level security;
alter table public.intraday_news_raw enable row level security;

drop policy if exists "Allow service role full access to research_runs" on public.research_runs;
create policy "Allow service role full access to research_runs"
  on public.research_runs for all
  using (auth.role() = 'service_role')
  with check (auth.role() = 'service_role');

drop policy if exists "Allow service role full access to intraday_news_raw" on public.intraday_news_raw;
create policy "Allow service role full access to intraday_news_raw"
  on public.intraday_news_raw for all
  using (auth.role() = 'service_role')
  with check (auth.role() = 'service_role');

grant all on public.research_runs to service_role;
grant all on public.intraday_news_raw to service_role;

-- PostgREST caches the schema; without this the new tables 404 until the next reload.
notify pgrst, 'reload schema';
