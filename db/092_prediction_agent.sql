-- 092 — Prediction Agent: predicts every football score, bets where the price is wrong (paper)
--
-- The operator's brief (2026-12-09), after Grok called Barcelona 2-1 City and
-- its three scorers: an agent that predicts the result the way Grok did and
-- bets on it, named Prediction Agent, whose goal is to make money; that reviews
-- and improves its predictions every week; on the operator's My agents.
--
-- How it predicts (agent/prediction.py): a Dixon-Coles score model fitted to
-- the game's own liquid Polymarket lines (1X2 + Over/Under 2.5), ten minutes
-- before kick-off. How it bets: exact-score cells whose real CLOB price, after
-- the 5% sports fee, is below what the model says (agent/prediction_agent.py).
--
-- Five tables, all server-only (RLS on, nothing granted to anon/authenticated):
--
--   prediction_arms       the betting rules it runs side by side. mode = active
--                         (books paper trades), shadow (priced and settled,
--                         never booked) or stopped. The weekly review moves
--                         arms between modes; it never edits an arm's params.
--   prediction_games      one row a game: the prediction (most likely score,
--                         result probabilities, every cell's probability and
--                         price), and after the game what happened.
--   prediction_positions  every bet, booked or shadow. An arm's record is ALL
--                         its positions; `booked` only says it also wrote a
--                         paper trade on the agent's tab.
--   prediction_models     the model versions. Version 1 is the plain fit; the
--                         weekly review adds a calibration as a new version
--                         only when it beats the active one on weeks it was
--                         not fitted on.
--   prediction_reviews    one row a week: what it read, what it changed, why.

begin;
set local lock_timeout = '5s';

create table if not exists public.prediction_models (
    version      integer     primary key,
    created_at   timestamptz not null default now(),
    status       text        not null check (status in ('active', 'retired')),
    calib        jsonb,
    fitted_from  date,
    fitted_to    date,
    evidence     jsonb,
    why          text        not null
);

insert into public.prediction_models (version, status, calib, why)
values (1, 'active', null, 'The plain Dixon-Coles fit to the 1X2 and Over/Under 2.5, no calibration.')
on conflict (version) do nothing;

create table if not exists public.prediction_arms (
    id           serial primary key,
    key          text        not null unique,
    base_key     text        not null,
    label        text        not null,
    params       jsonb       not null,
    mode         text        not null check (mode in ('active', 'shadow', 'stopped')),
    mode_since   timestamptz not null default now(),
    daily_cap    integer     not null default 60 check (daily_cap between 0 and 500),
    note         text,
    created_at   timestamptz not null default now()
);

create table if not exists public.prediction_games (
    id             bigserial primary key,
    game_id        text        not null unique,     -- Polymarket gameId
    event_slug     text,
    title          text        not null,
    team_a         text        not null,
    team_b         text        not null,
    league         text,
    kickoff        timestamptz not null,
    predicted_at   timestamptz not null default now(),
    model_version  integer     not null references public.prediction_models(version),
    lambda_a       numeric(6,3) not null,
    lambda_b       numeric(6,3) not null,
    rho            numeric(6,3) not null,
    fit_rmse       numeric(7,5) not null,
    inputs         jsonb       not null,
    p_a            numeric(6,4) not null,
    p_draw         numeric(6,4) not null,
    p_b            numeric(6,4) not null,
    call           text        not null,            -- the predicted result: a team or 'Draw'
    headline       text        not null,            -- "FC Barcelona 2-1 Manchester City FC"
    headline_q     numeric(6,4) not null,
    cells          jsonb       not null,            -- every cell: label, kind, q, yes/no price
    -- after the game
    result_label   text,                            -- "2-1", or "other"
    call_right     boolean,
    headline_right boolean,
    settled_at     timestamptz
);

create index if not exists prediction_games_open_idx
    on public.prediction_games (kickoff) where settled_at is null;

