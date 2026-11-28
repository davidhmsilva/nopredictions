#!/usr/bin/env python3
"""
Tail recorder: every book change and every trade on the main lines and the
tail of upcoming soccer games, from the CLOB websocket. Phase 1 of the
tail-maker plan (docs/research_log.md, H-TAIL-CONSISTENCY and
H-TAIL-MAKER-REPLAY). Research only: it records, it never quotes or trades.

WHY
---
A maker's result is decided by two things the price history cannot show: the
book it would have stood in (queue, depth, spread, second by second) and the
fills that arrive (which side, what size, at what moment against the fair
price). Polymarket keeps neither for a closed market. The fair price must also
move as fast as the main line does: finding-maker-adverse-selection lost
because its quotes could not be re-priced. This keeps all of it, from a game's
first appearance in the window until its kick-off, so any maker rule can be
replayed later on what really happened.

WHAT
----
Every REFRESH_S it lists Gamma soccer games starting between now + 2 min and
now + HORIZON_H, keeps their moneyline, totals, team totals and spreads
markets, and (re)subscribes the CLOB market channel to both tokens of each, in
connections of at most CHUNK tokens. Each event is written as it arrives, with
the local receive time:

  book       a full snapshot (top LEVELS a side)
  pc         one price level changed, with the best bid / ask after it
  trade      a match: price, size, the taker's side, the fee rate
  tick       a tick-size change

Files: data/tail_tape/<UTC day>/
  meta.jsonl.gz       one row per token the day saw: its index, token, market,
                      game, family, question, outcomes, kick-off
  HH.jsonl.gz         the events of that hour, the token as its day index
  outcomes.jsonl.gz   written by --settle: token 0's result once the market closed

    python tail_recorder.py                     # the daemon
    python tail_recorder.py --minutes 10        # a bounded run, for a test
    python tail_recorder.py --settle            # results for closed games
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import requests
import websockets

log = logging.getLogger("tail_recorder")

GAMMA = "https://gamma-api.polymarket.com/events"
WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "data", "tail_tape")

FAMILIES = {"moneyline", "totals", "soccer_team_totals", "spreads"}
HORIZON_H = 6.0
REFRESH_S = 300
CHUNK = 400
LEVELS = 10
FLUSH_S = 30


def _clock() -> float:
    """The one clock every row is stamped with (tests replace it)."""
    return time.time()


def utc_now() -> datetime:
    return datetime.fromtimestamp(_clock(), timezone.utc)


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _jl(x) -> list:
    if isinstance(x, list):
        return x
    try:
        v = json.loads(x or "[]")
        return v if isinstance(v, list) else []
    except (TypeError, ValueError):
        return []


# ── what to record ───────────────────────────────────────────────────────────

def list_markets(session: requests.Session, now: datetime, horizon_h: float) -> list[dict] | None:
    """Every market of the kept families in soccer games starting within the
    window, as {tok0, tok1, cid, game, fam, q, outs, ko, title}. None when Gamma
    failed: a failed listing must not unsubscribe everything."""
    base = {"tag_slug": "soccer", "closed": "false",
            "end_date_min": _iso(now + timedelta(minutes=2)),      # Gamma: a game's endDate == its start
            "end_date_max": _iso(now + timedelta(hours=horizon_h))}
    out, off = [], 0
    while off < 2000:
        try:
            r = session.get(GAMMA, params={**base, "limit": 100, "offset": off}, timeout=30)
            if r.status_code != 200:
                return None
            page = r.json()
        except (requests.RequestException, ValueError):
            return None
        if not isinstance(page, list):
            return None
        for e in page:
            if not e.get("gameId"):
                continue
            for m in e.get("markets") or []:
                fam = (m.get("sportsMarketType") or "").lower()
                toks, outs = _jl(m.get("clobTokenIds")), _jl(m.get("outcomes"))
                if fam not in FAMILIES or m.get("closed") or len(toks) != 2 or len(outs) != 2:
                    continue
                ko = m.get("gameStartTime") or e.get("startTime")
                out.append({"tok0": str(toks[0]), "tok1": str(toks[1]), "cid": m.get("conditionId"),
                            "game": f"g:{e['gameId']}", "fam": fam, "q": m.get("question"),
                            "outs": [str(o) for o in outs], "ko": str(ko), "title": e.get("title")})
        if len(page) < 100:
            break
        off += 100
    return out


# ── the writer ───────────────────────────────────────────────────────────────

class Tape:
    """Day-indexed tokens and hourly gz files. One writer, one event loop.
    Every flush appends one complete gzip member and closes the file, so the
    current hour is readable while it is written and a crash loses at most the
    last FLUSH_S of events (gzip readers join the members transparently)."""

    def __init__(self, root: str = ROOT, levels: int = LEVELS, prefix: str = ""):
        self.root, self.day, self.hour = root, None, None
        self.prefix = prefix                          # hour files are <prefix>HH.jsonl.gz
        self.levels = levels                          # book rows keep this many levels a side
        self.index: dict[str, int] = {}
        self.path: str | None = None
        self.buf: list[str] = []
        self.last_flush = time.time()
        self.counts: dict[str, int] = {}
        self._until = 0.0                             # when the current hour file ends, epoch s

    def _day_dir(self, day: str) -> str:
        d = os.path.join(self.root, day)
        os.makedirs(d, exist_ok=True)
        return d

    def _roll(self, now: datetime) -> None:
        day, hour = now.strftime("%Y-%m-%d"), now.strftime("%H")
        if day != self.day:
            self.flush()
            self.day, self.index = day, {}
            meta = os.path.join(self._day_dir(day), "meta.jsonl.gz")
            if os.path.exists(meta):                      # a restart the same day keeps its indexes
                with gzip.open(meta, "rt") as f:
                    for line in f:
                        try:
                            row = json.loads(line)
                            self.index[row["tok"]] = row["i"]
                        except (ValueError, KeyError, EOFError):
                            pass
        if hour != self.hour or self.path is None:
            self.flush()
            self.hour = hour
            self.path = os.path.join(self._day_dir(self.day), f"{self.prefix}{hour}.jsonl.gz")
        self._until = (now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).timestamp()

    def roll(self) -> float:
        """The hour file and the index of now, at the cost of one clock read unless
        the hour has changed. Returns the clock read."""
        t = _clock()
        if t >= self._until:
            self._roll(datetime.fromtimestamp(t, timezone.utc))
        return t

    def register(self, markets: list[dict]) -> None:
        self._roll(utc_now())
        new = []
        for m in markets:
            for side, tok in ((0, m["tok0"]), (1, m["tok1"])):
                if tok not in self.index:
                    self.index[tok] = len(self.index)
                    new.append({"i": self.index[tok], "tok": tok, "side": side,
                                **{k: v for k, v in m.items() if k not in ("tok0", "tok1")}})
        if new:
            with gzip.open(os.path.join(self._day_dir(self.day), "meta.jsonl.gz"), "at") as f:
                for row in new:
                    f.write(json.dumps(row) + "\n")

    def write(self, kind: str, row: dict, rt: int | None = None) -> None:
        """One row. `rt` is the receive time in ms when the caller took it off the
        socket; without it, the time of this call."""
        t = self.roll()
        row["k"], row["rt"] = kind, rt if rt is not None else int(t * 1000)
        self.buf.append(json.dumps(row, separators=(",", ":")))
        self.counts[kind] = self.counts.get(kind, 0) + 1
        if t - self.last_flush > FLUSH_S:
            self.flush()

    def flush(self) -> None:
        if self.path and self.buf:
            with gzip.open(self.path, "at") as fh:
                fh.write("\n".join(self.buf) + "\n")
        self.buf = []
        self.last_flush = time.time()

    def close(self) -> None:
        self.flush()


def _levels(side: list, best_first_desc: bool, n: int = LEVELS) -> list:
    rows = []
    for x in side or []:
        try:
            rows.append([float(x["price"]), float(x["size"])])
        except (KeyError, TypeError, ValueError):
            continue
    rows.sort(key=lambda r: -r[0] if best_first_desc else r[0])
    return rows[:n]


def handle(tape: Tape, ev: dict, rt: int | None = None) -> None:
    """One websocket event into one or more tape rows, all stamped with `rt`, the
    message's receive time. Unknown tokens are dropped."""
    kind = ev.get("event_type")
    tape.roll()                    # the index must be the day the row is written in: at midnight it empties
    idx = tape.index
    if kind == "book" or (kind is None and "bids" in ev):
        i = idx.get(str(ev.get("asset_id")))
        if i is not None:
            tape.write("book", {"i": i, "ts": int(ev.get("timestamp") or 0),
                                "b": _levels(ev.get("bids"), True, tape.levels),
                                "a": _levels(ev.get("asks"), False, tape.levels)}, rt)
    elif kind == "price_change":
        ts = int(ev.get("timestamp") or 0)
        for c in ev.get("price_changes") or []:
            i = idx.get(str(c.get("asset_id")))
            if i is None:
                continue
            try:
                tape.write("pc", {"i": i, "ts": ts, "p": float(c["price"]), "s": float(c["size"]),
                                  "side": c.get("side"), "bb": float(c.get("best_bid") or 0),
                                  "ba": float(c.get("best_ask") or 0)}, rt)
            except (KeyError, TypeError, ValueError):
                continue
    elif kind == "last_trade_price":
        i = idx.get(str(ev.get("asset_id")))
        if i is not None:
            try:
                tape.write("trade", {"i": i, "ts": int(ev.get("timestamp") or 0), "p": float(ev["price"]),
                                     "s": float(ev["size"]), "side": ev.get("side"),
                                     "fee": int(float(ev.get("fee_rate_bps") or 0))}, rt)
            except (KeyError, TypeError, ValueError):
                pass
    elif kind == "tick_size_change":
        i = idx.get(str(ev.get("asset_id")))
        if i is not None:
            tape.write("tick", {"i": i, "ts": int(ev.get("timestamp") or 0), "t": ev.get("new_tick_size")}, rt)
    elif kind == "market_resolved":
        # only a market this tape follows: the channel may announce others
        win = str(ev.get("winning_asset_id") or "")
        ours = [idx[str(a)] for a in ev.get("assets_ids") or [] if str(a) in idx]
        if idx.get(win) is not None or ours:
            tape.write("res", {"cid": ev.get("market"), "wi": idx.get(win), "is": ours,
                               "out": ev.get("winning_outcome"), "ts": int(ev.get("timestamp") or 0)}, rt)


