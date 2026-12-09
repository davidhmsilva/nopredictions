"""
Prediction Agent — the model. Pure functions, no network, no database: the
backtest (prediction_backtest.py) and the agent (prediction_agent.py) call the
same code, so what was tested is what trades.

HOW IT PREDICTS A GAME
----------------------
Grok answers "who wins, what score" from what it has read. This agent answers
from the most accurate opinion there is on a game, the money in its liquid
markets: the three 1X2 prices and the Over/Under 2.5 on Polymarket, which track
the sharp bookmakers' line within a tick (finding_pm_mid_is_pinnacle).

It fits a Dixon-Coles score model to those four prices: goals for each side
(lambda_A, lambda_B) and a correction for the low scores (rho). The fit gives a
probability for every score, 0-0 to 10-10. Its prediction is the most likely
score and the probabilities of each result.

HOW IT BETS
-----------
The exact-score books (~33 cells a game, "FC Barcelona 2 - 1 Manchester City
FC?") are thin and bought for the story. A cell is a bet when the model's
probability beats its real price after Polymarket's fee:

    cost a share  c = ask + 0.05 · ask · (1 − ask)      (sports taker fee)
    expected return a unit staked  r = q / c − 1

"Yes" is bought at the CLOB ask, "No" at 1 − the Yes bid (the CLOB matches a
No buy against Yes bids). Which r is enough, and which cells, is each arm's
rule (prediction_agent.ARMS), measured in prediction_backtest.py first.

WHAT IT WILL NOT DO
-------------------
  * Predict from a broken main line: every 1X2 and O/U 2.5 book two-sided with a
    spread of 4pp or less, the 1X2 summing to 0.97-1.08, and a fit within 2pp.
  * Match a cell to a team by a substring: the question must read exactly
    "Exact Score: A x - y B?" with A and B the moneyline's own names.
  * Buy into a broken cell: two-sided, spread 3pp or less, $25+ in the top
    three levels of the side it takes.

The weekly review (prediction_review.py) may add a calibration on top of the
fit, as a new model version, only when it beats the current one on weeks it was
not fitted on. `predict(..., calib=...)` applies it.
"""
from __future__ import annotations

import math
import re
from typing import Optional

import numpy as np
from scipy.optimize import least_squares
from scipy.stats import poisson

FEE_RATE = 0.05
MAXG = 10
MAIN_MAX_SPREAD = 0.04
ML_SUM = (0.97, 1.08)
FIT_MAX_RMSE = 0.02
CELL_MAX_SPREAD = 0.03
CELL_MIN_USD = 25.0

GOALS = np.arange(MAXG + 1)
I, J = np.meshgrid(GOALS, GOALS, indexing="ij")
TOT, MARG = I + J, I - J

WIN_Q = re.compile(r"^Will (.+) win on \d{4}-\d{2}-\d{2}\?$")
DRAW_Q = re.compile(r"^Will (.+) end in a draw\?$")
SCORE = re.compile(r"^(\d{1,2}) - (\d{1,2})$")
OTHER_Q = "Exact Score: Any Other Score?"


# ── the score model ──────────────────────────────────────────────────────────

def dc_matrix(la: float, lb: float, rho: float) -> np.ndarray:
    m = np.outer(poisson.pmf(GOALS, la), poisson.pmf(GOALS, lb))
    m[0, 0] *= 1 - la * lb * rho
    m[0, 1] *= 1 + la * rho
    m[1, 0] *= 1 + lb * rho
    m[1, 1] *= 1 - rho
    m = np.clip(m, 0.0, None)
    return m / m.sum()


def _probs(m: np.ndarray, specs: list[tuple]) -> np.ndarray:
    out = []
    for kind, arg in specs:
        if kind == "a":
            out.append(m[MARG > 0].sum())
        elif kind == "d":
            out.append(m[MARG == 0].sum())
        elif kind == "b":
            out.append(m[MARG < 0].sum())
        elif kind == "over":
            out.append(m[TOT > arg].sum())
        elif kind == "btts":
            out.append(m[1:, 1:].sum())
    return np.array(out)


