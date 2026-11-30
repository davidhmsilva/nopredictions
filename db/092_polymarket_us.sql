-- 092 — the product trades on Polymarket US (operator's direction, 2026-11-30).
--
-- The agents people build on Create, and their copies, stop paper-trading at
-- polymarket.com prices and start at Polymarket US prices: a different
-- exchange with its own book, leagues and fees. Nothing that already happened
-- is rewritten. A row says which venue it was, and every row from before this
-- file is polymarket.com:
--
--   venue = 'polymarket'      polymarket.com (Gamma + CLOB), everything to date,
--                             and the operator's own agents, which stay there
--   venue = 'polymarket_us'   Polymarket US (gateway.polymarket.us), from now
--
-- A Polymarket US market has no token id and no condition id. It is a SLUG
-- with a long and a short side (1X2 "atc-…-cov", O/U 2.5 "tsc-…-2pt5" with
-- Over = long). pm_markets keeps it as platform 'polymarket_us', external_id
-- = the slug; the side bought is `pm_side`.
--
-- `fee_rate` is the taker fee coefficient the trade was charged (fee per
-- contract = rate × p × (1 − p)): 0.02085 while Polymarket US rebates 70% of
-- API taker fees (to 2026-12-31 ET), 0.0695 after. NULL on older rows, which
-- were charged nothing (pre-match) or the rate kept in their own tables (live).
--
-- ⚠️ TWO PHASES, like 088. The decision log's key gains `venue`; the old key
-- cannot be dropped while the old runner (whose ON CONFLICT names it) is on
-- the server. So:
--   phase 1 (up to the marker): BEFORE the server pull;
--   phase 2 (after the marker): AFTER the server pull.
-- Between the two, a Polymarket US fixture whose title, kick-off and leg match
-- a polymarket.com row already logged by the same agent is refused by the old
-- key; the runner logs that and carries on (the log is written after the trade,
-- in its own try, so a trade is never at risk).
--
-- Written only by the runners over DATABASE_URL. Nothing is granted to the client.

-- ── phase 1 ─────────────────────────────────────────────────────────────────
begin;
set local lock_timeout = '5s';

alter table public.paper_trades
    add column if not exists venue    text not null default 'polymarket',
    add column if not exists fee_rate numeric(7,5),
    add column if not exists pm_side  text;

do $$ begin
    alter table public.paper_trades
        add constraint paper_trades_pm_side check (pm_side is null or pm_side in ('long', 'short'));
exception when duplicate_object then null;
end $$;

create index if not exists paper_trades_venue_open
    on public.paper_trades (venue) where result is null;

alter table public.lab_decisions
    add column if not exists venue       text not null default 'polymarket',
    add column if not exists market_slug text,
    add column if not exists side        text;

create unique index if not exists lab_decisions_key_venue
    on public.lab_decisions (strategy_id, variant_id, venue, event_title, kickoff, leg_side)
    nulls not distinct;

-- The settle job's two queues on Polymarket US: no close yet, no result yet.
create index if not exists lab_decisions_us_need_close
    on public.lab_decisions (kickoff)
    where close_source is null and market_slug is not null;
create index if not exists lab_decisions_us_need_result
    on public.lab_decisions (kickoff)
    where won is null and market_slug is not null;

alter table public.lab_inplay_positions
    add column if not exists venue       text not null default 'polymarket',
    add column if not exists market_slug text,
    add column if not exists side        text;

commit;

-- ── phase 2: run only once the new runners are on the server ────────────────
-- begin;
-- set local lock_timeout = '5s';
-- drop index if exists public.lab_decisions_key;
-- alter table public.lab_decisions
--     drop constraint if exists lab_decisions_strategy_id_event_title_kickoff_leg_side_key;
-- commit;