# ── the websocket ────────────────────────────────────────────────────────────

async def listen(tape: Tape, tokens: list[str], stop: asyncio.Event) -> None:
    """One connection for a chunk of tokens, reconnecting until told to stop."""
    sub = json.dumps({"assets_ids": tokens, "type": "market", "custom_feature_enabled": True})
    while not stop.is_set():
        try:
            async with websockets.connect(WS_URL, open_timeout=20, ping_interval=None,
                                          max_size=2 ** 24) as ws:
                await ws.send(sub)

                async def keepalive():
                    while not stop.is_set():
                        try:
                            await ws.send("PING")
                        except Exception:  # noqa: BLE001 - the reader sees the close
                            return
                        await asyncio.sleep(10)

                ka = asyncio.create_task(keepalive())
                try:
                    while not stop.is_set():
                        try:
                            msg = await asyncio.wait_for(ws.recv(), timeout=5)
                        except asyncio.TimeoutError:
                            continue
                        if msg == "PONG":
                            continue
                        try:
                            payload = json.loads(msg)
                        except ValueError:
                            continue
                        for ev in payload if isinstance(payload, list) else [payload]:
                            if isinstance(ev, dict):
                                handle(tape, ev)
                finally:
                    ka.cancel()
        except Exception as e:  # noqa: BLE001 - a dropped connection is retried
            if not stop.is_set():
                log.warning("websocket: %r; reconnecting", e)
                tape.write("note", {"err": repr(e)[:200], "n": len(tokens)})
                await asyncio.sleep(3)


