"""pm_com_board.py — reading a polymarket.com (Gamma) soccer board.

These are the helpers lab_strategy_runner.py used until 2026-11-30, when the
product's agents moved to Polymarket US (pm_us.py). The operator's own agents
still trade polymarket.com, and close_maker_agent.py reads its boards with
exactly these, so they live here unchanged rather than being deleted.

Do not use them for anything a user's agent trades: that is pm_us.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

# Lab league code → the Polymarket competition tags that mean it, by slug and by
# label (lowercased). Built from the tags actually stored in pm_markets and a
# live board, 2026-09-11. Anything unlisted is NOT traded rather than guessed:
# "Premier League (Kazakhstan)" and "Brazil Serie A" are real labels, which is
# exactly why nothing here matches on a substring.
PM_COMPETITIONS: dict[str, tuple[set[str], set[str]]] = {
    "ENG-PR":  ({"epl", "premier-league"}, {"epl", "premier league", "english premier league"}),
    "ENG-CH":  ({"efl-championship", "championship"}, {"efl championship", "championship"}),
    "ENG-L1":  ({"efl-league-one", "league-one"}, {"efl league one", "league one"}),
    "ENG-L2":  ({"efl-league-two", "league-two"}, {"efl league two", "league two"}),
    "ENG-CON": ({"national-league"}, {"national league"}),
    "ESP-LL":  ({"laliga", "la-liga"}, {"la liga", "laliga"}),
    "ESP-L2":  ({"laliga-2", "la-liga-2", "segunda-division"}, {"la liga 2", "laliga 2", "segunda división", "segunda division"}),
    "ITA-SA":  ({"sea", "serie-a"}, {"serie a"}),
    "ITA-SB":  ({"seb", "serie-b"}, {"serie b"}),
    "GER-BL1": ({"bundesliga"}, {"bundesliga"}),
    "GER-BL2": ({"bundesliga-2", "2-bundesliga"}, {"bundesliga 2", "2. bundesliga"}),
    "FRA-L1":  ({"ligue-1"}, {"ligue 1"}),
    "FRA-L2":  ({"ligue-2"}, {"ligue 2"}),
    "NED-ED":  ({"eredivisie"}, {"eredivisie"}),
    "POR-PL":  ({"primeira-liga", "liga-portugal"}, {"primeira liga", "liga portugal"}),
    "BEL-JPL": ({"belgium-pro-league", "jupiler-pro-league"}, {"belgium pro league", "jupiler pro league"}),
    "TUR-SL":  ({"super-lig", "turkey-super-lig"}, {"süper lig", "super lig"}),
    "GRE-SL":  ({"greece-super-league"}, {"greece super league", "super league greece"}),
    "SCO-PR":  ({"scottish-premiership"}, {"scottish premiership"}),
    "SCO-CH":  ({"scottish-championship"}, {"scottish championship"}),
    "SCO-L1":  ({"scottish-league-one"}, {"scottish league one"}),
    "SCO-L2":  ({"scottish-league-two"}, {"scottish league two"}),
    "USA-MLS": ({"mls"}, {"mls"}),
    "ARG-PD":  ({"arg"}, {"argentina primera división"}),
    "BRA-SA":  ({"brazil-serie-a"}, {"brazil serie a"}),
    "MEX-LMX": ({"mex"}, {"liga mx"}),
    "JPN-J1":  ({"japan-j-league"}, {"japan j league"}),
    "SWE-AL":  ({"sweden-allsvenskan"}, {"sweden allsvenskan"}),
    "NOR-EL":  ({"norway-eliteserien"}, {"norway eliteserien"}),
    "RUS-PL":  ({"rus"}, {"russian premier league"}),
    "CHN-CSL": ({"chinese-super-league"}, {"chinese super league"}),
    "DEN-SL":  ({"denmark-superliga"}, {"denmark superliga"}),
    "AUT-BL":  ({"austria-bundesliga"}, {"austria bundesliga"}),
}

_TITLE_RE = re.compile(r"^(.+?)\s+vs\.?\s+(.+?)$", re.I)
_WIN_RE = re.compile(r"^will\s+(?P<team>.+?)\s+win(?:\s+on\s+[\d-]+)?\??$", re.I)
_DRAW_RE = re.compile(r"\bdraw\b", re.I)
_OU25_RE = re.compile(r"\bO/U\s*2\.5\b", re.I)


def _jl(v) -> list:
    if isinstance(v, list):
        return v
    try:
        out = json.loads(v or "[]")
        return out if isinstance(out, list) else []
    except (TypeError, ValueError):
        return []


def _f(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def competition_code(event: dict) -> str | None:
    """The one Lab league this event belongs to, or None — including when its
    tags point at two different leagues, which is ambiguity, not a choice."""
    hits: set[str] = set()
    for t in event.get("tags") or []:
        slug = str(t.get("slug") or "").strip().lower()
        label = str(t.get("label") or "").strip().lower()
        for code, (slugs, labels) in PM_COMPETITIONS.items():
            if slug in slugs or label in labels:
                hits.add(code)
    return hits.pop() if len(hits) == 1 else None


def is_full_match_event(title: str) -> bool:
    """The main fixture event, or its "More Markets" sibling.

    Polymarket splits one fixture across sibling events — "A vs. B - Halftime
    Result", "- Exact Score", "- Second Half Result". Those carry questions a
    draw pattern matches happily ("Will the first half end in a draw?"), and a
    Lab spec is always about the full 90 minutes."""
    m = re.search(r"\s+-\s+(.+)$", title or "")
    return m is None or m.group(1).strip().lower() == "more markets"


def teams_from_title(title: str) -> tuple[str, str] | None:
    clean = re.sub(r"\s+-\s+.*$", "", title or "").strip()
    m = _TITLE_RE.match(clean)
    return (m.group(1).strip(), m.group(2).strip()) if m else None


def kickoff_of(event: dict) -> datetime | None:
    raw = event.get("startTime") or next(
        (m.get("gameStartTime") for m in event.get("markets") or [] if m.get("gameStartTime")), None)
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00").replace(" ", "T"))
    except ValueError:
        return None


def _leg(m: dict, outcome: str) -> dict | None:
    toks, outs, prices = _jl(m.get("clobTokenIds")), _jl(m.get("outcomes")), _jl(m.get("outcomePrices"))
    labels = [str(o).strip().lower() for o in outs]
    if len(toks) != len(labels) or outcome not in labels:
        return None
    i = labels.index(outcome)
    return {"token_id": str(toks[i]), "mid": _f(prices[i]) if i < len(prices) else None,
            "condition_id": m.get("conditionId"), "question": m.get("question") or "",
            "outcome": outs[i]}


def parse_markets(event: dict) -> dict:
    """The markets a Lab spec can buy: the three 1X2 legs and O/U 2.5.

    Families come from `sportsMarketType`, never the question text — "… O/U 2.5
    Corners" matches a goals pattern perfectly. Over/Under come from the outcome
    LABELS, never their order."""
    out: dict = {"win": {}, "draw": None, "ou25": None}
    for m in event.get("markets") or []:
        if m.get("closed") or m.get("active") is False:
            continue
        kind = str(m.get("sportsMarketType") or "").lower()
        q = str(m.get("question") or "").strip()
        rem = q.split(": ", 1)[1] if ": " in q else q
        if kind == "moneyline":
            leg = _leg(m, "yes")
            if leg is None:
                continue
            if _DRAW_RE.search(rem):
                out["draw"] = leg
            else:
                w = _WIN_RE.match(rem)
                if w:
                    out["win"][w.group("team").strip()] = leg
        elif kind == "totals" and _OU25_RE.search(q):
            over, under = _leg(m, "over"), _leg(m, "under")
            if over and under:
                out["ou25"] = {"over": over, "under": under}
    return out
