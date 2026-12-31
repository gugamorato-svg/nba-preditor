import csv
from datetime import datetime, timedelta, timezone

import fetch_polymarket as fp
import nba_common


def test_the_final_result_appended_by_the_api_is_never_a_price(monkeypatch):
    points = [{"timestamp": 100, "price": 0.54, "resolution_seconds": 10800},
              {"timestamp": 200, "price": 0.675, "resolution_seconds": 0},   # negócio exato: é preço de verdade
              {"timestamp": 201, "price": 1.0, "resolution_seconds": 0}]     # resultado do jogo
    monkeypatch.setattr(nba_common, "http_get_json", lambda url, pause: {"data": points})
    assert nba_common.price_history("1", as_of=300) == [{"t": 100, "p": 0.54}, {"t": 200, "p": 0.675}]


def test_price_before_drops_a_stale_point(monkeypatch):
    start = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
    point = {}
    monkeypatch.setattr(fp, "cached_json", lambda name, fetch: [point])
    point.update(t=int((start - timedelta(minutes=65)).timestamp()), p=0.6)
    assert fp.price_before("1", start)[::2] == (0.6, 65)
    point.update(t=int((start - timedelta(hours=11)).timestamp()))
    assert fp.price_before("1", start) is None


def test_saved_prices_survive_when_the_api_no_longer_has_them(tmp_path):
    path = tmp_path / "market.csv"
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["slug", "start_utc", "p_home"])
        writer.writeheader()
        writer.writerows([{"slug": "old", "start_utc": "2025", "p_home": "0.4"},
                          {"slug": "new", "start_utc": "2026", "p_home": "0.5"}])
    merged = fp.keep_saved([{"slug": "new", "start_utc": "2026", "p_home": 0.6}], str(path))
    assert [(r["slug"], str(r["p_home"])) for r in merged] == [("old", "0.4"), ("new", "0.6")]
