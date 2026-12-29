-- 094_nba_confirm_shadow.sql — H-NBA-CONFIRM, a shadow arm of NBA Every Game (#28).
--
-- agent/nba_confirm_shadow.py waits 30 minutes after each bet the agent places
-- and records whether the edge is still there. It writes ONLY these two tables:
-- no strategy row, no paper_trades row, nothing in nba_candidates, so it cannot
-- reach the agent's bets or its record.
--
-- paper_trade_id carries no foreign key on purpose: a key would make deleting
-- or locking a paper trade depend on this table.
--
-- RLS on, no policies: nothing here is for the client (db/045, db/048).

BEGIN;

CREATE TABLE IF NOT EXISTS nba_confirm_signals (
    id               bigserial PRIMARY KEY,
    created_at       timestamptz NOT NULL DEFAULT now(),
    rule_version     smallint    NOT NULL,
    game_slug        text        NOT NULL,
    kickoff          timestamptz NOT NULL,
    home_team        text        NOT NULL,
    away_team        text        NOT NULL,
    seq              smallint    NOT NULL,     -- 1 = the agent's own bet; 2+ = a later signal
    source           text        NOT NULL CHECK (source IN ('agent', 'shadow')),
    paper_trade_id   integer,                  -- the agent's bet (seq 1), read only
    market_type      text        NOT NULL,
    line             numeric,
    side             text        NOT NULL,     -- canonical club, 'Over' or 'Under'
    condition_id     text        NOT NULL,
    token_id         text        NOT NULL,
    signal_at        timestamptz NOT NULL,
    signal_ask       numeric     NOT NULL,
    signal_fair      numeric,
    signal_fair_raw  numeric,
    signal_source    text,                     -- dk_exact | dk_model | sharp_exact | sharp_model
    signal_ev        numeric,                  -- net of fee and haircut, %
    status           text        NOT NULL DEFAULT 'waiting'
                     CHECK (status IN ('waiting', 'confirmed', 'gone', 'missed', 'too_late')),
    status_reason    text,
    decided_at       timestamptz,
    confirm_bid      numeric,
    confirm_ask      numeric,                  -- what the shadow bet pays when confirmed
    confirm_depth_usd numeric,
    confirm_fair     numeric,
    confirm_fair_raw numeric,
    confirm_source   text,
    confirm_ev       numeric,
    close_pm         numeric,                  -- Polymarket's mid at tip-off
    close_pm_source  text,                     -- clob_book | prices_history_1m
    close_ref        numeric,                  -- the reference book's fair price at tip-off
    payout           numeric,                  -- per share: 1, 0 or 0.5
    settled_at       timestamptz,
    UNIQUE (game_slug, seq)
);
CREATE INDEX IF NOT EXISTS nba_confirm_signals_open_idx
    ON nba_confirm_signals (kickoff) WHERE payout IS NULL;

-- One row per cycle for each watched bet, from the signal to tip-off. This is
-- what nba_candidates cannot give: the agent stops pricing a game once it bets.
CREATE TABLE IF NOT EXISTS nba_confirm_readings (
    id             bigserial PRIMARY KEY,
    signal_id      bigint      NOT NULL REFERENCES nba_confirm_signals(id) ON DELETE CASCADE,
    observed_at    timestamptz NOT NULL,
    minutes_since  numeric     NOT NULL,
    minutes_to_ko  numeric     NOT NULL,
    pm_bid         numeric,
    pm_ask         numeric,
    ask_depth_usd  numeric,
    fair           numeric,
    fair_raw       numeric,
    fair_source    text,
    ev_pct         numeric
);
CREATE INDEX IF NOT EXISTS nba_confirm_readings_signal_idx
    ON nba_confirm_readings (signal_id, observed_at);

ALTER TABLE nba_confirm_signals  ENABLE ROW LEVEL SECURITY;
ALTER TABLE nba_confirm_readings ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON nba_confirm_signals, nba_confirm_readings FROM anon, authenticated;
REVOKE ALL ON SEQUENCE nba_confirm_signals_id_seq, nba_confirm_readings_id_seq
    FROM anon, authenticated;

INSERT INTO research_hypotheses (title, description, rationale, source, status, created_by)
SELECT 'H-NBA-CONFIRM — an NBA edge that is still there 30 minutes later closes better than one bought at first sight',
       'Shadow arm of NBA Every Game (#28), no trades written. Signal: the bet the agent places. Between 30 and 60 minutes '
       'later the SAME token is priced again by the agent''s own code (same reference book, thresholds, odds cap, spread, '
       'liquidity and depth gates) at its CLOB ask. Still an edge: the shadow buys there. Gone: no bet, and a later edge on '
       'the game starts a new 30-minute wait. One shadow bet per game at most. '
       'PRIMARY, read once at 100 shadow bets with a close: mean net CLV, close / ask - 1 - 5% x (1 - ask), against Polymarket''s '
       'mid at tip-off, with its 95% interval. Interval above 0: waiting finds an edge. Interval below 0: waiting does not fix '
       'the agent. Interval across 0: read again at 200. '
       'SECONDARY: the agent''s own entries split by confirmed / gone; the price paid for waiting; a bid posted at confirmation; '
       'P&L. EXPLORATORY, never a verdict: other waits (10, 15, 60, 120 minutes) from the readings.',
       'Measured 2026-12-29 on 359 settled bets: net CLV -3.3% (se 0.56), -3.6% (se 0.73) on the 210 under the current rules. '
       'On the 198 with DraftKings at both ends, DraftKings gave back 79% of its gap to Polymarket by tip-off and Polymarket '
       'closed 10%. On weak signals the agent recorded and did not bet (EV 1-3%, 133 games), the gap fell from 2.7pp to 1.6pp in '
       '30 minutes, 0.86pp of it DraftKings and 0.25pp Polymarket, and 40% still passed. The 30 minutes were chosen before any '
       'forward row, and those weak signals are the only data that informed it.',
       'agent', 'pre_registered', 'claude'
WHERE NOT EXISTS (SELECT 1 FROM research_hypotheses WHERE title LIKE 'H-NBA-CONFIRM —%');

COMMIT;