async def run(minutes: float | None, horizon_h: float) -> None:
    tape = Tape()
    session = requests.Session()
    deadline = time.time() + minutes * 60 if minutes else None
    current: tuple = ()
    stop: asyncio.Event | None = None
    tasks: list[asyncio.Task] = []
    try:
        while deadline is None or time.time() < deadline:
            markets = await asyncio.get_running_loop().run_in_executor(
                None, list_markets, session, utc_now(), horizon_h)
            if markets is None:
                log.warning("Gamma listing failed; keeping the current subscription")
            else:
                tape.register(markets)
                tokens = tuple(sorted({t for m in markets for t in (m["tok0"], m["tok1"])}))
                if tokens != current:
                    if stop:
                        stop.set()
                        await asyncio.gather(*tasks, return_exceptions=True)
                    stop, current = asyncio.Event(), tokens
                    tasks = [asyncio.create_task(listen(tape, list(tokens[k:k + CHUNK]), stop))
                             for k in range(0, len(tokens), CHUNK)]
                    games = len({m["game"] for m in markets})
                    log.info("subscribed: %d games, %d markets, %d tokens, %d connections",
                             games, len(markets), len(tokens), len(tasks))
                    tape.write("note", {"games": games, "markets": len(markets), "tokens": len(tokens)})
            wait = REFRESH_S if deadline is None else max(0.0, min(REFRESH_S, deadline - time.time()))
            await asyncio.sleep(wait)
            log.info("events since start: %s", tape.counts)
    finally:
        if stop:
            stop.set()
            await asyncio.gather(*tasks, return_exceptions=True)
        tape.close()


