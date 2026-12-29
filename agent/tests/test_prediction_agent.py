"""Prediction Agent (db/092): predicts every football score from its own main
lines, bets the exact-score cells priced below the prediction.

What these pin: the fit gives back the prices it was fitted to; a cell names
its teams exactly or is not read (never a substring); a broken main line is no
prediction; the fee is in every cost and the gate is on the side taken; an arm
buys at most its cap a game, best expected return first, and only gated
cells; the Grok arm buys the most likely listed score; the weekly review moves
an arm only on the evidence its rules name and keeps a model only when it wins
on games it never saw.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import prediction as pdx  # noqa: E402
import prediction_agent as pa  # noqa: E402
import prediction_review as rv  # noqa: E402

A, B = "FC Barcelona", "Manchester City FC"
GROUP = f"{A} vs. {B}"


def book(bid, ask, usd=500.0):
    return {"bid": bid, "bid_size": 1000, "ask": ask, "ask_size": 1000, "bid_usd3": usd, "ask_usd3": usd}


def ml(q, mid, spread=0.01):
    return {"cid": q, "family": "moneyline", "question": q, "outcomes": ["Yes", "No"],
            "book": book(mid - spread / 2, mid + spread / 2), "tok0": q + "-y", "tok1": q + "-n"}


def game(cells: dict, a=0.485, d=0.225, b=0.295, over=0.55, over_first=True):
    mk = [ml(f"Will {A} win on 2026-12-08?", a), ml(f"Will {GROUP} end in a draw?", d),
          ml(f"Will {B} win on 2026-12-08?", b),
          {"cid": "ou", "family": "totals", "line": 2.5, "question": f"{GROUP}: O/U 2.5",
           "outcomes": ["Over", "Under"] if over_first else ["Under", "Over"],
           "book": book((over if over_first else 1 - over) - 0.005, (over if over_first else 1 - over) + 0.005)}]
    for label, (bid, ask) in cells.items():
        q = "Exact Score: Any Other Score?" if label == "other" else f"Exact Score: {A} {label} {B}?"
        mk.append({"cid": label, "family": "soccer_exact_score", "question": q, "outcomes": ["Yes", "No"],
                   "book": book(bid, ask), "tok0": label + "-y", "tok1": label + "-n"})
    return mk


ALL = {f"{x} - {y}": (0.01, 0.02) for x in range(4) for y in range(4)}


def test_fit_gives_back_its_inputs():
    specs = [("a", None), ("d", None), ("b", None), ("over", 2.5)]
    target = np.array([0.47, 0.25, 0.28, 0.52])
    m, (la, lb, rho), rmse = pdx.fit(specs, target)
    assert rmse < 0.005
    assert abs(m.sum() - 1) < 1e-9
    assert la > lb


def test_a_cell_names_its_teams_exactly():
    assert pdx.cell_of(A, B, f"Exact Score: {A} 2 - 1 {B}?") == (2, 1)
    assert pdx.cell_of(A, B, "Exact Score: Barcelona 2 - 1 Manchester City FC?") is None
    assert pdx.cell_of(A, B, f"Exact Score: {A} 2 - 1 {B} (ET)?") is None
    assert pdx.cell_of("1. FC Köln", "Mainz 05", "Exact Score: 1. FC Köln 3 - 0 Mainz 05?") == (3, 0)


def test_prediction_names_the_most_likely_score_and_the_call():
    p = pdx.predict(GROUP, game({**ALL, "other": (0.02, 0.03)}))
    assert not p.get("skip")
    assert p["call"] == A
    assert p["headline"].startswith(A + " ") and p["headline"].endswith(" " + B)
    listed = [c for c in p["cells"] if c["kind"] != "other"]
    assert [c for c in listed if c["rank"] == 1][0]["label"] == "{}-{}".format(*p["headline_score"])
    other = [c for c in p["cells"] if c["kind"] == "other"][0]
    assert abs(other["q"] + sum(c["q"] for c in listed) - 1) < 1e-9


def test_totals_listed_under_first_are_read_the_right_way_round():
    p1 = pdx.predict(GROUP, game(ALL, over=0.60, over_first=True))
    p2 = pdx.predict(GROUP, game(ALL, over=0.60, over_first=False))
    assert abs(p1["inputs"]["over25"] - p2["inputs"]["over25"]) < 1e-9


def test_a_broken_main_line_is_no_prediction():
    mk = game(ALL)
    mk[0]["book"] = book(0.40, 0.50)                      # 10pp spread on the home win
    assert pdx.predict(GROUP, mk)["skip"] == "no 1X2 price"
    assert pdx.predict(GROUP, game(ALL, a=0.60, d=0.30, b=0.30))["skip"] == "1X2 does not add up"
    no_ou = [m for m in game(ALL) if m["family"] != "totals"]
    assert pdx.predict(GROUP, no_ou)["skip"] == "no O/U 2.5 price"
    assert pdx.predict("Barcelona v City", game(ALL))["skip"]


def test_fee_and_gate_are_on_the_side_taken():
    yes = pdx.price_side(book(0.08, 0.09), "yes", 0.10)
    assert abs(yes["cost"] - (0.09 + 0.05 * 0.09 * 0.91)) < 1e-12
    assert abs(yes["r"] - (0.10 / yes["cost"] - 1)) < 1e-12
    no = pdx.price_side(book(0.08, 0.09), "no", 0.90)
    assert no["ask"] == 0.92                               # 1 − the Yes bid
    assert no["gate"]
    thin = pdx.price_side({**book(0.08, 0.09), "ask_usd3": 10}, "yes", 0.10)
    assert not thin["gate"]
    wide = pdx.price_side(book(0.05, 0.09), "yes", 0.10)
    assert not wide["gate"]
    assert pdx.price_side({**book(0.08, 0.09), "bid": None}, "yes", 0.1) is None


def test_an_arm_buys_its_cap_best_first_gated_only():
    p = pdx.predict(GROUP, game({**ALL, "1 - 1": (0.04, 0.05), "2 - 1": (0.04, 0.05), "1 - 0": (0.04, 0.05)}))
    params = {"side": "yes", "r_min": 0.10, "px_min": 0.02, "px_max": 0.50, "cap_game": 2}
    got = pa.picks(params, p)
    assert len(got) <= 2
    assert all(g["price"]["gate"] and g["price"]["r"] >= 0.10 for g in got)
    assert [g["price"]["r"] for g in got] == sorted((g["price"]["r"] for g in got), reverse=True)


def test_the_grok_arm_buys_the_most_likely_listed_score():
    p = pdx.predict(GROUP, game({**ALL, "1 - 1": (0.11, 0.12), "1 - 0": (0.10, 0.11), "2 - 1": (0.09, 0.10)}))
    got = pa.picks(pa.ARMS["headline"][1], p)
    top = next(c for c in p["cells"] if c["rank"] == 1)
    assert len(got) == 1 and got[0]["cid"] == top["cid"] and got[0]["token"] == top["tok0"]
    assert got[0]["title"] == f"{A} {top['label']} {B} — Yes"


def _more(p_btts=(0.52, 0.53), p_o15=(0.74, 0.75), p_team=(0.60, 0.61), p_spread=(0.30, 0.31)):
    return [
        {"cid": "btts", "family": "both_teams_to_score", "question": f"{GROUP}: Both Teams to Score",
         "outcomes": ["Yes", "No"], "book": book(*p_btts), "tok0": "btts-y", "tok1": "btts-n"},
        {"cid": "o15", "family": "totals", "line": 1.5, "question": f"{GROUP}: O/U 1.5",
         "outcomes": ["Over", "Under"], "book": book(*p_o15), "tok0": "o15-o", "tok1": "o15-u"},
        {"cid": "o20", "family": "totals", "line": 2.0, "question": f"{GROUP}: O/U 2",
         "outcomes": ["Over", "Under"], "book": book(0.6, 0.61), "tok0": "o20-o", "tok1": "o20-u"},
        {"cid": "tA", "family": "soccer_team_totals", "line": 1.5, "question": f"{GROUP}: {A} O/U 1.5",
         "outcomes": ["Over", "Under"], "book": book(*p_team), "tok0": "tA-o", "tok1": "tA-u"},
        {"cid": "spA", "family": "spreads", "line": -1.5, "question": f"Spread: {A} (-1.5)",
         "outcomes": [A, B], "book": book(*p_spread), "tok0": "spA-a", "tok1": "spA-b"},
        {"cid": "bad", "family": "spreads", "line": -1.5, "question": "Spread: Barcelona (-1.5)",
         "outcomes": ["Barcelona", B], "book": book(0.01, 0.02), "tok0": "bad-a", "tok1": "bad-b"},
    ]


def test_every_market_is_priced_from_the_same_scores():
    mk = game(ALL) + _more()
    p = pdx.predict(GROUP, mk)
    m = p["matrix"]
    tot = np.add.outer(np.arange(m.shape[0]), np.arange(m.shape[1]))
    i = np.arange(m.shape[0])[:, None] + 0 * tot
    j = np.arange(m.shape[1])[None, :] + 0 * tot
    by = {(s["cid"], s["outcome"]): s for s in pdx.price_all(p, mk)}
    assert abs(by[("o15", 0)]["q"] - m[tot > 1.5].sum()) < 1e-12
    assert abs(by[("o15", 1)]["q"] - m[tot < 1.5].sum()) < 1e-12
    assert abs(by[("btts", 0)]["q"] - m[1:, 1:].sum()) < 1e-12
    assert abs(by[("tA", 0)]["q"] - m[i > 1.5].sum()) < 1e-12
    assert abs(by[("spA", 0)]["q"] - m[i - j > 1.5].sum()) < 1e-12      # A wins by 2+
    assert abs(by[("ou", 0)]["q"] - m[tot > 2.5].sum()) < 1e-12
    assert by[("spA", 1)]["label"] == f"{B} +1.5"
    assert by[("tA", 1)]["label"] == f"{A} under 1.5"
    assert ("o20", 0) not in by                   # a whole line can push: not priced
    assert ("bad", 0) not in by                   # a name that is not the game's own
    assert abs(by[("spA", 1)]["ask"] - (1 - 0.30)) < 1e-9   # the second outcome at 1 - the first's bid


def test_the_best_arm_takes_the_one_market_that_pays_most():
    mk = game(ALL) + _more()
    p = pdx.predict(GROUP, mk)
    q = {(s["cid"], s["outcome"]): s["q"] for s in pdx.price_all(p, mk)}

    def fair(x):                             # a 1pp book centred on the model: no value
        return (round(x - 0.005, 4), round(x + 0.005, 4))
    cells = {lab: fair(q[(lab, 0)]) for lab in ALL}
    cheap = round(q[("btts", 0)] - 0.10, 2)  # Both score priced ~10pp under the model
    mk = game(cells) + _more(p_btts=(cheap - 0.01, cheap), p_o15=fair(q[("o15", 0)]),
                             p_team=fair(q[("tA", 0)]), p_spread=fair(q[("spA", 0)]))
    p = pdx.predict(GROUP, mk)
    params = pa.ARMS["best"][1]
    got = pa.picks(params, p, mk)
    assert len(got) == 1
    assert got[0]["cid"] == "btts" and got[0]["side"] == "yes" and got[0]["token"] == "btts-y"
    assert got[0]["price"]["r"] >= params["r_min"]
    assert all(s["r"] <= got[0]["price"]["r"] + 1e-12 for s in pdx.price_all(p, mk)
               if s["gate"] and params["px_min"] <= s["ask"] <= params["px_max"])
    assert pa.picks({**params, "r_min": 5.0}, p, mk) == []
    assert pa.picks({**params, "predictor": "form"}, p, mk) == []     # no form prediction, no bet


def test_seeded_arms_start_in_shadow_with_their_variants():
    arms = pa.seed_arms()
    assert {a["key"] for a in arms} >= {"yes_value", "no_value", "headline",
                                         "yes_value@r_min=0.05", "no_value@r_min=0.04"}
    assert all(a["mode"] == "shadow" for a in arms)


NOW = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)


def _pos(arm_id, n, pl, start=NOW - timedelta(days=30)):
    return [{"arm_id": arm_id, "game_ref": i, "kickoff": start + timedelta(hours=6 * i),
             "entered_at": start + timedelta(hours=6 * i), "status": "settled", "stake": 1.0, "pl": pl(i)}
            for i in range(n)]


def _arm(i, key, mode, since=NOW - timedelta(days=60)):
    return {"id": i, "key": key, "base_key": key.split("@")[0], "label": key, "mode": mode,
            "mode_since": since, "created_at": since}


def test_review_stops_a_losing_active_arm_and_leaves_a_short_record():
    arms = [_arm(1, "yes_value", "active")]
    lose = _pos(1, 80, lambda i: -1.0 if i % 10 else 4.0)              # −50%
    ch, _ = rv.decide_arms(arms, lose, NOW)
    assert ch and ch[0]["to"] == "shadow"
    ch, _ = rv.decide_arms(arms, lose[:30], NOW)                       # under 50 bets
    assert not ch


def test_review_respects_the_cooldown():
    arms = [_arm(1, "yes_value", "active", since=NOW - timedelta(days=3))]
    ch, _ = rv.decide_arms(arms, _pos(1, 80, lambda i: -1.0), NOW)
    assert not ch


def test_review_resumes_a_shadow_arm_only_on_a_clear_record():
    arms = [_arm(1, "no_value", "shadow")]
    win = _pos(1, 120, lambda i: 0.10 if i % 25 else -1.0)             # +5.6% a bet, every 25th loses
    ch, _ = rv.decide_arms(arms, win, NOW)
    assert ch and ch[0]["to"] == "active"
    thin = _pos(1, 120, lambda i: 0.05 if i % 25 else -1.0)            # +0.8%: interval crosses zero
    ch, _ = rv.decide_arms(arms, thin, NOW)
    assert not ch
    ch, _ = rv.decide_arms(arms, win[:60], NOW)                        # under 100 bets
    assert not ch


def test_a_better_model_needs_to_win_on_games_it_never_saw():
    rng = np.random.default_rng(1)
    games = []
    for i in range(800):
        ko = NOW - timedelta(days=40) + timedelta(hours=1.2 * i)
        cells = []
        res = None
        for k, label in enumerate(["1-0", "0-0", "1-1", "2-1"]):
            q = [0.10, 0.08, 0.12, 0.09][k]
            cells.append({"label": label, "kind": "a" if label in ("1-0", "2-1") else "draw", "q": q, "q_fit": q,
                          "yes": {"ask": q + 0.01}, "no": {"ask": 1 - q + 0.01}})
        u = rng.random()
        acc = 0.0
        for c in cells:                                            # the truth: 2× the model on every cell
            acc += c["q"] * 2.0
            if u < acc and res is None:
                res = c["label"]
        cells.append({"label": "Any other score", "kind": "other", "q": 0.61, "q_fit": 0.61,
                      "yes": None, "no": None})
        games.append({"id": i, "kickoff": ko, "cells": cells, "result_label": res or "other",
                      "call_right": None, "headline_right": False})
    out = rv.read_model(games, {"version": 1, "calib": None}, NOW - timedelta(days=7))
    assert out["fit_games"] >= rv.CALIB_MIN_FIT_GAMES
    assert out["test_games"] >= rv.CALIB_MIN_TEST_GAMES
    assert out["adopt"] and out["calib"]["shift"]["a"] > 0 > out["calib"]["shift"]["other"]
    few = rv.read_model(games[:100], {"version": 1, "calib": None}, NOW - timedelta(days=7))
    assert not few["adopt"]


# ── the form prediction ──────────────────────────────────────────────────────

import prediction_form as pf  # noqa: E402


def _fit(recent=20):
    return {"teams": ["1", "2", "3"], "attack": [0.2, -0.1, 0.0], "defense": [-0.2, 0.1, 0.0],
            "home_adv": 0.25, "rho": -0.05,
            "recent": {"1": recent, "2": recent, "3": 1},
            "names": {"1": ["Arsenal", "Arsenal FC"], "2": ["Chelsea"], "3": ["Arsenal Women"]}}


def test_live_form_reads_home_and_away_from_the_fit():
    lh, la, rho = pf.lambdas_live(_fit(), "Arsenal FC", "Chelsea FC")
    assert abs(lh - np.exp(0.2 + 0.1 + 0.25)) < 1e-9
    assert abs(la - np.exp(-0.1 - 0.2)) < 1e-9
    assert rho == -0.05
    rev = pf.lambdas_live(_fit(), "Chelsea FC", "Arsenal FC")
    assert rev[0] < lh and rev[1] > la                         # home advantage moved with the venue


def test_live_form_refuses_what_it_cannot_read():
    assert pf.lambdas_live(_fit(), "Arsenal FC", "Arsenal FC") is None      # one team twice
    assert pf.lambdas_live(_fit(), "Arsenal FC", "Tottenham Hotspur") is None
    assert pf.lambdas_live(_fit(recent=5), "Arsenal FC", "Chelsea FC") is None
    assert pf.team_in(_fit(), "Arsenal Women") == "3"           # a squad marker is a different team


def test_the_form_arm_bets_only_on_a_form_prediction():
    mk = game(ALL)
    p = pdx.predict(GROUP, mk)
    form = pf.with_matrix(p, 2.5, 0.4, p["rho"])
    assert abs(form["matrix"].sum() - 1) < 1e-9
    assert pf.top_score(form["matrix"])[:2] in ((2, 0), (1, 0), (3, 0))
    params = pa.ARMS["best_form"][1]
    assert pa.picks(params, p, mk, {"market": p}) == []
    got = pa.picks(params, p, mk, {"market": p, "form": form})
    assert len(got) <= 1


def test_a_game_outside_our_leagues_has_no_form():
    g = {"slug": "x", "events": [{"slug": "x", "tags": [{"slug": "uefa-champions-league"}]}],
         "kickoff": datetime(2026, 12, 9, 20, tzinfo=timezone.utc)}
    more, note = pa.form_preds(g, pdx.predict(GROUP, game(ALL)), {})
    assert more == {} and "skip" in note


def test_the_review_scores_the_three_ways_of_predicting():
    import prediction_review as pr
    truth = (2.6, 0.5, 0.0)
    rng = np.random.default_rng(3)
    m = pdx.dc_matrix(*truth)
    flat = m.flatten() / m.sum()
    games = []
    for k in range(300):
        i = rng.choice(len(flat), p=flat)
        x, y = divmod(int(i), m.shape[1])
        games.append({"id": k, "kickoff": datetime(2026, 12, 1, tzinfo=timezone.utc),
                      "result_label": f"{x}-{y}" if max(x, y) <= 3 else "other",
                      "cells": [{"label": f"{a}-{b}", "kind": "a"} for a in range(4) for b in range(4)],
                      "lambda_a": 1.3, "lambda_b": 1.2, "rho": 0.0,
                      "inputs": {"form": {"la": truth[0], "lb": truth[1], "rho": 0.0,
                                          "blend_la": 1.84, "blend_lb": 0.77}}})
    r = pr.read_predictors(games, datetime(2026, 11, 1, tzinfo=timezone.utc))["all"]
    assert r["games"] == 300
    assert r["ll_form"] < r["ll_blend"] < r["ll_prices"]
    assert r["form_lo90"] > 0