def fit(specs: list[tuple], target: np.ndarray) -> tuple[np.ndarray, tuple, float]:
    """(score matrix, (lambda_A, lambda_B, rho), RMS miss of the inputs)."""
    r = least_squares(lambda x: _probs(dc_matrix(*x), specs) - target, x0=[1.4, 1.1, -0.05],
                      bounds=([0.05, 0.05, -0.25], [6.0, 6.0, 0.25]))
    return dc_matrix(*r.x), tuple(float(v) for v in r.x), float(np.sqrt(np.mean(r.fun ** 2)))


# ── reading the markets ──────────────────────────────────────────────────────

def teams_of(group: str) -> Optional[tuple[str, str]]:
    parts = (group or "").split(" vs. ")
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        return None
    return parts[0].strip(), parts[1].strip()


def mid(book: Optional[dict], max_spread: float) -> Optional[float]:
    if not book or book.get("bid") is None or book.get("ask") is None:
        return None
    bid, ask = float(book["bid"]), float(book["ask"])
    if ask < bid or ask - bid > max_spread + 1e-9 or bid <= 0 or ask >= 1:
        return None
    return (bid + ask) / 2


def _first_is(mk: dict, name: str) -> Optional[bool]:
    outs = mk.get("outcomes") or []
    if len(outs) != 2:
        return None
    return outs[0] == name


def main_lines(a: str, b: str, markets: list[dict]) -> dict:
    """The liquid lines a game is predicted from, as probabilities of the
    first-named event, or the reason they are not usable."""
    ml: dict[str, Optional[float]] = {"a": None, "d": None, "b": None}
    overs: dict[float, float] = {}
    btts = None
    for mk in markets:
        fam, q = mk.get("family"), mk.get("question") or ""
        if fam == "moneyline":
            if _first_is(mk, "Yes") is not True:
                continue
            p = mid(mk.get("book"), MAIN_MAX_SPREAD)
            w = WIN_Q.match(q)
            dq = DRAW_Q.match(q)
            if w and w.group(1) == a:
                ml["a"] = p
            elif w and w.group(1) == b:
                ml["b"] = p
            elif dq and dq.group(1) == f"{a} vs. {b}":
                ml["d"] = p
        elif fam == "totals":
            try:
                line = float(mk.get("line"))
            except (TypeError, ValueError):
                continue
            if abs((line % 1.0) - 0.5) > 1e-9 or not q.endswith(f"O/U {line:g}"):
                continue
            first_over = _first_is(mk, "Over")
            p = mid(mk.get("book"), MAIN_MAX_SPREAD)
            if first_over is None or p is None:
                continue
            overs[line] = p if first_over else 1.0 - p
        elif fam == "both_teams_to_score":
            first_yes = _first_is(mk, "Yes")
            p = mid(mk.get("book"), MAIN_MAX_SPREAD)
            if first_yes is not None and p is not None:
                btts = p if first_yes else 1.0 - p
    if None in ml.values():
        return {"skip": "no 1X2 price"}
    s = ml["a"] + ml["d"] + ml["b"]
    if not ML_SUM[0] <= s <= ML_SUM[1]:
        return {"skip": "1X2 does not add up"}
    if 2.5 not in overs:
        return {"skip": "no O/U 2.5 price"}
    return {"a": ml["a"] / s, "d": ml["d"] / s, "b": ml["b"] / s, "overs": overs, "btts": btts}


def cell_of(a: str, b: str, q: str) -> Optional[tuple[int, int]]:
    """(x, y) for 'Exact Score: A x - y B?', None for anything else."""
    head, tail = f"Exact Score: {a} ", f" {b}?"
    if not (q.startswith(head) and q.endswith(tail)):
        return None
    m = SCORE.match(q[len(head):-len(tail)])
    return (int(m.group(1)), int(m.group(2))) if m else None


def price_side(book: Optional[dict], side: str, q: float) -> Optional[dict]:
    """The price of buying a side of a cell, its cost after the fee, the
    expected return r, and whether the book passes the gate."""
    if not book or book.get("bid") is None or book.get("ask") is None:
        return None
    bid, ask = float(book["bid"]), float(book["ask"])
    if not (0 < bid <= ask < 1):
        return None
    spread_ok = ask - bid <= CELL_MAX_SPREAD + 1e-9
    if side == "yes":
        px, usd = ask, float(book.get("ask_usd3") or 0)
    else:
        px = 1.0 - bid
        usd = float(book.get("bid_usd3") or 0) * (1.0 - bid) / bid
    cost = px + FEE_RATE * px * (1.0 - px)
    return {"q": q, "ask": round(px, 4), "cost": cost, "r": q / cost - 1.0,
            "gate": bool(spread_ok and usd >= CELL_MIN_USD), "depth_usd": round(usd, 2)}


