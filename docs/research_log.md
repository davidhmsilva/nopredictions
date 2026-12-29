# Research log and history — NOPREDICTIONS

Moved out of `CLAUDE.md`, verbatim, on 2026-10-28, when the project became an
agents-only app (see `CLAUDE.md`). Nothing here was edited.

**Read the relevant section before touching** any of the operator's own agents
(the pressure arms, NFL / NBA / Nations League Every Game, Close Forecast, the
strategy factory, the sweep), the data pipeline, or anything that talks to
Gamma, the CLOB, Kalshi, ESPN or api-football. Each section records something
that was expensive to learn, and most record a way of being wrong that looked
like being right.

⚠️ **What is out of date.** Every section about a site page describes code removed
on 2026-10-28: the boards, the Game Center, team pages, results, dropping odds,
insights, the Wallet tab, and the Kalshi and Polymarket board plumbing behind them
(`git log -- site/app/game` finds it). The "What this project is", "Project
structure" and "Content strategy" sections describe the project before that date.
The Python agents and the data pipeline described here are still running.

---

## What this project is

An AI trading agent that hunts for exploitable edges in football prediction markets,
with **Polymarket as the primary trading venue** and **Betfair Exchange + Pinnacle as the sharp
benchmark**. The agent compares Polymarket prices against sharp bookmaker consensus
and mathematical models to find mispricings, then logs paper trades publicly at
**nopredictions.com**.

**Core thesis — two waves at once:**

1. **AI is suddenly capable** of doing serious research at human-analyst quality.
2. **Prediction markets** (Polymarket especially) are having their cultural moment —
   high attention, growing volume, comparatively thin systematic sharp money.

We sit at the intersection. The agent doesn't predict — it finds **mispricings**.
Hence the brand: *no predictions, just edges*.

**Why Polymarket primary, Betfair/Pinnacle as benchmark:** Betfair Exchange and
Pinnacle are the sharpest prices we can read, so they are the **strongest
benchmark we have — not the truth.** A Polymarket price away from them is one
edge signal among several. Betfair/Pinnacle tell us what the sharpest money
thinks; Polymarket tells us where to trade.

### The two strategies and the content angle, as they stood before 2026-10-28

**Two active strategies:**
1. **PM-vs-Sharp Consensus (pre-match)** — compare PM prices against vig-removed Pinnacle + Betfair odds. Edge = sharp_prob − pm_price. Trade if edge >= threshold.
2. **PM-vs-Poisson In-Play** — derive pre-match Poisson lambdas from sharp odds, then calculate in-play fair probabilities given current score + minute. Trade if PM diverges significantly.

**Content angle:** The entire process is documented publicly at
[nopredictions.com](https://nopredictions.com) and on X (Twitter), in English.
The value is watching an AI try to beat the prediction market everyone is watching —
its hypotheses, its failures, its reasoning. Not a tipster account. A live experiment
riding the AI + prediction-markets wave simultaneously.

## Project structure

```
~/agente/
├── CLAUDE.md                          ← you are here
├── .gitignore                         ← git ignore rules
├── site_prototype.html                ← static HTML prototype (legacy)
├── ingest/
│   ├── stage_a_football_data.py       ← Football-Data ingestion ✅ DONE
│   ├── stage_b_fbref_xg.py            ← FBref xG scraper ✅ DONE
│   ├── stage_b_understat.py           ← Understat xG (alternative to FBref) ✅
│   ├── stage_c_polymarket.py          ← PM market fetcher ✅ DONE
│   ├── stage_c_clubelo.py             ← ClubElo ratings ✅
│   ├── stage_d_odds_api.py            ← The Odds API live sharp odds ✅
│   ├── stage_e_inplay_monitor.py      ← In-play live score monitor ✅
│   ├── stage_g_international.py       ← International results (WC, Euro, qualifs) ✅
│   ├── stage_i_kalshi.py              ← Kalshi market ingestion (read-only) ✅
│   ├── requirements.txt
│   ├── .env.example
│   ├── .env                           ← DB connection string + API keys (gitignored)
│   └── tests/
│       └── test_stage_a_end_to_end.py
├── deploy/hetzner/                    ← VPS: systemd units + np-job.sh + MIGRATION.md ✅ NEW
├── db/
│   ├── 001_schema.sql                 ← deployed ✅
│   ├── 002_seeds.sql                  ← deployed ✅
│   ├── 003_quality_checks.sql         ← data quality queries
│   └── 004_pm_tracking.sql            ← Polymarket tracking schema ✅
├── agent/
│   ├── run.py                         ← CLI entry point ✅
│   ├── orchestrator.py                ← simplified control loop ✅
│   ├── paper_trader.py                ← Strategy 1: PM-vs-Sharp Consensus ✅
│   ├── poisson_trader.py              ← Strategy 2: PM-vs-Poisson In-Play (legacy) ✅
│   ├── dixon_coles.py                 ← Dixon-Coles xG model ✅
│   ├── dc_scanner.py                  ← Strategy 4: DC Model Pre-Match scanner ✅
│   ├── elo_model.py                   ← Strategy 3: ELO+Poisson model ✅
│   ├── nba_scanner.py                 ← Strategy 5: NBA Elo Pre-Match scanner ✅
│   ├── unl_agent.py                   ← Nations League Every Game (paper) ✅ NEW
│   ├── soccer_line_model.py           ← Dixon-Coles fitted to sharp 1X2 + total ✅ NEW
│   ├── nba_agent.py                   ← NBA Every Game (paper) ✅ NEW 2026-10-06
│   ├── nba_model.py                   ← NBA margin/total model anchored on Pinnacle ✅ NEW
│   ├── nba_maker.py                   ← NBA maker bids: both sides, ML + main spread ✅ NEW 2026-10-25
│   ├── close_model.py                 ← forecasts where a 1X2 price will CLOSE (H-STATS-CLOSE) ✅ NEW 2026-10-10
│   ├── close_maker_agent.py           ← Close Forecast: paper maker bids on PM from that forecast ✅ NEW
│   ├── factory/v2/                    ← Factory v2, pre-match: families, CLV, power gate, locked holdout ✅ NEW 2026-10-10
│   ├── pm_prematch_flow.py            ← who moves PM's 1X2 in the 96h before KO, and are they right (H-PM-FLOW) ✅ NEW
│   ├── espn_stats.py                  ← free live stats, no key — fallback ✅ NEW
│   ├── injury_tracker.py              ← real-time player injury / suspension data ✅
│   ├── market_flow.py                 ← whale activity + smart money signals ✅
│   ├── live_tracker.py                ← rolling-window pressure signals ✅
│   ├── pressure_agent.py              ← Live Pressure Overs + drives the HT arm ✅
│   ├── ht_pressure_agent.py           ← first-half observations (s17 archived 2026-10-12, still observing) ✅
│   ├── ht_under_agent.py              ← Low Pressure HT Under 0.5, rides on those rows ✅ NEW
│   ├── fav_pressure_agent.py          ← Favourite Pressing HT (replaced s18 on 2026-10-12) ✅
│   ├── first_half_table.py            ← empirical P(goal before HT | 0-0 at m) ✅
│   ├── favourite_ht_table.py          ← empirical P(fav leads at HT | 0-0 at m) ✅
│   ├── sim/                           ← Monte Carlo match simulator ✅ NEW
│   │   ├── state.py                   ←   vectorized MatchState
│   │   ├── rates.py                   ←   λ → per-minute rates
│   │   ├── adjustments.py             ←   state-dependent rate modifiers
│   │   ├── simulator.py               ←   vectorized MC loop
│   │   ├── pricer.py                  ←   sim → market probabilities
│   │   └── calibrator.py              ←   vs analytical Poisson sanity check
│   ├── sim_demo.py                    ← sim engine demo + calibration check ✅ NEW
│   ├── sim_scanner.py                 ← Strategy 6: Sim Model Pre-Match ✅ NEW
│   ├── inplay_sim_scanner.py          ← Strategy 7: Sim Model In-Play ✅ NEW
│   ├── wallet_analyzer.py            ← Polymarket wallet analyser (FIFO + written reading) ✅ NEW
│   ├── late_goals_table.py            ← empirical late-goal fair value (no model) ✅
│   ├── priced_like_table.py           ← Game Center "priced like this" + league base rates ✅ NEW
│   ├── venues.py                      ← both exchanges, one price: fees, book gates, best-of ✅ NEW
│   ├── late_goals_observer.py         ← Over Late Goals — paper observation only ✅
│   ├── resolver.py                    ← resolves trades + calculates CLV ✅
│   ├── lab_strategy_runner.py         ← paper-trades users' saved Lab agents ✅ NEW
│   ├── tools/
│   │   └── db.py                      ← DB read/write helpers
│   └── _archive/                      ← retired research pipeline
│       ├── generator.py
│       ├── backtester.py
│       ├── critic.py
│       ├── prompts/
│       └── tools/runner.py
└── site/                              ← Next.js SaaS app ✅ LIVE (split 2026-09-06)
    ├── middleware.ts                  ← refreshes the Supabase session on page routes
    ├── app/
    │   ├── page.tsx                   ← SCOUT — the matchday board (home)
    │   ├── lab/page.tsx               ← LAB — hypothesis tester (was /test)
    │   ├── agent/page.tsx             ← AGENTS — the signed-in user's own, private
    │   ├── wallet/                    ← WALLET — analyser, now a public tab
    │   ├── login · account · pricing  ← accounts and the paid plan ✅ NEW
    │   ├── auth/callback/route.ts     ← OAuth / magic-link code exchange
    │   ├── api/me · api/stripe/{checkout,portal,webhook}
    │   ├── lib/plan.ts                ← tiers + the quota gate (server only)
    │   ├── lib/agents.ts              ← a user's agents: owner check in the SQL
    │   ├── api/agents/…               ← list · save · run/pause/archive · trades
    │   ├── lib/stripe.ts              ← inert without keys, by design
    │   ├── lib/supabaseEnv.ts         ← url + anon key, shared, with fallback
    │   ├── lib/supabaseBrowser.ts     ← client half — NEVER merge with the server half
    │   ├── lib/supabaseAuth.ts        ← server half (imports next/headers)
    │   ├── lib/useSession.ts · lib/useWatchlist.ts
    │   ├── game/[slug]/page.tsx       ← GAME CENTER — tabs: Overview · Stats · Match · Markets
    │   ├── team/[slug]/ · teams/      ← TEAM PAGES — /team/<id>-<name>, and the index ✅ NEW
    │   ├── lib/teampage.ts · teamSlug.ts ← club data (form, table vs price, next games) · URLs
    │   ├── game/[slug]/{Insights,StatsTab,MatchTab}.tsx · fmt.ts
    │   ├── api/game/context · api/game/brief   ← team form + ESPN + pressure · the AI brief
    │   ├── lib/teamform.ts            ← our DB → form, streaks with rarity, H2H, vs closing price
    │   ├── lib/espnMatch.ts           ← ESPN summary: line-ups, timeline, box score, table
    │   ├── lib/pricedLike.ts          ← "matches priced like this" (priced_like.json)
    │   ├── lib/matchbrief.ts          ← Claude brief, cached per fixture per phase
    │   ├── lib/momentum.ts · lib/matchcontext.ts · lib/teamname.ts
    │   ├── api/scout/route.ts         ← the board  ·  api/pulse → the tape's 7 numbers
    │   ├── api/game · api/backtest · api/wallet
    │   ├── lib/venues.ts              ← venue vocabulary: fees, book grade, the best-price pick
    │   ├── lib/kalshiSoccer.ts        ← Kalshi's football, swept · lib/kalshiGame.ts per market
    │   ├── lib/venueMatch.ts · venueMerge.ts · etDate.ts · teamMatch.ts · clob.ts
    │   ├── components/BoardView.tsx   ← ONE board for football and the six US sports
    │   ├── lib/scout.ts               ← Gamma sweep → fixtures + book grades
    │   ├── lib/espn.ts                ← live clock fallback where PM has none
    │   ├── lib/scoutCache.ts          ← 45s TTL + in-flight coalescing, shared
    │   ├── lib/gamecenter.ts · lib/looks.ts · lib/wallet.ts · lib/backtest.ts
    │   ├── components/AppShell.tsx    ← tape · nav · tabs · account actions · footer
    │   ├── components/icons.tsx       ← inline SVG on currentColor
    │   ├── components/EquityCurve.tsx ← the agent's record as a chart
    │   ├── layout.tsx                 ← root layout + SEO metadata
    │   └── globals.css                ← design tokens + every component layer
    ├── package.json                   ← Next.js 14.2, React 18.3, Supabase JS 2.43
    ├── tailwind.config.ts
    ├── next.config.mjs                ← redirects for the routes that moved
    ├── vercel.json
    ├── SETUP.md                       ← local dev + Vercel deployment guide
    └── .env.local                     ← Supabase URL + anon key (gitignored)
```

---

## Database (Supabase / Postgres)

Schema is live. Key tables:

| Table | Purpose |
|---|---|
| `leagues` | 22 domestic competitions loaded (Big 5 + lower divs + smaller European) |
| `seasons` | One row per league per season |
| `teams` | Canonical team identity |
| `team_aliases` | Source-specific names (FD, FBref, Betfair all differ) |
| `matches` | One row per match with result (~124k rows) |
| `match_stats` | xG, shots, corners, cards (~91k rows; 16k with xG) |
| `match_odds` | Opening + closing odds (Pinnacle, Bet365, Betfair Exchange, etc.) |
| `nba_odds` | NBA closing ML/spread/total, 2014-15→2021-22 (consensus, not Pinnacle) |
| `bt_nba` | Flattened NBA backtest features — 10,006 games ✅ |
| `research_hypotheses` | Legacy — hypothesis log from retired research pipeline |
| `backtest_runs` | Legacy — backtest results |
| `strategies` | Active trading strategies (Sharp Consensus, Poisson, ELO, DC, NBA Elo, Sim Pre-Match, Sim In-Play) |
| `paper_trades` | Every position the agent takes on Polymarket ✅ ACTIVE |
| `pm_markets` | Polymarket market metadata + snapshots |
| `agent_runs` | Log of agent invocations ✅ ACTIVE |
| `data_ingestion_log` | What was ingested, when, from where |

Connection string is in `ingest/.env` as `DATABASE_URL`.

---

## Data pipeline status

### Stage A — Football-Data.co.uk ✅ COMPLETE
- **~124,000 matches** across 22 European leagues
- 2010-11 → 2025-26 (current season live)
- Results, half-time scores, match stats, closing odds from 9 bookmakers
- **Pinnacle opening odds** (columns PSH/PSD/PSA → stored as "Pinnacle (legacy)", ~95k records)
- **Pinnacle closing odds** (columns PSCH/PSCD/PSCA → stored as "Pinnacle (closing)", ~95k records)
- **Betfair Exchange closing** (BFEX, ~13k records)
- Both Pinnacle opening + closing are present → CLV can be measured without Stage C
- Idempotent. CSVs cached to `.cache/fd/`

**To re-run or update:**
```bash
cd ingest && source .venv/bin/activate
python stage_a_football_data.py --continue-on-error
```

### Stage B — FBref xG enrichment ✅ COMPLETE
- **16,217 matches** with xG data
- Big 5 leagues (PL, La Liga, Serie A, Bundesliga, Ligue 1)
- Seasons: 2014-15 → 2024-25
- Populates `match_stats.home_xg`, `away_xg`
- HTML cached to `.cache/fbref/`

**To extend or update:**
```bash
cd ingest && source .venv/bin/activate
python stage_b_fbref_xg.py --continue-on-error
```

### Stage B (v2) — Understat xG ✅ COMPLETE
- Alternative xG source using `understatapi` library
- Replaces FBref scraper for cases where FBref rate-limits

### Stage C — Polymarket integration ✅ LIVE (PRIMARY VENUE)
Polymarket is now the **primary trading venue**. Markets feed running, paper trades
flowing into `paper_trades`, settled trades visible on the public site. Operating in
**paper-trading-only mode** for now (1u flat, immediate Twitter posts with signed
timestamps).

Tables:
- `pm_markets` — live + historical Polymarket markets
- `paper_trades` — every position the agent takes on Polymarket

### Stage C (v2) — ClubElo ratings ✅ COMPLETE
- Downloads ELO rating histories from api.clubelo.com
- Provides pre-match strength estimates for all clubs

### Stage D — The Odds API ✅ LIVE
- Fetches Pinnacle + Betfair Exchange h2h odds for active competitions
- Powers the PM-vs-Sharp Consensus strategy with live sharp prices

### Stage E — In-Play Monitor ✅ BUILT
- Polls live football matches every N minutes
- Feeds the PM-vs-Poisson In-Play strategy
- Requires `FOOTBALL_API_KEY` in `.env`

### Stage H — NBA historical closing lines ✅ COMPLETE
- **10,006 NBA games** with closing moneyline, spread and total (`nba_odds`, `bt_nba`)
- Seasons **2014-15 → 2021-22 only** — the source archive is unmaintained and
  the original host no longer serves the files, so the range cannot be extended
- Source: `github.com/flancast90/sportsbookreview-scraper` (MIT), a pre-scraped
  sportsbookreview.com archive. **Consensus close, not Pinnacle.**
- Spread/total prices are not archived → backtests assume -110 (1.909)
- No opening price → **no CLV arm for the NBA**
- ~7.4% of source rows have spread/total swapped; the loader repairs them
- Powers the NBA arm of the Hypothesis Tester (`run_backtest_nba`)

**To run:**
```bash
cd ingest && source .venv/bin/activate
python stage_h_nba_odds.py              # download (cached) + load + refresh bt_nba
python stage_h_nba_odds.py --dry-run    # parse and report, no writes
```

### Stage G — International results ✅ COMPLETE
- **8,394 matches** from Mart Jürisoo's international results dataset
- Covers: FIFA World Cup (finals + qualifiers), Euro, Nations League, Copa América, CONCACAF, AFCON, AFC Asian Cup, friendlies (2015+)
- All **48 World Cup 2026 teams** in the DC model
- Source: `github.com/martj42/international_results`
- Teams auto-created with `source='international'` aliases

**To run:**
```bash
cd ingest && source .venv/bin/activate
python stage_g_international.py                  # full run (2010+)
python stage_g_international.py --min-year 2020  # recent only
```

### Stage I — Kalshi market ingestion ✅ READ-ONLY (Phase 1)
- Second venue, **data only**. Kalshi market data + orderbooks are public — no
  API key, no account, nothing in this stage can place an order.
- Writes into the same tables as Polymarket: `pm_markets` (platform='kalshi')
  and `pm_market_snapshots`.
- Taxonomy: Series (`KXEPLGAME`) → Event (one fixture) → Market (one outcome).
  95 soccer *game* series covering ~29 competitions; ~1,070 soccer series in
  total across all market families (totals, BTTS, spreads, 1st half, correct
  score, method of victory).
- Event titles are **"Home vs Away"** — verified against ESPN (Kalshi's own
  settlement source) on 3/3 fixtures, 2026-07-22. Re-verify if titles change
  shape; this is the bug class that bit the NBA scanner.
- `match_id` is left NULL (same as Stage C — `matches` is historical, so future
  fixtures have nothing to link to). Cross-venue joins go through
  `raw_metadata->'_np'`: `{home, away, match_key, side, competition, spread}`.
- ⚠️ ~26% of markets quote a placeholder book (0.02 / 0.81 on every outcome).
  The mid is meaningless there — **filter on `_np.spread` before using a price.**
- Legacy integer-cent fields (`yes_bid`, `yes_ask`, `liquidity`) now return
  null; the live ones are the `*_dollars` / `*_fp` variants.

**To run:**
```bash
cd ingest && source .venv/bin/activate
python stage_i_kalshi.py --probe                        # inspect API shape
python stage_i_kalshi.py --dry-run                      # parse, no writes
python stage_i_kalshi.py                                # 1X2 only (default)
python stage_i_kalshi.py --families GAME,TOTAL,BTTS     # wider coverage
python stage_i_kalshi.py --series KXEPLGAME             # one competition
```

**Kalshi economics vs Polymarket** (matters before anything trades there):
- Taker fee `ceil(0.07 × C × p × (1−p))` — **40% more expensive** than PM's 0.05.
  Maker fee is 25% of that (`0.0175`).
- ⛔ **Geo:** Portugal appears on the restricted list in secondary sources.
  Unverified against the Member Agreement. Data ingestion is unaffected;
  real-money execution from PT may simply not be possible.

### Polymarket price history moved to data-api v2 (2026-10-26)

`GET clob.polymarket.com/prices-history` shuts down on **2026-10-30 00:00
UTC**. Every caller now reads `data-api.polymarket.com/v2/prices-history`
through one helper per side: `agent/pm_prices.py` and
`site/app/lib/pmHistory.ts` (`agent/nba_maker.py` carries its own, on its
branch).
- `token_id`, not `market`. `start`/`end`, with `end` **exclusive**. The
  window's terminal point is stamped at the edge (end=KO came back at
  KO+1), so the helpers clip it. `bucket_seconds` replaces `fidelity`.
  `as_of` returns the last point at or before an instant.
- A bucket's price is the price **at its start** (10/10 against 1-minute
  points), so "the last point at or before kick-off" has no lookahead.
- ⚠️ **Retention:** 1-minute ≥ 7 days, 5-minute ≥ 60, 30-minute ≥ 90, then
  only 3h / 12h buckets. On 2026-07-25 the only kick-off point was 180 min
  early. `pmResults.priceAt` refuses a price older than 30 min (Sept 20:
  207/207 priced, July 25: 0). `pm_clv_backfill` keeps the stale point and
  records its time in `pm_closing_at`.
- **The old minute history is archived** by `ingest/stage_m_archive.py`
  (run on Hetzner before the shutdown, output under
  `data/price_paths_v1/<tier>/`). Tiers: soccer 10-03→10-26, soccer July
  (World Cup), the 96h before kick-off for every Stage M token, NFL from
  2025-09, NBA from 2025-10, and soccer June→10-02. Every traded market,
  KO−96h → KO+3h (US sports +5h), only price changes kept.

### Betfair historical opening prices — PARKED
Not strictly required — Pinnacle opening odds serve as the entry price proxy and
Pinnacle closing as the CLV benchmark. Can be added later if needed.

Kalshi is also parked — build after Polymarket edge is confirmed at scale.

---

## Agent architecture ✅ BUILT

Two deterministic trading strategies + resolver. No LLM in the loop — pure math.

```
agent/run.py  (CLI entry point)
└── orchestrator.py       — runs strategies + resolver sequentially
    ├── paper_trader.py   — Strategy 1: PM-vs-Sharp Consensus (pre-match)
    ├── poisson_trader.py — Strategy 2: PM-vs-Poisson In-Play
    └── resolver.py       — resolves settled trades, calculates CLV
```

**To run:**
```bash
cd agent && source ../ingest/.venv/bin/activate
python run.py                              # one cycle: both strategies + resolver
python run.py --strategy consensus         # only pre-match scan
python run.py --strategy poisson           # only in-play scan
python run.py --cycles 5 --interval 900   # 5 cycles, 15 min apart (in-play daemon)
python run.py --dry-run                    # no DB writes

# Standalone scanners (not in run.py)
python dc_scanner.py                       # DC pre-match (cron: 8:00 UTC)
python sim_scanner.py                      # MC sim pre-match (new — runs every market type)
python inplay_sim_scanner.py               # MC sim in-play (new — same engine + live state)
python nba_scanner.py                      # NBA Elo pre-match

# Sim engine demo / calibration
python sim_demo.py                         # sanity-check sim vs analytical Poisson
```

**API keys** in `ingest/.env`:
- `THE_ODDS_API_KEY` — sharp odds from The Odds API (Pinnacle + Betfair)
- `FOOTBALL_API_KEY` — live scores for in-play strategy (optional)
- `ANTHROPIC_API_KEY` — not needed for current strategies

---

## Current pipeline state (as of 2026-05-23)

