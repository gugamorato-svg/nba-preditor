import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("pandas")

from estudos.contra_desfalque import bets, offset_slope  # noqa: E402


def test_a_fair_price_shows_no_overreaction_and_loses_the_fee():
    rng = np.random.default_rng(0)
    price, x = rng.uniform(.2, .8, 20000), rng.normal(0, 1.5, 20000)
    y = (rng.random(20000) < price).astype(float)
    assert abs(offset_slope(x, y, np.log(price / (1 - price)))) < 0.03
    assert np.mean(bets([{"price": p, "won": w} for p, w in zip(price, y)])) < 0
