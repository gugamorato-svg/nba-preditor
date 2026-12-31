import datetime as dt

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")

from estudos import moneyball as mb  # noqa: E402

HOME, AWAY = "Boston Celtics", "Miami Heat"


def make_season(days=14, seed=3):
    rng = np.random.default_rng(seed)
    start = dt.datetime(2025, 11, 1, 0, 30, tzinfo=dt.timezone.utc)
    games, rows = [], []
    for i in range(days):
        t = start + dt.timedelta(days=2 * i)
        hs, as_ = int(rng.integers(95, 125)), int(rng.integers(95, 125)) + 1
        games.append({"game_id": f"2025-{i:04d}", "season": 2025, "start_utc": t, "home": HOME, "away": AWAY,
                      "home_pts": hs, "away_pts": as_})
        for team, other, side in ((HOME, AWAY, 0), (AWAY, HOME, 1)):
            for j in range(8):
                stats = dict(zip(mb.STATS, rng.integers(0, 12, len(mb.STATS)).astype(float)))
                rows.append({"game_id": i, "season_type": 2, "t": pd.Timestamp(t), "athlete_id": side * 100 + j,
                             "athlete_display_name": f"Player {'HA'[side]}{j}", "team_display_name": team,
                             "opponent_team_display_name": other, "minutes": 30.0, "poss": 62.0, "plus_minus": 0.0, **stats})
    return games, pd.DataFrame(rows)


def test_names_from_both_sources_match():
    assert mb.norm_name("Porter Jr., Michael") == mb.norm_name("Michael Porter Jr.") == "michael porter"
    assert mb.norm_name("Dončić, Luka") == mb.norm_name("Luka Doncic")


def test_game_day_and_future_boxes_never_change_the_features():
    games, boxes = make_season()
    before = mb.player_features(games, boxes, {})
    day = games[9]["start_utc"]
    broken = boxes.copy()
    future = broken.t >= pd.Timestamp(day)
    broken.loc[future, mb.STATS] = 50.0
    broken.loc[future, "minutes"] = 1.0
    broken = broken[~future | (broken.athlete_id % 2 == 0)]  # metade de quem "jogou" some
    after = mb.player_features(games, broken, {})
    for i in range(10):
        gid = games[i]["game_id"]
        assert before.get(gid) == after.get(gid)
    assert before[games[12]["game_id"]] != after[games[12]["game_id"]]


def test_injury_report_only_counts_if_published_before_the_cutoff():
    games, boxes = make_season()
    game = games[10]
    tip = pd.Timestamp(game["start_utc"]).tz_convert("America/New_York").tz_localize(None)
    name = np.array(["player h0"])

    def lost(minutes_before):
        when = np.array([np.datetime64(tip - pd.Timedelta(minutes=minutes_before), "s")])
        reports = {(HOME, tip.date()): (when, name, np.array(["Out"]))}
        return mb.player_features(games, boxes, reports)[game["game_id"]]["lost"]

    assert lost(mb.INJURY_LEAD_MIN + 30) > 0
    assert lost(mb.INJURY_LEAD_MIN - 30) == 0


def test_missing_star_lowers_the_team_and_minutes_stay_at_240():
    full = [(34, 5.0, 0.0)] + [(29.5, 0.0, 0.0)] * 7
    without = [(0, 5.0, 0.0)] + [(29.5, 0.0, 0.0)] * 7
    assert mb.team_value(without)[0] < mb.team_value(full)[0]
    assert mb.team_value([(48, 1.0, 0.0)] * 2)[0] == pytest.approx((80 * 1.0 + 160 * mb.REPLACEMENT) / 48)
