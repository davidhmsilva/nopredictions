#!/usr/bin/env bash
# np-job.sh — the one entry point systemd uses for every NOPREDICTIONS job.
#
# Each case below is a line of the Mac crontab (reports/crontab_backup_2026-09-19.txt)
# or a launchd daemon, with the same flags, the same AF_COUNTER_NAME and the same
# log file. The schedule moved into systemd timers (deploy/hetzner/systemd/), and
# cron_guard.sh is gone: it existed only because macOS cron skips jobs missed while
# asleep. A timer with Persistent=true catches up on its own, and a oneshot service
# never starts twice while a run is still going, so every-minute jobs cannot stack.
#
#   np-job.sh <job>          # what the units call
#   np-job.sh list           # the job names
#   np-job.sh py <script> …  # run any agent script with the env + venv loaded
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
AGENT="$ROOT/agent"
INGEST="$ROOT/ingest"
SELF="$ROOT/deploy/hetzner/np-job.sh"
job="${1:-}"

if [ "$job" = "list" ]; then
  grep -oE '^  [a-z-]+\)' "$SELF" | tr -d ' )'; exit 0
fi
[ -f "$INGEST/.env" ] || { echo "missing $INGEST/.env" >&2; exit 1; }

# Same loading as the Mac wrappers: the .env is shell syntax, not systemd's
# EnvironmentFile syntax, so it is sourced rather than handed to systemd.
set +u; set -a; . "$INGEST/.env"; set +a
. "$INGEST/.venv/bin/activate"; set -u

cd "$AGENT" || exit 1

case "$job" in
  # ── daemons (Type=simple, Restart=always) ──────────────────────────────────
  pressure-daemon)
    # The wrapper, not python directly: pressure_health.py reads the heartbeat
    # stamp this wrapper writes, and would call the agent WEDGED without it.
    exec bash "$AGENT/pressure_daemon.sh" ;;
  settled-sweep)
    # flock singleton inside the observer; systemd does the restarting.
    AF_COUNTER_NAME=sweep exec python settled_sweep_observer.py --interval 30 \
      >> settled_sweep_observer.log 2>&1 ;;
  price-reader)
    # Price Reader (#46, db/089): every sport, price only. flock singleton inside;
    # it connects per 60 s cycle through 6543 and holds no pooler slot between.
    exec python price_reader_agent.py >> price_reader.log 2>&1 ;;
  goal-race)
    # Research only, no orders, no database: PM's sports websocket and the in-play
    # soccer books on one clock, to time the score message against the reprice
    # (H-GOAL-RACE). Writes agent/data/race_tape/; stops book rows under 8 GB free.
    exec python goal_race_recorder.py >> goal_race_recorder.log 2>&1 ;;

  # ── periodic jobs (Type=oneshot, driven by a .timer) ────────────────────────
  pressure-settle)
    AF_COUNTER_NAME=pressure_settle exec python pressure_agent.py --settle >> pressure_agent.log 2>&1 ;;
  pressure-health)
    exec python pressure_health.py --quiet --recover >> pressure_health.log 2>&1 ;;
  sweep-settle)
    AF_COUNTER_NAME=sweep_settle exec python settled_sweep_observer.py --settle >> settled_sweep_observer.log 2>&1 ;;
  stage-a)
    cd "$INGEST" && exec python stage_a_football_data.py --current-season --refresh --continue-on-error \
      >> stage_a_cron.log 2>&1 ;;
  stage-j)
    # Polymarket only, and only what the replay reads (db/085). 5 days of catalog; a
    # fixture waiting for its result in `matches` is retried for 21 days.
    cd "$INGEST" && exec python stage_j_venue_history.py --pm-catalog --recent-days 5 --link \
      --prices --venue polymarket --linked-only >> stage_j_cron.log 2>&1 ;;
  nfl-agent)
    exec python nfl_agent.py --once >> nfl_agent.log 2>&1 ;;
  unl-agent)
    exec python unl_agent.py --once >> unl_agent.log 2>&1 ;;
  nba-agent)
    exec python nba_agent.py --once >> nba_agent.log 2>&1 ;;
  nfl-live)
    exec python nfl_live_recorder.py --once >> nfl_live_recorder.log 2>&1 ;;
  factory-run)
    exec python factory_cli.py run >> factory.log 2>&1 ;;
  factory-settle)
    exec python factory_cli.py settle >> factory.log 2>&1 ;;
  factory-grid)
    exec python factory_cli.py grid --refresh --register >> factory_grid.log 2>&1 ;;
  soccer-live)
    exec python soccer_live_recorder.py --once >> soccer_live_recorder.log 2>&1 ;;
  soccer-live-settle)
    exec python soccer_live_recorder.py --settle >> soccer_live_recorder.log 2>&1 ;;
  lab-runner)
    exec python lab_strategy_runner.py --once >> lab_runner.log 2>&1 ;;
  lab-settle)
    exec python lab_strategy_runner.py --settle >> lab_runner.log 2>&1 ;;
  price-reader-review)
    exec python price_reader_review.py >> price_reader_review.log 2>&1 ;;
  prediction-agent)
    # Prediction Agent (#48, db/092): predicts every football game 2-10 min before
    # kick-off, prices its exact-score arms, settles. flock singleton inside; 6543.
    exec python prediction_agent.py --once >> prediction_agent.log 2>&1 ;;
  prediction-review)
    # The Prediction Agent's weekly review: its predictions, its model, its arms.
    exec python prediction_review.py >> prediction_review.log 2>&1 ;;
  venue-open)
    # where each market opened on the venue, and its last quote before kick-off
    exec python venue_open_recorder.py --once >> venue_open_recorder.log 2>&1 ;;
  close-maker)
    # Close Forecast: paper maker bids where close_model expects the price to shorten (db/073)
    exec python close_maker_agent.py --once >> close_maker_agent.log 2>&1 ;;
  close-maker-settle)
    exec python close_maker_agent.py --settle >> close_maker_agent.log 2>&1 ;;
  team-watch)
    # weekly: is the market slow on clubs having a good season? CLV report -> reports/team_watch_<date>.md
    exec python team_watch.py --report --save >> team_watch.log 2>&1 ;;
  drift-scan)
    # Pre-Match Drift: open NO-on-longshot positions 1.5–48h out (db/020, db/075)
    exec python drift_scanner.py >> drift_scanner.log 2>&1 ;;
  drift-monitor)
    # Pre-Match Drift: exit on +10% target / -5% stop / force-close before kick-off
    exec python drift_monitor.py >> drift_monitor.log 2>&1 ;;

  # ── by hand: any agent script with the server's env and venv ────────────────
  py)
    shift; exec python "$@" ;;

  *)
    echo "unknown job: '$job' (try: np-job.sh list)" >&2; exit 2 ;;
esac