# ── results ──────────────────────────────────────────────────────────────────

def settle(root: str = ROOT, days_back: int = 10) -> None:
    """Token 0's result for every recorded market whose market has closed, from
    Gamma. Only 1/0 resolutions are written; a void or an open market waits."""
    s = requests.Session()
    today = utc_now().date()
    for k in range(days_back + 1):
        day = (today - timedelta(days=k)).isoformat()
        d = os.path.join(root, day)
        meta, outp = os.path.join(d, "meta.jsonl.gz"), os.path.join(d, "outcomes.jsonl.gz")
        if not os.path.exists(meta):
            continue
        done = set()
        if os.path.exists(outp):
            with gzip.open(outp, "rt") as f:
                done = {json.loads(x)["cid"] for x in f if x.strip()}
        cids = set()
        with gzip.open(meta, "rt") as f:
            for line in f:
                row = json.loads(line)
                if row["side"] == 0 and row["cid"] not in done:
                    cids.add(row["cid"])
        written = 0
        todo = sorted(cids)
        for i in range(0, len(todo), 50):
            part = todo[i:i + 50]
            try:
                r = s.get("https://gamma-api.polymarket.com/markets",
                          # Gamma's /markets answers closed markets only when asked: without
                          # closed=true it returns nothing for them (found 2026-11-28)
                          params=[("condition_ids", c) for c in part] + [("limit", 50), ("closed", "true")],
                          timeout=30)
                rows = r.json() if r.status_code == 200 else []
            except (requests.RequestException, ValueError):
                continue
            with gzip.open(outp, "at") as fo:
                for m in rows if isinstance(rows, list) else []:
                    res = _jl(m.get("outcomePrices"))
                    if not m.get("closed") or len(res) != 2:
                        continue
                    try:
                        r0, r1 = float(res[0]), float(res[1])
                    except (TypeError, ValueError):
                        continue
                    if {r0, r1} == {0.0, 1.0}:
                        fo.write(json.dumps({"cid": m.get("conditionId"), "win0": int(r0 == 1.0)}) + "\n")
                        written += 1
            time.sleep(0.2)
        log.info("settle %s: %d markets open or unread, %d results written", day, len(todo), written)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=None)
    ap.add_argument("--horizon-h", type=float, default=HORIZON_H)
    ap.add_argument("--settle", action="store_true")
    a = ap.parse_args()
    if a.settle:
        settle()
    else:
        asyncio.run(run(a.minutes, a.horizon_h))
