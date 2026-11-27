#!/usr/bin/env python3
"""
Goal race recorder: Polymarket's own sports feed and its order books, on one
clock, for every soccer game in play. Research only: it records, it never
quotes or trades (H-GOAL-RACE in docs/research_log.md).

WHY
---
The in-play wallets that kept winning out of sample buy a goal while the book
is still repricing it (reports/wallet_ideas_2026-11-27.md). An agent that reads
Gamma's score once a minute buys after the move: H-GOAL-TAIL lost 7.7% on
6,051 goals. Polymarket also publishes a sports websocket that pushes every
score change. Whether that message reaches us before the book reprices decides
whether an agent can do what those wallets do.

Soccer markets hold a marketable order for `secondsDelay` (1 s on every soccer
market, 2026-11-27) before it matches, while a maker can cancel at once. So an
old ask only counts if it is still in the book a second after we could have
sent the order. This keeps what is needed to measure that goal by goal: when
the score message arrived, and every book change and trade around it.

WHAT
----
- The sports websocket (wss://sports-api.polymarket.com/ws). Every message, every
  sport, as received. No key, no subscription; the server pings and the client
  library answers.
- The CLOB market channel. It covers the main markets of every soccer game from
  PRE_MIN before kick-off until POST_END_MIN after the sports feed says the game
  ended, or MAX_GAME_H after kick-off at most. The markets kept are moneyline,
  totals, both teams to score, first team to score, first-half totals and the
  half-time result.

New games join on a connection of their own, so a kick-off never cuts the feed
of the games already in play. A game the sports feed has not mentioned 15
minutes after kick-off is not covered by it and cannot be timed, so it is
dropped; its first message brings it back. A game the feed calls live that the
listing missed is looked up on Gamma by its gameId. One example is a game
played weeks after Gamma's start time.

Each change comes in once for each of a market's two tokens, mirrored (a bid at
p on Yes is an ask at 1-p on No). So the book rows and price changes are kept
for the first token only, and trades for both.

Every row carries `rt`, the local receive time in ms, taken when the message
came off its socket. Book rows also carry the exchange's own `ts`. The sports
feed runs in a process of its own, so a burst of book changes at a goal can
never delay the score message's receive time.

Files: data/race_tape/<UTC day>/
  meta.jsonl.gz      one row per token: day index, token, market, game, family,
                     question, outcomes, item, line, kick-off, home, away, delay
  HH.jsonl.gz        the hour's market rows: book, pc, trade, tick, res, note
                     (subscriptions, errors, loop lag)
  sp-HH.jsonl.gz     the hour's sports messages (sp), as sent, from the sports process
  outcomes.jsonl.gz  --settle: token 0's result once its market closed

    python goal_race_recorder.py                 # the daemon
    python goal_race_recorder.py --minutes 5     # a bounded run, for a test
    python goal_race_recorder.py --settle        # results, for the replay
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import multiprocessing
import os
import queue
import shutil
import signal
import time
from datetime import datetime, timedelta, timezone

import requests
import websockets

from tail_recorder import GAMMA, WS_URL, Tape, _iso, _jl, handle, settle, utc_now

log = logging.getLogger("goal_race_recorder")

SPORTS_WS = "wss://sports-api.polymarket.com/ws"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "data", "race_tape")

FAMILIES = {"moneyline", "totals", "both_teams_to_score", "soccer_first_to_score",
            "first_half_totals", "soccer_halftime_result"}
PRE_MIN = 10            # subscribe a game this long before kick-off
MAX_GAME_H = 3.5        # never keep one longer than this after kick-off
POST_END_MIN = 15       # keep it this long after the feed says it ended: the whistle window
REFRESH_S = 60
CHUNK = 300             # tokens a connection at most; a game is never split
PING_S = 10
DEAD_S = 45             # nothing at all, PONG included, for this long: the connection is dead
SPORTS_IDLE_S = 120     # no sports message for this long: reconnect
LAG_EVERY_S = 60
MIN_FREE_GB = 8.0       # below this the book rows stop; the sports rows go on
LEVELS = 30             # book levels a side: deep enough to price the old asks a goal leaves
COVER_GRACE_S = 15 * 60  # a game the sports feed has said nothing about this long after kick-off is
                         # not covered by it, so it cannot be timed: it is dropped (and comes back
                         # with its first message)
EXTRA_KEEP_S = 30 * 60   # a game found through the feed is kept this long after its last message
LOOKUP_MAX = 40          # Gamma look-ups a refresh, for live games the listing missed
LOOKUP_NO_S = 12 * 3600  # a look-up that found no soccer game is not retried for this long
LOOKUP_ERR_S = 10 * 60   # nor one that failed, for this long
SOCCER_PERIODS = {"1H", "HT", "2H", "ET", "PEN", "FT"}


def _ts(x) -> float | None:
    """A Gamma time ('2026-11-27T14:00:00Z', '2026-11-27 14:00:00+00') as epoch seconds."""
    if not x:
        return None
    s = str(x).strip().replace(" ", "T").replace("Z", "+00:00")
    if len(s) > 3 and s[-3] in "+-" and s[-2:].isdigit():          # '+00' -> '+00:00'
        s += ":00"
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


# ── what to record ───────────────────────────────────────────────────────────

def parse_events(page: list, games: dict, teams: dict) -> None:
    """One Gamma page into games {game: [market rows]} and teams {game: (home, away)}.
    A game spans several events (main, More Markets, Halftime Result) on one gameId."""
    for e in page:
        gid = e.get("gameId") if isinstance(e, dict) else None
        if not gid:
            continue
        g = f"g:{gid}"
        side = {t.get("ordering"): t.get("name") for t in e.get("teams") or [] if isinstance(t, dict)}
        if side.get("home") or side.get("away"):
            teams[g] = (side.get("home"), side.get("away"))
        for m in e.get("markets") or []:
            fam = (m.get("sportsMarketType") or "").lower()
            toks, outs = _jl(m.get("clobTokenIds")), _jl(m.get("outcomes"))
            if fam not in FAMILIES or m.get("closed") or len(toks) != 2 or len(outs) != 2:
                continue
            games.setdefault(g, []).append({
                "tok0": str(toks[0]), "tok1": str(toks[1]), "cid": m.get("conditionId"), "game": g,
                "fam": fam, "q": m.get("question"), "outs": [str(o) for o in outs],
                "item": m.get("groupItemTitle"), "line": m.get("line"),
                "ko": str(m.get("gameStartTime") or e.get("startTime")), "title": e.get("title"),
                "delay": m.get("secondsDelay")})


def list_games(session: requests.Session, now: datetime) -> dict | None:
    """{game: [market rows]} for every soccer game from PRE_MIN before kick-off to
    MAX_GAME_H after it. None when Gamma failed: a failed listing must not drop a
    game in play."""
    base = {"tag_slug": "soccer", "closed": "false",
            "end_date_min": _iso(now - timedelta(hours=MAX_GAME_H)),   # Gamma: a game's endDate == its start
            "end_date_max": _iso(now + timedelta(minutes=PRE_MIN))}
    games: dict = {}
    teams: dict = {}
    off = 0
    while off < 3000:
        try:
            r = session.get(GAMMA, params={**base, "limit": 100, "offset": off}, timeout=30)
            if r.status_code != 200:
                return None
            page = r.json()
        except (requests.RequestException, ValueError):
            return None
        if not isinstance(page, list):
            return None
        parse_events(page, games, teams)
        if len(page) < 100:
            break
        off += 100
    for g, ms in games.items():
        home, away = teams.get(g, (None, None))
        for m in ms:
            m["home"], m["away"] = home, away
    return games


def lookup_games(session: requests.Session, gids: list[str]) -> tuple[dict, dict]:
    """Soccer games the listing missed, by the gameId the sports feed sent (a game
    played on another day than Gamma's start time is one). Returns ({game: market
    rows}, {game: "none" | "error"} for the rest)."""
    found, rest = {}, {}
    for g in gids:
        try:
            r = session.get(GAMMA, params={"game_id": g.split(":", 1)[1], "limit": 20}, timeout=20)
            page = r.json() if r.status_code == 200 else None
        except (requests.RequestException, ValueError):
            page = None
        if not isinstance(page, list):
            rest[g] = "error"
            continue
        soccer = [e for e in page if isinstance(e, dict) and not e.get("closed")
                  and any((t or {}).get("slug") == "soccer" for t in e.get("tags") or [])]
        games, teams = {}, {}
        parse_events(soccer, games, teams)
        if g in games:
            home, away = teams.get(g, (None, None))
            for m in games[g]:
                m["home"], m["away"] = home, away
            found[g] = games[g]
        else:
            rest[g] = "none"
    return found, rest


def plan(games: dict, slots: list[set], ended_at: dict, now_s: float,
         seen: dict | None = None, ko: dict | None = None,
         sports_since: float | None = None) -> tuple[list, list[int]]:
    """Which games to open connections for, and which connections to close.

    games         the listing, {game: [market rows]}
    slots         the games each open connection carries
    ended_at      game -> when the sports feed first said it ended
    seen          game -> its last sports message
    ko            game -> kick-off, epoch seconds
    sports_since  when the sports feed first connected

    A game is wanted unless it ended more than POST_END_MIN ago, or the feed has
    watched it for COVER_GRACE_S since kick-off without one message about it.

    Returns ([(games, tokens)] for new connections, never splitting a game and at
    most CHUNK tokens each unless one game alone is bigger, [index of each slot
    whose games are all unwanted])."""
    seen, ko = seen or {}, ko or {}

    def uncovered(g):
        k = ko.get(g)
        return (sports_since is not None and k is not None and g not in seen
                and now_s - max(k, sports_since) > COVER_GRACE_S)

    wanted = {g for g in games
              if not (g in ended_at and now_s - ended_at[g] > POST_END_MIN * 60) and not uncovered(g)}
    have = set().union(*slots) if slots else set()
    batches, cur_g, cur_t = [], [], []
    for g in sorted(wanted - have):
        toks = [t for m in games[g] for t in (m["tok0"], m["tok1"])]
        if cur_t and len(cur_t) + len(toks) > CHUNK:
            batches.append((cur_g, cur_t))
            cur_g, cur_t = [], []
        cur_g.append(g)
        cur_t += toks
    if cur_t:
        batches.append((cur_g, cur_t))
    stale = [k for k, s in enumerate(slots) if not (s & wanted)]
    return batches, stale


# ── the recorder ─────────────────────────────────────────────────────────────

class Recorder:
    """One tape, one event loop: the sports feed, the market connections and the
    listing all write here, so rows stay in receive order."""

    def __init__(self, root: str = ROOT):
        self.tape = Tape(root, LEVELS)
        self.root = root
        self.slots: list[dict] = []          # {"games": set, "stop": Event, "task": Task}
        self.ended_at: dict[str, float] = {}
        self.games: dict = {}                # the last good listing
        self.books_on = True
        self.sports_n = 0
        self.sports_since: float | None = None
        self.seen: dict[str, float] = {}     # game -> its last sports message
        self.live: dict[str, float] = {}     # game -> its last message saying live, not ended
        self.soccerish: set[str] = set()     # games whose messages carry a soccer period (1H, HT, 2H...)
        self.extra: dict[str, list] = {}     # games found by looking up a live sports message
        self.no_lookup: dict[str, float] = {}
        self.mirror: set[str] = set()        # every market's second token

    def on_sports(self, d: dict, rt: int) -> None:
        """A sports message read in this process: its row, then what it says."""
        self.tape.write("sp", dict(d), rt)
        self.on_sport_state(d.get("gameId"), rt, d.get("live"), d.get("ended"), d.get("period"))

    def on_sport_state(self, gid, rt: int, live, ended, period) -> None:
        """What a sports message says about its game; the row itself was written by
        whoever read it (the sports process, in the daemon)."""
        self.sports_n += 1
        if gid is None:
            return
        g, t = f"g:{gid}", rt / 1000.0
        self.seen[g] = t
        if ended is True:
            self.ended_at.setdefault(g, t)
        elif live is True:
            self.live[g] = t
        if str(period or "").upper() in SOCCER_PERIODS:
            self.soccerish.add(g)

    def on_market(self, ev: dict, rt: int) -> None:
        """A book row or price change on the second token is the first one's mirror
        (bid p on Yes = ask 1-p on No, in the same message), so only the first is kept."""
        if not self.books_on:
            return
        kind = ev.get("event_type")
        if kind == "price_change":
            ch = [c for c in ev.get("price_changes") or [] if str(c.get("asset_id")) not in self.mirror]
            if not ch:
                return
            ev = dict(ev, price_changes=ch)
        elif kind == "book" and str(ev.get("asset_id")) in self.mirror:
            return
        handle(self.tape, ev, rt)

    def register(self, markets: list[dict]) -> None:
        self.tape.register(markets)
        self.mirror.update(m["tok1"] for m in markets)

    def reregister(self) -> None:
        """Every followed token into today's index. After midnight UTC the tape
        starts a new day with an empty index and would drop every row until this."""
        live = set().union(*(s["games"] for s in self.slots)) if self.slots else set()
        self.register([m for g in live for m in self.games.get(g, [])])

    def to_look_up(self, games: dict, now_s: float) -> list[str]:
        """Games the sports feed calls live in the last 10 minutes that neither the
        listing nor an earlier look-up holds."""
        out = [g for g, t in self.live.items()
               if now_s - t < 600 and g not in games and g not in self.extra
               and self.no_lookup.get(g, 0) < now_s and g not in self.ended_at]
        # the feed also carries tennis, esports, basketball: soccer-looking games first
        return sorted(out, key=lambda g: (g not in self.soccerish, g))[:LOOKUP_MAX]

    def add_lookups(self, found: dict, rest: dict, now_s: float) -> None:
        self.extra.update(found)
        for g, why in rest.items():
            self.no_lookup[g] = now_s + (LOOKUP_ERR_S if why == "error" else LOOKUP_NO_S)
        if found:
            log.info("found through the sports feed: %s", sorted(found))
            self.tape.write("note", {"found": sorted(found)})

    def merged(self, games: dict, now_s: float) -> dict:
        """The listing plus the games found through the feed, while it still talks about them."""
        out = dict(games)
        for g, ms in self.extra.items():
            if g not in out and now_s - self.seen.get(g, 0) < EXTRA_KEEP_S:
                out[g] = ms
        return out

    def check_disk(self) -> None:
        try:
            os.makedirs(self.root, exist_ok=True)
            free = shutil.disk_usage(self.root).free / 1e9
        except OSError:
            return
        on = free >= MIN_FREE_GB
        if on != self.books_on:
            log.warning("disk free %.1f GB: book rows %s", free, "resume" if on else "stop")
            self.tape.write("note", {"disk_gb": round(free, 1), "books": on})
        self.books_on = on

    def refresh(self, listing: dict) -> None:
        now_s = time.time()
        games = self.merged(listing, now_s)
        self.games = games
        ko = {g: _ts(ms[0].get("ko")) for g, ms in games.items() if ms}
        batches, stale = plan(games, [s["games"] for s in self.slots], self.ended_at, now_s,
                              self.seen, ko, self.sports_since)
        for k in sorted(stale, reverse=True):
            s = self.slots.pop(k)
            s["stop"].set()
            s["task"].cancel()
        for gs, toks in batches:
            self.register([m for g in gs for m in games[g]])
            stop = asyncio.Event()
            task = asyncio.create_task(market(self, toks, stop))
            self.slots.append({"games": set(gs), "stop": stop, "task": task})
        self.reregister()
        if batches or stale:
            n_games = sum(len(s["games"]) for s in self.slots)
            log.info("connections %d (+%d -%d), games %d", len(self.slots), len(batches), len(stale), n_games)
            self.tape.write("note", {"conns": len(self.slots), "new": [g for gs, _ in batches for g in gs],
                                     "closed": len(stale), "games": n_games})
        # forget what can no longer matter
        for d in (self.ended_at, self.seen, self.live):
            for g in [g for g, t in d.items() if now_s - t > 6 * 3600]:
                del d[g]
        for g in [g for g in self.extra if now_s - self.seen.get(g, 0) > 6 * 3600]:
            del self.extra[g]
        for g in [g for g, t in self.no_lookup.items() if t < now_s]:
            del self.no_lookup[g]


# ── the websockets ───────────────────────────────────────────────────────────

def _now_ms() -> int:
    return int(time.time() * 1000)


async def sports(on_msg, note, stop: asyncio.Event, on_up=None) -> None:
    """The sports feed, reconnecting until told to stop. on_msg(dict, rt) for each
    message, note(dict) for the connection's own news, on_up() on each connect."""
    while not stop.is_set():
        try:
            async with websockets.connect(SPORTS_WS, open_timeout=20, ping_interval=None,
                                          max_size=2 ** 22) as ws:
                note({"feed": "sports", "up": 1})
                if on_up:
                    on_up()
                while not stop.is_set():
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=SPORTS_IDLE_S)
                    except asyncio.TimeoutError:
                        raise ConnectionError(f"sports feed silent for {SPORTS_IDLE_S}s")
                    rt = _now_ms()
                    if isinstance(msg, bytes):
                        msg = msg.decode("utf-8", "replace")
                    if msg.strip().lower() == "ping":                 # a text ping, if it ever sends one
                        await ws.send("pong")
                        continue
                    try:
                        payload = json.loads(msg)
                    except ValueError:
                        continue
                    for d in payload if isinstance(payload, list) else [payload]:
                        if isinstance(d, dict):
                            on_msg(d, rt)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - a dropped connection is retried
            if not stop.is_set():
                log.warning("sports websocket: %r; reconnecting", e)
                note({"feed": "sports", "err": repr(e)[:200]})
                await asyncio.sleep(3)