def apply_calib(q: float, kind: str, calib: Optional[dict]) -> float:
    """A weekly-review calibration: q' = sigmoid(logit q · slope + shift[kind]).
    None leaves the fit's probability as it is (model version 1)."""
    if not calib:
        return q
    qq = min(max(q, 1e-6), 1 - 1e-6)
    z = math.log(qq / (1 - qq)) * float(calib.get("slope", 1.0)) + float(calib.get("shift", {}).get(kind, 0.0))
    return 1.0 / (1.0 + math.exp(-z))


def predict(group: str, markets: list[dict], model: str = "M0", calib: Optional[dict] = None) -> dict:
    """The agent's prediction for one game and its price for every exact-score
    cell. `markets` are {cid, family, line, question, outcomes, tok0, tok1,
    book: {bid, bid_size, ask, ask_size, bid_usd3, ask_usd3}, winner?}."""
    teams = teams_of(group)
    if teams is None:
        return {"skip": "title is not 'A vs. B'"}
    a, b = teams
    lines = main_lines(a, b, markets)
    if lines.get("skip"):
        return lines
    specs = [("a", None), ("d", None), ("b", None), ("over", 2.5)]
    target = [lines["a"], lines["d"], lines["b"], lines["overs"][2.5]]
    if model == "M1":
        for ln in (1.5, 3.5):
            if ln in lines["overs"]:
                specs.append(("over", ln))
                target.append(lines["overs"][ln])
        if lines["btts"] is not None:
            specs.append(("btts", None))
            target.append(lines["btts"])
    m, (la, lb, rho), rmse = fit(specs, np.array(target))
    if rmse > FIT_MAX_RMSE:
        return {"skip": "the main lines do not fit one score model"}

    raw = []
    listed: set[tuple[int, int]] = set()
    for mk in markets:
        if mk.get("family") != "soccer_exact_score" or _first_is(mk, "Yes") is not True:
            continue
        q = mk.get("question") or ""
        if q == OTHER_Q:
            raw.append((mk, None))
            continue
        xy = cell_of(a, b, q)
        if xy is None or xy[0] > MAXG or xy[1] > MAXG:
            continue
        listed.add(xy)
        raw.append((mk, xy))
    if not listed:
        return {"skip": "no exact-score cell names the teams exactly"}

    listed_mass = float(sum(m[x, y] for x, y in listed))
    ranked = sorted(listed, key=lambda xy: -m[xy])
    rank_of = {xy: k + 1 for k, xy in enumerate(ranked)}
    cells = []
    for mk, xy in raw:
        if xy is None:
            kind, label, q_fit, rank = "other", "Any other score", max(0.0, 1.0 - listed_mass), None
        else:
            x, y = xy
            kind = "a" if x > y else "b" if x < y else "draw"
            label, q_fit, rank = f"{x}-{y}", float(m[x, y]), rank_of[xy]
        q_yes = apply_calib(q_fit, kind, calib)
        book = mk.get("book")
        cells.append({"cid": mk["cid"], "label": label, "kind": kind, "rank": rank,
                      "question": mk.get("question"), "tok0": mk.get("tok0"), "tok1": mk.get("tok1"),
                      "q_fit": q_fit, "q": q_yes,
                      "yes": price_side(book, "yes", q_yes),
                      "no": price_side(book, "no", 1.0 - q_yes),
                      "winner": mk.get("winner")})
    hx, hy = ranked[0]
    p = {"a": float(m[MARG > 0].sum()), "d": float(m[MARG == 0].sum()), "b": float(m[MARG < 0].sum())}
    call = max(p, key=p.get)
    return {"teams": [a, b], "la": la, "lb": lb, "rho": rho, "rmse": rmse, "model": model,
            "inputs": {"a": lines["a"], "d": lines["d"], "b": lines["b"],
                       "over25": lines["overs"][2.5]},
            "p": p, "call": {"a": a, "d": "Draw", "b": b}[call],
            "headline": f"{a} {hx}-{hy} {b}", "headline_score": [int(hx), int(hy)],
            "headline_q": float(m[hx, hy]), "cells": cells}
