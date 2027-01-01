import random
from datetime import datetime, timedelta, timezone

import estudos.preco_anda as pa

NOW = datetime(2027, 6, 1, tzinfo=timezone.utc)
TIPOFF = datetime(2027, 1, 10, 1, tzinfo=timezone.utc)


def capture(game, minutes, model, mid, start=TIPOFF):
    return {"game_id": game, "captured_utc": (start - timedelta(minutes=minutes)).isoformat(),
            "minutes_before": str(minutes), "p": str(model), "mid_home": str(mid),
            "ask_home": str(round(mid + 0.005, 4)), "ask_away": str(round(1 - mid + 0.005, 4))}


def find(rows, **kwargs):
    return pa.pairs(rows, "p", pa.OPENINGS[pa.MAIN], kwargs.pop("now", NOW), **kwargs)


def season(follow, games=400, seed=1):
    """Preço que anda `follow` da distância até o modelo, mais ruído."""
    rng, rows = random.Random(seed), []
    for i in range(games):
        start, mid, gap = TIPOFF + timedelta(days=i // 6), rng.uniform(.3, .7), rng.gauss(0, .07)
        rows += [capture(str(i), 720, mid + gap, mid, start),
                 capture(str(i), 55, mid + gap, mid + follow * gap + rng.gauss(0, .03), start)]
    return find(rows)


def test_uses_the_prediction_of_the_opening_capture_and_the_last_price_before_30_minutes():
    rows = [capture("g", 900, .1, .5), capture("g", 700, .6, .5), capture("g", 85, .1, .9), capture("g", 35, .1, .54),
            capture("g", 10, .1, .99)]
    (game,) = find(rows)
    assert abs(game["gap"] - .1) < 1e-9 and abs(game["move"] - .04) < 1e-9


def test_movement_sign_follows_the_side_the_model_prefers():
    (away,) = find([capture("g", 720, .4, .5), capture("g", 55, .4, .46)])
    assert abs(away["move"] - .04) < 1e-9
    # comprou o visitante a 0,505 mais a taxa e ele terminou valendo 0,54
    assert abs(away["net"] - (.54 - pa.taker_cost(.505))) < 1e-9


def test_skips_games_not_started_without_both_prices_or_opened_before_the_registration():
    rows = [capture("g", 720, .6, .5), capture("g", 55, .6, .5)]
    assert len(find(rows)) == 1
    assert find(rows, now=TIPOFF - timedelta(minutes=5)) == []
    assert find(rows[:1]) == [] and find(rows[1:]) == []
    assert find(rows, begin=TIPOFF - timedelta(hours=1)) == []


def test_verdict_sees_a_leading_model_and_rejects_noise():
    assert pa.verdict(season(follow=.8)) == (True, True)
    assert pa.verdict(season(follow=0)) == (False, False)
    assert pa.verdict(season(follow=.15)) == (True, False)  # antecipa, mas não paga o custo


def test_nothing_but_the_count_is_shown_before_400_games(tmp_path, monkeypatch, capsys):
    path = tmp_path / "sombra.csv"
    rows = [dict(capture("g", m, .6, mid), versao=pa.VERSION) for m, mid in ((720, .5), (55, .58))]
    path.write_text("\n".join([",".join(rows[0])] + [",".join(r.values()) for r in rows]).replace(",p,", ",p_sombra,"),
                    encoding="utf-8")
    monkeypatch.setattr(pa, "SHADOW_CSV", str(path))
    monkeypatch.setattr(pa, "datetime", type("Later", (datetime,), {"now": classmethod(lambda cls, tz=None: NOW)}))
    monkeypatch.setattr("sys.argv", ["preco_anda.py"])
    pa.main()
    shown = capsys.readouterr().out
    assert shown.startswith("1 de 400 jogos") and "centavo" not in shown