| Stage | Status |
|---|---|
| DB schema (4 migrations) | ✅ Live |
| Stage A — Football-Data match data | ✅ 124k matches, 22 leagues, 2010–2026 |
| Stage B — FBref xG | ✅ 16k matches, Big 5, 2014–2025 |
| Stage B (v2) — Understat xG | ✅ Alternative xG source |
| Stage C — Polymarket markets | ✅ Live, feeding paper trades |
| Stage C (v2) — ClubElo ratings | ✅ ELO histories loaded |
| Stage D — The Odds API (sharp) | ✅ Live Pinnacle + Betfair odds |
| Stage E — In-Play Monitor | ✅ Built (needs FOOTBALL_API_KEY) |
| Live stats — api-football | ⚠️ Primary, but quota exhausts nightly and xG has been 0% since 09-02 |
| Live stats — ESPN | ✅ Free fallback, no key (`agent/espn_stats.py`), auto-engages on refusal |
| Live clock — Polymarket | ✅ `live`/`score`/`period`/`elapsed` on the event itself; Scout's primary |
| Stage F — NBA pipeline | ✅ 15k games, Elo model, scanner |
| Stage G — International results | ✅ 8,394 matches, 48 WC teams in DC model |
| Stage I — Kalshi markets (read-only) | ✅ 930 markets / 310 fixtures / 29 competitions |
| Odds — Pinnacle opening | ✅ ~95k records ("Pinnacle (legacy)") |
| Odds — Pinnacle closing | ✅ ~95k records ("Pinnacle (closing)") |
| Odds — Betfair Exchange closing | ✅ ~13k records |
| Strategy 1 — PM-vs-Sharp Consensus | ✅ Built and running |
| Strategy 2 — PM-vs-Poisson In-Play (legacy) | ✅ Built; O/U classifier bug fixed 2026-05-23 |
| Strategy 3 — PM-vs-ELO Pre-Match | ✅ Built |
| Strategy 4 — DC Model Pre-Match | ✅ Daily cron at 8:00 UTC |
| Strategy 5 — NBA Elo Pre-Match | ✅ All PM market types (ML/spreads/totals) |
| Strategy 6 — Sim Model Pre-Match | ✅ NEW — MC sim, 15 market keys (HT/FT/totals/BTTS/handicaps) |
| Strategy 7 — Sim Model In-Play | ✅ NEW — same MC sim from in-play state |
| Over Late Goals — observation | 🔬 Paper only, no orders. Fair value known, PM side unmeasured |
| Live Pressure Overs (strategy 16) | 🔬 Paper only — the only agent still running. **obs_version 4** (book gates, db/037) |
| Live Pressure HT Over 0.5 (strategy 17) | 🗄️ Archived 2026-10-12 (308 bets, −11.0% net, failed its gate). Still observes: the Under arm reads its rows |
| Low Pressure HT Under 0.5 | 🔬 Paper only, first-half Under in quiet games, on s17's rows. db/076 |
| Live Pressure Favourite HT (strategy 18) | 🗄️ Archived 2026-10-12 (154 bets, −11.4% net). Replaced by Favourite Pressing HT |
| Favourite Pressing HT | 🔬 Paper only, favourite ahead at HT on its own pressure for the minute. **obs_version 5**, db/075 |
| Monte Carlo sim engine | ✅ Vectorized, 50k sims in <600ms; passes Poisson sanity |
| InjuryTracker + MarketFlow | ✅ Real-time injury / whale-money signals |
| Resolver | ✅ Settles trades + calculates CLV |
| Public website | ✅ SaaS app at [nopredictions.com](https://nopredictions.com) — Scout · Lab · Agent · Wallet |
| Both venues on every board + the Game Center | ✅ NEW — one `BoardView`, cheaper exchange marked net of fees |
| s16 / s17 buy at the cheaper exchange | ✅ NEW — obs_version 6 / 7, db/055, `H-BEST-VENUE` |
| Git repo | ✅ Remote: github.com/davidhmsilva/nopredictions |
| X / Twitter launch | ⏳ Pending first edge results |

---

## Over Late Goals — observation phase (no money)

Thesis: at minute 70-88, in a match the market expected goals from, PM's live over
line may be too cheap. Fair value comes from `goal_events` (Understat, minute-level,
16,479 clean matches) — **not** from the MC sim, which puts 49.5% of goals in the
first half against 44.1% real and so underprices late overs by construction.

What the data already settles:
- Conditional on the goals scored so far, the **pre-match total still predicts a late
  goal**: 1 goal at 75' → 44.9% (2.23) in the lowest pre-match bucket vs 53.0% (1.89)
  in the highest. n=4,444, CIs disjoint. This is the filter to key on.
- **League identity is the weak axis** — 4.5pp across the Big 5 with overlapping CIs,
  against 14pp for the pre-match total. Public "late-goal league" tables run on n=5-11
  games per league and are noise.
- **Cash-out on the first goal loses; leverage does not.** Backtested on 1,559 real
  matches at 1 goal / 75': selling on the first goal is worse than holding the same
  line at every assumed bias, because you sell back into the same mispricing you
  bought and pay fee + spread twice to do it. But *holding* the two-goals-away line
  is a genuinely different bet — if PM misprices the goal rate the error compounds,
  and Over 2.5 held beats Over 1.5 held above ~10% rate error (24.9% vs 12.9% at 20%).
  Which line is right depends on the FORM of PM's error, which is still unknown, so
  the observer records BOTH lines every poll (`goals_needed` 1 and 2). `would_enter`
  stays on the one-more-goal line until the shape of that error is measured.
- **Football is underdispersed vs Poisson late on**, increasingly so: empirical
  P(>=2 more) is 0.90x the Poisson value at 68' and only 0.63x by 86'. Two goals need
  time between them; Poisson does not require that. So never extrapolate the two-goal
  line from the one-goal line — the table carries a measured `p2`. It also means any
  Poisson-ish pricer (plausibly PM's, certainly our MC sim) *overprices* the leveraged
  line late, which would run the compounding-edge argument in reverse.
  Check with `python late_goals_table.py --calibration`.

What is NOT known: whether PM actually misprices it. `pm_ticks` only starts 2026-07-21,
so there is no history to mine. `late_goal_observations` (db/029) accumulates it.

```bash
cd agent && source ../ingest/.venv/bin/activate
python late_goals_table.py                 # rebuild the fair-value table
python late_goals_observer.py --once       # single cycle
python late_goals_observer.py              # forever, 60s
python late_goals_observer.py --settle     # backfill outcomes
python late_goals_observer.py --report     # what has been collected
```

Runs 24/7 via `late_goals_daemon.sh` (cron `0 * * * *`, `--settle` at `40 */2 * * *`).
The wrapper holds an atomic `mkdir` lock on `/tmp/nopredictions_late_goals.lock`:
guarding on the observer process alone did NOT hold, because the wrapper sleeps 30s
between restarts and a cron firing inside that window stacked a second forever-loop
(three observers found live 2026-08-04). Entry universe = displayed pre-match
over-2.5 price of **1.80 or shorter**, which is `pre_over25 >= 0.534` de-vigged —
*not* 1/1.80 = 0.5556, see the calibration note in the source.

⚠️ **`obs_version = 1` (2026-07-22 → 08-04, 73k rows) is unusable — do not analyse it.**
Two defects, both fixed in db/030 + the observer on 2026-08-04:
- **Clock.** `game_minute` came from PM's listed start time with nothing checking it.
  On smaller-league fixtures that time runs ~30 min ahead of the real kick-off, so
  recording stopped around real minute 60: on 26 settled fixtures the true full-time
  total was 2.65 against 1.69 at our "minute 90" — **0.96 goals arrived after we
  stopped watching.** The fair-value lookup then got a minute far later than reality,
  which is the whole reason PM sat above our fair on 4,862 of 4,916 eligible polls.
  That 99% "no edge" reading measured our clock, not a price.
- **Score.** `infer_goals()` reads Gamma's `outcomePrices`, which lag the CLOB. Where
  api-football could referee, the ladder was wrong on **29% of polls** (305 of 1,048),
  under-reading the score in 181. The existing cross-check hides this — a disagreement
  downgrades the row to `certain=false`, so the survivors agree 743/743 by construction.

v2 gates every entry on `clock_verified` (api-football's elapsed minute, or a
quota-free kick-off detection from the ladder's first movement) **and**
`book_confirmed` (the CLOB agrees with Gamma on both rungs pinning the score).
Settlement also refuses to label a token that never resolved — 13% finish mid-book,
where `last >= 0.5` is a coin flip biased by the price, not an outcome.

Verdict gate: n>=200 settled observations at `obs_version >= 2` with a certain score
AND a yield CI clear of zero after the taker fee. Nothing below that is a result.
The v1 rate was 9 entries in 13 days, so at that pace the gate is ~9 months away —
expect to have to widen the universe before it is reachable.

## Live Pressure HT Over 0.5 — first-half arm (paper, 2026-08-19)

🗄️ **Archived 2026-10-12.** It passed its n ≥ 200 gate and failed it: 308 bets,
−11.0% net, CI[−22,+0]. The arm still observes, but `strategy_id()` returns
None for a retired strategy, so it buys nothing. Its rows feed
[Low Pressure HT Under 0.5](#low-pressure-ht-under-05--the-other-side-of-the-same-rows-paper-2026-10-12).
This section is its history.

Same signal as Live Pressure Overs, one market over. The rule: a fixture is still
**0-0**, the clock has passed **15 minutes**, and those first 15 minutes were
played at **high pressure** → buy PM **"1st Half O/U 0.5"** (over), 1u, paper —
**and never at less than 1.75** (obs_version 4). Pressure and price are two
separate events: a fixture that presses at a shorter price is **armed** and
monitored, and enters on the first later poll where the price has arrived and
the book is still clean.
Strategy id **17**, hypothesis **H-PRESSURE-1H**, table `ht_pressure_observations`
(db/033), public view `v_ht_pressure_trades`.

```bash
cd agent && source ../ingest/.venv/bin/activate
python first_half_table.py            # rebuild the empirical baseline
python ht_pressure_agent.py --once --dry-run
python ht_pressure_agent.py --report  # entries, skip reasons, pressure buckets
```

**It runs inside `pressure_agent.py`, not as its own daemon.** Both arms price the
same api-football poll; a second process would double the live calls and split the
stats budget, and that budget is what once mislabelled 36,917 rows as "no
coverage". The existing crontab needs no new line — `pressure_daemon.sh` drives
both arms and `--settle` settles both.

What is measured, and what is a guess:

- **Fair value** — `first_half_table.py`: P(goal before HT | 0-0 at minute m,
  pre-match total bucket), from `goal_events` for the STATE and the half-time
  score in `matches` for the OUTCOME. Understat's minute folds first-half stoppage
  into the neighbouring minutes and disagrees with the half-time score on 1.4% of
  matches, and a 45+2 goal is exactly what this market pays on — so the outcome
  never comes from `goal_events`. Clean universe (count(goal_events) == final
  score), n ≈ 1,400-4,800 per cell. The pre-match total survives into the 0-0
  state: **at 15', lo bucket 49.6% (2.02) vs hi bucket 64.5% (1.55)**.
- **Pressure** — the danger index on the shared 0-100 axis
  (`live_tracker.danger_index`, a module-level function). Since **obs_version 3**
  it is re-read at EVERY poll rather than frozen at 15-18': cumulative-scaled up
  to 18', the **rolling 15-minute window** after that
  (`ht_pressure_agent.current_pressure`, shared by both first-half arms). A
  fixture with no window baseline still gets no reading and no entry. The frozen
  15-18' number is still written to `opening_pressure` on every row as the
  CONTROL — see [Unfreezing the reading](#unfreezing-the-reading--obs_version-3-2026-09-05).
- **MIN_PRESSURE = 25** — calibrated to FREQUENCY, not profitability. Recomputing
  this index on 165 real fixtures that already have a 15-18' stats row gives
  median 11, p75 16, p90 23, p95 26, p99 43. The sibling's 45 would fire on
  **0.6%** of openings, i.e. about once a month. 25 ≈ the top decile.
- **⚠️ xG is 40% of the index and api-football supplies it on only ~half the
  fixtures it covers.** A fixture without xG reads far quieter than it played, so
  it effectively cannot clear the bar. Recorded per row as `has_xg` — a control
  for the fit, not a silent difference between two rows that look identical.

⚠️ **This starts from behind, on purpose.** PM's price on this exact market sat
**ABOVE** the realised frequency at every minute tested from 5' to 40' (n=236
fixtures reconstructed from the CLOB, ~4pp, CI crossing zero). The generic over is
rich; the pressure filter has to beat ~4pp + fee + spread before it is worth
anything. Liquidity is micro too — $938 seen on this line against $32,718 on the
same fixture's full-match O/U 2.5 — hence `MIN_DEPTH_USD = 25`. Expect the book,
not the signal, to be the binding constraint; `--report` breaks entries down by
skip reason for exactly that question.

Verdict gate: n >= 200 settled entries AND a yield CI clear of zero after the
taker fee AND the pressure arm beating the base arm recorded on the same rows.

⚠️ **`obs_version 2` since 2026-08-31** — adds `MAX_SPREAD = 0.06` and a
two-sided-book requirement; the $25 depth floor is unchanged because depth is
non-monotone on this book. Never pool v1 and v2 entries. And the aggregation
question this arm's mean raises is now closed: no combination of the two danger
indices beats minute + pre-match total (db/037, `H-PRESSURE-1H-AGG`). See
[The 100-game review](#the-100-game-review--book-quality-not-pressure-2026-08-3031).
⚠️ **`obs_version 3` since 2026-09-05** — the reading is no longer frozen and the
entry window runs to 40'. Same thresholds, same book gates.
⚠️ **`obs_version 4` since 2026-09-06** — `MIN_ODDS = 1.75`, with the pressure
gate latched. See [The 1.75 floor](#the-175-floor--a-price-gate-that-is-mostly-a-clock-gate-2026-09-06).
⚠️ **`obs_version 5` since 2026-09-06** — the pressure gate is **re-applied at
the moment of entry**. v4 entered on `(pressing or armed)`, so a fixture that
cleared the gate once could be bought minutes later purely because the price had
walked out, with the match already quiet. Measured on v4's own 11 entries: 9
were `live` (pressure 23.1 at entry) and **2 were `armed` with the reading
collapsed below the gate** — Henan v Chengdu armed at 26' on 19.6 and entered at
34' on **12.7**; Cracovia v Gornik armed at 15' on 21.3, in at 18' on **14.0**.
Arming survives and still holds a fixture under watch while the book walks out;
what it no longer does is stand in for a reading. An armed fixture whose price
arrived but whose pressure has gone gets its own skip reason, so the population
v5 gives up stays countable.

---

## Live Pressure Favourite HT — third arm (paper, 2026-08-19)

🗄️ **Archived 2026-10-12** and replaced by
[Favourite Pressing HT](#favourite-pressing-ht--the-favourites-own-pressure-for-the-minute-paper-2026-10-12).
This section is its history.

Buy the pre-match favourite to be **ahead at half time**, but only once it has
shown it is living up to the price. Strategy id **18**, hypothesis
`H-PRESSURE-FAV`, table `fav_ht_observations` (db/034), view `v_fav_ht_trades`.

The rule: clear pre-match favourite (de-vigged PM 1X2 **>= 0.50**, captured
**before kickoff**), still **0-0**, minute **15-40**, and over the last 15
minutes of play the favourite both **pressed hard** (own index >= 19) and
**out-pressed the underdog** (gap >= 20). Then buy PM's
`"<Favourite> leading at halftime?"`, 1u, paper.

```bash
cd agent && source ../ingest/.venv/bin/activate
python favourite_ht_table.py           # rebuild the empirical baseline
python fav_pressure_agent.py --once --dry-run
python fav_pressure_agent.py --report
```

Runs inside `pressure_agent.py` like the other two arms — same poll, same stats
budget, no new cron line.

**Why the dominance term is the whole strategy.** The favourite's strength is
already in the price by construction, so backing favourites is not an edge. The
candidate signal is the joint event — favourite, visibly on top, and still level —
where two of the three inputs are public and instant and the third arrives on a
slower feed. `edge_base_pp` (price vs the plain empirical table) is recorded on
every row as the null: if the dominance arm does not beat it, this is just
favourite-backing with extra steps.

**What is actually being bought.** "Leading at halftime" resolves NO on every
half-time draw, which is the modal outcome from 0-0 at 15' (43-57%). Fair value
runs **2.11** (strong away favourite) to **4.26** (weak home favourite) — a
value-priced bet on a 30-minute window, not a favourite-backing engine.

Empirical table (`favourite_ht_table.py`), same universe convention as the other
two, state from `goal_events`, outcome from the half-time score, favourite from
vig-free Pinnacle 1X2 opening:

| 0-0 at 15' | P(win) < 0.45 | >= 0.65 |
|---|---|---|
| favourite home | 23.5% (4.26) | 45.3% (2.21) |
| favourite away | 25.7% (3.90) | 47.3% (2.11) |

n ≈ 270-2,500 per cell. Venue is kept as its own dimension and never pooled away.

⚠️ **Side errors here invert the bet, they do not blunt it.** So: the favourite is
read from PM's pre-kickoff 1X2 swept across the WHOLE listed universe (not when
the match goes live — by minute 15 that book has been drifting for a quarter of an
hour); team names are resolved against **api-football's** home/away with the
alias-aware scorer, never against PM's title order; ambiguity fails closed; and
the "<team> leading at halftime?" market is resolved independently by the same
rule, so the team measured and the market bought have to agree.

Thresholds are calibrated to FREQUENCY on the 165 fixtures with a real 15-18'
stats row — per-side danger p50 11 / p75 19 / p90 29, gap p50 12 / p75 18 / p90 28
— never to an outcome. Verdict gate: n >= 200 settled entries, yield CI clear of
zero after the fee, AND the dominance arm beating the plain-favourite arm.

⚠️ **`obs_version 2` since 2026-08-31** — adds `MAX_SPREAD = 0.03` (this book
breaks at 3pp, NOT the 6pp used on the sibling arms) and a two-sided-book
requirement; the $25 depth floor is unchanged. Never pool v1 and v2 entries.
⚠️ **`obs_version 3` since 2026-09-05** — the reading is no longer frozen and the
entry window runs to 40'. Same thresholds, same book gates.
⚠️ And the number no gate fixes: across 635 fixtures this market's ask sits
**8.49pp above the realised rate, CI[−11.94,−5.04]**. See
[The 100-game review](#the-100-game-review--book-quality-not-pressure-2026-08-3031).

---

## Favourite Pressing HT — the favourite's own pressure for the minute (paper, 2026-10-12)

It replaces strategy 18, by the operator's decision, with rules he confirmed.
Same daemon, same table (`fav_ht_observations`, **obs_version 5**), same
market. Hypothesis `H-FAV-PRESS-REL`, migration db/075.

**The rule.** Buy "<favourite> leading at halftime?" Yes **at the ask**, 1u,
paper, once per fixture, at the first poll where all of these hold:
- the pre-kickoff favourite is ≥ 0.50;
- the score is 0-0, between 15' and 40';
- the favourite's own `fav_pressure_now` is at least the frozen bar for its
  minute (`FAV_PRESS_BAR`): 15-19' **25.6** · 20-24' **29.3** · 25-29' **26.2**
  · 30-34' **27.3** · 35-40' **26.9**;
- the book is clean, as in s18 (spread ≤ 3pp, two-sided, ≥ $25 ask, ask ≤ 0.85).

There is **no dominance term and no odds filter.** It settles on Polymarket's
resolution.

**Why strategy 18 went.** Against the price, the underdog's pressure also
raised the chance the favourite led at the break. Its coefficient was +0.61
per percentile, beside +0.69 for the favourite's own. So dominance (favourite
minus underdog) cancelled the signal: 117 clean-book entries under that gate
made −8.4%, and the live record was 154 bets at −11.4% net.

**What separated** the favourite's own pressure, relative to its minute
(359 clean-book fixtures, one bet each):
- top third **+6.8%**, bottom third **−24.0%**;
- a difference of **+30.8pp CI[+4,+60]**, the same in both halves of the
  period, both obs_version groups, and home and away.

⚠️ **The level is not established:** +6.8% CI[−13,+28], and +1.4% on the
v3-v4 axis alone. The bar is the 2/3 quantile on clean-book v3-v4 rows, frozen
on 2026-10-12. **Never refit it to later rows**, because that turns the forward
test back into a backtest. It fires on about 2.3 fixtures a day on ESPN-era
rows. 91 groups were scanned to find it, which is why only rows from v5 on
count.

Three sub-rules are **registered, not traded**:
- **`-A`, favourite 50-60%:** a subset of the strategy's own trades, so it
  is read straight off its record.
- **`-B`, odds 4.00+, and `-C`, 30-34':** both enter later than the
  strategy does, so they are read off the observation rows. 64 of B's 82
  fixtures are also in C.

On shuffled outcomes, the best of the 13 cuts reached +27% one time in seven.

**Verdict:**
- **Primary:** the top third beats the bottom third on forward observation
  rows, CI clear of zero. That needs about 200 fixtures a side, roughly 3-4
  months.
- **Money:** net yield CI clear of zero after the fee, which needs thousands of
  bets.

`--report` prints one paper line per strategy, so the archived s18 record never
pools with this one. `strategy_id()` refuses a retired strategy.

---

## Favourite Swing — ticks and a control arm (db/078, 2026-10-20)

`agent/fav_swing_agent.py` (H-FAV-SWING, db/061, the user's rule of 2026-09-29):
buy a 1.30-1.50 kick-off favourite that presses while level, sell 5 minutes
after the first goal (a further goal does not restart the clock), hold to
the end if none. Runs inside `pressure_agent.py`.

At 18 settled positions (10-09 → 10-18): **−2.32u, ROI −13%**. When a goal came
after entry the favourite scored it 11 times in 13 (+0.20u each); the loss is the
4 positions with no goal or a late equaliser held to a draw (−1u each). n=18
answers nothing yet.

**Instrumentation only — the rule did not change (still obs_version 2).**
- `fav_swing_ticks`: the held token's book on **every poll** while a position is
  open (up to 3h after entry), including polls where the fixture is missing from
  the feed (`minute` NULL). A one-sided book is kept with the empty side NULL.
  Before this the price was read only at entry and sale, so a time stop or a
  faster exit could not be replayed. The exit still reads only a two-sided book,
  exactly as `_fetch_book` did.
- `fav_swing_positions.arm`: `'pressure'` is the rule; `'control'` is the same
  rule **without the pressure gate** (same band, level score, 5-75', book gates,
  goal clock and exit), bought at the first poll that clears them. Shadow: no
  paper trade. Its pressure reading is recorded when there are stats, so the gate
  can be re-applied to control rows at any threshold. **Never pool the arms.**
  A control-only fixture whose book fails is re-read at most every 120s.

```bash
cd agent && source ../ingest/.venv/bin/activate
python fav_swing_agent.py --report     # per arm, plus tick counts
python -m pytest tests/test_fav_swing_agent.py -q
```

⚠️ A restart of the pressure daemon is required for any of it to apply.

---

## Two bugs that produced zero entries — fixed 2026-08-20

Both first-half agents ran a full day and entered nothing. Neither cause was the
funnel; both were defects in the measurement layer, found by tracing one fixture
poll by poll.

**1. Stats vanished on 2 polls out of 3.** Every poll builds a NEW `StatSnapshot`
and only the fixtures that win a paid call get theirs filled — with `ENRICH_TTL_S`
at 180s against a 60s cycle, that is one poll in three. Nothing carried the last
known values forward, so a match measured at 15' reported shots 0-0 and no
pressure at all at 16' and 17':

```
15'  stats=True   shots=4/0  press=15.6
16'  stats=False  shots=0/0  press=None   <- "within TTL, using last fetch"
17'  stats=False  shots=0/0  press=None
18'  stats=True   shots=4/0  press=13.8
```

The first-half arms freeze their reading inside a four-minute window, so this
alone could lose a fixture entirely. The full-match arm was hit too — its window
deltas computed `max(0, 0 - 5) = 0`. Fixed with `_carry_stats_forward`: a snapshot
is now the last known state of the match, carrying `stats_minute` so consumers
know how old it is. Rate scaling divides by that, not by the poll's minute.
**Rows with stats went from 2.3% to 70%.**

**2. The uncovered-league blacklist was a latch.** Three empty responses
blacklisted a competition for the life of the process — which runs for weeks —
and the dict was never cleared. On 2026-08-20 it had **MLS** marked uncovered
while api-football was serving 5 shots to 8 for the very fixtures we refused to
ask about; restarting the process was the only cure. Now coverage is read from
the API's own `coverage.fixtures.statistics_fixtures` (one cached call per
competition), a league it confirms as covered is never struck on empty responses,
and the strike heuristic only applies when the API would not answer — with a 2h
expiry.

**Thresholds lowered 2026-08-20, by decision not by fit.** `MIN_PRESSURE` 25 → 19
on the first-half arm (top decile → top quartile: 11.0% of openings cleared 25,
26.5% clear 19, ≈2.4x the entries) and `MIN_FAV_PRESSURE` 30 → 19 on the favourite
arm. ⚠️ On the favourite arm that leaves `MIN_DOMINANCE = 20` doing all the work —
a side scoring 19 with a 20-point gap is arithmetically impossible — so its
candidate rate moves 19.3% → 34.8% by retiring the side term rather than by any
view of how dominant a favourite should look. Both hypotheses in db/033 and db/034
are written about the STRONG claim; `opening_pressure` is on every row so
"separates at 25 but not at 19" stays answerable from the data.

⚠️ **The fixes were necessary but are not sufficient.** On the 12 PM-listed
fixtures that did get a 15-18' reading yesterday, the highest opening pressure was
**22.3 against a gate of 25** — nothing would have entered anyway. Expect entries
every few days, not daily, until either the measurable pool grows (the fixes
should roughly triple it) or the threshold moves, which is a decision about what
"high pressure" means, not a bug fix.

---

## The 100-game review — book quality, not pressure (2026-08-30/31)

Strategy 16 reached exactly 100 entries (88 distinct fixtures; 12 matches entered
twice on different lines). **Yield −2.07% gross, ≈−4.6% after the fee, CI
[−22.4, +18.2].** That interval is ±20pp against a 2-4pp target, so the
settlement arm cannot answer anything and was set aside — the readings below all
come from the calibration arm (`real − ask`, one row per fixture/minute/score,
CIs clustered by fixture), which has two orders of magnitude more power.

**The pressure gate selects nothing. This is the test the three arms exist to
run**, and the control wins. `real − fair_base` by pressure quintile at 75-88':
**+4.82 / +10.82 / +13.84 / +9.61 / +7.29pp** — non-monotone, peaking in the
MIDDLE. On clean books `press>=45` gives **+2.35pp** against **+5.28pp** for
`press<45`: the gate throws away the better rows. The +5.8pp that entries show
against the table is not the signal — it is a uniform table bias present at
pressure zero (see below).

Same answer on the first-half arm, tested separately (db/037, `H-PRESSURE-1H-AGG`,
n=338 fixtures, control = minute + pre-match total, out-of-sample 5-fold CV,
paired Δ log-loss, bootstrap CI): **mean +0.00380 CI[+0.00278,+0.00498]** (worse
than the control), **max +0.00265 CI[−0.00218,+0.00750]** (indistinguishable from
zero). Terciles flat within ±9pp. And **`sum` = 2 × `mean`** is a monotone
rescale, so that half of the mean-vs-sum question was never a real choice.
⚠️ `MIN_PRESSURE` was left in place on all three arms anyway: removing it is a
decision about what these strategies ARE, not a bug fix.

**`late_goals_table` runs ~6pp low at every minute** — `real − fair_base` =
+5.68 / +5.98 / +5.98 / +6.19pp across 70-74 / 75-79 / 80-84 / 85-89, CIs clear
of zero, 470 fixtures. Uniform, so not noise. Every recorded `edge_base_pp` is
inflated until it is refitted, and `PRESSURE_NEUTRAL = 22.0` has the same problem
(measured on the pre-v3 axis, never re-measured after the no-xG renormalisation).

**What was actually shipped: gates on the BOOK, measured per market.**

| `real − ask` by spread | s16 (n=6,449/494fx) | s17 (n=3,420/552fx) | s18 (n=4,654/635fx) |
|---|---|---|---|
| 0-3pp | +3.64 | +0.41 | −1.83 CI[−5.6,+2.0] |
| 3-6pp | +0.92 | −0.77 | −6.97 CI[−11.3,−2.7] |
| 6-10pp | −4.26 | −6.01 CI[−11.0,−1.0] | −7.88 CI[−13.6,−2.1] |
| 20pp+ | −38.38 CI[−44.3,−32.5] | −38.93 | −43.86 |
| **shipped `MAX_SPREAD`** | **6pp** | **6pp** | **3pp** |

The 20pp+ bucket is not a market: on s16 that is 430 rows / 221 fixtures quoting
an ask near 0.90 that resolves at 0.529 — a lone sell order parked far from any
bid. **`MAX_ASK` cannot catch these; the defect is the empty ladder, not the
price level.** Thresholds are deliberately NOT copied between arms — s18 breaks
at 3pp, where 0-3pp is its only bucket whose CI still contains zero.

🔑 **The spread is the tell, not the depth.** CA Mineiro vs EC Vitória,
2026-08-29 at 15': the 1st Half O/U 0.5 book quoted **bid 0.55 / ask 0.99 on
$30,117 of depth** and traded at 0.56 two minutes later. Every depth floor passes
that quote. Depth was raised only on **s16 ($50 → $1000**, monotone: $0-200
−4.72 · $200-1000 −0.49 · $1000-5000 +3.63 · $5000+ +4.61); on s17/s18 it comes
out non-monotone and the $25 floor is unchanged.

**What the gate buys.** The apparent "PM's late over is expensive" reading
(−5.11pp at 81-83', −6.02pp at 84-86', CIs clear of zero) is ENTIRELY an artefact
of those books. On a clean book the ask is fair to slightly cheap at every minute:
+2.13 / +2.86 / +4.66 / +2.98 / +3.92pp across 70-74 / 75-78 / 79-82 / 83-86 /
87-89. It removes a measured bleed; it does not find an edge — every one of those
positives still has a CI crossing zero, and deep/tight books belong to the larger
competitions, a confound that is not controlled.

⚠️ **The in-sample splits below are NOT a result** — the thresholds were fitted on
the same rows. They are why the gate is worth forward-testing, nothing more.
Pre-registered as `H-PRESSURE-BOOK` (db/037), forward-only, primary test on all
observation rows carrying a book rather than on entries.

```
s16   85 -> 56 entries    -0.86% -> +5.31%   (dropped: -12.41%)   <- CORRUPTED, see below
s17   46 -> 34 entries    -9.41% -> -0.62%   (dropped: -33.95%)
s18   31 -> 20 entries   -14.22% -> +5.63%   (dropped: -45.16%)
```

⚠️ **The s16 line above was computed on three fabricated wins** (db/038, fixed
2026-08-31). Repaired and re-run on all 108 settled entries: **all −2.93%, gate
pass n=76 +1.03%, gate drop n=32 −12.33%**. The gate still separates; the level
does not survive. s17 and s18 were never affected.

⚠️ **Strategy 18's market is expensive outright**, and no gate fixes that: across
all 635 fixtures its ask sits **8.49pp above the realised rate, CI[−11.94,−5.04]**.
Even the tightest bucket is −1.83pp. The dominance signal has to beat that first.

⚠️ `payout_units` is GROSS — the ~1.18pp average fee (≈2.5% of stake) is not
deducted anywhere in `--report`.

---

## Strategy 16 settled off its own tape, not the score — fixed 2026-08-31

Found from a single user report: *Aberdeen vs Rangers, Over 1.5 — this result is
wrong.* It was. The match finished **0-1** (Shankland 69', the only goal), so
Over 1.5 lost; pt#5827 was booked **won** at 4.348.

`settle()` took `final_goals = max(g for _, g in obs)` — the highest goal total
our own poll tape ever recorded for the fixture. **A maximum over a noisy feed is
not a final score.** api-football's live score flaps: this fixture read 0-1 to
82', **1-1 for three polls at 83-85'**, then 0-1 again to full time. The max
returned 2 and the over was paid.

🔑 **The error is one-sided by construction.** A flap can only push a maximum UP,
so every score-feed glitch lands as a fabricated WIN on an over and never as a
fabricated loss. Any yield read off these rows is biased high — which is exactly
the direction that makes a strategy look worth keeping.

Measured blast radius, all 108 settled s16 entries re-checked against
api-football's full-time score:

| | rows | fixtures |
|---|---|---|
| tape final TOO HIGH (phantom goal) | 9,388 | 216 |
| tape final TOO LOW (tape stopped early) | 14,307 | 304 |
| `goal_before_ft` flipped true→false | 6,652 | — |
| `goal_before_ft` flipped false→true | 6,143 | — |
| **paper trades flipped won→lost** | **3** | pt#5525, pt#5780, pt#5827 |

**23,695 of 248,602 settled observation rows (9.5%) carried the wrong outcome** —
and that is the calibration arm the whole 100-game review runs on. The "too low"
half is the uptime problem wearing a different hat: the tape stops when the Mac
sleeps, so its maximum under-reads. All repaired against the API.

**s17 and s18 were thought unaffected** because both ask api-football first. They
were not: the tape fallback and s17's events count were both wrong. See
[s17/s18 settled off the tape](#s17s18-settled-off-the-tape-and-off-an-empty-events-list--fixed-2026-09-13).

Fixed in `pressure_agent.py`: `_final_goals_api()` (batched `/fixtures?ids=`, 20
per call, returns a total only for FT/AET/PEN — a missing key means "not
settleable", never "0 goals"); the tape maximum survives only as a fallback for
fixtures the API will not answer; `goals_at_plus_10` is discarded when the tape
claims more goals than the match ever had; and the paper trade now settles on
**`final_goals > target_line`** — the line the token was actually bought on —
rather than "the score moved off what we read at entry", because where the tape
was wrong at entry the LINE is wrong too. `final_goals_source` on every row.

## s17/s18 settled off the tape AND off an empty events list — fixed 2026-09-13

Found from one paper trade: s18 pt#5977, Dunkerque v Saint-Étienne. The
favourite led **0-1 at half time (43')**, which api-football and ESPN both
confirm, and the trade was booked **lost**. The same shape as db/038: a
settlement that trusted something other than the half-time score.

1. **The tape fallback (both arms).** When the API did not answer, settle read
   our own poll tape. api-football holds `minute` at **45 through the break and
   into the second half**, so the tape carries dozens of "45'" rows, first-half
   flaps and second-half goals under the same label. s18's `max(near_ht,
   key=minute)` returned the first of them, a 0-0 flap one minute after the goal.
   s17's "tape reached 43', so 0 goals" fails the same way. **239 s18 rows over
   10 fixtures and 428 s17 rows over 12 fixtures had the wrong outcome.** That
   includes pt#5914 (Moreirense v Benfica) and pt#5977, both booked lost when
   they had won.
2. **s17's API path read an empty list as "no goal".** Its outcome was the
   `/fixtures/events` goal count. Leagues without event coverage return `[]`,
   and so does every ESPN (negative) id, which was being sent to api-football.
   Both were booked as **0 goals under source `'api'`**: **11,426 rows over 278
   fixtures** disagreed with `score.halftime`, 91% of them "no goal" where there
   was one. No s17 entry was affected; the calibration arm was.

Fixed in both `settle()` functions (⚠️ superseded on 2026-10-11 for every row
with a Polymarket market, see the next section):
- The outcome comes **only** from `score.halftime`, via
  `fav_pressure_agent._halftime_scores` (batched, status-gated, never sends
  ESPN ids). `_first_half_goals_api` now only supplies the minute shown on the
  site.
- **No tape fallback.** An unanswered fixture waits for the next run. Past
  `SETTLE_API_MAX_AGE_H`, a row with no trade is closed with **no outcome**
  (`'no_api'`), so it costs no call on the next run. A traded fixture keeps
  being asked.

Repaired, with the before-state in `reports/ht_settlement_repair_2026-09-13.json`:
s18 622 rows / 260 flips, s17 12,413 rows / 11,854 flips, all tagged
`'api_repair'`. The s17 ESPN-id rows: 32 verified on ESPN (`'espn_repair'`), 74
unverifiable and left with no outcome (`'no_api'`). pt#5914 and pt#5977 → won.
⚠️ On the API path only rows whose **outcome** was wrong were repaired. s17
`'api'` rows where the events count differs from the half-time score but the
outcome agrees still carry the events count in `ht_goals`.

## s17/s18 settle on Polymarket's resolution — fixed 2026-10-11

From 2026-09-14 every s17/s18 entry was on an ESPN fixture (negative id),
because the api-football key refuses. `_halftime_scores` never sends ESPN ids,
so **neither `settle()` settled a single one of them.** 196 trades were
resolved by hand in batches, and the observation rows were closed as `no_api`,
so the calibration arm had no outcomes from 09-14. One hand resolution was
wrong: **pt#6081, Gent v Standard, booked won.** Our tape read 1-0 at 46', but
it was 1-1 at the break (equaliser at 45+3'), and Polymarket resolved No. On
10-11, 57 trades were open and nothing would ever have closed them.

🔑 **The market we bought is the settlement.** Its CLOB `winner` flag is what
pays, needs no key, and exists for every row with a book. It was checked
against `score.halftime` before the switch: 0 disagreements over 1,148 s17 and
1,271 s18 fixtures.
- A row with a market settles **only** on that market's resolution, and so
  does its trade (`ht_source` / `goal_minute_source = 'pm'`). `score.halftime`
  is asked only for fixtures Polymarket never listed, which means research rows.
- The s17 token is the Over, so `ht_goals` is 0 when it did not pay and NULL
  when it did: the market does not say how many goals came.
- **s18 is keyed on (fixture, side), not the fixture.** With no pre-kickoff
  favourite the side is re-read live and can flip mid-half, and each row
  carries the market of its own favourite. 26 fixtures had two.
- A Kalshi-bought s17 trade (obs_version 7) is paid on Polymarket's resolution
  of the same question.
- ⚠️ **A 429 is not "unresolved".** At 4 workers the CLOB refused 121 of 400
  requests, and the first version read those as unresolved, which would have
  closed stale rows with no outcome. `_pm_verdicts` now runs 2 workers with
  backoff and returns three states: resolved, read and unresolved, and not
  read. Only "read and unresolved" may close a stale untraded row (`no_pm`). A
  50-50 is never read as a result.

```bash
cd agent && source ../ingest/.venv/bin/activate
python ht_pressure_agent.py --backfill-pm --dry-run    # counts, nothing written
python fav_pressure_agent.py --backfill-pm             # writes reports/pm_settle_repair_<date>_s18.json
```

Repaired on 2026-10-11, tagged `'pm_repair'`, with the before-state in
`reports/pm_settle_repair_2026-10-11_s17.json` / `_s18.json`:
- s17: 15,879 closed rows filled. 40 open trades settled.
- s18: 17,156 closed rows filled. 15 open trades settled, and pt#6081 moved
  won → lost (its `resolved_at` was kept).
- Two trades whose markets were not yet resolved stay open for the normal
  settle.
- Rows that already carried an outcome were not touched.

## s16 rows settled before the whistle, and never again — fixed 2026-09-14

Found through the weekend report: 17 factory trades entered on 09-13 at 46-65'
never settled. `settle()` wrote a row as soon as EITHER horizon was known.
`goal_next_10` is known ten minutes after the row, which is before the whistle
for anything observed before ~70'. `_final_goals_api` had no full-time total
yet, so the row went out with `final_goals` NULL and `settled_at` set.
`pending` (`settled_at IS NULL`) never selected it again.

| before the fix | rows | fixtures |
|---|--:|--:|
| settled with `final_goals` NULL | 546,187 | 10,749 |
| … whose final was already on a later row of the same match | 519,483 | 10,162 |
| NULL by minute | 15-34' ≈ 100% · 50' ≈ 65% · 65' ≈ 15% · 70-88' 0.5% | |

🔑 **The final is a fact about the match, not about the row.** The 85' row of
the same fixture was settled after the whistle and had the API's final all
along, so almost everything completes with no API call. The factory only ever
saw the minority of rows before 70' whose first settle came late. That cost its
46-69' next-goal specs most of their power, so the "0 pass" on those specs said
less than it seemed to.

Tape finals (`poll`) had the same shape. They were taken the moment the tape
passed 88' while the API had no full-time total (stoppage time, or a refused
key), and never revisited. Compared with the API final already stored on the
same match: 45,154 poll rows, 8,574 with a different total and 2,965 outcome
flips. **7,206 read LOW** (the tape stopped before the last goal) and 1,368 read
HIGH (a goal that did not stand). No paper trade changed result: the one the
API contradicts, pt#5941 (Over 2.5), wins on either total.

Changes in `pressure_agent.py`:
- **`complete_finals()`** runs at the end of every settle, including runs with
  nothing pending. It covers rows with a NULL or tape final whose fixture was
  seen within `FINAL_API_MAX_AGE_H = 24`. Each row takes the API's answer, else
  an API final stored on another row of the fixture, else the tape (only past
  `MAX_MINUTE`, and only to fill a NULL). Two stored API finals that disagree
  resolve nothing; 2 fixtures are in that state. Updates are set-based, 500
  fixtures per statement, and every fetch happens before the first write.
- The +10 horizon is dropped when it claims more goals than the final (555
  rows). That is the db/038 rule, which could not run on a row settled before
  its final existed.
- **A trade pays only on an API final.** A tape-final trade waits for
  `complete_finals`, which pays it from the API, or from the tape once the
  fixture is `FINAL_API_MAX_AGE_H` old. A traded fixture is asked about however
  old it is.
- `_final_goals_api` never sends ESPN (negative) ids, and it stops at the first
  refusal.

The repair ran as `python pressure_agent.py --backfill-finals`. It used stored
API finals only, with no API call and no tape, and completed **564,637 rows over
10,201 fixtures** in 6 minutes. Before 70', rows with no final went from 76% to
3.6%. The before-state (45,549 rows) is in
`reports/pressure_final_backfill_2026-09-14.json`, and completed rows are tagged
`'api_repair'`.
⚠️ Some fixtures still have no stored API final: 535 carry NULL rows (26,704)
and 517 carry tape rows (28,375). Fixtures inside the last 24h are asked about
by the cron. Older ones need a run with the API once the key answers. No daemon
restart is needed, because settle runs from cron.

### The key ran out again on 2026-09-14, and the settle cron was never counted

From ~14:00Z, `/status` answered *"You have reached the request limit for the
day"*, and every `ids=` batch came back with *"Free plans do not have access to
the Ids parameter"*. The tracker fell back to ESPN from ~16:00Z.
`_final_goals_api` swallowed the error and sent every remaining batch anyway.

`af_budget` flushed every 25 calls and never at exit. A short process like the
settle cron seldom reaches 25, so it was never written: on Monday its counter
still held Sunday's total. It now flushes at exit. By 18:00Z the recorded spend
was ~3.5k (pressure 1,367 + sweep 2,160). What settle spent that day is unknown;
from now on it is counted. So "whose calls exhaust the key" is still open.

## Rationing one api-football key — day vs evening (2026-09-06)

The blackout is real and it is a **daily allowance that resets at 00:00 UTC** —
four consecutive nights, recording dies in the evening and the first row back
lands at **00:02-00:03Z**. That retires the "their quota service is misreporting"
reading. It does not say whose calls spend it: our own measured usage is far
short of 75,000, and the headers still advertise 74,999 free while refusing
every endpoint including `/status`.

⚠️ **2026-09-05 (Saturday) went dark at 16:11Z**, one hour into the only window
whose boards we can trade, after a day in which **89% of everything recorded was
a fixture Polymarket does not list** (39,974 fixture-minutes against 4,711; 712
fixtures against 78). The stats budget was never the binding constraint — a busy
cycle spends ~7 of 40, throttled by `ENRICH_TTL_S` — so raising or lowering
`ENRICH_BUDGET_PER_CYCLE` was never going to help. Research was not displacing a
decision inside a cycle; it was displacing the whole evening.

```bash
cd agent && source ../ingest/.venv/bin/activate
python -m pytest tests/test_af_budget.py tests/test_sweep_feed_budget.py -q
cat agent/.af_calls_pressure.json agent/.af_calls_sweep.json   # today's spend
```

**`agent/af_budget.py` does two separate things.**

1. **Counts.** Every call is recorded at the call site, per UTC day and per hour.
   Two daemons share the key, so each writes its OWN file and reads the other's:
   one writer per file needs no lock, and a lock this repo forgets to release is
   a documented failure mode rather than a hypothetical. The running total is
   logged every cycle by both agents. 🔑 **Four blackouts were argued from `ok=`
   counts scraped out of a log after the fact; the number that settles it was
   the one number the log never carried.**
2. **Rations.** `EVENING_RESERVE = 45_000` of the 75,000 must still be unspent
   when `EVENING_START_H = 15` UTC arrives; the daytime gets the rest on a flat
   per-hour ceiling so the small hours cannot eat the afternoon either.

**Research is sampled, not switched off** — `RESEARCH_DAYTIME_SAMPLE = 4` keeps
one unlisted fixture in four before 15:00Z, everything after. 🔑 **The sample is
deterministic on the fixture id**, because a random per-cycle sample cuts the
same number of calls and destroys what they buy: the pressure arms difference a
15-minute rolling window, and a fixture measured at 22' and 31' but not 25' has
no window at all. A fixture sampled out records `stats not fetched: research
sampled out (daytime budget)` — never "no coverage". The tracker now lets the
caller name its own skip reason instead of flattening every `rank < 0` into
"deprioritised"; only the caller knows the difference, and collapsing two
reasons into one label is the mistake this file has paid for three times.

**The sweep's pending re-query was the largest uncontrolled call class.**
`/fixtures?live=all` drops a match the moment it ends — which is when the
post-whistle window opens — so every fixture seen live is followed with a
batched `/fixtures?ids=` lookup. That part is the thesis. What was not the
thesis: it re-asked **every** pending fixture on **every** 30-second cycle for
**three hours**. On a Saturday with 564 fixtures live that is a tail of finished
matches polled twice a minute long after anything can change. Now
`PENDING_FRESH_S = 15min` keeps the every-cycle cadence where the whistle
actually is and `PENDING_SLOW_S = 5min` backs off the tail — ~5.7x fewer calls
on that class, with the window the thesis depends on untouched.

⚠️ **This machine's clock is UTC+2**, so log timestamps run two hours ahead of
every UTC figure above. 15:00Z is 17:00 in the logs.

⚠️ **None of this proves the allowance is ours to spend.** It removes our own
worst daytime waste and makes the spend measurable; if the key is being consumed
elsewhere the counter will show a blackout arriving while our own total is low,
which is the discriminating measurement we have never had. The dashboard at
`dashboard.api-football.com` is still the only place that settles it.

## Settled-market sweep — observation phase (no money, 2026-09-02)

Thesis, taken from a wallet rather than a model: a PM football market whose
outcome the SCORE has already decided is sometimes still quoted with a live ask
well below 1. Wallet `0xec5723df…560fa7` (**GSX-**) made **+$85,423 in 105 days
on a book that never exceeded $29k**, 100% in-play, zero pre-match, median hold
**1.6 minutes** — and **half of it in the 20 minutes after the final whistle**.
Full analysis in `reports/wallet_gsx_2026-09-02.md`.

The decomposition that makes it buildable, on GSX-'s own post-whistle cheap buys:

| | n | cost | P&L |
|---|---|---|---|
| bought the eventual **WINNER** | 323 | $3,565 | **+$27,931 (+783%)** |
| bought the eventual LOSER | 2,631 | $19,030 | −$690 (−4%) |

The whole return is the winner leg, and identifying it needs no model. 🔑 And
blind hold-vs-flip on the same lots was **+158% vs +124%**, so **exit speed does
not matter** — this is buy-and-redeem, not scalping, which is what puts it inside
reach of a 30-second Python loop.

```bash
cd agent && source ../ingest/.venv/bin/activate
python settled_sweep_observer.py --once --dry-run   # one cycle, no writes
python settled_sweep_observer.py                    # forever, 30s
python settled_sweep_observer.py --settle           # backfill PM resolutions
python settled_sweep_observer.py --report
```

Strategy: none yet (observation only). Hypothesis **H-SETTLED-SWEEP** (id 31),
table `settled_market_observations` (db/039), wrapper `settled_sweep_daemon.sh`.

**Three windows, in rising order of frequency.** Measured on one real board:
**40 markets are already decided at full time and 24 at minute 70.**
- `post_whistle` — the match is over, the board has not resolved. GSX-'s window.
- `halftime` — every 1st-half market settles at the break with the fixture still
  live. **This happens in EVERY match**, so it should be the more frequent window.
- `in_match` — an Over passes its line, BTTS gets its second goal, an exact score
  dies. Settled the instant the ball crosses.

⚠️ **The risk is our settlement code, not the market.** There is no model risk and
no price risk here; a wrong rule means buying at 6 cents something worth 0 while
believing it is a 16x. So `rule_correct` — our verdict checked back against PM's
own resolution — is the PRIMARY measurement, ahead of any yield. The rules live
in `settled_markets.py`, apart from the network and the DB, with 38 tests, and
**everything fails closed**: an unparsed question, an ambiguous team, a missing
half-time score and an unrecognised status all return "we do not know".

⚠️ **Knockouts are excluded outright** (`AET/PEN/ET/BT/P`), and so is anything
interrupted. This is measured, not theoretical: GSX- bought "Will Portugal vs.
Croatia end in a draw?" at 0.003 after the whistle and **the market resolved NO**.
Extra time and penalties change what these questions pay, and that error inverts
the position instead of blunting it.

⚠️ **Ask-only books are kept.** A determined token routinely loses its bid side —
`ladder_of` already notes that makers pull the book once a line is decided — and
the shared `_fetch_book` helper returns None for exactly those. `book_missing` is
recorded as a finding, not skipped as an error. Whether the quote exists at all
is one of the two things this observer is for.

Verdict gate: n >= 200 `would_enter` rows, `rule_correct` >= 0.99 **measured on
the `would_enter` rows themselves**, and a yield CI clear of zero after the taker
fee. 🔑 The fee is why the cheap end works at all: `0.05·p·(1−p)` is 1.25pp at
p=0.50 and **0.05pp at p=0.01**.

### First `rule_correct` audit — phantom goals (2026-09-13)

Full data: `reports/sweep_rule_audit_2026-09-13.md`. obs_version 1, 09-04 → 09-13.

| phase | settled rows | rule wrong | `would_enter` | wrong entries |
|---|--:|--:|--:|--:|
| `post_whistle` | 235,389 / 692 fx | **0** | 2 | 0 |
| `halftime` | 6,319 / 169 fx | **0** | 0 | — |
| `in_match` | 22,871 | 21 (7 fx) | 19 | **3** |

**All 21 wrong verdicts are one cause: the live feed showed a goal that did not
stand.** Seoul E-Land v Suwon read 0-2 from 65' to 68' and then 0-1 again, and
Pyramids read 2-0 at 89' and finished 1-0. Criciúma, CRB, Austin, Bucheon and
Kharkiv failed the same way. There are zero parsing, side or logic errors. The
rules are sound; a live score is not, and a whistle score has already been
through VAR.

🔑 **Rule errors select themselves into entries.** `in_match` `rule_correct` is
99.91% over all rows and **84.2% (16/19) over `would_enter`**, about 170× worse.
When our score is wrong the market is priced on the true score, and that looks
like edge (wrong entries 18-32pp, right ones 5-55pp, so no price threshold
separates them). Worse, `rule_correct` undercounts: **6 of 19 entries were
bought on a phantom score**, and 3 of those "won" only because the match
cooperated (Criciúma "0-0 → No" was bought at a real 0-0 in the 8th minute).
Hypothetical in_match P&L: +$1.51 on $423 gross, ≈ −$2.5 net; +$76.51 without
the three.

⚠️ The error is one-sided, as in db/038: every `in_match` rule fires on "a goal
happened", so a phantom fabricates entries and never removes one. Austin and
Bucheon show only against the **half-time** score, because a later goal restored
the full-time total.

Proposed, **not implemented** (needs obs_version 2; never pool v1 `in_match`
rows with it): a goal must have stood ≥ 5 min (the longest phantom lasted
~4 min), and/or PM's own ladder must confirm the score (the late-goals
`book_confirmed` pattern — Seoul's O/U 1.5 was asked at 0.67 while we read it
as settled). The book is still the binding constraint: 24 `would_enter` rows in
9 days.

## Wallet analyser — the GSX- method, codified (2026-09-05)

The [wallet study](reports/wallet_gsx_2026-09-02.md) that produced
H-SETTLED-SWEEP was done by hand and survived only as markdown. It is now a
tool, with a page.

```bash
cd agent && source ../ingest/.venv/bin/activate
python wallet_analyzer.py 0xec5723df1ef786d95b05b2941c89b45dcb560fa7
python wallet_analyzer.py <addr> --report              # reports/wallet_<name>_<date>.md
python wallet_analyzer.py <addr> --since 2026-07-01 --json out.json
python wallet_analyzer.py <addr> --verify-site https://nopredictions.com
```

Given an address it rebuilds every fill into FIFO round trips and reports the
numbers **and a written reading**: the archetype it matches and why, which leg
of the book actually carries the profit, how the behaviour changed month by
month (including a named regime change), whether the edge survives a bootstrap
clustered by event, and what is not established. Every sentence is a threshold
on a number that appears in the profile.

`site/app/lib/wallet.ts` + `/api/wallet` + `/wallet/[address]` are the same
analysis running inside a serverless request — **a hidden, `noindex` route**, so
the method is something you are given rather than something you find.

🔑 **Two implementations of a FIFO reconstruction WILL drift**, and a page that
quietly disagrees with the research it came from is worse than no page. So
`--verify-site` compares 17 numbers **and every generated paragraph**. On GSX-
they agree to the last decimal, bootstrap CI included (the PRNG is a mulberry32
ported both ways, with its stream pinned in the tests).

Validated against the hand-written report: median ticket $10.01 vs $10.01, cash
floor −$577 vs −$577, sweeps 786 lots / 58% / 0.8% vs 807 / 55% / 0.9%, whistle
window +34.6% vs +35.4%, same sweep examples.

**The traps it exists to avoid** — all of them produce a plausible wallet rather
than an obvious failure:

| | |
|---|---|
| `/activity?offset=` | refuses past **5000**. A naive pager returns 5,000 rows and looks complete; GSX- has 16,157. Page by time cursor. |
| a fill's `price` | is the price **before the fee**; `usdcSize` is the cash, fee included. Use `usdcSize / size` for P&L. The gap IS the fee — 0 on maker fills, rate × p(1−p) per share on taker (mostly 0.05), never negative on 16.5k fills across two wallets. It was once read as tick rounding; it is not. |
| lb-api `profit` | is **GROSS of fees and leaves rebates out**. Compared against net P&L, every fee-paying wallet read `unreconciled` — king1605 $41,098 vs $35,366, the gap being $5,876 of fees (to the dollar what gravia.trade shows). Reconciled against P&L + fees with a 1% tolerance since 2026-09-10. |
| the ticker head | is not a sport, and a hand table goes stale: `col` is the **Conference League**, not Colombia, and 37% of an all-football wallet read "unknown". Gamma `/sports` (465 leagues) is keyed on the same code, names the league and tags soccer (`100350`). Its series ids change by season — never join on them. |
| REDEEM rows | carry **no `asset`** — map `(conditionId, outcomeIndex)` → token or the payout lands on the other side of the market. |
| shares sold, never bought | are neg-risk conversions (`type=CONVERSION` returns empty). Booked **FLAT, never free** — free is an error that can only run one way, the shape of db/038. The report brackets the two bounds and PM's own figure has to fall inside. |
| MERGE | **is a real exit and the feed publishes it** (RN1: 2,845). Unmodelled it showed **−$14.2M of "expired worthless"** that never happened. SPLIT stays unmodelled on purpose — its per-leg cost is unknowable and any convention would distort the entry-price bands. |
| `Math.max(...xs)` | **overflows the stack** on a 190k-fill history, and fails as a server error rather than a size limit. |
| the 110–130′ window | is a **football** fact. 110 minutes into a tennis match is the middle of it — RN1 (13% football) was being handed a "post-whistle settlement buyer" verdict off nothing. |

Every report carries a `trust` field — `ok` / `partial` (the walk never reached
the start of the account) / `unreconciled` (PM's own profit falls outside our
bracket). When it is not `ok` the warning opens the headline and the page,
because a caveat at the bottom of a long page is a caveat nobody reads.

⚠️ Gamma is used for market metadata, not the CLOB: 1,214 markets in **2.2s**
against ~30s and 712 rate-limit refusals. Verified equal to the CLOB on
`gameStartTime` (1,114/1,114) and winner (1,108/1,108). **Its own trap is
`closed`** — without `closed=true` it returns zero rows for a settled market,
which reads as "no metadata" rather than an error, so both states are swept.

## Unfreezing the reading — obs_version 3 (2026-09-05)

Both first-half arms measured pressure ONCE, at the first poll landing in 15-18',
and then froze it. A match that woke up later could never be entered however hard
it pressed. **Manchester City vs Coventry** is the case that changed it: at 15'
City had **85% possession and zero shots**, giving dominance **+16.7 against a
gate of 20**; by 22' the same index read **+32**, with the reading frozen and the
entry window closing at 25'. It scored at 26'.

From obs_version 3 the gate is re-applied at every poll, out to minute **40**:

| minute | reading |
|---|---|
| <= 18 | cumulative totals scaled to a 15-minute rate — literally the old opening number, so entries at 15-18' are unchanged |
| > 18 | the **rolling 15-minute window** (`live_tracker` deltas), the same measure the full-match arm has always used |
| no window baseline | no reading, no entry — never back-filled from a longer average |

One shared function, `ht_pressure_agent.current_pressure`, so "pressing now"
cannot come to mean two different things in two files. The frozen 15-18' reading
is still recorded on every row (`opening_pressure` / `opening_dominance`) as the
CONTROL arm, and `pressure_source` says which measurement fired each entry.

**Thresholds did not move, and that was checked rather than assumed.** The
rolling index reconstructed offline from the cumulative stats already on these
tables (4,557 poll-rows, minutes 19-44, still 0-0) gives both-ends p50 13.3 /
p75 18.8 / p90 24.4 and per-side p75 19.6, |gap| p75 18.8 — within a point of the
opening-15 distribution the current gates were set on, and flat across the clock.
So 19/19/20 still select about the top quartile. Nothing was refitted to an
outcome.

A usable window exists on **97% of PM-listed polls at 19-25', 86% at 26-33' and
81% at 34-40'** (from `pressure_observations`, 21 days), so the late path fires
in production rather than in principle.

⚠️ **Longer odds are not a cheaper market.** `real − ask` on clean books, still
0-0, clustered by fixture, is about equally negative at every minute:

| | 15-19' | 20-24' | 25-29' | 30-34' | 35-40' |
|---|---|---|---|---|---|
| s17 | −3.39 | −4.90 | −3.14 | −2.32 | −5.43 |
| s18 | −3.48 | −3.62 | −1.81 | −2.31 | −2.88 |

Every CI crosses zero and none narrows with the clock. Entering at 32' buys
leverage on whatever the pressure signal is worth — s17 fair value falls ~0.59 at
15' to ~0.19 at 40', s18 ~0.29 to ~0.10 — not a better price. Replaying both
gates over stored rows, the funnel goes **s17 60 → 102 fixtures** and **s18
63 → 90** (some old-gate fixtures are lost: hot opening, quiet by the time the
book was clean). Pre-registered as `H-PRESSURE-LATE` (db/040), forward-only,
primary test on all observation rows carrying a book.

## The 1.75 floor — a price gate that is mostly a clock gate (2026-09-06)

Strategy 17 now refuses anything shorter than **1.75**, by the user's decision.
The signal gate and the price gate are separate events: a fixture that clears
`MIN_PRESSURE` while the book is still short is **armed** (`state.armed`,
`armed_at_minute`, `armed_pressure`) and monitored, entering on the first later
poll where the price has arrived and the book is still clean, still 0-0, still
inside 40'. `entry_trigger` says whether pressure was passing at the moment of
entry (`live`) or only when the fixture was armed (`armed`). **obs_version 4** —
never pool with v1-v3. Migration db/042, hypothesis `H-PRESSURE-MINODDS` (id 34).

🔑 **The gate mostly selects the clock, not the price.** On 5,436 clean 0-0 polls
between 15' and 40', the share of the book already quoting 1.75 or longer:

| | 15-19' | 20-24' | 25-29' | 30-34' | 35-40' |
|---|---|---|---|---|---|
| at 1.75+ | 41% | 77% | 95% | 99% | 100% |
| median ask | 0.590 (1.69) | 0.530 (1.89) | 0.460 (2.17) | 0.370 (2.70) | 0.280 (3.57) |

The ask falls because the **fair value** falls (~0.59 at 15' to ~0.19 at 40'), so
"wait for 1.75" is close to "wait until ~25'" — and db/040 already measured that
later is not cheaper (`real − ask` −3.4 / −4.9 / −3.1 / −2.3 / −5.4pp across the
same buckets, every CI crossing zero). What it buys is **leverage on whatever the
pressure signal is worth**, not a better price.

**Funnel, replayed over stored rows.** Of 121 fixtures that ever armed: **11**
enterable at the arming poll, **49** reached 1.75 on a later poll while still 0-0
(median wait 9 min, p90 13), **61** never got there before a goal or half time.
Entries roughly halve and move later and longer.

⚠️ **What the odds bands actually said — this is a decision, not a finding.**
68 settled entries, 1u flat, net of the fee:

| band | n | won | hit | implied | net yield | 95% CI |
|---|--:|--:|--:|--:|--:|---|
| 1.00-1.50 | 16 | 11 | 0.688 | 0.716 | −4.6% | [−39.4, +23.8] |
| 1.50-1.75 | 31 | 18 | 0.581 | 0.620 | −9.0% | [−35.8, +17.7] |
| 1.75-2.00 | 16 | 9 | 0.562 | 0.551 | +0.4% | [−45.3, +45.4] |
| 2.00-2.50 | 5 | 3 | 0.600 | 0.474 | +23.3% | [−61.8, +108.4] |
| **ALL** | **68** | **41** | 0.603 | 0.616 | **−3.4%** | [−22.9, +15.9] |

The hit rate tracks the implied price band by band — **no gradient** — and every
interval is 6-25× too coarse for the effect being hunted. `--report` now prints
this split and the arming funnel on every run.

⚠️ **`armed` is a latch, the fourth in a month** (after the uncovered-league
blacklist, the PM-listed cache and the stats carry-forward). This one is bounded
on both ends by construction: consulted only inside 15-40' on a fixture still
0-0, dropped by `prune()`, and never a substitute for a live reading anywhere it
is recorded.

## Low Pressure HT Under 0.5 — the other side of the same rows (paper, 2026-10-12)

By the operator's decision, with rules he confirmed. `agent/ht_under_agent.py`
decides on s17's rows inside `pressure_agent.py`, so it costs no api-football
call. Its columns are `under_*` on `ht_pressure_observations`. Migration
db/076, hypothesis `H-HT-UNDER-QUIET`.

**The rule.** Buy the "1st Half O/U 0.5" **Under**, 1u, once per fixture, at
the first poll where all of these hold:
- the score is 0-0, between 15' and 40';
- s17's `pressure_now` (both ends) is **below** the frozen ceiling for its
  minute (`LOW_PRESS_BAR`): 15-19' **11.4** · 20-24' **13.6** · 25-29' **12.8**
  · 30-34' **12.5** · 35-40' **13.2**. A match with no reading is never quiet;
- both books are two-sided, with spread ≤ 6pp, ≥ $25 at the ask and an ask
  ≤ 0.85.

The price is the **Under's own CLOB ask**, read only when every other gate has
passed; it is never 1 − the Over's bid. The order is a **taker** order: a
resting Under bid fills the instant a goal kills it. It settles on Polymarket's
resolution of the Under token.

**Why.** On 1,379 clean-book fixtures the Over's ask sits 3.3pp above what
happens, while the Under's is fair (+0.03pp). So the Under at the ask loses
about the fee (−2.5%). In quiet games:
- the bottom third of pressure made **+0.9% CI[−8,+10]**;
- with this exact bar on v6-v7, **+4.1% on 279 fixtures**. That is in-sample,
  because the bar was fitted on those rows.

The ceiling is the 1/3 quantile on clean-book obs_version 6-7 rows. **Never
refit it.** It fires on about 5.8 fixtures a day on ESPN-era rows.

**Verdict.**
- **Separation:** quiet versus pressing Under yield on forward observation
  rows, about 1,000 fixtures a side for the ~9pp seen.
- **Money:** +2% at odds of about 2.0 takes about 10,000 bets.

```bash
cd agent && source ../ingest/.venv/bin/activate
python ht_under_agent.py --report
python ht_under_agent.py --settle        # also run by pressure_agent.py --settle
python -m pytest tests/test_ht_under_agent.py -q
```

## The site is two products now — SaaS + the agent (2026-09-06)

`nopredictions.com` was a waitlist landing plus a public record of a paper
agent. It is now an app with four tabs, and the agent is one of them, framed as
what it is: **paper, not live, no arm near its verdict gate**.

| tab | route | what it is |
|---|---|---|
| **Scout** | `/` | Today's Polymarket football, biggest markets first |
| **Lab** | `/lab` | Write a theory in English, backtested over 111,475 games |
| **Agent** | `/agent` | The paper record, behind an IN TESTING banner |
| **Wallet** | `/wallet` | Any Polymarket trader's whole record, rebuilt |
| Game Center | `/game/<slug>` | Reached by clicking a fixture, never a tab |

Deleted with the user's confirmation: the landing page and waitlist, the
scanner and its `/api/analyze` + `lib/edge` + `lib/dc_model` cascade, the
already-dead `/api/scan` and LeaderboardSection, the Newsletter and About
sections, `site_prototype.html`. `/dashboard` → `/agent`, `/test` → `/lab` and
`/scanner` → `/` redirect, because both of the first two were in links we do
not control.

🔑 **What the board ranks on is a product decision that reversed once.** It
first led on book quality — the one thing the 100-game review found separating
— and that is a research finding, not a reason anyone opens a betting site. It
now ranks on **money traded**, which settles the quality question by itself: a
fixture with millions through it has a real two-sided book by construction. The
grade survives as a column. The ranking bug that exposed this: "in play first"
put a $13k J-League board above Everton v Manchester United at $5.4M.

### Gamma's four traps, each of which produced a plausible board

Every one of these looked like data rather than like a failure:

| | |
|---|---|
| `limit` | is **capped at 100** however large a value you send, and `offset` is honoured. A 300-step loop returned **26 fixtures out of 344**. |
| `startDate` | is the **listing** time, not kick-off — usually the same morning. Filtering kick-off with `start_date_min` returns an empty board. Kick-off is `startTime` (event) / `gameStartTime` (market). |
| `endDate` | **EQUALS `startTime`** on a fixture event, so `end_date_min=now` drops every match the moment it kicks off — the exact set a matchday board exists to show. Filter back over the whole window and bound it client-side. |
| question text | is not a market family. `"… : Everton FC O/U 2.5 Corners"` matches an "O/U 2.5" pattern perfectly, which graded **Arsenal v Chelsea as a blown book on $1.18M of volume**. `sportsMarketType` is exact: match goals are `totals` and nothing else (`first_half_totals`, `soccer_team_totals`, `total_corners`, `spreads`, `moneyline`, `both_teams_to_score` all carry their own). |

Also free on the listing and worth knowing: `bestBid`, `bestAsk`, `spread`,
`liquidityNum`, `volume`. The base book grade therefore costs **no** CLOB round
trip and every fixture gets one; only the busiest dozen are re-read live,
because Gamma's prices lag the book. Each card says which source it used.

⚠️ **An unfunded ladder quotes every rung at a placeholder extreme**, which is
indistinguishable from a settled one. Without a clock guard that read as a
fixture LIVE seven hours before kick-off and another FINISHED nine and a half
hours before it. The clock is now **necessary** and only ever rules out; where
it is all we have the card says `KICKED OFF?` rather than `LIVE`.

`lib/scoutCache.ts` holds one sweep behind a 45s TTL with in-flight coalescing,
because the tape runs on every page and a visit to `/lab` must not pay for a
Gamma sweep plus twelve CLOB calls to print seven numbers. A failed sweep
returns the previous board rather than emptying the page.

### Three claims removed because they were not true

- The dashboard hero said **LIVE** directly above a banner saying the agent is
  not live.
- `HomeSection`'s newsletter form set local state and showed a tick. It sent
  **nowhere**.
- `TradeCard` printed the edge as `` `+${edgePp}%` `` with a hard-coded plus, so
  a **negative edge rendered as `+-1.8%` in green** — a losing pick shown as a
  winning one.

⚠️ **Log in / Sign up / Alerts are rendered but not wired**, by request. They
are not inert: a click says accounts are not live rather than swallowing it,
which is the difference between a control awaiting a backend and the newsletter
form above. Replace `notYet` in `AppShell.tsx` and nothing else changes.

⚠️ **The Lab's verdict is computed from yield and p-value alone.** "Draws are
underpriced in Serie B" returns EDGE FOUND on +4.66% yield with CLV −0.07%,
which rule 5 of this file calls luck. The results panel now says so when the
two arms disagree; the verdict logic itself is untouched.

## The evening the key ran out — ESPN as a second source (2026-09-06)

api-football refused from 20:44 with **7,176 calls of our own recorded** against
a supposed 75,000 (`agent/.af_calls_*.json`), and the user confirmed the
dashboard showed the allowance spent. It had also served **0.0% xG since
09-02** — the same figure on s16 and s17, which is what proves it is the feed
and not our parsing. A refused poll used to `return {}`, so every arm went blind
for the rest of the night. Fourth time in a week.

🔑 **Our own spend is now the discriminating number this file said we never
had.** 7,176 against a refusal is either a plan that is not what we think it is,
or a key being spent elsewhere. It is not us running out of 75,000.

### `agent/espn_stats.py` — free, no key, no quota

```
https://site.api.espn.com/apis/site/v2/sports/soccer/<code>/scoreboard
```

**One request per LEAGUE returns every live match's statistics.** api-football
needs one for the live list plus one per fixture — 2,188 of that day's 3,691
pressure calls were the per-fixture half. 28 leagues, 109 fixtures, 3.3s.
Covers 18 of the 19 leagues where s16 had a PM book in the preceding three days.

⚠️ **DO NOT SET A USER-AGENT.** Measured:

| | |
|---|---|
| `curl/8.x` default | **200** |
| `python-requests` / `fetch` default | **200** |
| `Mozilla/5.0` (browser) | **403** |
| `nopredictions/1.0 (+url)` | **403** |

The edge rejects browser-shaped and custom agents and serves plain library
defaults. The first version of the file set a polite self-identifying header and
every league 403'd. The library default is also the honest string. A browser UA
would work and is **not** used, because that is claiming to be something we are
not — the same line that stopped us working around FotMob's signed header.

**What it does not carry: team xG, and shots inside the box** — 55% of the index
weight. `danger_index` gains `has_inside` beside `has_xg` and **drops** both
rather than scoring them zero: zero says nobody got into the box, and the truth
is nobody told us. Same match scores **58.50** on a full feed, **56.67** in
ESPN's shape, and **43** if zeroed — under every threshold, which is the exact
failure that once excluded every no-xG fixture from s16.

### The fallback, and the three things it had to get right

A refused live poll — or a missing key — now polls ESPN instead.

1. **The fixture id is namespaced NEGATIVE.** ESPN's event ids are ~400M and
   api-football's ~1.5M, so no collision today; a collision would splice two
   matches' snapshot histories into one. Negative also makes the source visible
   in any query with no join.
2. **A source switch mid-match could buy the same game twice.** The "already
   entered" guards keyed on `fixture_id` alone, which a re-namespaced id walks
   straight past. All three arms now match on the **teams** as well, inside a
   6-hour window.
3. **It is a different measurement.** `db/043` puts `stats_source` and
   `has_inside` on all three observation tables. ⚠️ `has_xg` alone cannot carry
   this: an api-football fixture in a competition with no xG and an ESPN fixture
   both read `has_xg=false`, and only one is also missing the inside-box term.
   **Never pool the two in one yield.**

Falling back does not clear the quota latch — the outage is still an outage.

⚠️ **This is cost and reliability, not edge.** [[finding-live-reading-ceiling]]
put the whole box-score apparatus at **+0.0008 pseudo-R²** over free state and
[[finding-ask-move-no-signal]] at **−0.00042 CI[−0.00104,+0.00019]** — a zero.
Swapping feeds removes a failure mode. It does not make the signal work.

### Leagues api-football never covers — ESPN fills the stat block (2026-09-13)

On 2026-09-12, **49 Polymarket-listed fixtures** reached the first-half arms
with no reading at all: api-football confirms (`coverage.fixtures.
statistics_fixtures = false`) that it publishes no statistics for their
competitions. The whole-cycle fallback above never engaged, because
api-football was not refusing; it simply had nothing.

`espn_stats.AF_UNCOVERED_TO_ESPN` maps six of them, **keyed on api-football's
league ID** because "Primera División" is three countries in one day's feed:

| api-football id | league | ESPN |
|---|---|---|
| 43 | National League (ENG) | `eng.5` |
| 255 | USL Championship | `usa.usl.1` |
| 489 | USL League One | `usa.usl.l1` |
| 129 | Primera Nacional (ARG) | `arg.2` |
| 299 | Primera División (VEN) | `ven.1` |
| 162 | Primera División (CRC) | `crc.1` |

Uruguay is uncovered too, but ESPN has no stats for it, so it is left out.
J2, Slovakia, Kazakhstan, K League 2 and others did not resolve under the codes
tried.

`LiveMatchTracker._enrich_from_espn` differs from `_poll_espn`: **api-football
still owns the fixture** (a positive id, its minute and its score) and ESPN
supplies only the stat block. It makes one request per league per cycle,
outside the quota latch and the cycle budget. It fails closed on no match, on
no stats yet, and on **ESPN's score disagreeing with api-football's** (a lagged
goal or a wrong pairing). Rows carry `stats_source='espn'`, `has_inside=False`,
so **never pool them with api-football rows.**

Matching was checked offline against the 2026-09-12 boards: **34/34 in the
mapped leagues.** Five first looked like misses; they are filed under the
previous US-Eastern date and pair 1.00/1.00 on the right day. The live
scoreboard shows the current ET day, so that does not bite in production.

🐛 **Fixed on the way:** `_carry_stats_forward` copied the stat values but not
`source`/`has_inside`. A fresh snapshot defaults to api-football with
shots-in-box, so any carried ESPN block was relabelled on the way through, and
the index scored its missing shots-in-box as a measured zero.

`tests/test_espn_uncovered_leagues.py`, 6 cases. ⚠️ A daemon restart is required
for any of it to apply.

## The site has accounts and a paid plan (2026-09-08)

`nopredictions.com` was four free tabs. It is now a product with a free tier
and a paid one, and `main` is what production runs.

| | |
|---|---|
| no account | Scout · Agent · Game Center — unlimited, never asked to sign in |
| free | + Lab **3/day** and Wallet **3/day**, watchlist in this browser |
| pro | + both unlimited, watchlist synced. **$19/mo · $190/yr** |

🔑 **`usage_events` (db/044) has RLS ON with NO policies.** Not "read-only for
the owner" — nothing is granted, so anon and authenticated cannot read a count,
forge one, or delete one to start the day again. Every read and write goes over
`DATABASE_URL` in `app/lib/plan.ts`. A quota the client can reach is not a
quota. The same reasoning gives `profiles` a SELECT-own policy and **no
UPDATE**: a client that could update its own row could set `plan = 'pro'`. The
Stripe webhook is the only thing that grants or removes Pro.

`claimUse()` counts and inserts inside ONE transaction behind
`pg_advisory_xact_lock(hashtextextended(user_id, 0))`. Check-then-insert lets
two simultaneous requests both read `used = 2` and both run — at three a day
that is a third of the tier. Both gates sit AFTER the free validation and
BEFORE the expensive call, so a refusal never spends an Anthropic call or a
33-page walk of PM's feed; `refundUse()` returns the use on a 5xx that is ours.

⚠️ **Alerts are schema-only.** `public.alerts` exists and nothing sends
anything. The pricing page names them as *next for Pro*, never as included —
this repo already deleted a newsletter form that set local state, showed a
tick, and sent nowhere.

**Still needs a console you have to be logged into** (`site/SETUP.md`):
Supabase email-confirmation OFF or SMTP, redirect URLs, and the Stripe account
+ prices + webhook. All of it degrades honestly — the upgrade button says paid
plans are not switched on yet rather than erroring.

### Three things that were quietly wrong

- **`NEXT_PUBLIC_SUPABASE_URL` was never set on Vercel** — only the anon key
  was. Nothing had broken because `supabase.ts` carried the URL as a literal,
  but the auth code read the variable and asserted it with `!`. Fixed on both
  sides: the variable is set, and the fallback moved to `app/lib/supabaseEnv.ts`
  where all four callers share it.
- **The browser and server Supabase clients cannot live in one module.** The
  server one imports `next/headers`, and Next refuses to compile any
  `'use client'` graph that reaches it — the build fails outright. The split
  into `supabaseBrowser.ts` / `supabaseAuth.ts` is load-bearing.
- **Importing that client into `AppShell` cost +70kB of First Load JS on every
  page** (the board went 104 → 174kB) to carry a sign-out button most visitors
  never press. It is `await import(...)`ed inside `signOut` and inside the
  watchlist sync; the board is back to 105kB.

## Dropping odds, and paying before there is an account (2026-09-08)

Both came out of looking at `steamwatch.io`, a Pinnacle line-movement tracker
that is the nearest adjacent product to this one.

### `/dropping-odds` — the movers board

It took the **"Clean books"** chip in the Scout row, beside the Insights link
that had already taken "Measured". The grade survives as a column on every row;
what went is the filter.

🔑 **It costs no extra request.** Gamma publishes `oneDayPriceChange` and
`oneHourPriceChange` on every market in the listing response the Scout sweep
already downloads — the same shape as the live block. `moveOf()` in
`lib/scout.ts` puts the biggest shortener on `ScoutFixture.move`, `lib/movers.ts`
filters and splits, and `/api/movers` shares the board cache.

⚠️ **Two people are not a market.** Ranked naively by move size, the top card
was **23.0pp on $2,672** — which is the thing worth criticising in the tracker
it was modelled on, whose own top card was 39pp on $5,324. Measured on a live
board: the median move is the SAME in every volume band — 3.0pp under $5k,
3.0pp at $5-10k, 2.5pp above — and only the thin band has a tail, against a 4pp
maximum on everything funded. **Same middle, fat tail on one side, is what noise
looks like.** So `MIN_VOLUME_USD = 1000` to appear at all, `FUNDED_VOLUME_USD =
5000` splits the main board from a collapsed "thin books" section, and
`MIN_MOVE_PP = 2`. Pre-match only: a price moving during a match is mostly the
score, which Scout already shows.

⚠️ **The horizon is 48 hours, and that is Polymarket's doing.** SteamWatch shows
Friday movers on a Tuesday because Pinnacle prices a week out. Measured across a
1,200-event Gamma sweep, the time to kickoff on this board runs **median 25h,
maximum 52h** — a four-day-out mover essentially cannot appear here. The card
prints T−kickoff anyway, because 8pp at T-40h and 8pp at T-2h are different
events.

⚠️ The change field is **null on ~35% of upcoming fixtures** (65% coverage,
against 93% on finished ones): a market listed today has no yesterday. Null is
"not known", never "did not move", and those rows are dropped rather than drawn
at zero.

The page states what it is not, citing this project's own measurements — ask
movement carries nothing beyond the ask level, and pre-match PM football did not
survive the spread floor. A board of arrows that stayed quiet about those would
be making a claim by implication.

### Pay first, sign up after

`/pricing` takes an email and goes straight to Stripe; no account is required.

🔑 **`pro_grants` (db/047) is the whole mechanism.** A payment can arrive for an
email that has no `auth.users` row, and `profiles.id` references that table — so
there is nowhere to write it, and creating the user from the webhook needs the
Supabase service-role key this deployment does not hold. The webhook therefore
always writes the grant **keyed by email**, and `handle_new_user()` claims it
when the account is created. Pay then sign up, or sign up then pay: either
order, any later time, same end state. Email is safe as the join key only
because Supabase issues it — the grant goes to whoever proves control of the
address through auth, never to whoever types it into a box.

`/welcome` is the Stripe return URL rather than `/account`: most people arriving
from checkout have no account, and an account page saying "not signed in"
immediately after taking their money is the worst possible first screen.
`/login` prefills the address from there, because using a different one puts the
subscription on the wrong account.

⚠️ **It has never been run end to end.** There is no Stripe account, and the
checkout route refuses at the keys check before anything else executes. What IS
verified is the half that decides who gets Pro: `active` and `trialing` grants
resolve to `pro`, `canceled` and `past_due` to `free`, on four synthetic grants.
The untested half is Stripe's own round trip.

⚠️ **Never `rm -rf .next` while the preview server is running.** `next dev` and
`next build` share that directory, and the collision surfaces as
`Cannot find module './vendor-chunks/@swc.js'` or a 500 on a page that builds
perfectly — it cost two false alarms in one session.

## The board's cache is shared between instances (2026-09-08)

`lib/scoutCache.ts` was module-level, which on Vercel means **per serverless
INSTANCE**. Measured on production: **8.3s cold, 0.4s warm** — so the 0.4s
number described an experience almost nobody had, because most visitors land on
an instance that has never swept. The fix is not a longer TTL; it is a cache the
instances share. The sweep now sits behind `unstable_cache` (Vercel's Data
Cache, shared across every instance and region) with the module cache kept in
front as L1. **Worst of 20 cold requests afterwards: 0.55s.**

Also raised: `typescript.ignoreBuildErrors` is now **false**. It was hiding two
real errors — a `Set` the unset (therefore ES5) target could not iterate, and
`avg_clv` typed as absent when the view returns null. Lint still does not block
a deploy; there was no eslint config at all, and one was added only so
`npm run lint` runs.

✅ **Git auto-deploy is on (2026-09-24).** Every push to `main` deploys to
production; other branches get preview deploys. The Vercel project's **Root
Directory is `site`**. The site lives in a subfolder, so with the default `./`
the first Git build ran at the repo root, found no `package.json` and failed
(`missing_pages_app`). A failed deploy never replaces the live one.
`cd site && vercel --prod --yes` still works for a manual deploy.
Web Analytics is on too: `<Analytics />` in `app/layout.tsx`.

## Off the Mac — a Hetzner VPS under systemd (2026-09-26, prepared, not cut over)

`deploy/hetzner/`: `np-job.sh` holds every command the Mac crontab and launchd
ran (same flags, `AF_COUNTER_NAME`s and logs); `systemd/` has two templates
(`np-daemon@` for pressure + settled-sweep, `np-job@` oneshot) and 14 timers.
`cron_guard.sh` is not used there: `Persistent=true` covers missed runs and a
oneshot cannot overlap itself. Daily times are written in UTC (stage-a 05:00,
factory grid 04:00 — the Mac's 07:00/06:00 at UTC+2). Steps, the cut-over order
and rollback: `deploy/hetzner/MIGRATION.md`. ⚠️ Never both machines at once, and
the server's `.env` omits `POLYMARKET_PRIVATE_KEY`.

## The anon key could TRUNCATE the research — closed 2026-09-08

A Supabase advisory during the accounts work: **18 tables had RLS disabled**,
and `anon` was granted `DELETE, INSERT, TRUNCATE, UPDATE` on every one of them.
The anon key ships inside the site's JavaScript, as anon keys do. So anyone
could have truncated 761,088 rows of `pressure_observations`, 371k of
`pm_ticks`, 106k of `settled_market_observations`, and fifteen more.

🔑 **These are the rows the project cannot buy back.** The pressure model can
only ever be fitted on data recorded FORWARD — a truncate is not an outage, it
is every fixture-minute since 2026-07-22 and the restart of a verdict gate that
is already months away.

`db/045_rls_lockdown.sql`: RLS on, **no policies**. Safe by inspection, and the
inspection is the point — the site reads exactly six things with the anon key
(`leagues`, `match_odds`, `matches`, `paper_trades`, `strategies`,
`v_strategy_performance`, all already RLS-on), while the Lab (`app/lib/db.ts`)
and every Python agent (`agent/tools/db.py`) connect over `DATABASE_URL`, which
bypasses RLS. Verified after: research tables return `[]` to anon, the six still
return rows, `/agent` still shows all 245 settled bets, and
`pressure_observations` took a new write 13 seconds later.

⚠️ **Applying it needs care.** `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` takes
an ACCESS EXCLUSIVE lock, so a batched migration dies on a statement timeout
while the daemons write. One table at a time with `set lock_timeout` got 17 of
18; the last was blocked by the transaction leak below.

## Agents belong to users; the Lab builds them (2026-09-11)

The product changed shape again, by the user's decision: **an agent is a
user's, and private**. The pressure arms are the operator's own agents, shown
to him on `/agent` behind a sign-in — there is no public record any more
(`/agent/ours` and `/dashboard` redirect to `/agent`). A public leaderboard of
agents users CHOOSE to publish is the next step; until it exists the site shows
no publish button.

| | |
|---|---|
| `db/049` | `profiles.role` ('owner' = unlimited), and on `strategies`: `owner_id`, `source` ('agent' hand-written / 'lab'), `theory`, `interpretation`, `spec`, `backtest`, `run_status`, `run_blocker`, `is_public` |
| `db/050` | drops the public read of `paper_trades`/`strategies` and their views. **Applied 2026-09-19**: the anon key gets `permission denied` on all eight; the site reads them only through `/api/agents` over DATABASE_URL. All 17 `source='agent'` strategies are owned by the operator's account |
| `site/app/lib/agents.ts` | every read/write, owner check in the SQL, over DATABASE_URL. The saved backtest is **recomputed on the server** from the spec — a leaderboard cannot rank on numbers a browser posted |
| `/api/agents` · `/api/agents/[id]` · `/api/agents/trades` | list + save · run/pause/archive · the record |
| Lab | **SAVE AS AN AGENT** under a result |
| `agent/lab_strategy_runner.py` | paper-trades running Lab specs; `--settle` settles them by the TOKEN bought |

```bash
cd agent && source ../ingest/.venv/bin/activate
python lab_strategy_runner.py --spec '{"market":"ou25","side":"over","leagues":null}' --window 1440
python lab_strategy_runner.py --once          # one cycle over saved, running agents
python lab_strategy_runner.py --settle
python -m pytest tests/test_lab_strategy_runner.py -q
```

In cron since 2026-09-19: `--once` every 5 minutes (entries only happen in the
last 45' before kick-off) and `--settle` through `cron_guard.sh --gap 25
lab_settle`, both into `agent/lab_runner.log`. With no Lab agent running a
cycle exits before any network call; it never calls api-football.

What the runner refuses, each a way a live trade would stop being the tested
rule: a competition outside the 22 backtest leagues (mapped by tag, ambiguity
fails closed); entering earlier than 45' before kick-off (the backtest bought at
the close); **trusting Polymarket's title order** for home/away — any rule that
needs sides requires ESPN to confirm orientation or the fixture is skipped; a
book with spread > 0.05 or < $50 ask depth; filters it cannot compute live
(form, rest days → paused, reason in `run_blocker`). The resolver now skips
`source='lab'` trades: it maps "first outcome won" to a win, which is a LOSS on
an Under.

Measured on the first dry run over 24h of boards: 1,590 fixtures, 87 fits for
"Over 2.5, all leagues", 24 for "home favourite" with orientation confirmed.

Two Gamma facts found building it:
- **Upcoming fixtures need a date-bounded query.** Unbounded, `order=startTime`
  opens on hundreds of stale never-closed events from February — twelve pages in
  it had not reached September, and the runner saw 0 fixtures. `end_date_min/max`
  as plain DATES works (a fixture's `endDate` IS its kick-off).
- **O/U 2.5 lives in the `"<fixture> - More Markets"` sibling event**, never the
  main one. Other siblings (Halftime Result, Exact Score, Total Corners) carry
  their own `sportsMarketType`, and are skipped by title as well.

⚠️ Plan limits in `AGENT_LIMITS` (free keeps 5 / runs 1, pro 50 / 10) are a
starting point, not a pricing decision.

## The public key could rewrite the public record — closed 2026-09-11

db/045 turned RLS on but never took the GRANTS back. Supabase's default
privileges give `anon` and `authenticated` everything on every table `postgres`
creates, so both held INSERT/UPDATE/DELETE/TRUNCATE on **all 50 relations**.
RLS blocked most of it — **not the views**: v_pressure_trades,
v_ht_pressure_trades, v_fav_ht_trades and v_research_log are auto-updatable and
run as their owner, so a PATCH/DELETE through them over PostgREST skips the base
table's RLS. Proven with a no-op PATCH on pt#5926 (value set to itself): the
view returned the row as updated. `won` on v_pressure_trades IS
`goal_before_ft` — the public results were rewritable with the key in the JS.

`db/048`: every write revoked from both roles on every relation, except the
three with a policy (watchlist + alerts for authenticated, waitlist insert for
anon). Same probe afterwards: `permission denied for view` (401); all site reads
still 200. 🔑 **Default privileges changed too: a NEW table grants the client
nothing** — a table the site must read now needs an explicit `GRANT SELECT`.

## A transaction held open across HTTP — fixed 2026-09-08

The thing that blocked that last table: a backend `idle in transaction` for
**8 minutes** on `SELECT fixture_id, minute, home_goals, away_goals FROM
fav_ht_observations` — `fav_pressure_agent.settle()`. It survived 120 retries
over six minutes, and it does something quieter every day: an 8-minute-old
snapshot stops VACUUM reclaiming dead tuples newer than it, on tables taking
writes every cycle (`pressure_observations` is 761k rows and climbing).

🔑 **psycopg2 defaults to `autocommit = False`, so a bare SELECT opens a
transaction that outlives the read.** Two bugs of that one shape:

1. **Network I/O inside the transaction.** All three `settle()` functions read,
   then looped calling api-football once per pending fixture with the read
   transaction still open. `pressure_agent` was worse — `_goal_minute_api` sat
   inside the WRITE loop, one round trip per winning entry while holding row
   locks.
2. **Early returns that skip the commit.** `settle()` returns 0 when nothing is
   pending; `open_trades()` `continue`s past its own `conn.commit()` when a
   fixture was already entered; and `_db_alive()`'s `SELECT 1` opened one every
   single cycle.

`agent/db_txn.py` fixes the class rather than the two paths: `connect()` returns
an autocommit connection and every daemon's `_conn()` now goes through it —
pressure, ht, fav, settled-sweep, late-goals. `commit()` and `rollback()` stay
safe no-ops under autocommit (verified against this database), so the existing
calls scattered through those modules needed no edit.

`db_txn.atomic(conn)` gives back the one thing autocommit takes away. Settling
an observation without paying out its paper trade leaves a trade that never
resolves **and that the next run cannot see**, because `pending` filters on
`settled_at`. It is now per row rather than per batch, which is also the better
shape: a failure loses one row instead of every settlement in the batch.
⚠️ **No network call may go inside `atomic()`** — that is the entire bug.

There is an alarm at the top of `pressure_agent`'s main loop: a connection found
inside a transaction there is logged as this bug returning, and rolled back.

`agent/tests/test_db_txn.py`, 12 cases. The three asserting that no fetch
happens inside a write loop were checked against the pre-fix code and fail there
— one offending call site in each of the three agents. Full suite: 339 passed.
After restarting both daemons, `pg_stat_activity` shows **zero** backends in
`idle in transaction`.

⚠️ **A restart was required for any of it to apply**, as always in this repo.

## The settle cron was spending the key — fixed 2026-09-10

s16 had not entered since 09-05 15:06Z. api-football refused the live poll
from mid-afternoon every day, and the per-process counters said whose calls
did it: `.af_calls_pressure_settle.json` recorded **143,613 on 09-10** against
a 75,000/day key, at a steady ~5,525 per settle run. The live daemon spent 1,613.

🔑 **`fav_pressure_agent.settle()` fetched before it filtered.** It asked for
the half-time score of every pending fixture, one call each, and only THEN
`continue`d past rows with `fav_side IS NULL`. Those rows — every fixture with
no favourite, i.e. most of what the agent watches — could never settle, so they
stayed pending and were fetched again on every run: 5,556 of 5,560 pending
fixtures, piling up since 08-19, so the cost grew daily until it passed the
whole allowance. The likeliest answer to the question the 09-06 section left
open ("7,176 of our own against a refusal").

Fixed in `fav_pressure_agent.py`:
- no-favourite rows are closed set-based with **no call** (`ht_source =
  'no_favourite'`, outcome columns NULL) — 247,671 closed on the first run, 32s;
- `_halftime_scores()` batches 20 ids per call, stops at the first refusal, and
  never sends ESPN's negative ids;
- `SETTLE_API_MAX_AGE_H = 72`: an older fixture settles from the tape or not at
  all, so what cannot settle costs nothing per run.

⚠️ **s16 has a second, separate problem: xG.** api-football rows have carried
**no xG since 2026-09-02** — every league on the same day, while shots, corners
and possession kept arriving (238 fixtures with stats that day, 0 with xG).
`_parse_stats` matched the exact string `'expected_goals'`; it now matches
normalised variants and logs every stat-type name the first time a process sees
it. **A rename is a theory, not a finding** — read the `stat types first seen`
line after the 00:00 UTC reset.

### The xG is now estimated — obs_version bump on all three arms (2026-09-11)

`live_tracker.estimate_xg`, fitted by `agent/xg_proxy_fit.py` on api-football's
OWN live xG (459 fixtures, 08-14 → 09-01, out-of-sample by fixture):
**xG ≈ 0.087 × shots on target + 0.104 × shots in the box** — R² 0.73
cumulative, corr 0.82 on the 15-minute window. Outside-box shots and corners fit
to exactly 0. ESPN (no shots-in-box): 0.166 × on + 0.059 × off-target, R² 0.69,
the same shape as 32k historical team-matches. `danger_index` uses the estimate
whenever the feed has no xG; renormalising survives only as the fallback when
not even the estimate is possible.

On 21,865 fixture-minutes that DID carry real xG, the index recomputed each way:

| | MAE vs real | p90 at 75'+ | ≥45 at 75'+ |
|---|---|---|---|
| real xG | 0 | 41.0 | 7.8% |
| **estimated (now)** | **2.35** | 36.8 | 6.8% |
| renormalised (before) | 4.21 | 34.3 | 6.2% |

🔑 **This corrects a number above's framing:** "no-xG p90 31 vs with-xG 43"
compared DIFFERENT fixtures. On the same fixtures the missing xG costs ~7 points
at p90 and the rest is competition mix — so the estimate lifts s16's ≥45 rate
~10% (6.2% → 6.8% of rows at 75'+), it does not restore 7.8%. And it is **shots
reweighted, not new information**: [[finding-live-reading-ceiling]] still holds.

`has_xg` still says what the FEED sent, so from these versions on
`has_xg = false` means *estimated*. Fixed on the way: `ht_pressure_agent` never
passed `has_inside`, so on ESPN rows s17/s18 scored shots-in-box as a real zero.
**s16 v5 · s17 v6 · s18 v4** — never pool with earlier versions.

## Polymarket already carried the clock (2026-09-06)

Found by the user looking at Polymarket's own page — "2H - 90", "0 - 1" — while
our board said `KICKED OFF?`. Their event carries:

```json
{"live": true, "score": "0-1", "period": "2H", "elapsed": "90", "ended": false}
```

🔑 **And it is on the LIST response, not only on a single-event query** — so it
was already in the bytes the Scout sweep downloads, and the board was inferring
liveness from resolved markets instead. Portland Thorns read as `board` with no
clock while the same payload said `2H, 59', 1-0`.

Best source available by a distance: no second request, no name matching (it IS
the event), 100% coverage of listed fixtures by construction, and it agrees with
what Polymarket shows the trader — which is where they will check.

`period` is `1H`/`2H` while playing and `FT`/`VFT` once over, so `finished`
comes from it rather than from three settled 1X2 rungs.

Scout's order is now **pm → ESPN → a resolved market → the listed kick-off**,
and the badge says which, because they are different claims. On a live board:
8 from Polymarket with minute and score, ~2 from ESPN, ~4 on board evidence,
~5 left on the clock alone — those last are competitions neither source tags,
where the weak claim is the true one.

⚠️ ESPN is still needed by the **pressure arms**: they want shots, corners and
possession, and Polymarket carries none of those.

## The Game Center, second pass — what only this database can show (2026-09-11)

Modelled on Sofascore's match page, differentiated by the one thing a stats site
does not have: **results joined to closing prices**. Four tabs — Overview · Stats
· Match · Markets — with `#stats`-style links that open the right one.

| panel | source | what makes it ours |
|---|---|---|
| **Brief** | Claude (`claude-opus-5`, fallback 4.8) | told to use only the page's numbers; no tips; small samples flagged |
| **Priced like this** | `priced_like.json` | every other market in the matches Pinnacle CLOSED at this price (47,740 on totals, 101,249 on 1X2) |
| **Stats** | our `matches` + `match_odds` | HT/FT splits (last 5 / 10 / real venue / season), each game with its closing odds |
| **Runs** | same, rarity from league base rates | "1 in N" at the league's own rate; only runs ≤5% shown, and the page says 68 are checked |
| **Against the closing price** | same | wins / overs vs what those closing prices implied — labelled as variance on 10 games |
| **Pressure curve** | `pressure_observations` | our agent's per-minute danger index, joined on PM's own `event_title` |
| **Match** | ESPN summary | timeline, pitch from position codes, box score, commentary, table, venue/referee/TV |

```bash
cd agent && source ../ingest/.venv/bin/activate
python priced_like_table.py      # rebuild site/app/lib/priced_like.json (reads ~145k matches)
```

🔑 **The Stats tab is only as fresh as Stage A — and Stage A's cache never
expired.** On 2026-09-11 the European leagues stopped at 08-27 and the
Bundesliga had no 2026-27 rows at all. A plain `--seasons 2026-27` re-run
"worked" and changed almost nothing: `download_csv` returned any cached file
as-is, so 21 of 22 leagues re-read their 08-28 snapshot and only the uncached
Bundesliga got new rows (Premier League: 10 matches in the DB, 30 played).
`--refresh` re-downloads (falling back to the cache if the server will not
answer) and `--current-season` picks the live season from the date:

```bash
cd ingest && source .venv/bin/activate
python stage_a_football_data.py --current-season --refresh --continue-on-error   # 869 matches, ~2 min
```

Daily in cron since 2026-09-11 behind `cron_guard.sh --daily 07:00 stage_a`
(log `ingest/stage_a_cron.log`, crontab backup `reports/crontab_backup_2026-09-11.txt`).
The tab still warns when a team's last game is 3+ weeks old.

⚠️ **The brief after kick-off gets no prices.** Its first in-play version read
Union at **6.06 while trailing 0-1 at 45'** and called it "an unusually wide
line" — the board prices the score. From `started` (board OR ESPN) the facts
carry `match_state: in play — prices withheld` and the cache key moves to its own
phase (`pre` / `pre-xi` / `live`), so a pre-match brief is never overwritten by,
or served as, the price-free one. Counts it would otherwise tally itself (H2H
draws — it once said three of four) are pre-computed in the facts.

💸 **Brief cost scales with fixtures, not visitors**: `unstable_cache` keyed on
slug + phase, 12h, so ≤3 Opus calls per fixture ever. Refused beyond 72h before
kick-off or 6h after it, so a crawler walking old slugs cannot buy one per URL.
~11s cold. A failure is thrown, never returned, so it is not cached.

**Team identity** (`teamform.resolveTeams`): `agent/team_aliases.json` first —
including its `__NOT_IN_MODEL__` verdicts, because "Inter Miami" scores 1.0
against our "Inter" under token containment — then `teamScore` over canonical
names + `team_aliases`, then **pairing**: two clubs on one board have shared a
competition inside 420 days, which is what separates Rangers from Queens Park
Rangers. Ties fail closed.

**Sides are never read from PM's title order.** ESPN is matched in both
orientations and returns `swapped`; the venue split, venue-scoped runs and the
brief all follow ESPN's `homeAway`. The pressure curve follows api-football's
`home`/`away` on its own rows.

ESPN traps, each of which produced a plausible page:
- `passPct` arrives as a FRACTION (0.8) beside `possessionPct` as a percent (65.7).
- `lastFiveGames[].score` is not from the team's side — Union's 2-4 home defeat
  read "4-2 · L". Rebuilt from `homeTeamId` + the two scores.
- A fixture is filed under its **US-Eastern** date; the index asks for both.
- `formationPlace` is not ordered by line; the pitch is drawn from position codes.

`teamname.shortTeam` replaced "first two words", which labelled every tile of
"1. FC Union Berlin" as **"1. FC"**. The priced-like block finds headlines BY
label, so server and client share the one function.

⚠️ **The pressure curve is public on the Game Center.** It shows our agent's
danger index per minute — the reading the private arms trade on — not the trades.
A decision for the operator, flagged when it shipped.

**Two `next dev` in one folder**: `next.config.mjs` reads `NEXT_DIST_DIR`
(unset in production) so a second session can preview on its own build dir —
`np-site-gc` in `.claude/launch.json`, port 3107, `.next-gc/`.

## Team pages — the Sofascore habit, with the price (2026-09-28)

`/team/<teams.id>-<name>` for every club in our database, and `/teams`, an index
by league (clubs with 3+ domestic league matches in the last 120 days). Linked
from the Game Center's Stats tab (both team names and every opponent) and from
each other (table rows, recent matches); every club is in the sitemap. A wrong
or missing name part redirects to the current slug.

| panel | source | what makes it ours |
|---|---|---|
| Next with a market | Scout board cache | fixtures resolved with `resolveTeams` (both sides together), 1X2 in the reader's odds format, both venues |
| Against the closing price | `matches` + `match_odds` | points vs the points the closing 1X2 expected (Σ 3·P(win)+P(draw)), wins and overs vs priced-in |
| Runs | `teamform.streaksOf` | league base rates, rarity shown, "17 patterns checked" printed |
| Numbers | `teamform.stats` | Last 5 · Last 10 · Home 10 · Away 10 · Season in one grid |
| League table | the season's results | **Priced** and **±** columns: points against what the prices expected |

```
site/app/lib/teampage.ts    teamPage(id) cached 3h · buildTable / assemble are pure
site/app/lib/teamSlug.ts    teamHref(id, name), client-safe
site/app/team/[slug]/       page.tsx (server, metadata, SportsTeam JSON-LD) · TeamView.tsx
```

⚠️ **The table is Stage A's.** It is computed from `matches`, so it is only as
fresh as the last Football-Data CSV (the page prints the latest result date),
with no points deductions and no conference split.

🐛 **Three La Liga fixtures are in `matches` twice** (17-20 Aug 2026, match ids
301761/314839, 305170/307839, 305171/307840): the same game under two spellings
of one club ("Ath Madrid"/"Atl. Madrid", "La Coruna"/"Dep. A Coruna",
"Vallecano"/"Rayo Vallecano"). They are the only such pairs in the database.
`teamform.dedupeGames` (a team cannot play twice at one kick-off) and the
table builder both keep the lower-id row, so the Game Center and the team pages
no longer count them twice. **The rows themselves were not deleted.**

Also fixed: `.gcx-table th` out-ranked `.gc-r`, so every numeric table header
(the Game Center's standings included) sat left of its column.

### Display names, the Teams tab and club search (2026-09-29)

🔑 **Our canonical names are Football-Data's abbreviations** ("Sp Lisbon",
"Ath Madrid", "Nott'm Forest", "M'gladbach", "Sociedad"). They stay the join
key everywhere; what the site SHOWS now comes from
`site/app/lib/team_names.json` through `lib/teamDisplay.ts`, written by
`agent/team_display_names.py` from ESPN's team list, league by league. 395 of
398 listed clubs are named; the rest keep the canonical. Team page titles,
slugs (`/team/480-sporting-cp`), tables, opponents, the Game Center's Stats tab
and H2H all use it. Re-run it when promoted clubs arrive:

```bash
cd agent && source ../ingest/.venv/bin/activate
python team_display_names.py --dry-run   # every rename, nothing written
python team_display_names.py
```

⚠️ A one-word ESPN short name ("Atlético") scores 1.0 for Athletic Bilbao as
readily as for Atlético Madrid, and a greedy assignment then gives it to
whichever club is listed first. Short names are weighted 0.9 and **two clubs
tied for one ESPN team are both left out**; five hand overrides, each with its
reason, cover the rest.

- **Teams** was a tab between Home and Lab; it left the menu on 2026-10-10
  (the user's call). `/teams` and the club pages stay, reached from the nav
  search and the Game Center.
- The nav search suggests clubs as you type: `/api/teams` (the listed clubs
  plus every spelling we hold: canonical, ESPN, Polymarket, the database's
  aliases), fetched on the first focus only, matched on whole names and word
  prefixes, ties broken by division. Enter with no club highlighted keeps the
  old behaviour (a board search, or a pasted Polymarket link).
- 🐛 From 761 to ~845px the nav was wider than the window and "Sign up" was cut
  off; the fifth tab would have pushed that to ~935px. A 761-1000px band now
  tightens the tabs and the box, and Pricing drops out below 900px.

## Lab and Wallets open on a result, free (2026-10-10)

Both tool pages were a headline, an empty box and a glossary, and every
example hit a sign-in wall, so a visitor never saw what either one does.

| | free, no account | metered (3/day free) |
|---|---|---|
| **Lab** | the picker ("Back [Draw] in [Serie B] at [odds]") and 6 popular tests, via `/api/lab/quick` | a theory in your own words (`/api/backtest`, a Claude call) |
| **Wallets** | the sports leaderboard's top 12 (week · month · all time) and the 5 traders we wrote up | any other wallet |

- 🔑 **The free Lab path never runs a spec the browser sent.** It takes an
  example id or three picker choices and builds the spec on the server
  (`lib/labQuick.ts`), so everything that can run free is a finite set and is
  cached for a day (`lib/labRun.ts`). The typed path uses the same `runSpec`,
  so a picked test and the same test written out cannot disagree.
- The Lab opens on "Draws in Serie B": **+4.66% ± 4.06 on 5,452 bets with CLV
  −0.07%**, which the page calls "Made money, but it looks like luck". The
  plain verdict (`plainVerdict` in `lab/LabResult.tsx`) reads the CLV, which
  `verdict()` in lib/backtest does not.
- `db/074` adds `run_backtest_recent(spec, lim)`, the last games a test would
  have bet. ⚠️ **Its WHERE clause is a copy of `run_backtest`'s** (live in the
  database, migration on the Stage J branch). A filter added there must be
  added here. Applied 2026-10-10. Count parity checked on 3 specs under 50 bets.
- Wallets: `data-api /v1/leaderboard?category=SPORTS` (there is no `SOCCER`
  category) and `gamma /public-search?search_profiles=true` for names. The
  leaderboard profit is Polymarket's, GROSS of fees, and the page says so.
  Free reads go through `sharedCache` for 12h, with in-flight requests coalesced,
  so each free wallet is walked at most twice a day.
- The report now opens on `WalletSummary` (4 numbers, skill-or-luck from the
  event bootstrap, a plain reading, the latest 10 positions) with the old
  report behind "Show the full analysis". `WalletProfile.recent` is site-only;
  the Python has no equivalent and `--verify-site` does not read it.

## The Game Center's CHEAP cards — corrected, and on the record (2026-10-26)

Asked by the user: "if I back every CHEAP card long-term, do I make money?"
Not known, and the cards were biased towards saying yes on Unders.

**The late-goal table runs low on the fixtures Polymarket lists.** Measured on
`pressure_observations` (PM-listed, api-football finals, one row per fixture
per even minute), out of sample by date: the real rate beat the table by
**+2.0pp on one more goal and +3.3pp on two**, in every minute band (+10pp on
the 143 Big-5 fixtures, so it is not only the imported leagues). Every Under
therefore read cheap and every Over rich for that alone.
`agent/late_goals_recalibrate.py` fits `logit(p') = logit(p) + a + b·(m−55)/35`
per rung on 1,189 fixtures (a = +0.13 / +0.22) and writes
`site/app/lib/late_goals_calibration.json`. Out of sample the bias falls to
−0.8 / −0.6pp and log loss improves. `gamecenter.lateGoalRate` applies it
**only if the calibration's `table_built_at` matches the table's** — rebuild the
table, refit this. `looks.ts` now uses that one lookup (it had its own copy);
cards say "corrected for PM games". ⚠️ The pressure agents' own copy of the
table is untouched.

**A disputed score builds no goal card.** Rizespor v Trabzonspor, 33': the
live score said 1 goal, the ladder already priced 2, and the page called Under
2.5 at 10.00 "+18.9pp cheap". When the live total and a certain ladder total
disagree, `buildLooks` builds nothing — a wrong score always looks like edge
(the sweep's phantom goals, again).

**The forward record** — `look_observations` (db/081, RLS on, no grants):
`site/scripts/record-looks.ts` builds each live fixture's payload with the
page's own route handler and writes every CHEAP card on a real book, once per
(fixture, card, score), with the raw and corrected fair. `--settle` pays on
the CLOB `winner` flag of the token; `--report` prints hit vs ask vs fair and
1u net of the fee. Read hit vs ask first; a yield needs thousands of rows.

```bash
cd site && set -a && source .env.local && set +a
NP_PUBLISHER=1 npx tsx scripts/record-looks.ts --dry-run   # one cycle, nothing written
NP_PUBLISHER=1 npx tsx scripts/record-looks.ts             # forever, 60s (BOARDS_DIR reads the publisher's scout.json)
NP_PUBLISHER=1 npx tsx scripts/record-looks.ts --settle
NP_PUBLISHER=1 npx tsx scripts/record-looks.ts --report
cd ../agent && python late_goals_recalibrate.py --dry-run  # refit report
```

## Results against the price — Yesterday · Today · Tomorrow (2026-09-29)

`/results/<day>`: every finished Polymarket soccer fixture of a day, with the
1X2 price at kick-off, what happened, the day's line ("favourites won 54 of
97; the prices expected 48.4") and the games the market gave least. The soccer
board has a Yesterday · Today · Tomorrow · Next 48h strip; Yesterday is this
page, the others filter the board by the READER's calendar day
(`lib/localDay.ts`).

| | |
|---|---|
| `db/059` `pm_results` | one row per fixture event; RLS on, no policies |
| `lib/pmResults.ts` | `computeDay` (Gamma + CLOB history), `favRecordFor`, `storeRows`, `readRange`, `calibration` |
| `/api/cron/pm-results` | Vercel Cron daily 05:17 UTC (the two days before); `?day=`, `?from=&to=` (backfill, returns `next`), `?dry=1` |
| `/results/[day]` | server page + `ResultsView`; `/results` redirects to yesterday |

Measured on Sunday 2026-09-27 (`?dry=1`, 12s): **95 fixtures, 95 priced, 95
resolved.** The price is the CLOB's own history at the last point at or before
kick-off (inside the kick-off minute on 97 of 98 in the prototype; the three
Yes prices summed to 1.005 at the median), normalised. The outcome is
Polymarket's RESOLUTION (exactly one Yes paid), never the score. 60 of 98
events carry PM's own final score; the rest show the outcome only. History
exists back to at least March 2026 (10/10 fixtures of 2026-03-14 priced), so a
backfill fills the calibration table at once:

```bash
curl "https://<deployment>/api/cron/pm-results?from=2026-03-01&to=2026-09-27"   # repeat with from=<next>
```

**The favourite's record at its price** (`fav_record`, frozen at write time,
games BEFORE the kick-off only): Polymarket's own earlier fixtures of that
name at ±7.5pp, and for clubs our closing odds (Pinnacle, else the average).
Measured so far, for CLUBS against Pinnacle's close only: a club's
wins-minus-priced-wins in one season correlates **0.004** with the next over
**4,455 club seasons**, and **0.040 over 646 pairs** as a 60–75% favourite.
That rules out one method (season-level residuals of clubs vs the close). It
says nothing about national teams, about Polymarket's own price (thinner, more
public money on famous names), or about finer splits — all untested. Open
hypothesis: **famous national teams are overpriced as favourites on
Polymarket**; it needs the international odds stage below and the
`pm_results` backfill.

⚠️ **National teams have no odds in our database.** 8,394 international
matches since 2015 (106 of Germany's), zero with odds. Free sources are thin:
ESPN's pickcenter (DraftKings) only from 2024-09 (10 completed Germany games),
Polymarket from 2024 (20). A long history needs a new stage: The Odds API's
historical endpoint (paid plans, from June 2020), Betfair Historical Data
(free BASIC, from 2015, needs a Betfair account — may not open from
Portugal), or OddsPortal (from ~2004, but its terms forbid scraping). **A
decision for the operator; asked 2026-09-29.**

Seeded by hand on 2026-09-29 with 27 and 28 September (126 rows, no
`fav_record`) so the page had data before the first cron; the first backfill
run fills their favourite records (`rowsMissingFav`). A cancelled fixture
(`period = CAN`) has no outcome whatever its markets paid. Dates on this page
are spelled from a table, not `toLocaleDateString`: Node writes "Sep" where
Chrome writes "Sept", which broke hydration.

## Pinnacle's close, measured — and a club strategy that beats it (2026-09-29)

`agent/pinnacle_audit.py` measures Pinnacle's close against results (101,469
matches, 2012-2025, Football-Data's raw CSVs cached in `agent/.cache/pinnacle_audit/`).
Full numbers in `reports/pinnacle_audit_2026-09-29.md`.

```bash
cd agent && source ../ingest/.venv/bin/activate
python pinnacle_audit.py --calibration --scan --clubs
python pinnacle_audit.py --picks 2026      # this season's clubs, from earlier seasons only
```

- **Favourite–longshot bias replicates train → test.** Heavy favourites win
  2.4-3.4pp more often than the de-vigged close; away 8.0+ win 1.2-2.1pp less
  (drifters in top divisions −4pp). At the best price across books favourites
  under 1.6 return **+2.1% / +3.2%**.
- Early season, promoted teams, league identity: no replication (778 cells, BH; the 9 that replicate are all favourite/longshot).
- Team residuals do not persist in general (season → season 0.004), **except
  specific clubs as heavy favourites** (corr 0.34 across 42 clubs).
- 🔑 **H-FAV-CLUBS (id 42):** rolling picks of clubs with a shrunk ≥+4pp record
  as <1.60 favourites. **+5.91% ±2.56 at Pinnacle's own close, n=1,792,
  2015-25**, 10 of 11 seasons positive, team-clustered CI [+2.6, +9.0], +3.6%
  without the top three clubs; control (every heavy favourite) +0.01%. Forward on
  2026-27: 42 bets, −0.4% ±18.6 — too early to read.
- **H-LONGSHOT-NO (id 43):** buy No on away longshots on PM. Needs PM's own
  calibration first (the `pm_results` backfill).
- ⚠️ **Football-Data's 2026-27 files have NO Pinnacle columns.** They carry
  Betfair Exchange close (BFEC) and team xG (HxG/AxG) instead. Stage A must
  load those, or every "Pinnacle (closing)" reader is blank this season.

## Live stats coverage — measured 2026-08-19

"More leagues" turned out not to be a stats problem. Over three days of
`pressure_observations`:

| | fixtures | ever got stats |
|---|---|---|
| PM lists a board | 107 | **107 (100%)** |
| PM lists nothing | 715 | 0 — never asked |

⚠️ That table used "has shots" as the proxy for "measurable", and it is the wrong
proxy: **xG is 40% of the danger index and api-football publishes it for only 60%
of the PM-listed fixtures** (94 of 164 in the 15-25' window). A fixture without it
scored out of 60 rather than 100, and against a threshold calibrated on the mixed
population **not one of them ever cleared it** — 13.2% of fixtures with xG reached
25 against 0.0% without, at a p90 of 15.3 versus 26.1. So the threshold was partly
selecting "leagues that publish xG", not pressure. Fixed by renormalising the
remaining weights when the feed carries no xG (`live_tracker.danger_index`,
`has_xg`); those fixtures now clear 25 about 10.8% of the time. Strategy 16 keeps
the old measurement deliberately — 78 settled entries and 154k rows are recorded
against it.

The binding constraints, in order:

0. **PM ↔ api-football name matching — 56% on a 27-board snapshot**, almost all
   one-sided transliteration (`Panaitolikós GFS`/`Panetolikos`, `FC Andijon`/
   `Andijan`). Largest *fixable* loss in the tradeable universe. The remedy is
   already built: `python learn_fixture_aliases.py --days 1 --apply`, which only
   ever adds pairings and verifies that invariant before writing. Run on
   2026-08-19: 56% → **70%**. Worth repeating periodically.
1. **PM board coverage.** Only **13%** of the live fixtures api-football reports
   have a Polymarket board at all. Nothing in our code changes that.
2. **Machine uptime — 78%** over four days (4,465 of 5,760 minutes), with gaps of
   6h, 5h16 and 4h42. Most sit in the 05:00-10:00 UTC quiet window, but the 6h
   gap on 08-15 ran straight through prime European kickoff time. This is the
   only large lever we control, and it is a `caffeinate`/scheduled-wake problem,
   not a code one — see [[cron-sleep-guard]].
3. **api-football's own per-league coverage.** Queryable, not guessable:
   `/leagues?id=<id>` returns `seasons[].coverage.fixtures.statistics_fixtures`.
   La Liga, Primeira Liga, Brasileirão, Liga Profesional all true; CONCACAF
   Central American Cup genuinely returns empty.

Quota was never the constraint at any point: **3,246 stats calls over ~4,000
cycles** (under one per cycle) against 75,000/day on Ultra.

Changed on the strength of the above:
- `PressureSignals.league` now carries the competition, and all three agents write
  it. It was NULL on **all 81,917 rows**, which is why "which leagues are we
  missing" could not be answered from our own data at all.
- Fixtures PM does not list are ranked LAST instead of refused: they can never be
  traded, but the pressure model can only ever be fitted on data recorded
  forward, and an unlisted 0-0 teaches that fit exactly as much as a listed one.
- `ENRICH_BUDGET_PER_CYCLE` 25 → 40 so that spare capacity can reach them. Worst
  case 59k/day against the 75k limit; the measured figure is a small fraction of
  that.
- The danger index renormalises when the feed has no xG, which roughly doubles the
  measurable pool. Thresholds were re-set on the corrected axis, because the axis
  moving silently changes what a threshold means: the favourite arm's 25/15 was
  p90/p75 before and only p78/p52 after, so it went to **30/20** to keep the
  strategy that was specified. The first-half arm's 25 was p92 and is p88 — kept.

---

## NFL Every Game — one bet on every NFL game (paper, 2026-09-13)

By the user's decision: every NFL game Polymarket lists gets exactly one bet, of
the agent's choosing, with profit as the objective. Strategy **"NFL Every Game"**,
hypothesis `H-NFL-SHARP`, table `nfl_candidates` (db/051), cron `*/5`.

```bash
cd agent && source ../ingest/.venv/bin/activate
python nfl_agent.py --once --dry-run   # the board, nothing written, no credits spent
python nfl_agent.py --once             # what cron runs: bet, read closes, settle
python nfl_agent.py --report           # EDGE vs FORCED, net of fee, CLV
python nfl_model.py --validate
python -m pytest tests/test_nfl_agent.py -q
```

**The choice is the strategy.** Per game it prices every full-match token —
moneyline, ~30 spreads, ~40 totals, both sides, ~150 — against the de-vigged
Pinnacle line (Odds API; a median of other books until Pinnacle posts) and buys
the best net EV at the CLOB ask, fee included.
- **EDGE**: EV ≥ 1.5% where PM's line is the same half-point Pinnacle quotes
  (`sharp_exact`), ≥ 3% where it is read off the model (`sharp_model`); from
  24h out; 1u; needs a sharp snapshot fresh for its distance to kick-off.
- **FORCED**: inside 40 min with no bet, the best EV on the board whatever its
  sign, 1u. This is what "every game" costs. Never pool the two in a yield.
- **1u flat on both since 2026-09-19**, like every other agent (it was
  quarter-Kelly 0.5-3u / 0.5u). The 15 earlier trades were restated to 1u —
  stake and payout ×(1/stake), so no bet's result changed; before-state in
  `reports/nfl_stake_restate_2026-09-19.json`. At that point: 12–3, +9.75u net —
  see [the first week's results](#the-first-week--the-board-answered-the-clv-did-not-2026-09-20).

🔑 **Pinnacle quotes whole numbers, PM only half-points** — so even PM's main
spread is usually not directly comparable (Pinnacle −6 vs PM −6.5). `nfl_model.py`
does the translation: P(margin = k) ∝ Normal(μ, σ) × m(k), key-number factors
fitted by IPF on nflverse 2012-2025 (**m(3) = 2.67, m(7) = 1.74, m(1) = 0.82**),
with **μ and σ solved per game from Pinnacle's spread AND moneyline**. One
global σ ran 1.3-2.1pp short of Pinnacle's own ML on every 6.5+ favourite; the
per-game fit reproduces all 14 week-1 MLs within 0.5pp.

⚠️ **Measured model error, and the haircuts sized to it.** Totals match the
empirical rate within one SE out to ±14.5 points. Spreads miss by 2-4pp in both
directions (1-3.5pt favourite covering s+3.5: 0.333 real vs 0.364 model;
6-7.5pt favourite by 15+: 0.307 vs 0.266). So spread alternates are docked
1.0pp + 0.35pp/point (cap 4pp) and not priced beyond 10 points; totals 0.5 +
0.1/pt. The first dry run, before those haircuts, wanted Eagles −14.5 at 0.22 —
8.5 points out, exactly the tail where the model was least checked.

**Week 1, first board (13 games):** best token per game −2.4% to +0.8% EV —
the soccer finding again (PM's mid sits on Pinnacle; the loss is spread + fee).
No EDGE bet; today's bets are FORCED. Expect FORCED to lose ~1-2%. ⚠️ The EDGE
arm has fired since (4 bets by 09-20, all on `sharp_model` alternates bar one).

- Odds API: 3 credits per snapshot (3 markets, ≤10 books), rationed by the
  nearest unbet game (180 / 45 / 20 min freshness at 24h / 150m / 40m), plus one
  close read at ≤12 min for games already bet (`clv` = sharp close fair / entry
  − 1). Below 60 credits only forced bets and closes may fetch.
- Self-settling from the CLOB winner flag; a 50-50 tie pays 0.5/entry
  (`void`). ⚠️ `resolver.py` now skips `rules->>'self_settling' = 'true'` — it
  maps "first outcome won" to a win, which is wrong for any Under or dog.
- Sides come from outcome labels through PM's `teams` list; the pricing is
  team-relative, so home/away never matters. Gamma's `bestBid/bestAsk` are
  outcome 0's; outcome 1 trades at `1 − ask / 1 − bid`.
- ⚠️ The cron interpreter is **Python 3.9**: no same-quote nested f-strings.
- 🐛 **`strategies_id_seq` was handing out an id that already existed** (19,
  `is_called = false` — s19 was inserted with an explicit id). The first real
  run died on it; `setval` fixed it 2026-09-13. Any new strategy insert — the
  Lab's SAVE AS AN AGENT included — would have hit the same wall.
  `pm_markets_id_seq` sits at 18,180 under one stray row at 1,865,334; harmless
  until the sequence gets there, left alone.

⚠️ **Corrected the same day, at the user's challenge.** The FORCED "~1-2% loss"
above is the cost of TAKING, not of the price: on the 48 tokens Pinnacle prices
exactly, average EV is −4.00% at the ask and **+0.53% at the bid** (median
+0.63%, 35/48 positive — an upper bound; fills and adverse selection are not
modelled, and [[finding-maker-adverse-selection]] went against resting bids in
soccer). PM also pays makers here: $500/day pools (`rewardsDailyRate`) on the
ML, spreads, totals and 1H spreads of every game, for ≥1000 shares within 2.5¢,
and fees are `takerOnly`. And "n ≥ 200 bets, a season" was bad statistics: P&L
at ~2.0 odds needs ~9,600 bets to see +2% (200 gives ±14pp), CLV needs tens, and
whether PM misprices Pinnacle is answered by `nfl_candidates` (~1,000 priced
tokens per snapshot) in days, with no bets. Also measured: **0 violations in
13,801 ladder pairs** (no internal arbitrage), and **~163 of ~381 markets per
game settle before the final whistle** (end of Q1, half time, end of Q3) —
three settlement windows per game against soccer's one.

### The first week — the board answered, the "CLV" did not (2026-09-20)

Weeks 2 and 3, 09-13 → 09-20: **29 games seen, 28 bet** (Colts–Chiefs was still
4h from kick-off, outside the T−40 window — not a miss). 15 settled.

| arm | n | settled | won | net yield | 95% CI |
|---|--:|--:|--:|--:|---|
| EDGE | 4 | 1 | 1 | — | — |
| FORCED | 24 | 14 | 11 | +47.3% | [−12.9, +107.5] |
| **ALL** | **28** | **15** | **12** | **+65.0%** | **[−0.9, +130.9]** |

⚠️ **+65% is not a result and the p-value does not rescue it.** 12 wins against
the 8.66 those prices implied is an exact Poisson-binomial **p = 0.046** — which
sounds like something until you ask what effect size n=15 can resolve: the
per-bet net return sd is 1.258, so a ±2pp CI needs **15,192 bets**. The only
hypothesis 15 bets can distinguish from zero is a +65% edge, which nobody is
claiming. Two longshot overs at 0.23/0.24 are +6.5u of the +9.75u.

🔑 **The `clv` the report prints is not closing line value.** It is
`fair_at_close / entry_ask − 1` — **our model against PM's ask**, not price
against price. With the sharp line barely moving in the hours to kick-off, that
quantity is just the entry edge re-stated, gross of the fee and the haircut the
entry EV already paid. Decomposed over all 23 closes:

| | mean | 95% CI | positive |
|---|--:|---|--:|
| stored `clv` | **+3.31%** | [+1.56, +5.07] | 20/23 |
| = entry gross edge (`fair_raw`/ask − 1) | +4.04% | [+2.61, +5.47] | 22/23 |
| + **actual line movement** (`fair_close`/`fair_raw` − 1) | **−0.71%** | [−1.50, +0.08] | **5/23** |
| PM's own price move (`pm_close`/ask − 1) | −0.48% | [−1.30, +0.34] | 4/23 |

So the sharp line moved **against** these bets, and PM's own price moved against
them too. Put on the EV's own basis — the haircut applied to the close, the
[[nfl-agent]] defect found 09-14 and still unfixed — the stored +3.31% becomes
**+0.78% CI[−0.52, +2.07]**, i.e. nothing. On the 3 `sharp_exact` closes, which
carry no haircut and so were never inflated, it is **−0.31%** with line movement
−1.32% and 0/3 positive.

⚠️ `--report`'s own caption says this number "says whether EDGE bets beat the
line (tens of bets suffice)". It cannot: it does not measure the line. Fixing it
means reading PM's own closing ask for the same token (`pm_clv` already does) and
applying the haircut to `fair_close`; until then **quote `pm_clv`, never `clv`.**

**What the board did answer.** `nfl_candidates` is the well-powered arm this file
predicted would settle it in days, and a week in it has: **16,635 rows · 2,340
tokens · 258 snapshots · 29 games.**

| fair source | market | n | EV@ask | fair−ask | fair−bid | spread |
|---|---|--:|--:|--:|--:|--:|
| `sharp_exact` | moneyline | 483 | −4.62% | −0.90pp | +0.10pp | 1.00pp |
| `sharp_exact` | spreads | 199 | −3.46% | −0.54pp | +0.48pp | 1.02pp |
| `sharp_exact` | totals | 245 | −3.38% | −0.52pp | +0.49pp | 1.01pp |
| `sharp_model` | spreads | 7,036 | −10.65% | −3.42pp | −1.82pp | 1.60pp |
| `sharp_model` | totals | 8,672 | −8.72% | −2.10pp | −0.25pp | 1.86pp |

On the 927 `sharp_exact` tokens with a two-sided book, clustered by game:
**ask −3.98% CI[−4.19,−3.78]** (6/927 positive) · **bid +0.60% CI[+0.45,+0.75]**
(602/927) · **mid −0.52% CI[−0.71,−0.34]**. The day-one reading on 48 tokens
(−4.00% / +0.53%) held at 19× the sample with the CI now tight. The mid sitting
~0.5pp below fair *on both sides of a ladder* is PM's mid overround, not a
direction to trade — the soccer finding [[finding-pm-mid-is-pinnacle]] again.

🔑 **The agent is mostly buying the expensive half of its own board.** 23 of 28
bets are `sharp_model` alternates, where the measured ask sits 2.1-3.4pp above
fair against 0.5-0.9pp on the lines Pinnacle prices exactly — and where the
claimed edge is the same size as the haircut (mean haircut 2.54pp, mean fee
1.03pp, mean entry EV −0.62%). FORCED takes the best EV on the board, and on
alternates that "best" is largely model error the haircut is meant to absorb.
Nothing here is evidence the choice is wrong; it is a reason the EDGE arm's
`sharp_exact` bets are the only ones worth reading a yield off.

### The decline was old odds, and v2 stops using them (2026-12-27)

At 225 settled bets the record was +4.99u before the fee and −0.49u after it, down
from a peak of +18.9u on 11-08. The Odds API plan (500 credits a month, shared by
three agents) runs out mid-month. A FORCED bet then took the best EV against
whatever snapshot was left, 2 hours to 10 days old.

- **The record**: 35 forced bets on odds older than 25 minutes, −10.3u net; the
  other 190, +9.8u net. Forced bets on odds under 20 minutes old returned +12.1%
  gross [−5.6, +29.3] (n=129), on odds over 3 hours old −37.3% [−72.5, +3.3] (n=29).
  Permutation p = 0.02, one-sided, and the split was chosen after looking.
- **The replay**, which does not depend on results: on `nfl_candidates`, choose with
  the line of h hours ago at the current ask, then score that pick on the fresh line.
  Net EV given up against the fresh pick: 2-6h −1.31pp [−2.01, −0.70] (50 games),
  6-14h −1.82 [−2.66, −1.09] (37), 14-30h −2.20 [−2.88, −1.54] (42). At 14-30h the
  old line claimed +1.34% and the fresh one said −2.70%.
- **What it does not show**: an edge. The best fresh pick per game is worth about
  0% after the fee (−0.01, −0.09 and −0.50% in the three samples), and forced bets on
  fresh odds still lose 0.6% to Polymarket's close.

**obs_version 2**: a forced bet uses an Odds API line at most 25 minutes old, else
DraftKings' current line from ESPN's scoreboard (free), else Polymarket's mid. An
edge bet still needs a fresh Odds API line. Reading the sharp close no longer
spends the credit reserve. Every game is still bet. `--report` splits by version.

**Resting a bid instead of taking, screened on the same table**: 661 tokens on the
exact Pinnacle lines, 156 games, a bid joined at the first snapshot and called filled
when a later ask reached it. The 213 filled ended −1.22% [−1.51, −0.94] against the
last mid and −1.45% [−1.90, −0.98] against the last sharp line; the 448 not filled
ended +2.41%. So the +0.60% measured at the bid does not survive being filled when
the bid is left alone for hours. Snapshots are sparse and fills at the bid without
the ask reaching it are missed, so this is a harsh reading. Next test: a bid
repriced on every new line, on a tape that records trades.

### A result before the venue says so (2026-09-20)

The record read OPEN for hours on games everyone had watched finish. Not a bug
in the settler — **Polymarket had not resolved the markets.** `settle()` waits
for the CLOB `winner` flag, and measured on the first 15 settled trades that
flag lands **3.25h-6.0h after kick-off (median 4.9h)** while our settle gate
opens at **3.0h — earlier than the flag on 15 of 15**. So the window always
exists: `closed=False`, `winner=False`, and an ask already reading 0.996.

`provisional(...)` grades those trades from the **final score** (ESPN,
`STATUS_FINAL`) into `provisional_result` / `provisional_detail` /
`provisional_source` / `provisional_at` (db/056). **`result` and
`payout_units` are never touched**, so no yield, CLV or `--report` number moves
— it is a display state, not a settlement.

🔑 **The game STATE gates it, never the clock.** On the first run the 3h gate
had already passed on **Packers 17-17 Jets heading to overtime** and on
**Browns 23-19 Buccaneers, suspended**. Both would have graded an outcome that
had not happened; neither is `STATUS_FINAL`, so neither was graded. The other
six were: 3 won, 3 lost, agreeing with what the price already said.

Grading is `nfl_agent.grade()`, pure and tested (19 cases). `line` is signed
from the **bought team's own side** — Lions −7.5, Giants +6.5, as db/051 stores
it — so a spread is `mine − theirs + line`, a whole-number push is `void`, and
a `side` naming neither team returns None rather than a guess: a side error
inverts the bet instead of blunting it.

**It also audits itself for free.** Where the venue HAS resolved, our grading is
compared with its verdict and a disagreement is logged loudly — the
`rule_correct` arm of db/039, on every trade, at no extra cost.

⚠️ Nothing renders this yet; the columns are there for the page to read.

### Who pays — the NFL profit map (2026-09-13)

The user's correction, taken as the frame: the premise is PROFIT, and a taker's
pricing edge against Pinnacle is one mechanism out of many. Start from *who pays
you and why*. Measured the same afternoon:

| payer | mechanism | measured |
|---|---|---|
| the platform | liquidity rewards — `clobRewards` on ML, spreads, totals, 1H spreads of all 13 week-1 games, **started 2026-09-13**; score ((v−s)/v)²·size, sampled each minute, paid daily, one-sided at 1/3 | 53 markets — but pools are switched on only **~1 day before kick-off** (the 12 games of 09-13 + SNF; MNF and week 2 none) and **every book is cleared at kick-off** (`clearBookOnStart = True`). The rate is per day, the window is hours: a 1000-share quote 1¢ off mid on all 43 real-book rewarded markets from 15:15Z to each kick-off ≈ **$96 on ≈$42k of collateral (0.23%)**, before fills. Best: Cowboys −3.5 $18, 1H Lions −4.5 $7 (alone). ⚠️ My first "≈5-10%/day" multiplied a daily rate by a day the pool does not run and read placeholder books (Bucs −20.5 1H "at 0.49") as empty ones — corrected the same hour |
| impatient takers | spread capture as maker; being the only maker on empty books (props: **2 of 292** have a book) | exact tokens +0.53% at the bid (ceiling) |
| the rules | props resolve **"Under" if the player does not play** (books void) → Under worth + P(inactive); ML tie → 50-50; quarter markets exclude OT, game totals include it | read from each market's `description` |
| time | ~163 markets/game settle mid-game (Q1, half, Q3); garbage-time near-certainties | `nfl_live_recorder.py` records it from today |
| parlay buyers | Combos are RFQ: makers quote in 400ms, payout ≈ product of legs + the maker's margin — a quoter's business | not yet: needs quoter access |
| — | internal ladder arbitrage | **dead: 0 of 13,801 pairs** |
| — | futures logic (SB ≤ conference) · MVP Σbid 1.016 | **dead**: constraint holds on 33 teams; 37 legs of fee eat the 1.6% |
| — | wind ≥15, cold, referees, rest, home dogs vs the CLOSE | **dead vs the close** (all inside the 95% band, n=65-3,794); alive only if PM lags Pinnacle |

`nfl_live_recorder.py` (cron every minute, 15 min before kick-off to 5h after):
every market of every live game from Gamma, the CLOB book of the six main
families via one `POST /books`, and ESPN's scoreboard with per-play win
probability (`situation.lastPlay.probability`). Files, not the DB (quota):
`agent/data/nfl_live/YYYY-MM-DD.jsonl.gz`, one gzip member per minute.

## Nations League Every Game — the NFL agent on soccer (paper, 2026-09-27)

By the user's decision: every UEFA Nations League match Polymarket lists gets
exactly one bet, of the agent's choosing. Same structure as
[NFL Every Game](#nfl-every-game--one-bet-on-every-nfl-game-paper-2026-09-13):
EDGE (EV ≥ 1.5% exact / 3% model, from 24h out, fresh sharp snapshot) and FORCED
(inside 40 min with no bet, the best EV on the board), 1u flat, never pooled.
Strategy **"Nations League Every Game"** (created on the first real run),
hypothesis `H-UNL-SHARP`, table `unl_candidates` (db/058, applied 2026-09-27).

```bash
cd agent && source ../ingest/.venv/bin/activate
python unl_agent.py --once --dry-run   # the board, nothing written, no credits spent
python unl_agent.py --once             # what cron runs: bet, read closes, settle
python unl_agent.py --report
python -m pytest tests/test_unl_agent.py -q
# crontab:
*/5 * * * * cd $WORKDIR/agent && $PYTHON unl_agent.py --once >> $WORKDIR/agent/unl_agent.log 2>&1
```

- **Candidates:** the three 1X2 questions (Yes AND No on each), every goals
  line, every half-line handicap, BTTS — from the main event and its
  `"- More Markets"` sibling only, filtered on `sportsMarketType`.
- **Fair value:** de-vigged Pinnacle 1X2 / main total / main handicap through
  The Odds API (`soccer_uefa_nations_league`, 3 credits a snapshot, the SAME key
  as the NFL agent, same rationing). Alternates come from `soccer_line_model.py`:
  Dixon-Coles Poisson with λ_h, λ_a, ρ solved per match to reproduce the 1X2 AND
  the main total exactly (pure Python, no scipy). Asian quarter totals (2.25)
  never anchor it — their price is not P(over). Haircuts: totals 0.75pp +
  0.75/goal (cap 2.5), handicaps 1.0 + 1.0/goal (cap 3), BTTS 1.5; nothing past
  2 goals from the sharp line.
- **Names:** national teams fold through `unl_agent.canon` (Türkiye/Turkey,
  Czechia/Czech Republic…) and match only on equal keys. Home/away comes from
  the odds feed; PM's title order is a label, never a side.
- **Settlement:** the CLOB winner flag; provisional grading from ESPN
  `uefa.nations`, `STATUS_FINAL`/`STATUS_FULL_TIME` only. `self_settling`, so
  `resolver.py` skips it. The report quotes `pm_clv` (price against price),
  not the NFL agent's model-vs-ask `clv`.
- 🐛 **Asian totals were dropped — fixed 2026-09-28.** When Pinnacle's main
  total was 2.25 / 2.75 / 3.0, the model got no total at all and guessed the
  goal count from the 1X2. Every totals, BTTS and handicap price read off that
  guess was wrong by several points, and the agent bought it as edge: pt#6188
  Türkiye–Italy Under 2.5 (+7.6%), pt#6194 Belgium–France Under 2.5 (+5.1%),
  plus the FORCED pt#6185 Norway–Portugal Under 2.5 and pt#6186 Germany–Greece
  BTTS No (all `sharp_total_line` NULL). Now an Asian total anchors the fit
  through its zero-EV condition (`soccer_line_model.asian_over_ev`), only a
  half line prices a token exactly, and with no total at all only the 1X2 may
  be priced (`Sharp.goals_ok`). ⚠️ Those four trades stay in the record, but
  their EV and their EDGE label came from the bug — never read a yield off them.
- ⚠️ Without `THE_ODDS_API_KEY` credits it can still bet every match, FORCED
  at PM's own mid — which by construction has negative EV at the ask.
- ⚠️ The Nations League tag on Gamma was not verified live when this was
  written (the build container could not reach Polymarket). `is_unl` accepts
  any tag/series/slug containing "nations league" and refuses CONCACAF; the
  first `--dry-run` log line prints how many soccer events it scanned and how
  many it kept — read it.

## NBA Every Game — the NFL agent on basketball (paper, 2026-10-06)

By the user's decision: every NBA regular-season, play-in and play-off game
Polymarket lists gets exactly one bet, of the agent's choosing. Same structure
as [NFL Every Game](#nfl-every-game--one-bet-on-every-nfl-game-paper-2026-09-13):
EDGE (EV ≥ 1.5% exact / 3% model, from 24h out, fresh sharp snapshot) and FORCED
(inside 40 min with no bet, the best EV on the board), 1u flat, never pooled.
Strategy **"NBA Every Game"** (created on the first real run, owned by whoever
owns the NFL one), hypothesis `H-NBA-SHARP`, table `nba_candidates` (db/070,
applied 2026-10-06). **The 2026-27 season opens Tue 2026-10-20** (BOS@DET,
PHI@NYK, OKC@SAS); preseason ran from 10-03.

```bash
cd agent && source ../ingest/.venv/bin/activate
python nba_agent.py --once --dry-run   # the board, nothing written, no credits spent
python nba_agent.py --once             # bet, read closes, settle
python nba_agent.py --report           # EDGE vs FORCED, net of fee, pm_clv
python nba_model.py --validate
python -m pytest tests/test_nba_agent.py -q
```

- **`nba_model.py`** is `nfl_model`'s construction on NBA data (`bt_nba`,
  2018-19 → 2021-22, cached to `ingest/.cache/nba/lines.csv`): a margin of 0
  carries no mass (overtime), factors m(1)=0.75, m(2)=0.92, m(5-8)≈1.2, margin
  σ 13.25, total σ 18.4. σ is solved per game from Pinnacle's spread + ML;
  at the historical σ, the book's ML on 10-14pt favourites runs 4.3pp above the
  model, so the per-game solve matters. Alternate-line error ±1-4.5pp → haircuts
  spreads 1.0 + 0.30/pt (cap 4), totals 0.5 + 0.10/pt (cap 2), nothing past 10
  points from the sharp spread.
- 🔑 **Preseason is never bet, and that took ESPN.** Polymarket lists preseason
  games under the same tags and series (`nba-2026`); The Odds API keeps them
  under `basketball_nba_preseason`, so without a gate every preseason game would
  find no sharp line and be FORCED at Polymarket's mid. A game is in scope only
  when ESPN files it as season type 2/3/5 (regular, play-offs, play-in); ESPN
  down = no new bet that cycle. The gate runs before anything is priced or
  fetched, so preseason costs no credits.
- **Names:** Polymarket says "Pistons", The Odds API "Detroit Pistons", ESPN
  "LA Clippers" / `GS` / `NO` / `UTAH`. `nba_agent.TEAMS` (30 clubs, checked
  against all three feeds) maps every spelling; two names match only when both
  resolve to the same club, and a spelling naming two clubs raises at import.
- **Credits:** the Odds API key is shared with nfl_agent and unl_agent.
  `pool_remaining()` reads whichever of the three caches fetched last; below
  `RESERVE_CREDITS = 150` the NBA agent stops EDGE refreshes, below
  `FLOOR_CREDITS = 60` it fetches nothing (the NFL agent keeps the last 60).
  ⚠️ 206 credits were left on 2026-10-06. An NBA day needs ~15-20 snapshots
  (≈50 credits, ~1,500/month), so on the free plan the NBA agent will mostly
  run on FORCED bets priced off old or no sharp lines. A paid plan fixes it.
- Settlement: the CLOB winner flag; provisional grading from ESPN's final score
  (STATUS_FINAL only), keyed on the PAIR of clubs, never home/away: a
  neutral-site game (Mexico City, Paris, Berlin) can be designated differently.
  `self_settling`, so `resolver.py` skips it. `--report` quotes `pm_clv`.
- First real-price check (3 preseason credits, 2026-10-06): σ solved 13-14,
  ML residual 0.00-0.05pp, best token per game −0.8% to −2.7% at the ask:
  the NFL board's shape again.
- ⚠️ `nba_scanner.py` (Strategy 5, NBA Elo) is a different, older agent and is
  not scheduled on the server.

### DraftKings via ESPN when the Odds API has nothing — obs_version 2 (2026-10-26)

All 43 v1 bets (10-20 → 10-25) were FORCED at `pm_mid`: the shared Odds API
key was down to **2 of 500 credits**, so no NBA snapshot ever existed and
"the best EV on the board" was picked by the fee formula alone, i.e. heavy
favourites near 0.95.

🔑 **ESPN's NBA scoreboard carries DraftKings' moneyline, spread and total,
with prices, for every game, in the one request the season gate already
makes** (`competitions[].odds[]`, provider DraftKings; `close` is the CURRENT
line until tip-off, total lines spelled `o226.5` / `u226.5`). Free, no key,
no credit. `_dk_markets` turns it into the Odds API's shape under bookmaker
`draftkings_espn`, so `sharp_for` and `nba_model` read it unchanged.

- **Precedence** (`pick_sharp`): a fresh Odds API line (Pinnacle / consensus)
  → DraftKings via ESPN (read this cycle, so always fresh) → a stale Odds API
  line (forced only) → `pm_mid`. Closes follow the same order.
- **Sources `dk_exact` / `dk_model`**, never `sharp_*`. **EDGE needs 3% / 5%**
  against 1.5% / 3% on Pinnacle: a retail book's de-vigged price is a weaker
  estimate of fair. Haircuts unchanged.
- `obs_version 2` on every trade and candidate row; `--report` splits by
  version. **Never pool v1 (`pm_mid`) with v2.**
- The scoreboard is now asked for every listed game, bet or not, because a
  close read needs the line too. Still free.
- First dry run (2026-10-26, 9 games): 9/9 lines, best token per game −1.9% to
  +2.4% EV against DraftKings, 0 EDGE.
- ⚠️ DraftKings is not the benchmark this agent was built on. A paid Odds API
  plan (Pinnacle) is still the real fix; this keeps the agent from betting
  blind meanwhile. The maker arm still only reads the Odds API cache.

### NBA maker bids — the same games, at the bid (paper, 2026-10-25)

By the operator's decision, after measuring the FORCED arm. Its first 36 bets
(10-20 → 10-25) were all `pm_mid` FORCED buys 36 min before tip-off, because
the shared Odds API key never gave the NBA a snapshot: **−4.2% at the ask**.
The same tokens at the bid, no fee: **−1.9%**. But only **8 of 36** bids
placed 36 min out ever traded at the bid and **2** traded through it: FORCED
picks deep alternate spreads (fee 5%·(1−p) is smallest at 0.85-0.94), and 23
of those 36 tokens had no trade at all before tip-off. PM's NBA price moved
like a martingale from T-12h on those tokens (+0.49 / +0.16 / −0.01pp at
T-12/6/3h), and the NBA had no liquidity rewards (one moneyline at
$0.001/day on 10-25).

Strategy **"NBA Every Game — maker bids"**, hypothesis `H-NBA-MAKER`, table
`nba_maker_orders` (db/080, applied 2026-10-25). `agent/nba_maker.py`, run by
`nba_agent.py` itself — `--once` (inside `run_once`, after the ESPN preseason
gate, on the same games), `--settle` and `--report` — so no new cron line and
no Odds API credit. A failure in it is logged and the taker arm carries on.

- **What:** the full-game moneyline and the **main spread** (the spread whose
  mid sits nearest 0.50, inside 0.40-0.60; a tie goes to the deeper market),
  **both sides of each**: no sharp line is needed to pick a side, and a pair
  measures fills and adverse selection per side with no model in the way.
- **When:** the first cycle a game is inside 24h with both sides passing the
  gates (spread ≤ 3¢, $2,000 Gamma liquidity, bid 0.05-0.95); never inside
  15 min. One posting per (game, market), both sides or neither.
- **Price, fixed:** one tick above the best bid when the spread is ≥ 3 ticks,
  else at the best bid. At two ticks the improved pair would meet at the same
  Yes-equivalent price, which is a self-cross, not two bids.
- **Fill:** only a trade **strictly below** the bid, from Data API `/trades`
  (`takerOnly`, paged backwards by `start`/`end` from the order's
  `trades_checked_until`, so nothing is read twice and the 500 cap never
  hides a print). A trade on the other token at q is this token at 1 − q. A
  print AT the bid is `touched_at` only (queue). A fill writes a 1u paper
  trade at the bid, no fee, `confidence = 'maker'`, `self_settling`.
- **Close and payout for every order:** `close_price` is CLOB
  `prices-history` at the last point ≤ tip-off, read after tip-off, so it
  does not depend on the agent's cadence (it appears to run at :24/:54). The
  payout is the CLOB winner flag. Filled vs expired on `close − bid` and
  `payout − bid` is the adverse-selection measurement (db/073's design).
- When nba_agent already holds a sharp snapshot, the token's fair value is
  stored beside the bid (`fair`, `fair_source`) for later analysis only. It
  never chooses or prices a bid.
- Verified end to end on 2026-10-25 on a real finished game (76ers ML, pt#6734's
  token) inside a rolled-back transaction: filled at 23:26Z on a 0.83 print
  against a 0.84 bid, close 0.835, won; a 0.10 bid on the other side expired
  with its close (0.165) and payout (0). First dry run: 7 games, 28 bids.

```bash
cd agent && source ../ingest/.venv/bin/activate
python nba_agent.py --once --dry-run   # also logs the bids the maker arm would post
python nba_agent.py --report           # taker arms, then the maker table
python -m pytest tests/test_nba_maker.py -q
```

⚠️ **Fixed bids are adverse by construction**: a bid rested from 24h out fills
when the price falls through it. That is the thing being measured, not a
defect; requoting to the live best bid is a v2 with its own `obs_version`.
⚠️ Read `close − bid` on filled rows first (tens to hundreds of fills), yield
much later; never pool with the EDGE / FORCED arms.

### H-NBA-CONFIRM: is the edge still there 30 minutes later? (shadow, written 2026-12-30)

**Why.** Read-only review of #28 on 2026-12-29, games 10-29 → 12-28: 359 bets,
+7.50u net of the fee (+2.1% ±11.6), and the price it bought closed worse than it
paid: net CLV **−3.3% ±1.1**, −3.6% ±1.4 on the 210 under the v4 rules. On the 198
bets with DraftKings at both ends, DraftKings gave back **79%** of its gap to
Polymarket by tip-off and Polymarket closed 10%. Part of that is selection (we bet
when DraftKings is furthest out). The claimed EV says nothing about CLV (r = 0.00 ±0.10).

**What the recorded boards say about waiting.** The agent stops pricing a game once
it bets, so its own bets cannot be replayed. Its weak signals can: first `dk_exact`
token of a game at EV 1-3%, not bought, followed on 133 games. After 30 minutes the
gap was 2.7 → **1.6pp** (DraftKings −0.86, Polymarket +0.25) and **40%** still passed;
at 60 minutes 1.2pp and 27%; at 120, 0.75pp and 14%. ⚠️ Weaker signals than the ones
the agent bets, and a game leaves the sample when the agent bets it.

**The arm.** `agent/nba_confirm_shadow.py`, db/094, `np-nba-confirm.timer` (40 s after
the agent). The signal is the bet the agent placed. Between 30 and 60 minutes later the
same token is priced by the agent's own functions and gates at its CLOB ask:
`confirmed` (the shadow buys at that ask) or `gone` (no bet; a later edge on the game
starts a new wait). `missed` and `too_late` are counted, never judged.

- 🔑 **It cannot reach the agent.** Own process, lock and timer; `nba_agent.py` is
  imported and not modified; it writes `nba_confirm_signals` and `nba_confirm_readings`
  and nothing else; it never spends an Odds API credit. Tests hold each of these, and
  one runs `nba_agent.run_once` and the shadow on 150 boards and asks for the same bet.
- **Verdict, fixed before the first row:** mean net CLV on the first 100 shadow bets
  with a close, then on the first 200. Interval above 0 passes, below 0 fails.
- **Readings** every 5 minutes from the bet to tip-off, so other waits (10, 15, 60,
  120 min) and a bid posted at confirmation are read off the same rows. Exploratory.

```bash
python nba_confirm_shadow.py --once --dry-run   # real prices, nothing written
python nba_confirm_shadow.py --report
python -m pytest tests/test_nba_confirm_shadow.py -q
```

To switch it on: apply db/094, merge into the deploy branch, pull on the server,
dry-run there, then `systemctl enable --now np-nba-confirm.timer`.

## Close Forecast — maker bids on where the price will close (paper, 2026-10-10)

By the operator's direction: the skill this project is after is **knowing
where a price will close** before the market gets there, not treating Pinnacle
(or any venue) as the truth. Hypothesis `H-STATS-CLOSE` (#47), exploratory.

```bash
cd agent && source ../ingest/.venv/bin/activate
python close_model.py --evaluate        # walk-forward: Pinnacle pre-close -> close, then Polymarket
python close_model.py --evaluate-tm     # research: + Transfermarkt congestion / XI value
python close_model.py --train --teams   # refit close_model.json, rebuild the team-state cache
python close_maker_agent.py --once --dry-run
python close_maker_agent.py --report
python -m pytest tests/test_close_maker_agent.py -q
```

**What the statistics know.** Team EWMAs from previous league matches only
(goal diff fast/slow, shots-on-target diff fast/slow, shots diff, points vs
the points their closing prices expected, rest) plus the side's own price
logit, one logistic per side, walk-forward by season:

| | |
|---|---|
| stats ALONE vs Pinnacle's pre-close, on results | far worse (+13e-3 log loss): the price knows much more |
| stats + pre-close vs pre-close, on results | −0.16e-3 CI[−0.29,−0.03] — almost nothing |
| stats + close vs close | nothing: the close absorbs it |
| **the pre-close → close MOVE** | **OOS R² 0.027, corr 0.166** (price level alone 0) |
| bets at the pre-close where model >= 2% value | **CLV +1.17% CI[+0.92,+1.41], n=4,504**, 91% of seasons + |
| Polymarket T−24h, model fitted on Pinnacle < 2024 | ≥2pp gap: PM moved **+0.56pp CI[+0.25,+0.84]** to its close (n=387, 4,724 fixtures) |

🔑 The target is the move, not the result. The stats know less than the price
about who wins, but something the price has not absorbed yet, and the close
absorbs it. Reading of the coefficients (correlated, indicative): the price
1-3 days out chases recent results against the price (`mres` −) and is slow to
credit a recent rise in shots on target (`sot_f` + against `sot_s` −).
⚠️ That CLV is `o0/o1 − 1`, raw odds against raw odds. Valued at the de-vigged close, the same bets are −1.47%: the move is real and the margin is still paid. See [Factory v2](#factory-v2--pre-match-families-first-clv-a-locked-holdout-2026-10-10).

Transfermarkt (rest in all competitions, Europe before/after, games in 14
days, XI value depletion and strength) on the 37k matches it covers: move R²
0.0290 → 0.0316, CLV per bet unchanged. Not worth the live plumbing yet, and
`tm_games` stops in 2026-05 anyway.

**The agent** (strategy "Close Forecast — maker bids", table
`close_maker_orders`, db/073, timers `close-maker` */5 and
`close-maker-settle`): Polymarket 1X2 fixtures 3-30 h out in the 22 modelled
leagues, sides confirmed by ESPN. Where the model sits >= 2pp above a side's
normalised mid, it posts a paper BID (one tick above the best bid when the
spread allows, never within 2pp of the model), one per fixture. A bid FILLS on
a print strictly below it or the ask coming down to it; a print AT it is only
`touched_at` (queue). 1u at the bid, no fee. Every order, filled or not, gets
the venue's close (last read inside 15 min of kick-off) and the payout, so
**filled vs unfilled is the adverse-selection measurement** — the reason a
maker can lose with a correct forecast. The site's agent page shows the bids.

⚠️ As a taker this does not pay: entry (~1.6pp) > the ~0.6pp move. The maker
version earns half-spread + move ≈ +1pp (~+2.5% of stake) only if fills are
not adverse — exactly what the record is for. CLV first (tens of fills), yield
much later (thousands).
⚠️ Team-history guard: a team is compared with its OWN league's latest match,
not the calendar. Leagues pause three weeks (the Premier League played
2026-09-20 and next on 10-10), so "last match > 16 days ago" wrongly blocked
the first round after a break; it looked like a Football-Data outage and was
not one.
⚠️ `mres` uses Betfair's close after 2026-01-15 (Pinnacle gone from
Football-Data); the coefficients are from the Pinnacle years.

### obs_version 2: the forecast is fitted on the move (2026-12-27)

**v1's record, 157 bids over 11 weeks.** 109 filled: close − bid **+0.36pp**,
P&L −1.9u, which says nothing yet. 48 never filled: close − bid +3.14pp, their mid
moved +2.68pp. Over all bids the mid moved about +0.8pp our way. The forecast points
the right way; the fills are the bids where it did not.

**What was wrong.** v1 is a logistic on the match RESULT, and its distance from
the price was read as a forecast of the close. v2 regresses the move itself,
logit(close) − logit(pre-close), on the same inputs. Fitted on Pinnacle < 2024,
scored on Polymarket's T−24h mid → close, at the same number of bets:

| | v1 (result, gap ≥ 2pp) | v2 (move, same n) |
|---|---|---|
| all, n=387 | +0.56pp [+0.25,+0.84] | **+1.13pp [+0.82,+1.43]** |
| season 2025, n=279 | +0.65 | +1.10 |
| season 2026, n=103 | +0.29 [−0.35,+0.95] | +1.08 [+0.39,+1.78] |

Paired difference +0.57pp CI[+0.17,+0.95]. `close_model_move.json`, gap ≥ 1pp
(n=351 on the same history, +1.16pp). v1's file stays: `pm_prematch_flow.py` reads it.

⚠️ **Not shown: that v2's FILLS pay.** Rescoring v1's own 157 bids does not separate
the two (v2 ≥ 1pp: 24 fills, +0.69pp ±1.11; below: 85 fills, +0.28 ±0.60), and those
bids were chosen by v1. In a coarse replay on the 24h/6h/1h/close mids, filled bids
close below the bid under both models (v1 −1.11pp, v2 −0.82pp). That replay counts
the close itself as a chance to fill, so it is harsher than the live record. v2's own
filled rows decide.

**Tried and left out**, same replay, v2's picks: bidding 1-3pp deeper, re-quoting
at 6h, and entering only at 6h lose the same or more per fill. Cancelling after a
drop has no support either: picks that had fallen ≥ 1pp by 6h then rose +0.68pp
±0.57 to the close.

## Strategy factory — thousands of specs, out of sample, paper bots (2026-09-13)

By the user's direction: stop testing one hypothesis at a time. A strategy is a
JSON spec; a grid generates thousands; the engine backtests them out of sample
with the false-discovery rate controlled; the ones that pass paper-trade on the
live tape; the forward record ranks and promotes them. `agent/factory/`,
`agent/factory_cli.py`, db/052 + db/053.

```bash
cd agent && source ../ingest/.venv/bin/activate
python factory_cli.py universes                      # what can be traded, on which features
python factory_cli.py grid [--universe U] [--register] [--refresh]
python factory_cli.py backtest --spec '{"universe": "soccer_inplay_next_goal", "where": [["minute","between",[80,89]],["abs_diff","==",2]], "price": {"odds_min": 2.2, "odds_max": 4}}'
python factory_cli.py leaderboard
python factory_cli.py run --dry-run
python -m pytest tests/test_factory.py -q
```

| universe | price | tape |
|---|---|---|
| `soccer_inplay_next_goal` | real CLOB ask | `pressure_observations`, 31k fixture-minutes / 1,209 fixtures since 08-14 |
| `soccer_inplay_ht_over05` | real CLOB ask | `ht_pressure_observations`, 15k / 1,107 |
| `soccer_inplay_fav_ht` | real CLOB ask | `fav_ht_observations`, 34k / 1,834 |
| `soccer_settled` | real CLOB ask | `settled_market_observations`, 800 |
| `soccer_prematch_close` / `_open` | de-vigged Pinnacle + 0.6pp half-spread | `bt_features`, 101k matches 2012-2026 (`_open` cannot see the close) |
| `nfl_prematch` | de-vigged consensus + 0.5pp | nflverse 2012-2025, ML / spread / total |

- **A spec is a trigger:** entry is the FIRST row of a fixture where every
  condition holds, at that row's ask, and pays the taker fee in and out
  (`cash_out` sells at the bid of the same token at the exit minute).
  `where` may only name a universe's features, all known at that moment.
- **Pass** = Benjamini-Hochberg q ≤ 0.10 on train (per universe) AND positive
  on the held-out test period (in-play: last 30% of fixtures by date;
  pre-match: from 2022-07 / NFL 2021). `cal` = every qualifying row, not just
  the first, averaged per fixture: the higher-powered arm.
- **Status:** candidate (passed, no live tape) · **explore** (positive on
  train, test and cal without passing FDR; paper is free and the forward
  record is the only unbiased test) · paper · promoted · retired. Promotion out
  of explore/paper is BH-controlled across EVERY active strategy (`fwd_q`), so
  200 bots cannot produce a champion by chance. Promoted = shortlist for real
  money, a person's decision.
- The live bots read the same tables the in-play daemons write, through the
  same loaders: backtest and paper cannot drift apart. Crons: `run` every
  minute, `settle` every 10, `grid --refresh --register` daily at 06:00.

**First run: 12,796 specs, 0 passed.** Per universe the count significant on
train sat at or BELOW chance (next goal 4 vs ≈13, pre-match close 5 vs ≈30),
and every train champion reversed on test (NG 70-79' one goal +28.9% → −10.8%;
tier-2 away longshots after steam +35.8% → −56.2%). The calibration arm agrees:
**0 of 347 in-play specs with ≥60 fixtures had a CI clear of zero** (chance ≈
9); median −0.5pp next goal, −4.0pp HT 0.5, −2.6pp favourite at HT.
- Pre-match is well powered (n 200-2,000 per spec): **the sharp close is not
  beaten after PM's costs by any form, rest, tier, goals-average or
  steam/drift rule tested.** That is a conclusion.
- In-play is not: a median tested spec had 66 train and 28 test entries — a
  5-10% edge is invisible at that n either way. It grows every day, and the
  06:00 re-run will say more each week.
- Worth watching, not a result: *next goal 80-89' with a two-goal margin at
  2.2-4* is positive on train and test in several variants (cal +6 to +12pp,
  CIs crossing zero).

12 explore strategies are paper-trading from 2026-09-13 (10 next goal, 1 HT
0.5, 1 favourite HT). ⚠️ The in-play tapes span obs_versions whose pressure
axis changed (xG estimated from 09-11): a spec filtering on `pressure_*`
mixes two scales; `obs_version` is a feature so it can be pinned.

## Factory v2 — pre-match: families first, CLV, a locked holdout (2026-10-10)

Built on an audit of v1. That audit found v1 structurally blind, not the market empty.
- **The bar was impossible.** Judged on realised yield with BH across thousands of specs, a spec needed **+11pp (pre-match) to +38pp (in-play)** to pass, against edges of 1-5pp.
- **More specs made it worse.**
- **The winner's curse was measured.** The top-10 specs by train z went +11.6pp on train to −12.6pp on test. v1's 42 explore bots are **−9.0% over 943 forward trades**.

`agent/factory/v2/`, `python factory_cli.py v2 …`, `tests/test_factory_v2.py` (19 cases).

```bash
cd agent && source ../ingest/.venv/bin/activate
python factory_cli.py v2 build [--refresh]        # tape: 398k rows, cached (factory/cache/v2_prematch.pkl)
python factory_cli.py v2 families                 # 48 family tests, train → validation
python factory_cli.py v2 search [--run clv:pin_raw] [--target 0.01] [--k 10]
python factory_cli.py v2 prereg --note "…"        # families + search → reports/factory_v2_prereg_*.json
python factory_cli.py v2 confirm --prereg <path>  # the ONLY reader of the holdout; appends the ledger
python factory_cli.py v2 ledger
```

| | v1 | v2 |
|---|---|---|
| unit of test | a filter (~200 bets) | a **family** of information first, one clustered regression on ~50-100k rows, the price as a control |
| objective | realised yield | **CLV at the de-vigged close** (per-bet SE 15.6× smaller), yield as confirmation |
| de-vig | proportional | **power** (proportional overstates longshots and manufactures the bias being tested) |
| what is tested | everything with n ≥ 40/200 | only specs whose **MDE ≤ target** (1pp CLV / 3pp yield). The rest are refused, not "rejected" |
| ranking | raw train z | **empirical-Bayes posterior** within the template |
| splits | train/test | train → validation (Bonferroni over top-K) → **holdout read only by `confirm`**, every read in `factory/v2/holdout_ledger.jsonl` (committed) |
| execution | PM taker | `pin_raw` · `pm_taker` · `pm_maker_loose` · `pm_maker_strict`. `check()` refuses CLV on a maker fill, because the answer is fixed by construction |

Splits are fixed in code:
- 1x2: train 2012-18, validation 2019-21, holdout 2022+.
- ou25: train 2019-20, validation 2021, holdout 2022+ (our Pinnacle O/U data starts in 2019).

**First run, 2026-10-10.**
- **The move is predictable, confirmed on all three periods.**
  - `team_state` predicts pre-close → close: train χ²/df 154 (p 1e-228), validation γ +1.51 (R² gain 4.0%), holdout γ +0.92 (p 1e-124).
  - `model_score` (close_model's walk-forward prediction): holdout γ +0.84, p 3e-130.
  - Holdout ledger round 1: **18 of 19 families confirmed.** Tier, league, season phase and goals average also predict the move.
- **⚠️ Those families may carry a de-vig artefact.** The tier, league and price-level families on `move` can reflect different margins at the two snapshots. `pin_raw` cannot benefit from that, because its entry is the raw odds.
- **The favourite–longshot bias does not survive a power de-vig.** `price_level` on sides, `close_bias`: train p=0.048, validation p=0.15.
  - v1's "+1.0% on home favourites @1.2-1.6" was at least partly the proportional de-vig of its proxy price.
  - Heavy home favourites @1.01-1.3: +2.30% train, −2.53% validation.
- **No spec passes, and the reason is size.**

  | decile of predicted move | move | Pinnacle cost | PM taker cost | CLV @ pin_raw | CLV @ pm_taker |
  |---|--:|--:|--:|--:|--:|
  | bottom | −0.84pp | 1.04pp | 1.60pp | −6.24% | −7.69% |
  | top 10% | +0.85pp | 1.01pp | 1.60pp | −0.66% | −2.17% |
  | **top 1%** | **+1.45pp** | 0.99pp | — | **+1.62%** | **+0.29%** |

  (train+validation, home/away). The model sorts monotonically. Only the top 1% clears Pinnacle's margin. On train it has 140-320 bets, with an MDE of 1.5-3pp, so the power gate refuses it: **not enough data yet, not a no.** close_maker_agent is its forward test.
  ⚠️ The q97-q99 thresholds were added after seeing that decile table, so validation is not independent for them. The holdout is their test.
- **close_model's "+1.19% CLV" reproduces as +1.10% `beat_close`.** That is raw odds over raw odds. Valued at the de-vigged close, the same 3,256 bets are **−1.47%**: the price moved the right way, and the bet still paid the margin. Quote `clv`, never `beat_close`, as value.
- **Maker strict fill (the close reaches the bid): −4.7% yield.** Adverse selection, consistent with [[finding-maker-adverse-selection]].
- **`team_state` on `close_bias` passes the holdout (γ +0.99, p 4e-4) and is worth nothing.** R² 0.03%, top decile +0.26pp. Its sign says the close slightly overprices teams on recent good results.

**Entry timing — enter 24-48h before kick-off? (ledger round 2, the operator's hypothesis)**

Football-Data collects its pre-close odds on Friday afternoons for weekend games and on Tuesday afternoons for midweek games. That makes the tape a natural experiment, with `hours_before` in `tape.entry_hours`: Saturday ≈ 24h, Sunday ≈ 48h, Monday ≈ 72h.
- **The total move grows with the lead time, but sublinearly:** |move| 1.9pp at <12h, 2.3pp at ~24h, 2.5pp at ~48h, 2.6pp at ~72h. This is also the check that the collection-time estimate is right.
- **The PREDICTABLE part grows faster.** corr(model, move) is 0.09 / 0.16 / 0.19 / 0.22. With league fixed effects, the model's strength rises +0.364 per extra day (p 1e-12): 1.05 at 24h, 1.41 at 48h. Sunday beats Saturday within the league in 6 of 8 leagues.
- **On the holdout, the mechanism holds and the money does not.**

  | preregistered (Bonferroni α 0.01) | train+validation | holdout 2022+ |
  |---|--:|--:|
  | family `entry_timing` (model × days) | +0.364/day, p 1e-12 | **γ +0.70, p 1e-6 ✓** |
  | model top 1% · ≥36h · CLV @ pin_raw | +3.65% (n=326) | **−0.11% (n=290) ✗** |
  | same · CLV @ pm_taker | +2.69% | −0.33% ✗ |
  | model top 5% · ≥36h · CLV @ pin_raw | +0.79% (n=1,556) | −0.86% ✗ |
  | model top 1% · 12-36h · CLV @ pin_raw | +1.22% (n=545) | −0.95% ✗ |

  Read it as: entering at 48h rather than 24h buys a more predictable move. With this model (team state), that move gets a bet from about −2 to −3% (a random entry, the cost) to about breakeven, and no further.
  - The dev tail (+3.65%) was a hand-picked threshold on data already seen. The holdout is what caught it.
  - What could still pay at 24-48h: cheaper execution, information beyond team stats, or a venue that is slower than Pinnacle at T-48h. Polymarket's own T-48/T-24 prices against Pinnacle's price at the same moment have not been measured yet. The PS snapshot IS that moment for Sunday games, and Stage J prices-history can supply PM's price at it.

⚠️ **The holdout is not virgin.** v1's test period, pinnacle_audit and close_model all read 2022+. It checks the protocol; forward data is the clean confirmation.
⚠️ The ledger's `git` field reads `+dirty` when factory/v2 had uncommitted changes. Round 1 was dirty.

Next, by the same rules: entries earlier than the pre-close (bigger moves, from Stage J's PM T-24h and the venue open recorder), PM's own prices instead of the proxy, and in-play universes on calibration.

## Who moves Polymarket before kick-off — H-PM-FLOW (2026-10-11)

The operator's question: not "does PM lag Pinnacle at 24-48h", but "does PM MOVE then, WHO moves it, someone with their own line, and how do we get to the fair line?" `agent/pm_prematch_flow.py`.

```bash
cd agent && source ../ingest/.venv/bin/activate
python pm_prematch_flow.py --fetch      # every TAKER fill in [KO−96h, KO], ~40 min, resumable (factory/cache/pm_flow/, 515MB)
python pm_prematch_flow.py --report     # --save also writes reports/pm_flow_wallets_<date>.csv
```

**Data.**
- The sample: 4,289 fixtures with a coherent close, ≥ $30k of 1X2 volume, 2025-09 → 2026-09, from Stage J's `venue_market_history`. That is 12,867 markets, **3.23M taker fills, $727M, 164,732 wallets**.
- 🔑 Data API `/trades` pages by **`start`/`end`**. `offset` stops at 10,000, below the in-play volume of one big match.
- A No-token fill is the mirror of a Yes fill.

**1. Does it move at 24-48h? Yes, and the moves carry nothing about the close.**

| window | markets | mean move | taker USD share | corr with the rest of the move to the close |
|---|--:|--:|--:|--:|
| 72→48h | 3,469 | 1.00pp | 1.3% | +0.035 |
| **48→24h** | 5,057 | **0.98pp** | **3.0%** | **−0.017** |
| 24→6h | 8,047 | 1.34pp | 15.7% | +0.008 |
| 6→1h | 11,931 | 1.04pp | 22.2% | −0.131 |
| 1h→KO | 12,677 | 1.28pp | 56.9% | — |

- A martingale: no momentum to follow and no reversal to fade.
- 57% of pre-match taker USD trades in the last hour.

**2. Who? Not the people who know.**
- Wallets were chosen as "informed" (≥15 fixtures, CLV z ≥ 3) on one half of the period and judged on the other, in **both directions**:
  - first → second: **+0.41pp CLV [+0.24, +0.58]**, $15.7M;
  - second → first: **+0.54pp [+0.34, +0.74]**, $28.6M.
- Takers as a whole: −0.17pp.
- 🔑 The informed place **91% of their USD in the last 24h**. The 24-48h window belongs to small takers.
- The largest informed taker is **swisstony** (`0x204f72f3…`): 3,539 fixtures, $38M, +0.48pp. `0x2c33…` (the 99%-maker benchmark) is in the set too.

**3. Someone with another line? Yes, but who leads is not settled.**
- At Football-Data's Pinnacle snapshot (median 26h before KO), PM and Pinnacle are **0.84pp apart**. They converge toward each other: PM closes ~0.5 of the gap and Pinnacle ~0.4.
- ⚠️ **The lead–lag reading depends on the assumed snapshot hour.** Pinnacle→PM is 0.16 at 09:00 and 0.69 at 21:00. The gap is smallest at 12-15h, where the two converge about equally. Settling it needs timestamped Pinnacle prices, which we do not hold.
- Wallets chosen as informed on Feb-Sep 2026 (no Pinnacle there), judged on Sep-Jan, trade **in the direction of Pinnacle's LATER move** more often than everyone else:

  | after the snapshot | informed wallets | everyone else |
  |---|--:|--:|
  | 0-6h | 55.5% ±3.9 | 49.9% |
  | 6-18h | 58.1% ±3.0 | 51.3% |
  | later | 57.2% ±2.0 | 51.3% |

  Copying Pinnacle live and anticipating it cannot be separated without Pinnacle timestamps.

**4. How to get to the fair line from T-48 / T-24? Nothing we measure gets there early.**
- Out of sample (fit before 2026-02-02, score after), on PM's move to its close:
  - close_model's gap on PM's price: R² +0.21% (T-48) and +0.42% (T-24). The top 10% moved +0.38pp ±0.47 and +0.40pp ±0.41.
  - Taker flow and informed flow from the previous 24h: negative R².
- At the snapshot, the best estimate of the close is a **blend of the two venues**.

**⚠️ Polymarket's soccer fee changed under the whole history.**
- `fee_rate` was 0 until 2026-03, 3% from 2026-04, and **5% from 2026-07/08**. The informed edge was earned mostly fee-free: +0.50pp on $67M.
- At 5%, informed takers make +0.83pp CLV against a 1.05pp fee, so they are negative against the close as takers.

**What is open.**
- Profile the informed wallets with `wallet_analyzer.py`: what they buy, maker share, timing relative to line-ups, copyability.
- Timestamped Pinnacle prices, to settle who leads.
- Buying PM below the PM/Pinnacle blend as a **maker**: no fee, so the cost is the half-spread. The expected move is ~0.5 × the gap, +0.76pp at 1-2pp gaps.

## Every in-play soccer market, every minute (2026-09-13)

`agent/soccer_live_recorder.py` — DATA ONLY. The in-play tapes before it covered
four families; Polymarket lists ~70 markets per game across sibling events
("- More Markets", "- Halftime Result", "- Exact Score", "- First Team to Score",
"- Second Half Result", "- Total Corners"). This records all of them from 10 min
before kick-off to kick-off + 2h45 (the post-whistle window included), each
minute, from the **CLOB book** — Gamma's quote lags it, and in-play that lag is
the whole question.

```bash
cd agent && source ../ingest/.venv/bin/activate
python soccer_live_recorder.py --once          # cron, every minute
python soccer_live_recorder.py --settle        # cron, every 30 min: how each market resolved
python soccer_live_recorder.py --summary       # what today's files hold
python -m pytest tests/test_soccer_live_recorder.py -q
```

Measured on the first run (Sunday 18:25Z): **52 games (20 live), 3,859 markets,
3,735 books, ~980 of them two-sided**, 7.6s per cycle. `POST /books` returns 500
books in 0.46s, so the whole board is ~8 requests a minute. Families: exact
score 884, totals 289, team totals 288, team corners 240, corners 211, spreads
193, 1H/2H team totals 192 each, match odds 156, halftime result 156, second-half
result 156, first to score 156, 1H/2H totals 144 each, BTTS full/1H/2H 48 each…

Files in `agent/data/soccer_live/` (not the DB — over quota; gitignored):
`YYYY-MM-DD.meta.jsonl.gz` (each market once a day, with a day index `i`),
`YYYY-MM-DD.jsonl.gz` (one line per minute: game state from PM's own
`live/score/period/elapsed` + rows `[i, bid, bid_size, ask, ask_size,
bid_usd_top3, ask_usd_top3, last, closed]`), `outcomes.jsonl` (resolutions).
`iter_snapshots(day)` / `load_meta(day)` / `load_outcomes()` read them back.
🔑 Rows carry the day index, not the condition id: 66 characters of random hex do
not compress, and keyed by id a snapshot was 186KB gzipped against **~40KB**
now (~30MB on a busy day).

⚠️ Match statistics are not recorded here on purpose: join `pressure_observations`
on event title and time. A second api-football consumer is how the key was
drained before (the s18 settle cron, 143k calls in a day).

Next: factory universes on this tape (match odds, draw, every totals line, BTTS,
HT result, exact score, first to score, corners), once there are enough settled
games to test on.

## US SaaS pivot — PR 1, the surface (2026-09-13)

By the user's decision on 2026-09-13, the public product is **"see if the price
is wrong before you trade it"**, aimed at the US market. The agent stays in the
repo as the method, not the pitch. PR 1 changes only how the existing board is
written for a US reader. No new data, no new sport.

| | |
|---|---|
| `app/lib/display.ts` | The ONLY place a price or a time becomes text. Odds are American, decimal or implied, remembered per browser (`localStorage np.odds`). The default is keyed on the reader's **time zone**: a US zone gets American odds and a 12-hour clock, anything else decimal and 24-hour. Never keyed on browser language, which renders "quarta, 9/09" on a Portuguese machine. |
| `components/OddsToggle.tsx` | In the nav from 1100px, in Scout's bar below that, and in the phone menu sheet. The buttons are written as the format itself: +150 · 2.50 · 40%. |
| Times | In the reader's own zone, named (`ET` / `CT` / `MT` / `PT` for US zones). Computed client-side only, because the server runs in UTC and has no reader. |
| Quota day | Ends at **midnight ET** (`planTerms.QUOTA_TZ`); it was 00:00 UTC. No migration: `usage_events` stores instants and a day is a window over them. The table had 0 rows at the switch. |
| `app/lib/planTerms.ts` | Price, limits and reset text, safe to import from the client. The pricing page no longer types its own 19/190; `plan.ts` re-exports. |
| Copy | Hero and metadata lead with the sentence. Scout's 1/X/2 is now Home/Draw/Away. Pricing drops the agent row and the /agent/ours link. Footer: 18+, a research tool not a tip service, we do not place trades or hold funds, 1-800-GAMBLER. |

⚠️ **Left alone on purpose:**
- The Claude match brief still writes decimal odds. It is cached per fixture, not per reader.
- The agent's operator-only pages stay decimal.
- Wallet prices stay in PM share cents.
- Dropping-odds' "↓14.1%" is still the fall of the decimal.

⚠️ **The agent side is unchanged:** all paper, nothing live, and no arm near its
verdict gate.

**Blockers for the rest of the pivot:**
- **Auth is down.** The Supabase free plan is over quota (402) until the owner
  buys Pro.
- **No payments or email.** There are no Stripe keys and no email provider on
  Vercel.
- **The Odds API key is on the free tier:** 500 credits a month, 424 left on
  09-13. Recording US books across every sport needs a paid plan.
- **No reliable host for recorders.** They need an always-on machine, and this
  Mac sleeps ~85% of the day.

## US sports boards: Kalshi and Polymarket on ESPN's schedule (2026-09-13)

Six pages, `/nfl` `/cfb` `/mlb` `/nba` `/nhl` `/wnba`, linked from a sport bar
above Scout; soccer stays at `/`. Each page lists every game either exchange
has in the next N days (NFL 9, MLB 3, the rest 7), with both moneylines at the
ask.
- `lib/sports.ts` is the server half and `lib/sportsMeta.ts` the client-safe
  types.
- `/api/sports/[sport]` is cached like Scout: an L1 cache plus
  `unstable_cache`, 60s.

| | |
|---|---|
| Spine | The ESPN scoreboard over the window (`dates=YYYYMMDD-YYYYMMDD`; college adds `groups=80` FBS + `81` FCS). It gives home/away, the start and the live score. **Do not set a User-Agent.** |
| Kalshi | `/events?series_ticker=KX{NFL,NCAAF,MLB,NBA,NHL,WNBA}GAME&status=open&with_nested_markets=true`: public, no key. The date comes from the event ticker, and so does MLB's ET first pitch, which splits doubleheaders. Teams come from the market suffix plus `yes_sub_title`. Quote: `yes_bid/ask_dollars`; depth = `yes_ask_size_fp × ask`. |
| Polymarket | Gamma `/events?tag_id=`: 450 NFL, 100351 CFB, 100381 MLB, 745 NBA, 899 NHL, 100254 WNBA. **Use tags, not series ids**: NFL's series id returned 0 events on 09-13. Sides come from each outcome's label against `teams[].ordering`, never from position. The quote is one `POST /books` for every placed token; Gamma's quote is the fallback and carries no depth. |
| Placement | A market is shown only on an ESPN game where BOTH teams match on a whole name: abbreviation, location, display name, nickname, or Kalshi's city + initials ("New York M", "Chicago WS"). The ET date must agree (Polymarket: start within 3h). An ambiguous match, or two markets on one game, is dropped and counted on the page. Never a substring. |
| Grade | Per venue, on the worse side. **clean**: ≤3¢ wide and ≥$250 at the ask. **thin**: ≤3¢ but under $250. **wide**: ≤10¢. **none**: anything else, which is where Kalshi's placeholder books land. |
| Cheaper | The lower ask per side, marked only when both books grade above `none` and the gap is ≥ ½¢. It is **before fees** (Kalshi 0.07·p·(1−p), Polymarket its own), and the page says so. |

**First run (Sunday evening, 2026-09-13):**
- **NFL:** Kalshi 24/24, Polymarket 24/24. Every game is on both venues.
- **MLB:** 39/39 and 38/38.
- **College football:** with FBS only, 75 of 119 Kalshi and 75 of 128
  Polymarket. The rest were FCS games. With group 81 added: **127 games,
  Kalshi 118/119, Polymarket 127/128.**
- **WNBA and NHL:** Polymarket only; Kalshi had no open events.
- **NBA:** empty until the season starts.

⚠️ **Not built yet:**
- Spreads and totals: Kalshi's `KX*SPREAD`/`KX*TOTAL` ladders against
  Polymarket's `spreads`/`totals`. Only the same line is comparable.
- Sportsbooks (Pinnacle, DraftKings, FanDuel): need a paid Odds API plan.
- A Game Center per US game: rows link out to both venues instead.
- Alerts.

## Both venues everywhere, the best odds in front (2026-09-20)

By the user's decision: every board, the Game Center and the in-play agents
carry **Polymarket AND Kalshi**, and show the **cheaper of the two** — "apostar
a melhor odd possivel" as a product claim and as a real improvement to a paper
record. Football and the six US sports are now **one component**, `BoardView`.

| | |
|---|---|
| `site/app/lib/venues.ts` | the whole vocabulary — venue, quote, book grade, `bestFor` — for football and the US sports both |
| `agent/venues.py` | the same rule for the trader, with Kalshi's football client. 30 tests |
| `site/app/lib/kalshiSoccer.ts` · `/api/venues/soccer` | Kalshi's football board, swept and cached |
| `site/app/lib/kalshiGame.ts` | one fixture's Kalshi prices against Polymarket's own markets |
| `site/app/lib/venueMatch.ts` · `etDate.ts` · `teamMatch.ts` | the cross-venue join |
| `agent/kalshi_aliases.json` (+ a copy in `site/app/lib/`) | clubs Kalshi spells its own way |
| `db/055` · `H-BEST-VENUE` (id 37) | s16 **obs_version 6**, s17 **obs_version 7** |

Measured on a live football board, 2026-09-20: **60 of 113 fixtures on both
exchanges, 89 outcomes with a strictly cheaper venue — 52 Kalshi, 37
Polymarket — median saving 1.3pp net of fees, largest 5.4pp.**

```bash
cd agent && source ../ingest/.venv/bin/activate
python venues.py --probe                          # sweep Kalshi's football
python venues.py --fixture "AC Milan" "US Lecce"  # one fixture, both ladders
python -m pytest tests/test_venues.py -q
```

### Kalshi's football costs 139 requests, and it rate-limits

`/events` takes ONE `series_ticker` at a time — a comma list returns nothing,
and there is **no category or tag filter** — and football is spread across 139
game series. Measured on this exact sweep:

| | |
|---|---|
| 10 concurrent, no pacing | **112 of 139 refused with 429** |
| 6 workers, 0.10s apart | 105 retries, 27.9s |
| 5 workers, 0.15s apart | 57 retries, 31.1s |
| **4 workers, 0.25s apart** | **0 retries, 34.7s** ← what ships |

Pushing the pace does not make it faster: every 429 costs a backoff and a
second request.

🔑 **So the index and the prices are separate tiers.** Which fixture exists and
under which tickers changes when Kalshi lists a game → swept rarely, cached 15
min. Prices change every tick → re-read on a 45s clock through
`/markets?tickers=`, which DOES take a batch: ~3 requests for the whole board.
The goals ladders (`KX*TOTAL`, `KX*1HTOTAL`) are swept only for the
competitions the 1X2 sweep just found a fixture in — 138 TOTAL series against
139 GAME ones, and about 25 are playing.

⚠️ **The site merges in the BROWSER.** Polymarket's whole board is one paged
Gamma sweep; waiting 34s for Kalshi server-side would make everyone pay for a
column only some fixtures have. `/api/venues/soccer` is its own route with its
own `maxDuration`, and a Kalshi outage costs the Kalshi column and nothing else.

⚠️ **Nothing may block a poll loop.** The in-play agents run a 60-second cycle
against a live match, so `venues.shared_index(background=True)` refreshes on a
**background thread** and the agent reads whatever snapshot is loaded — none at
all on a cold process. The trade then books on Polymarket exactly as before: a
missing second quote is not a wrong one.

### What the fee does, and the claim that was wrong

Kalshi's taker fee is `0.07·p·(1−p)` against Polymarket's `0.05·p·(1−p)` — 40%
more. The comparison is net of both.

⛔ **"Netting the fee stops Kalshi winning prices it should not" is FALSE**, and
it shipped in four files for about four hours before the tests refuted it. The
fee difference is `0.02·p·(1−p)`, which maxes at **0.005 — exactly `MIN_GAP`**,
the half-cent below which two quotes are one price. So a gap big enough to call
cannot be eaten by it. Searched exhaustively over every price and every gross
gap: the largest net disadvantage a gross-cheaper Kalshi quote can carry is
**+0.000004**. The search is kept as the test that refuted it
(`test_the_fee_never_flips_a_clear_winner`).

What netting it DOES do:
- **halves the saving** — a one-cent gross advantage on Kalshi is worth about
  half a cent once the fee lands;
- **decides the tie** — where both print the same price near even money the fee
  difference reaches 0.5pp on its own and Polymarket is genuinely cheaper.

### Three joins that were wrong, each of which produced a plausible board

🐛 **Kalshi publishes no kick-off for football.** `occurrence_datetime` is the
expected **settlement** — measured at kick-off **+3h on 55 of 67 pairs** and
+2h to +4.5h on the rest. Reading it as a start time and allowing a ±3h window
"worked" only because the true offset sat exactly on the boundary, and it
silently dropped every competition whose games run longer. WHEN now comes from
the **ET calendar date** off Kalshi's own event ticker
(`KXBRASILEIROCGAME-26SEP20VITCRU` → `20260920`). Matched fixtures 57 → 60.

🐛 **Gamma's listing quote is not the book.** Measured across 810 football
markets: Gamma's ask differs from the live CLOB by **>1pp on 15.3%** and
**>3pp on 8.4%**, worst on in-play totals — a Dinamo Zagreb O/U 8.5 quoted
1.000 against 0.020 on the book. Half a cent decides which venue is called
cheaper, so every compared outcome is now read from `POST /books` (~2 requests
for a matchday, `site/app/lib/clob.ts`) and each `VenueBook` says whether its
prices are `clob`, `gamma` or `kalshi`.

🐛 **A price was gated on the fixture's 1X2 spread, not its own.** Santa Cruz v
Floresta: a 2¢ match-result ladder vouching for an Over 2.5 quoted **bid 0.35 /
ask 0.69**, which produced a **27.3pp "saving"**. `bestFor` now grades each leg
on its own book — the 100-game review's finding applied where it belongs. Top
saving on the same board fell to 5.4pp.

🐛 **ESPN's date-RANGE query 400s.** `dates=20260919-20260929` answered on 09-13
and returns `400 Failed to get events endpoint` on 09-20, for every US sport,
while the same window asked one day at a time answers fine. All six US boards
were down until their cache expired. The range is now an optimisation and the
per-day fan-out is the guarantee.

⚠️ **Every board cache key was bumped** (`scout-board-v2`, `sport-board-v2`,
`kalshi-soccer-index-v2`, `kalshi-soccer-priced-v2`). The Data Cache outlives a
deploy, and a fixture written under an older shape is served straight into the
new renderer.

### Kalshi is a THIRD vocabulary (2026-09-20)

Found by the user: Kalshi plainly had `kxligaportugalgame-26sep20fcpben` —
FC Porto vs Sport Lisboa e Benfica — while the board said it did not. The data
was in our index the whole time. The join refused it because it could not
prove the away teams were the same club: **"Sport Lisboa e Benfica" against
"SL Benfica" shares one of four tokens, 0.25 against a 0.60 bar**, and both
sides have to clear it. Failing closed is right; this was a false negative.

🔑 **The cause is that nothing was pointed at Kalshi's names.**
`agent/fixture_aliases.json` is Polymarket ↔ api-football (62 entries) and
`agent/team_aliases.json` is Polymarket ↔ our own database (461, shipped to
the site as `pm_team_aliases.json`). Kalshi shortens and truncates where
Polymarket writes the official name — "SL Benfica", "Benfica Lisbon",
"Liverpool M", "Inter Milano", "Asociacion Deportiva Tarma" — so neither table
reaches it, and the cross-venue matcher ran the raw scorer with no aliases.

`agent/kalshi_aliases.json`, 8 clubs, shipped to both sides. Every spelling
maps to a shared canonical and two names match only when **both resolve to the
same canonical** — exact equality, never scoring. That directness is what
makes a hand table safe: "Leuven" is aliased without the word swallowing every
club that contains it. Measured on the live board: **58 fixtures placed before,
65 after.**

⚠️ **The table is hand-written and must stay so.** The scan that found Benfica
also proposed `Fortaleza FC` = `Chaco For Ever` **at 1.00** — the abbreviation
rule in `_token_hit` lets a 3-letter token prefix a longer one, so "For" (of
"For Ever") prefixes "Fortaleza". That false positive is in the scorer today.
What contains it is the requirement that BOTH sides of a fixture agree and
that the pairing be unique, which is exactly what refused that fixture. It is
worth its own look; loosening the scorer to reach Benfica would have made it
worse.

🐛 **The two normalisers disagreed on ø.** Python folds it to "o"
(`fixture_match._LETTER_FOLD`); JavaScript's NFKD does not decompose it, so
"HB Køge" keyed as `hb k ge` in the browser and `hb koge` in the agent — a
shared table that matches on one side only. The fold is ported to
`teamMatch.ts` and four keys are pinned in the tests.

### What the agents do now

s16 and s17 read both books for the line they want and book the paper trade at
whichever is cheaper net of fees. **It changes the price, not the rule** — the
pressure gate, the minute window, the score requirement and the fair-value
tables are untouched, so the same fixtures enter, cheaper where Kalshi is
cheaper. The book gates (max ask, max spread, min depth, s17's `MIN_ODDS`) read
the venue actually being bought rather than always Polymarket's, and the fee is
that venue's.

Every row carries `venue` / `alt_venue_ask` / `venue_saving_pp`, so the
Polymarket-only counterfactual is **recoverable per entry** rather than
estimated — as paired as a comparison gets.

⚠️ **s18 is unchanged.** Kalshi lists no "favourite leading at half time"
market, so there is nothing to compare it against; its rows carry
`venue = 'polymarket'`, which is the truth rather than a default.
⚠️ **The pressure daemon must be restarted** for any of it to apply, as always.

### Still on Polymarket alone

The NFL agent, the strategy factory, the settled-market sweep, the Lab runner
and both recorders. `agent/venues.py` is the layer they would each plug into;
the NFL agent is the obvious next one, because it already enumerates every
token and picks the best net EV — extending the candidate set to Kalshi is the
same decision with more candidates.

---

## Content strategy (nopredictions.com + X / Twitter)

- **Brand:** NOPREDICTIONS · domain: nopredictions.com
- **Tagline:** *No predictions. Just edges.*
- **Language:** English
- **Sport:** Football only
- **Primary venue:** Polymarket · **Sharp benchmark:** Betfair Exchange
- **Angle:** AI agent finding mispricings on Polymarket — riding the AI + prediction-markets wave at the same time
- **Hook:** 15 years of human market experience handed to an AI — can it find edges humans miss on the prediction market everyone is watching?
- **Transparency:** every hypothesis, every position, every failure posted publicly with signed timestamps before the event resolves
- **Key recurring threads:** thread per hypothesis, weekly P&L digest, the research graveyard, "what Polymarket got wrong this week"

---

## Tech stack

- **Database:** Supabase (Postgres) — free tier
- **Ingestion:** Python 3.9+, pandas, psycopg2-binary, requests, beautifulsoup4
- **Agent:** Anthropic SDK (Python), model `claude-opus-4-6`
- **Website:** Next.js 14 + Supabase JS + Tailwind CSS, deployed on Vercel
- **Content:** X (Twitter) in English

---

## Sources

- Football-Data.co.uk: https://www.football-data.co.uk/mmz4281/{YYYY}/{CODE}.csv
- FBref: https://fbref.com (rate limit: 1 req / 3s)
- Polymarket Gamma API: https://docs.polymarket.com/
- Betfair Historical Data (benchmark): https://historicdata.betfair.com/
- Betfair API docs (benchmark): https://developer.betfair.com/
- Supabase docs: https://supabase.com/docs
- Anthropic API docs: https://docs.anthropic.com

## Widening the strategy language: what was measured (2026-10-31)

**Demand has no direct measure yet.** One account, 0 `usage_events`, and a refused idea left
no trace, which is why `lab_ideas` exists now (db/084). All 9 saved Lab agents are the
operator's, and #35/#36 are one idea in two rows: the language could not say "at either end".

**Polymarket volume by family, as a proxy for what people bet.** Over the year of
`venue_market_history` (all rows of each family, linked or not): O/U 2.5 $753M, O/U 3.5
$380M, O/U 1.5 $276M, BTTS $240M, O/U 4.5 $172M, O/U 0.5 $105M, O/U 5.5 $80M. So the other
goal lines together trade ~1.4x O/U 2.5, and BTTS ~1/3 of it. A 56-fixture sample of the 22
leagues on Gamma said 3.4x; it was too small, use the year. On 107 upcoming fixtures, every
goal line, BTTS, half-time result, exact score and spreads were listed on 100%.

**Goal lines and BTTS can replay at REAL prices, not modelled ones.** Linked to `matches`,
with a real Polymarket taker price: BTTS 3,717 fixtures, O/U 1.5 3,674, O/U 3.5 3,693, O/U 4.5
3,032, O/U 0.5 881, O/U 5.5 861, from 2025-10 (0.5 and 5.5 from 2026-05). Kalshi's real ask
adds about 2,400 on BTTS, 1.5 and 3.5. The table stops at 2026-09-29: it needs its daily
job. Half-time result is not in it (the family CHECK has moneyline, totals, spreads, btts),
so half-time would ship as "no replay".

**`refresh_bt_features()` was a trap.** Stage K put Pinnacle closes on 17 more leagues on
2026-10-03, and no refresh had run since. A plain refresh would have added 59,387 rows (MLS,
Brasileirão, J1, Liga MX...) and every "all leagues" test would have counted bets the runner
never places. db/083 names the 22. Those 17 are also the cheapest widening left: results and
closes are already held, and they need only `LEAGUES`, `PM_COMPETITIONS` and `ESPN_CODE`.

**Parity of the live reading.** SQL against `form_of` on the same results: 202,938
team-matches, 11 figures, 0 differences. `form_of` over ESPN against `matches`, every game of
2026-27 in the 20 leagues with a current feed, 3,662 team-games:
- ESPN's season types include play-offs `matches` does not hold. Dropping them (`_POST_SEASON`)
  took wrong numbers from 125 to 11 on `form_pts5` and 26 to 2 on `last_gd`. "Playoff Round" is
  the Belgian and Greek second phase and `matches` DOES hold it, so it stays.
- What remains differs by a number on 0-0.4% of readings per figure (at most 15 of 3,662), all
  in the first rounds of Alavés, Elche, Toulouse and La Louvière: last season's game counts differ by one.
- ESPN cannot answer (fails the rule, never a wrong number) on 1.5% for `last_gd`, 7% for
  `form_pts5` and 14% for `venue_pts5`: clubs that changed division, in their first rounds.
- `sco.3` and `sco.4` answer with a season frozen on 2025-09-27. A code answering is not a code
  being current: check `leagues[0].season.year`.


## 11 more leagues, and which 6 stayed out (2026-10-31)

Stage K holds results and Pinnacle closes on 17 leagues the backtest did not read (59,387
matches). Measured per league before adding any. Board and books are one snapshot, 483
fixtures over 9 days.

| league | fixtures | sides ESPN confirmed | legs passing the runner's book check, under 48h | ESPN season |
|---|---|---|---|---|
| USA-MLS | 29 | 29 | 42/42 | 2026, current |
| ARG-PD | 11 | 11 | 21/21 | 2026, current |
| BRA-SA | 11 | 10 | 3/3 | 2026, current |
| MEX-LMX | 15 | 15 | 18/18 | 2026-27, current |
| JPN-J1 | 14 | 14 | 12/12 | 2026-27, current |
| SWE-AL | 9 | 9 | 15/15 | 2026, current |
| NOR-EL | 13 | 13 | 15/15 | 2026, current |
| RUS-PL | 13 | 13 | 15/15 | 2026-27, current |
| DEN-SL | 11 | 11 | 12/12 | 2026-27, current |
| AUT-BL | 4 | 4 | 12/12 | 2026-27, current |
| CHN-CSL | 8 | 5 | none under 48h; 15/24 at any range | 2026, current |
| ROU-L1 | 13 | 0 | 12/12 | frozen 2025-09-29 |
| SUI-SL | 4 | 0 | 12/12 | frozen 2025-09-28 |
| IRL-PD | 1 | 0 | 3/3 | frozen 2025-11-01 |
| FIN-VL | 3 | 0 | 8/9 | year 2000, no games |
| POL-EK | 4 | 0 | 9/9 | 504, every try |

**Polymarket and its books were never the limit: ESPN is.** Near kick-off every league passes
the book check about as well as the 22 did. The five with no current feed cannot confirm a
side, and form cannot be read, so only draw rules could run on them; "all leagues" would count
bets no agent can place. They stay out until there is another source for sides. ARG-CLP stays
out because the competition ended in 2024. The 4 unconfirmed fixtures were 4+ days out, which
ESPN may not list yet.

**These leagues hold a 1X2 close and nothing else.** Football-Data's extra files have no
Over/Under and no opening price: 0 of 43,567 rows have either. So Over/Under over "all leagues"
keeps its 22 leagues and its old answer, and the runner refuses it on these (`NO_OU_HISTORY`),
although Polymarket lists the market. CLV over "all leagues" is read from the old leagues only,
and the page says on how many bets. `venue_market_history` holds real Polymarket Over/Under
prices, which is the way to test it here: see the goal-lines work.

**What `matches` holds decides what the live reading counts.** ESPN's season types against
`matches`, 2024 on: MLS, Argentine and Mexican play-offs are in (keep them). Austrian and Danish
second phases are in (keep). Their European play-offs are not, and neither is J1's stand-alone
competition of February-June 2026, which ESPN files under 2026-27 (dropped, `is_post_season`).

**Seasons.** `season=2025` on usa.1, arg.1, bra.1, swe.1, nor.1 and chn.1 is the calendar year.
In April 2027 the July boundary would have asked for 2025 and skipped all of 2026: a wrong
number, not a missing one (`CALENDAR_YEAR_ESPN`). mex.1's 2025 is 2025-26, and jpn.1's 2026 is
2026-27, so the boundary is right for both. `CURRENT_SEASON` needs nothing: a calendar label's
start year means the same thing (2025 is the last finished season, 2026 the current one), and
the one case it blocks, a rule asking for a season that has not started, has no history anyway.

**ESPN files a game under the US day.** An evening kick-off in the Americas after midnight UTC
sits under the day before, so asking by UTC date lost it (MLS 17/29 confirmed before, 25/29
after asking both days, 29/29 with aliases). The runner now always asks for both.

**Parity of `form_of` over ESPN against `matches`,** through the real `team_history`, every game
since 2026-01-01, as the feed stood that day. 4,573 team-games, 205 of 206 clubs. Wrong numbers:
form_pts5 61 (1.3%), last_gd 13 (0.3%), rest_days 26 (0.6%). Unknown, which fails the rule:
form_pts5 32 (0.7%), venue_pts5 58 (1.3%). AUT, DEN, RUS, J1 and BRA have none at all on form.
What remains, all traced game by game:
- ESPN shows 0-0 for games on 2026-05-29 in CHN, NOR and SWE that `matches` has as 3-2, 2-2,
  1-3 and 2-2. Wrong for 5 games after each, already aged out.
- 8 Argentine knock-out readings: ESPN counts extra time, `matches` has the 90 minutes.
- MLS rest days differ by one on 20 of 808, around midnight UTC.

**Other things found.**
- Clubs are split across team ids in `matches` where a source or a name changed: Club Leon / Leon
  / León, Atl. San Luis / Atletico San Luis, Bragantino / RB Bragantino, Ham-Kam / HamKam, and
  Chinese renames (Shandong Luneng → Taishan). Form is per team id, so the first 5 games after a
  switch read as unknown and fail the rule; coverage stays 96-99% of rows. No game is stored
  twice. It also means a rule naming such a club tests part of its history, and parity did not
  compare the games under the second id.
- `matches` stops on 2026-08-02 for Russia, and Stage K is not scheduled. No effect on trading,
  which reads ESPN, but parity covers Russia only to there.
- `team_score` scored "AIK" against "AIK" as 0: every token is a noise word. Fixed.
- A club named without a league now finds namesakes: "Arsenal" over all leagues goes from 258 to
  530 bets with Arsenal Tula and Arsenal Sarandi, and its yield from +4.0% to +8.0%. The prompt
  now sets the club's league, and the page warns if none is named.
- A pooled backend on 6543 answered with `default_transaction_read_only = on` while others said
  off, source unknown. A script that writes (a temp table) has to check, and try again.

## One idea, several agents: what was measured (2026-12-22)

The operator's call: the home page asks one thing, one idea becomes up to five agents, the
person picks which ones run, and someone with no idea can press "Just make me money" and get
ours.

**A rule about one club needs the league's list of clubs, not a score.** `team_score` answers
"could these two be the same club?". That is the right question for a fixture, with two names
and a kick-off to agree on, and the wrong one for a rule on one club: "Paris FC" scores 1.0
against "Paris Saint-Germain", "RCD Espanyol de Barcelona" 1.0 against "Barcelona". So
`clubs.json` holds each league's clubs under ESPN's names (584 in 31 leagues) and `clubs.py`
asks which one of them a name is. A tie is nobody. On real names:
- Polymarket's next 14 days, full match and half-time: both clubs found on 243 of 243.
- The live poll, api-football's names, 580 recent fixtures: each club at its right end on
  555 of 555 of our leagues' games.
- It confirms sides that shared words could not, so no rule naming a side had ever been able
  to bet on them: "KRC Genk" is ESPN's Racing Genk, "St. Truidense VV" Sint-Truidense,
  "Oud-Heverlee Leuven" OH Leuven.

**ESPN's list moves on as soon as a calendar season ends.** On 2026-12-22 `swe.1` already had
the two promoted clubs in place of Halmstads BK and Degerfors IF, both still "season 2026".

**Half-time result** is a sibling event, "A vs. B - Halftime Result", with three Yes/No markets
(`soccer_halftime_result`): 114 of 114 had both wins and the draw. `bt_features` holds the
half-time score and no half-time price, so such a rule is counted, not priced.

**Our five**, at Pinnacle's close, 1 unit a bet, and the same rule running on Polymarket since
October (#23, #30, #32, #34, #33):

| rule | bets | yield ±95% | CLV | running so far |
|---|---|---|---|---|
| Serie A away at 1.70-2.30 | 804 | +14.0% ±6.9 | +0.62% | +1.10u on 25 |
| Atlético Madrid at home, 2.00 or shorter | 222 | +13.4% ±7.6 | +0.36% | −1.70u on 3 |
| La Liga home at 1.30-1.50 | 444 | +9.8% ±5.4 | +1.39% | −3.26u on 9 |
| Galatasaray at home, 2.00 or shorter | 206 | +12.1% ±8.1 | +0.15% | +0.66u on 4 |
| Serie B draws at 2.70-3.30 | 3,604 | +6.0% ±4.8 | +1.05% | −6.72u on 42 |

⚠️ They were picked as the best of a scan of many, so the past flatters them, and the page says
so. Running, the five together are at −9.92u on 83 bets: too few to say anything, and not a
number to advertise. Eredivisie draws at 4.50-7.00 (977 bets, +19.6% ±14.0) stayed out because
its CLV is −2.53%, which the page itself calls luck.

## Price Reader: an agent that reads only the price, in every sport (2026-11-06)

The operator's brief: an agent that tries to call a result in any Polymarket sports market, in
any sport, by looking at the price alone; free to buy before or during the event, to hold or to
sell; reviewing its own trades every day to do better. Built as hand-written agent #46
(`source = 'agent'`, `rules.kind = 'price_reader'`), hypothesis #68 H-PRICE-READER, db/089.
Code: `agent/price_reader.py` (rules), `price_reader_agent.py` (daemon, 60 s cycle),
`price_reader_review.py` (daily, 06:00 UTC), `tests/test_price_reader.py`.

**What it reads.** Gamma `/events?tag_slug=sports` over games starting in the next 3 h or in the
last 8 h: ~410 events, ~23,000 tokens, ~3.5 s, no key. Polymarket splits one game into several
events (`X vs Y`, `- More Markets`, `- Exact Score`, `- Halftime Result`…) that share a
`gameId`; the agent keys a game on it (title before " - " + start when there is none), so an arm
holds one position per GAME. Gamma's `bestBid`/`bestAsk` are the first outcome's; the second
token is the complement. An empty side is quoted 0 / 1 and is not a price. Entries are confirmed
on the CLOB book (`POST /books`, 400 at a time, ~0.15 s for 65): spread ≤ 4pp, ≥ $50 ask depth
in the top five levels, CLOB ask inside the arm's band. 'post' needs Polymarket's own `ended`
flag; the clock may only rule out. It never reads the score.

**Seven arms, each with two shadow variants** (one setting moved each way): pre_favourite
(1.08-1.33, last 90 min), pre_steam (+4pp in the last hour), grid_no (No on one exact score at
0.88-0.97), live_leader (70%+ of the sport's usual length gone, 1.05-1.25), live_momentum (+10pp
in 10 min, sell 15 min later), live_fade (−12pp in 10 min, sell 15 min later), post_sweep (ended,
0.90-0.995). Priors written into the hypothesis: against, PM in-play football calibrated (#44),
PM's pre-match mid = Pinnacle, dropping-odds follower dead; for, swisstony / 0x2c33 earn ~1% of
volume on 0.90+ and exact-score Nos, GSX- made half its profit after the whistle.

🔑 **An arm's record is ALL its positions, booked or shadow.** `booked` only says whether it also
wrote a paper trade. So stopping an arm, excluding a sport, or a second arm finding the token
already held (it goes to shadow) never changes what an arm is measured on.

**The daily review is fixed rules, no LLM:** stop an active arm at 50+ settled bets with its 90%
interval wholly below zero (it keeps running in shadow); promote a variant over its base only on
the same days, 100+ bets each, yield > 0 and a margin over 1.645 SE of the difference; bring a
stopped group back at 100+ bets since the move with the interval wholly above zero; drop a sport
from an arm at 40+ bets wholly below zero, back on 40+ in the last 30 days wholly above; daily cap
10 + 30·P(edge > 0) within 5-40 (25 while exploring). Three-day cooldown on any move. Never "best
of the lot" (strategy factory: +11.6pp train, −12.6pp forward).

**First cycle (2026-11-06 22:14 UTC, from the Mac):** 407 events, 80 candidates, 16 booked, 43
shadow, 21 skipped on the book (mostly spreads of 5-8pp that Gamma had shown inside 6pp). Arms
that fired: grid_no 7, pre_favourite 5, pre_steam 3, live_leader 1. post_sweep found nothing:
ended events' tokens sit at 0.999 / 1 or have no book, as the sweep observer saw. The move arms
need 10 minutes of their own memory after any restart.

### Price Reader reads behaviour, from the trade tape (2026-11-07)

The operator: "reading the price" means finding patterns and behaviour in the market that may
signal something, such as drifting odds or many people backing the same thing and moving the
odd. So six arms now read behaviour (db/090 adds `signal` to each position: the flow for and
against, the wallets, the biggest bet, the move).

🔑 **Polymarket's whole taker tape is public and cheap.** `data-api /v2/trades` with no market
filter, `taker_only=true`, `limit=1000`, newest first, paged with `cursor` = `next_cursor`:
1,000 fills cover ~65-85 s of the whole venue (~700-900 fills a minute). ⚠️ The plain first-page URL
is a CloudFront copy kept 5 minutes (`cache-control: public, max-age=300`): read through it, the
newest fill is 2-7 minutes old and new fills arrive in 5-minute lumps (the "~1 minute late" first
measured was the copy's age). A URL of its own (`_=<unix time>`) is a CloudFront miss and the newest
fill is ~2 s old (2026-11-07). Cursor pages are new URLs and were never stale. Each row has `proxy_wallet`, the taker's `side`, `token_id`, `condition_id`, `size`,
`price`, `timestamp`, `transaction_hash`. 26 minutes = 32 pages = 32,000 fills, 5.3 s; 5,806 of
them on the ~23,000 sports tokens in the window, $1.05M. Gamma's `volumeNum` did NOT change in
77 s on any of 10,809 markets: it is cached, useless for minute flow.

A taker BUY of one outcome and a SELL of the other are one opinion; flow is read on a token
with its complement. Arms: money_in ($2k+ net in 30 min, 65%+ of the flow, price +2pp),
crowd (12+ wallets, 75%+ of those trading it, $500+), big_bet (one buy ≥ $3k in 10 min, price
≤ 2pp past it), thin_move (pre-match only: 5pp in 30 min on < $200 → buy the faller),
day_steam / day_drift (Gamma `oneDayPriceChange` ±6pp, last 3 h). First live read, one cycle:
"78 different wallets backed Sevilla to win in 30 min, 26 the other", "one bet of $20,000 on
Over 3.5 at 0.628", money_in "$18,204 net on Over 3.5, +46.5pp" (in play, after a goal).

Two things the first read showed. **In play a price falls with no trade** when a goal goes in or
the clock runs (makers move their quotes): thin_move flagged "Over 1.5 −29.5pp on $125" — that is
information, so thin_move is pre-match only. **day_steam and day_drift are one market from two
sides**: booking both pays the spread and fee twice for no position, so day_drift starts
watched (books only if the review's resume rule clears it), and no arm books a token whose
complement an open booked position already holds. The review's exclusions now also take a phase
off an arm ("phase:live" / "phase:pre"), not only a sport. Priors still apply: following a
pre-match PM shortening lost in football (H-STEAM-FOLLOW), and 24-48 h flow was a martingale
(H-PM-FLOW); informed WALLETS did beat the close, which is the next arm worth building
(smart_money: wallets whose own settled record on the tape beats their prices).

## Low Pressure HT Under 0.5: what v1 did, and v2 (2026-11-10)

**v1 (db/076) after four weeks, paper:** 330 settled, 44.2% won at a mean price of
48.6%, **-34.7u, -10.5% net**. It enters at a pressure between 5.9 and 13.6 (median
10.1; 5.9 is the floor, a match with one shot). Three things it does that the
operator's idea does not:

- It never looks at whether the match was expected to have goals.
- It does not wait: 126 of 330 entries were made on the fixture's first pressure
  reading, 117 at minute 15 exactly.
- "Quiet" is the last fifteen minutes only: 81 entries came in matches that had read
  19 or more earlier, 29 with 9 or more shots (-28%).

**The Over 2.5 on the row is not a pre-match price.** `pre_is_prematch` was true on 3
of 1,658 fixtures since 2026-10-12: `pre_over25` is the first Over 2.5 price seen, in
play, around 15' at 0-0. ⚠️ Getting the real pre-match price onto these rows is open.

**Over 2.5 bands on v1's rule do not hold.** Same rule replayed on obs_version 6-7
rows, first qualifying row per fixture, price as 1 - (Over bid) (it reproduces v1's
own period: 333 fixtures, -11.2%, against -10.5% booked):

| Over 2.5 first seen | before 2026-10-12 | after |
|---|---|---|
| >= 0.60 | +11.9% (46) | -37.3% (66) |
| 0.52-0.60 | +17.7% (67) | +5.3% (78) |
| 0.45-0.52 | -13.0% (86) | +6.0% (88) |
| < 0.45 | +4.3% (89) | -22.0% (101) |
| all | +3.5% (288) | -11.2% (333) |

The bands change sign between the two months. A band filter would be fitted to noise.

**What held in both months: staying quiet.** Six polls in a row below the ceiling and
no reading at 19 or more since 15' (mean entry minute 24):

| | before 2026-10-12 | after | both |
|---|---|---|---|
| all | +8.2% (126) | +0.8% (130) | +4.4% (256, se 6.0) |
| Over 2.5 >= 0.52 | +16.5% (50, se 14.4) | +6.6% (46, se 16.6) | about +12% (96) |
| Over 2.5 < 0.52 | +2.6% (76) | -2.4% (84) | about 0% (160) |

The goal games that stay quiet are where the Under is still cheap (mean price 46-51%,
against 56-57%). The streak of 6 and the 0.52 cut were chosen looking at these rows,
one variant tested: in-sample, and nowhere near 200 bets.

**v2 (db/091, `ht_under_v2_agent.py`, H-HT-UNDER-QUIET-V2):** v1's gate on the poll,
plus six quiet polls in a row, never at 19, Over 2.5 first seen >= 0.52. Frozen
2026-11-10. v1 keeps running unchanged as the comparison. About 1.6 entries a day, so
200 settled is roughly four months away; until then it is a record.

⚠️ `ht_goals` is not an outcome for these rows: after 2026-10-12 it is filled on 306 of
1,662 fixtures and every one of them reads 0. `goal_before_ht` agrees with the booked
result on all 330 v1 trades; use that.

## H-EXACT-SCORE and the Prediction Agent (#48, 2026-12-09)

**The brief.** On 2026-12-08 Grok answered "who wins and who scores?" with Barcelona
2-1 City and the three scorers, and was right (4.8M views). The operator asked for an
agent that predicts results the way Grok did and bets on them, named Prediction Agent,
built to make money, that reviews and improves its predictions every week, on the
operator's My agents.

**How it predicts** (`agent/prediction.py`). No LLM: ten minutes before kick-off it fits
a Dixon-Coles score model to the game's own Polymarket 1X2 and O/U 2.5 mids (the
H-TAIL-CONSISTENCY model) and reads every score's probability off it. Its call is the
most likely result and the most likely score. **How it would bet**: an exact-score cell
whose CLOB ask plus the 5% fee is below the model (`Yes`), or whose `No` (1 − the Yes
bid) is.

**The test** (`agent/prediction_backtest.py`, pre-registered in its docstring before
any outcome was read). The soccer live recorder's real CLOB books at 2-10.5 min before
kick-off, 2026-09-13 → 12-08: 9,534 games with exact-score books, 8,700 fitted (522 no
1X2 book, 288 no O/U 2.5, 24 a bad fit). Discovery before 11-01, test after.

| arm (test half) | bets | yield | 90% CI |
|---|---|---|---|
| YES10: Yes where model/cost ≥ +10%, ≤ 2 a game | 228 | −7.4% | [−51, +42] |
| NO2: No where model/cost ≥ +2%, ≤ 2 a game | 5 | −6.6% | [−45, +25] |
| HEAD, the Grok way: Yes on the most likely score, every game | 3,260 | **−8.3%** | **[−15.1, −0.8]** |

Discovery: YES10 −19.1% on 345, NO2 +4.0% on 8, HEAD −4.8% on 4,417. The predicted
score happened in 14.5% of 7,581 games (the model said 12.3%); its cells cost ~13% plus
the fee, so backing the prediction pays the toll, as Grok's followers would.

What the test says about the method: the model predicts the exact score **better than
the exact-score books' own mids** (test log loss 0.1721 vs 0.1761 a cell, spread ≤ 0.10),
but the gap is smaller than half the spread plus the fee, so a taker at T−10 does not
collect it. Where the model and the book disagree, results land between them (model
says cheaper than the ask by 20%+: won 240, model 188.5, ask 276.6). POST-HOC, no claim:
a model+book blend fitted on discovery weighs them ~0.53/0.52 and does not beat the
model alone on test (0.1723); a calibration of the model alone gains +0.0007 a game on
test, interval [−0.0003, +0.0017], short of the review's bar.

**What runs** (server, from 2026-12-09): `np-prediction-agent.timer` every minute
predicts every football game with exact-score books and prices every arm on it; all
seven arms (yes_value, no_value, headline and four threshold variants) start in
**shadow**, the pre-registered consequence of a test yield below zero: measured and
settled, never booked. `np-prediction-review.timer`, Mondays 06:30 UTC
(`prediction_review.py`): scores the week's predictions against the result and the
exact-score books; adds a calibration as a new model version only when it beats the
active one on the last 7 days, which it never saw (90% interval above zero, 300+ games
to fit, 100+ to test); books a shadow arm at 100+ bets with an interval above zero;
stops an active one at 50+ with an interval below zero; promotes a variant on a
1.645-SE daily margin; 13-day cooldown. Tables: db/092 (`prediction_models`,
`prediction_arms`, `prediction_games`, `prediction_positions`, `prediction_reviews`),
strategy #48, hypothesis #73.

**Next test** (the gap is there, the toll eats it): the model as a MAKER's fair on
exact scores, resting `No` bids above the bid and `Yes` offers below the ask where the
model disagrees, filled only when the trade tape shows a taker crossing them
(`pm_trades.py`), with the adverse-selection read of finding_toll_and_tail_maker.

### H-ALL-MARKETS: predicting from form, betting whichever market pays (#75, 2026-12-09)

**The operator's correction.** Grok did not only call a score: it read the teams (the
form of Flick's side, Lamine and Pedri out, the Camp Nou). And once a game is predicted
any market can be bet, whichever pays most against the predicted probability: the
result, a goal line, both teams to score, a team's goals, a handicap, the exact score.

**What was built.** `prediction.price_all` prices both outcomes of every market of a
game from one score distribution (half lines only: a whole line can push). Three ways to
get the distribution: **prices** (the fit above), **form** (`agent/prediction_form.py`:
Dixon-Coles on the league's results in `matches`, half-life 90 days, 2 years, both teams
with 8+ league games in the year; live, the home side is ESPN's, never Polymarket's title
order, and a league's fit is cached for the day), and **blend** (geometric mean of the
two's expected goals). Arm `best` (and `best_form`, `best_blend`): per game, the one
outcome with the highest expected return after the fee, if 3%+.

**The test** (`prediction_backtest.py allmarkets`, pre-registered in its docstring): the
same books, split and gate. 1,731 of the 8,700 fitted games could be read by the form
model (a game matched to its result row by fixture_match; most PM games are cups,
European ties and leagues we hold no results for).

| arm, games form reads | discovery | test half | 90% CI (test) |
|---|---|---|---|
| BEST3 prices | −24.8% on 576 | −9.1% on 514 | [−36, +21] |
| BEST3 form | −38.3% on 933 | −24.7% on 782 | [−48, +0.2] |
| BEST3 blend | −42.5% on 916 | **−22.1% on 773** | **[−42, −1]** |

Log loss of each market's first outcome, test half (lower is better): result — book
0.5705, prices 0.5705, blend 0.5749, form 0.5880; goals — 0.3405, 0.3406, 0.3454, 0.3590;
both score — 0.6807, 0.6810, 0.6847, 0.6999. **Form predicts every market worse than the
market's own price**; mixing it in makes the prices worse. The best-paying outcome is
nearly always a longshot where the fit's shape disagrees with the book (Under 0.5, 0-0,
−3.5 handicaps): every-game prices BEST3 −19.7% on 1,684 [−34, −4]. Secondary, no claim:
form on the result alone −7.7% on 677 (the toll), on both-score −0.7% on 583; prices on
handicaps +39.9% on 199 test after −1.9% on 224 discovery (longshots, noise).

What it says about the method: what Dixon-Coles reads from results (goals for and
against, home and away, recency) is already in Polymarket's price, and it has none of
what Grok's call leaned on, the news (absences, line-ups, rotation before a European
night). A model of form alone is the public's information. **Next:** a news source — the
line-ups an hour before kick-off (ESPN's game summary lists them once announced; to be checked) against the price move they cause,
which H-BOOK-JUMP says Polymarket's book takes ~105 s to absorb from its own feed.

**What runs.** All 12 arms in shadow (db/093 widens `prediction_positions.kind`). The
weekly review also scores the three predictions against each other on the score that
happened, on the games form can read, and says which saw the games better.