# ── the sports process ───────────────────────────────────────────────────────
# The market channel can deliver hundreds of messages a second when a goal moves
# every line of a game at once. In one event loop, the score message would wait
# behind them, and its receive time, the one number this test is about, would be
# late. So the sports feed runs in a process of its own. It writes its rows to
# sp-HH.jsonl.gz and tells the recorder what each message said through a queue.

async def _sports_child(root: str, q) -> None:
    tape = Tape(root, prefix="sp-")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass

    def on_msg(d: dict, rt: int) -> None:
        tape.write("sp", dict(d), rt)
        try:
            q.put_nowait((d.get("gameId"), rt, d.get("live"), d.get("ended"), d.get("period")))
        except Exception:  # noqa: BLE001 - a full or broken queue must not stop the recording
            pass

    def on_up() -> None:
        try:
            q.put_nowait(("up", time.time()))
        except Exception:  # noqa: BLE001
            pass

    task = asyncio.create_task(sports(on_msg, lambda n: tape.write("note", n), stop, on_up))
    try:
        await stop.wait()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        tape.close()


def sports_process(root: str, q) -> None:
    """The sports process's entry point."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [sports] %(message)s")
    asyncio.run(_sports_child(root, q))


def start_sports(root: str):
    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue(maxsize=20_000)              # macOS caps a semaphore at 32,767
    p = ctx.Process(target=sports_process, args=(root, q), name="goal-race-sports", daemon=True)
    p.start()
    return p, q


async def drain_sports(rec: Recorder, root: str, stop: asyncio.Event, proc: list) -> None:
    """Twice a second, what the sports process heard; it is restarted if it died."""
    while not stop.is_set():
        await asyncio.sleep(0.5)
        p, q = proc
        for _ in range(100_000):
            try:
                item = q.get_nowait()
            except queue.Empty:
                break
            except (OSError, EOFError, ValueError):
                break
            if item and item[0] == "up":
                if rec.sports_since is None:
                    rec.sports_since = item[1]
                continue
            rec.on_sport_state(*item)
        if not p.is_alive() and not stop.is_set():
            log.warning("the sports process died (exit %s); restarting it", p.exitcode)
            rec.tape.write("note", {"feed": "sports", "died": p.exitcode})
            proc[:] = list(start_sports(root))


async def market(rec: Recorder, tokens: list[str], stop: asyncio.Event) -> None:
    """One market connection for a fixed set of tokens, reconnecting until told to
    stop. The reader does nothing but read; a side task pings every PING_S and
    closes the connection when nothing, PONG included, has come for DEAD_S."""
    sub = json.dumps({"assets_ids": tokens, "type": "market", "custom_feature_enabled": True})
    while not stop.is_set():
        dead = [False]
        try:
            async with websockets.connect(WS_URL, open_timeout=20, ping_interval=None,
                                          max_size=2 ** 24, close_timeout=5) as ws:
                await ws.send(sub)
                seen = [time.time()]

                async def keepalive():
                    while True:
                        await asyncio.sleep(PING_S)
                        if time.time() - seen[0] > DEAD_S:
                            dead[0] = True
                            await ws.close()
                            return
                        try:
                            await ws.send("PING")
                        except Exception:  # noqa: BLE001 - the reader sees the close
                            return

                ka = asyncio.create_task(keepalive())
                try:
                    async for msg in ws:
                        rt = _now_ms()
                        seen[0] = rt / 1000.0
                        if msg == "PONG":
                            continue
                        try:
                            payload = json.loads(msg)
                        except ValueError:
                            continue
                        for ev in payload if isinstance(payload, list) else [payload]:
                            if isinstance(ev, dict):
                                rec.on_market(ev, rt)
                finally:
                    ka.cancel()
            if not stop.is_set():
                raise ConnectionError(f"market channel silent for {DEAD_S}s" if dead[0]
                                      else "market channel closed")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - a dropped connection is retried
            if not stop.is_set():
                log.warning("market websocket (%d tokens): %r; reconnecting", len(tokens), e)
                rec.tape.write("note", {"feed": "market", "err": repr(e)[:200], "n": len(tokens)})
                await asyncio.sleep(3)


async def lag_monitor(rec: Recorder, stop: asyncio.Event) -> None:
    """How late the event loop wakes, the worst of each minute. A busy loop stamps
    `rt` late, so the replay can leave such minutes out."""
    worst, n, since = 0.0, 0, time.time()
    while not stop.is_set():
        t0 = time.perf_counter()
        await asyncio.sleep(0.5)
        worst = max(worst, (time.perf_counter() - t0 - 0.5) * 1000)
        n += 1
        if time.time() - since >= LAG_EVERY_S:
            rec.tape.write("note", {"lag_ms": round(worst, 1), "n": n})
            worst, n, since = 0.0, 0, time.time()


async def run(minutes: float | None, root: str = ROOT) -> None:
    rec = Recorder(root)
    session = requests.Session()
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    proc = list(start_sports(root))
    side = [asyncio.create_task(drain_sports(rec, root, stop, proc)),
            asyncio.create_task(lag_monitor(rec, stop))]
    deadline = time.time() + minutes * 60 if minutes else None
    last_log = 0.0
    try:
        while deadline is None or time.time() < deadline:
            rec.reregister()                     # first, from the last listing: a new day loses nothing
            rec.check_disk()
            games = await loop.run_in_executor(None, list_games, session, utc_now())
            if games is None:
                log.warning("Gamma listing failed; keeping the current connections")
            else:
                missing = rec.to_look_up(games, time.time())
                if missing:
                    found, rest = await loop.run_in_executor(None, lookup_games, session, missing)
                    rec.add_lookups(found, rest, time.time())
                rec.refresh(games)
            if time.time() - last_log > 600:
                log.info("rows so far %s, sports messages %d, connections %d",
                         rec.tape.counts, rec.sports_n, len(rec.slots))
                last_log = time.time()
            now = utc_now()
            to_midnight = (datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
                           + timedelta(days=1) - now).total_seconds()
            wait = min(REFRESH_S, to_midnight + 0.2)
            if deadline is not None:
                wait = max(0.0, min(wait, deadline - time.time()))
            await asyncio.sleep(wait)
    finally:
        stop.set()
        tasks = side + [s["task"] for s in rec.slots]
        for s in rec.slots:
            s["stop"].set()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        p = proc[0]
        if p.is_alive():
            p.terminate()                          # SIGTERM: it flushes its rows and exits
            await loop.run_in_executor(None, p.join, 15)
        rec.tape.close()
        log.info("stopped; rows %s, sports messages %d", rec.tape.counts, rec.sports_n)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=None)
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--settle", action="store_true")
    a = ap.parse_args()
    if a.settle:
        settle(a.root)
    else:
        asyncio.run(run(a.minutes, a.root))