create table if not exists public.prediction_positions (
    id              bigserial primary key,
    arm_id          integer     not null references public.prediction_arms(id),
    arm_key         text        not null,
    booked          boolean     not null,
    paper_trade_id  integer     references public.paper_trades(id),
    game_ref        bigint      not null references public.prediction_games(id),
    kickoff         timestamptz not null,
    model_version   integer     not null,
    condition_id    text        not null,
    token_id        text        not null,
    side            text        not null check (side in ('yes', 'no')),
    cell            text        not null,           -- "2-1", "Any other score"
    kind            text        not null check (kind in ('a', 'b', 'draw', 'other')),
    question        text,
    q               numeric(7,5) not null,          -- the model's probability of the side bought
    entry_price     numeric(6,4) not null,          -- the CLOB price paid a share, before the fee
    cost            numeric(8,6) not null,          -- with the fee
    edge            numeric(8,5) not null,          -- q / cost - 1
    depth_usd       numeric(12,2),
    shares          numeric(14,6) not null,
    stake           numeric(10,4) not null,
    entered_at      timestamptz not null default now(),
    close_price     numeric(6,4),                   -- Polymarket's mid at kick-off, same side
    clv             numeric(8,5),
    status          text        not null default 'open'
                    check (status in ('open', 'settled', 'void')),
    settled_at      timestamptz,
    payout          numeric(14,6),
    pl              numeric(14,6),
    unique (arm_id, game_ref, condition_id, side)
);

create index if not exists prediction_positions_open_idx
    on public.prediction_positions (status, kickoff) where status = 'open';
create index if not exists prediction_positions_arm_idx
    on public.prediction_positions (arm_id, entered_at);
create index if not exists prediction_positions_ptid_idx
    on public.prediction_positions (paper_trade_id) where paper_trade_id is not null;

create table if not exists public.prediction_reviews (
    id           serial primary key,
    review_date  date        not null unique,
    created_at   timestamptz not null default now(),
    summary      text        not null,
    predictions  jsonb       not null,
    arms         jsonb       not null,
    model        jsonb       not null,
    changes      jsonb       not null
);

alter table public.prediction_models    enable row level security;
alter table public.prediction_arms      enable row level security;
alter table public.prediction_games     enable row level security;
alter table public.prediction_positions enable row level security;
alter table public.prediction_reviews   enable row level security;
revoke all on public.prediction_models, public.prediction_arms, public.prediction_games,
              public.prediction_positions, public.prediction_reviews from public;
do $$ begin
  revoke all on public.prediction_models, public.prediction_arms, public.prediction_games,
                public.prediction_positions, public.prediction_reviews from anon, authenticated;
exception when undefined_object then null;
end $$;

-- The hypothesis and the agent, owned by the operator so it shows on their tab.
insert into public.research_hypotheses (title, description, rationale, source, status, created_by)
select 'H-EXACT-SCORE — exact-score books drift from the score their own main lines imply',
       'Predict every football game on Polymarket ten minutes before kick-off with a Dixon-Coles score model fitted to its own 1X2 and Over/Under 2.5, and buy the exact-score cells whose CLOB price plus the 5% taker fee is below the model''s probability. Tested first on the recorder''s real books 2026-09-13 to 12-08 (agent/prediction_backtest.py, pre-registered thresholds, test half from 11-01). 1u paper. A weekly review stops an arm whose 90% interval is wholly below zero, promotes a variant only on a 1.645-SE margin, and adds a model calibration only when it beats the active model on weeks it was not fitted on.',
       'The operator''s brief (2026-12-09), after Grok''s exact Barcelona 2-1 City call reached 4.8M people. Exact-score cells are what that crowd buys: thin books priced for the story. The main lines are sharp (PM mid = Pinnacle line); a model fitted to them priced the soccer tail within ~0.7pp (H-TAIL-CONSISTENCY). Against: buying exact-score Nos by price alone lost -1.66% on 1,599 (Price Reader grid_no), the toll.',
       'user', 'pre_registered', 'claude'
where not exists (select 1 from public.research_hypotheses where title like 'H-EXACT-SCORE%');

insert into public.strategies (hypothesis_id, name, source, owner_id, theory, interpretation, rules,
                               run_status, promoted_at)
select h.id, 'Prediction Agent', 'agent',
       (select id from public.profiles where role = 'owner' limit 1),
       'Predict every football score from the sharpest opinion on the game, its own liquid prices, and bet only where the exact-score price is below the prediction.',
       'Ten minutes before kick-off it predicts every football game on Polymarket: the most likely score and each result''s chance, from a score model fitted to the game''s 1X2 and Over/Under 2.5. Then it reads the real exact-score books and bets only on the scores whose price, after the fee, is below its prediction. Every week it scores its own predictions, stops the bets that lose, and keeps a better model only when it proves itself on games it never saw. 1u at the Polymarket price plus the fee, paper.',
       '{"kind": "prediction", "phase": "paper-only", "venue": "polymarket", "stake_u": 1, "self_settling": true}'::jsonb,
       'running', now()
  from public.research_hypotheses h
 where h.title like 'H-EXACT-SCORE%'
   and not exists (select 1 from public.strategies where name = 'Prediction Agent');

commit;
