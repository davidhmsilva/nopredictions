"""Which club a name is, inside one league (clubs.py). The spellings here are the
ones Polymarket and api-football used in the 2026-27 season."""
import re
from pathlib import Path

import clubs
from clubs import CLUBS, club_of, club_side
from lab_strategy_runner import CURRENT_SEASON, ESPN_CODE

SITE = Path(__file__).resolve().parents[2] / "site" / "app" / "lib"


def test_every_club_is_itself_and_nobody_else():
    for code, names in CLUBS.items():
        for name in names:
            assert club_of(code, name) == name, (code, name)


def test_the_list_covers_the_leagues_espn_confirms_and_this_season():
    assert set(CLUBS) == set(ESPN_CODE)
    assert clubs.SEASON == CURRENT_SEASON
    site = int(re.search(r"const CURRENT_SEASON = (\d+)", (SITE / "agents.ts").read_text()).group(1))
    assert site == CURRENT_SEASON


def test_every_extra_spelling_is_for_a_club_in_the_list():
    # A name that left the list (relegated, or ESPN renamed it) reaches nobody.
    assert not [(code, c) for code, also in clubs.ALSO_KNOWN_AS.items() for c in also
                if c not in CLUBS[code]]


def test_the_feeds_spellings_reach_their_club():
    for code, name, club in [
        ("ESP-LL", "FC Barcelona", "Barcelona"),
        ("ESP-LL", "Club Atlético de Madrid", "Atlético Madrid"),
        ("ESP-LL", "Real Betis Balompié", "Real Betis"),
        ("ESP-LL", "Deportivo La Coruna", "Deportivo"),
        ("ITA-SA", "FC Internazionale Milano", "Internazionale"),
        ("ITA-SA", "Inter", "Internazionale"),
        ("ITA-SA", "SSC Napoli", "Napoli"),
        ("GER-BL1", "1. FC Köln", "FC Cologne"),
        ("GER-BL1", "BV Borussia 09 Dortmund", "Borussia Dortmund"),
        ("POR-PL", "Sport Lisboa e Benfica", "Benfica"),
        ("POR-PL", "SC Braga", "Braga"),
        ("ENG-PR", "Brighton", "Brighton & Hove Albion"),
        ("TUR-SL", "Rams Başakşehir FK", "Istanbul Basaksehir"),
        ("BRA-SA", "CA Mineiro", "Atlético-MG"),
        ("BRA-SA", "CA Paranaense", "Athletico-PR"),
        ("GRE-SL", "PAE PS Kalamata", "Kalamata"),
        ("GRE-SL", "POT Iraklis", "Iraklis"),
        ("SCO-PR", "Heart of Midlothian FC", "Heart of Midlothian"),
        ("CHN-CSL", "Shanghai Haigang FC", "Shanghai Port FC"),
        ("RUS-PL", "Dynamo", "Dinamo Moscow"),
    ]:
        assert club_of(code, name) == club, (code, name)


def test_a_namesake_is_not_the_club():
    # Each of these scores 1.0 against the other under fixture_match.team_score.
    for code, name, club in [
        ("FRA-L1", "Paris FC", "Paris FC"),
        ("FRA-L1", "Paris Saint-Germain FC", "Paris Saint-Germain"),
        ("ESP-LL", "RCD Espanyol de Barcelona", "Espanyol"),
        ("ESP-LL", "Deportivo Alavés", "Alavés"),
        ("BEL-JPL", "Cercle Brugge", "Cercle Brugge KSV"),
        ("BEL-JPL", "Club Brugge KV", "Club Brugge"),
        ("SCO-PR", "Dundee FC", "Dundee"),
        ("SCO-PR", "Dundee Utd", "Dundee United"),
        ("ARG-PD", "CA Independiente", "Independiente"),
        ("ARG-PD", "CS Independiente Rivadavia", "Independiente Rivadavia"),
        ("ARG-PD", "Estudiantes de La Plata", "Estudiantes de La Plata"),
        ("ARG-PD", "AA Estudiantes", "Estudiantes de Río Cuarto"),
        ("MEX-LMX", "Atlético San Luis", "Atlético de San Luis"),
        ("MEX-LMX", "Club Santos Laguna", "Santos"),
        ("JPN-J1", "FC Tōkyō", "FC Tokyo"),
        ("JPN-J1", "Tōkyō Verdy", "Tokyo Verdy 1969"),
    ]:
        assert club_of(code, name) == club, (code, name)


def test_no_guess():
    assert club_of("ESP-LL", "Real") is None                 # Madrid, Betis or Sociedad
    assert club_of("ESP-LL", "Barcelona SC Guayaquil B") is None
    assert club_of("ESP-LL", "Arsenal") is None              # another league's club
    assert club_of("SCO-L1", "Alloa Athletic") is None       # no list for this league
    assert club_of(None, "Barcelona") is None
    assert club_of("ESP-LL", None) is None


def test_club_side_needs_both_feeds_to_agree():
    ko = lambda club, home, away: club_side(club, "ESP-LL", home, away)
    assert ko("Barcelona", ["Barcelona", "FC Barcelona"], ["Getafe", "Getafe CF"]) == "home"
    assert ko("Barcelona", ["Getafe"], ["FC Barcelona"]) == "away"
    assert ko("Barcelona", ["Espanyol", "RCD Espanyol de Barcelona"], ["Getafe"]) is None
    # One name nobody recognises leaves the other to say who it is.
    assert ko("Barcelona", ["Barça", "FC Barcelona"], ["Getafe"]) == "home"
    # The poll and Polymarket describe two different matches: no bet.
    assert ko("Barcelona", ["Barcelona", "Real Madrid CF"], ["Getafe"]) is None
    # The same club at both ends is a wrong reading, not a side.
    assert ko("Barcelona", ["Barcelona"], ["FC Barcelona"]) is None
