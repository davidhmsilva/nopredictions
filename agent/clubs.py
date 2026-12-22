"""Which club a name is, inside one league.

A rule on Create can be about one club, under the name ESPN gives it
(site/app/lib/clubs.json, written by ingest/build_club_list.py). Every feed spells
that club its own way: Polymarket writes "FC Internazionale Milano", api-football
"Inter".

🔑 `fixture_match.team_score` answers "could these two be the same club?", and for
   matching a fixture, with two names and a kick-off to agree on, that is the right
   question. For a rule about ONE club it is not: "Paris FC" scores 1.0 against
   "Paris Saint-Germain", "RCD Espanyol de Barcelona" 1.0 against "Barcelona". So
   here the question is "which of this league's clubs is it?": every club of the
   league competes for the name, and a tie is None.

None means "cannot tell", and a rule that cannot tell does not bet.
"""
from __future__ import annotations

import json
import os

from fixture_match import _norm_key, _token_hit, team_score, tokens

CLUBS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "..", "site", "app", "lib", "clubs.json")


def _load() -> dict:
    with open(CLUBS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


_DATA = _load()
SEASON: int = _DATA["season"]
CLUBS: dict[str, tuple[str, ...]] = {code: tuple(clubs) for code, clubs in _DATA["leagues"].items()}

# What Polymarket and api-football call a club when no shared word leads to ESPN's
# name for it, or when one leads to a namesake too ("Deportivo Alavés" is not
# Deportivo). Per league, so "Inter" can only ever mean the one in Serie A.
ALSO_KNOWN_AS: dict[str, dict[str, tuple[str, ...]]] = {
    "ESP-LL": {"Alavés": ("Deportivo Alavés",), "Espanyol": ("RCD Espanyol de Barcelona",)},
    "ITA-SA": {"Internazionale": ("Inter",)},
    "GER-BL1": {"FC Cologne": ("1. FC Köln",), "Hamburg SV": ("Hamburger SV",)},
    "GER-BL2": {"Hertha Berlin": ("Hertha BSC",)},
    "FRA-L1": {"Brest": ("Stade Brestois 29",)},
    "FRA-L2": {"Dijon FCO": ("Dijon Football Côte d'Or",), "Stade Laval": ("Stade Lavallois Mayenne FC",)},
    "BEL-JPL": {"OH Leuven": ("Oud-Heverlee Leuven",), "Racing Genk": ("KRC Genk",),
                "Sint-Truidense": ("St. Truidense VV", "St. Truiden"),
                "Union St.-Gilloise": ("Union Saint-Gilloise",)},
    "TUR-SL": {"Amed SFK": ("Amed Sportif",), "Erzurum BB": ("Erzurumspor FK",),
               "Istanbul Basaksehir": ("Rams Başakşehir FK",)},
    "GRE-SL": {"Asteras Tripoli": ("Asteras Tripolis", "AGS Astéras Trípolis"),
               "Olympiacos": ("Olympiakos Piraeus",)},
    "RUS-PL": {"Dinamo Moscow": ("Dynamo",)},
    "SCO-CH": {"Inverness Caledonian Thistle": ("Inverness CT",)},
    "ARG-PD": {"Estudiantes de Río Cuarto": ("AA Estudiantes",), "Gimnasia (Mendoza)": ("Gimnasia M.",),
               "Gimnasia La Plata": ("Gimnasia L.P.",)},
    "BRA-SA": {"Athletico-PR": ("CA Paranaense", "Atletico Paranaense")},
    "MEX-LMX": {"Pumas UNAM": ("U.N.A.M. - Pumas",)},
    "SWE-AL": {"AIK": ("AIK Stockholm",)},
    "CHN-CSL": {"Qingdao Hainiu": ("Qingdao Jonoon",),
                "Qingdao West Coast": ("Qingdao Xihaian FC", "Qingdao Youth Island"),
                "Shanghai Port FC": ("Shanghai Haigang FC", "SHANGHAI SIPG"),
                "Tianjin Jinmen Tiger": ("Tianjin Jinmen Hu FC", "Tianjin Teda"),
                "Zhejiang Professional FC": ("Zhejiang Zhiye FC", "Hangzhou Greentown")},
    "DEN-SL": {"F.C. København": ("FC Copenhagen",)},
    "AUT-BL": {"RB Salzburg": ("Red Bull Salzburg",), "WSG Swarovski Tirol": ("WSG Wattens",)},
}


def _overlap(a: str, b: str) -> float:
    """Shared words as a fraction of the longer name."""
    ta, tb = tokens(a)[0], tokens(b)[0]
    if not ta or not tb:
        return 0.0
    hits = min(sum(1 for x in ta if any(_token_hit(x, y) for y in tb)),
               sum(1 for y in tb if any(_token_hit(x, y) for x in ta)))
    return hits / max(len(ta), len(tb))


def club_of(code: str | None, name: str | None) -> str | None:
    """The one club of league `code` this name means, or None."""
    clubs = CLUBS.get(code or "", ())
    if not clubs or not name:
        return None
    key, also = _norm_key(name), ALSO_KNOWN_AS.get(code, {})
    exact = [c for c in clubs if key and any(key == _norm_key(n) for n in (c, *also.get(c, ())))]
    if exact:
        return exact[0] if len(exact) == 1 else None
    # Otherwise one name has to contain the other, and of the clubs that fit, the
    # closest wins: "Cercle Brugge" is Cercle Brugge KSV before it is Club Brugge.
    fits = sorted(((_overlap(name, c), c) for c in clubs if team_score(name, c) == 1.0), reverse=True)
    if not fits or (len(fits) > 1 and fits[0][0] == fits[1][0]):
        return None
    return fits[0][1]


def club_side(club: str, code: str | None, home, away) -> str | None:
    """'home' or 'away', the end `club` is playing at, or None. `home` and `away`
    are each the names the feeds give that side; they have to agree on who it is."""
    def one(names) -> str | None:
        found = {c for c in (club_of(code, n) for n in names) if c}
        return found.pop() if len(found) == 1 else None
    h, a = one(home), one(away)
    if h == a:
        return None
    return "home" if h == club else "away" if a == club else None
