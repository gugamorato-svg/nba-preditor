import datetime as dt
import json

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")

import sombra_moneyball as sm  # noqa: E402
from estudos import moneyball as mb  # noqa: E402

START = dt.datetime(2026, 12, 31, 0, 30, tzinfo=dt.timezone.utc)
GAME = {"game_id": "2026-0001", "home": "Boston Celtics", "away": "LA Clippers", "start_utc": START,
        "home_pts": None, "away_pts": None}


def test_espn_list_is_ignored_when_old_and_maps_day_to_day(tmp_path, monkeypatch):
    path = tmp_path / "now.json"
    monkeypatch.setattr(sm, "CURRENT_JSON", str(path))
    path.write_text(json.dumps({"captured_utc": "2026-12-30T20:00:00+00:00", "rows": [
        {"team": "LA Clippers", "player": "Star Man", "status": "Day-To-Day"},
        {"team": "Boston Celtics", "player": "Big Name Jr.", "status": "Out"}]}), encoding="utf-8")
    fresh = dt.datetime(2026, 12, 30, 21, tzinfo=dt.timezone.utc)
    assert sm.espn_now(fresh) == {"LA Clippers": {"star man": "Questionable"}, "Boston Celtics": {"big name": "Out"}}
    assert sm.espn_now(fresh + dt.timedelta(hours=3)) == {}


def test_espn_wins_over_the_older_official_report():
    day = dt.date(2026, 12, 30)
    official = {("Boston Celtics", day): (np.array(["2026-12-30T00:00:00"], "datetime64[s]"), np.array(["big name"], object),
                                          np.array(["Questionable"], object))}
    when, names, status = sm.add_espn(official, {"Boston Celtics": {"big name": "Out"}}, [GAME])[("Boston Celtics", day)]
    assert list(names) == ["big name", "big name"] and list(status) == ["Questionable", "Out"]
    assert when[1] == np.datetime64("2026-12-30T18:00:00")  # 19:30 ET menos 90 min: ainda conta no corte do estudo


def test_frozen_weights_match_their_version_and_scoreboard_uses_last_valid_capture():
    import hashlib
    params = json.load(open(sm.PARAMS, encoding="utf-8"))
    version = params.pop("version")
    assert hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:10] == version
    assert params["columns"] == mb.VARIANTS["P3"]
    row = {"game_id": "2026-0001", "ask_home": ".5", "ask_away": ".5", "mid_home": ".5", "p_elo": ".6"}
    log = [dict(row, minutes_before="100", p_sombra=".1"), dict(row, minutes_before="40", p_sombra=".7"),
           dict(row, minutes_before="10", p_sombra=".9")]
    done = dict(GAME, home_pts=110, away_pts=100)
    assert sm.settled(log, [done]) == [{"y": 1, "sombra": .7, "elo": .6, "p_market": .5}]
