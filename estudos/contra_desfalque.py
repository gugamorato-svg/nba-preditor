"""O mercado exagera a falta da estrela? Regras em estudos/contra_desfalque.md.

Uso:  python estudos/contra_desfalque.py   (precisa da tabela gravada por estudos/moneyball.py)
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from estudos.moneyball import FOLDER, market_prices  # noqa: E402
from evaluate import SLIPPAGE, bootstrap_ci, fmt_ci, mean  # noqa: E402
from nba_common import MARKET_CSV, cached_json, parse_utc, price_history, read_csv, taker_cost  # noqa: E402

BIG, DROP, MIN_BETS = 3.0, 0.05, 100


def offset_slope(x, y, base):
    """Coeficiente de x numa logística com `base` (logit do preço) fixo."""
    b = 0.0
    for _ in range(25):
        p = 1 / (1 + np.exp(-(base + b * x)))
        b += np.sum((y - p) * x) / np.sum(p * (1 - p) * x * x)
    return b


def early_price(row):
    """Preço do mandante 24 h antes do jogo (último ponto entre 48 h e 24 h antes)."""
    start = int(parse_utc(row["start_utc"]).timestamp())
    begin, end = start - 48 * 3600, start - 24 * 3600
    points = cached_json(os.path.join("contra_desfalque", f"{row['home_token']}_{begin}_{end}_v2.json"),
                         lambda: price_history(row["home_token"], start=begin, end=end))
    return points[-1]["p"] if points else None


def bets(rows):
    """Lucro por unidade ao comprar o time desfalcado ao preço de 60 min antes, com taxa e derrapagem."""
    out = []
    for r in rows:
        cost = taker_cost(r["price"], SLIPPAGE)
        if 0.01 < r["price"] < 0.99:
            out.append(1 / cost - 1 if r["won"] else -1.0)
    return out


def report(label, rows):
    profit = bets(rows)
    if len(profit) < 2:
        print(f"{label}: {len(profit)} apostas")
        return
    gap = mean([r["won"] - r["price"] for r in rows])
    print(f"{label}: {len(profit)} apostas | venceu {mean([r['won'] for r in rows]):.1%}, preço médio "
          f"{mean([r['price'] for r in rows]):.1%} ({gap:+.1%}) | ROI {fmt_ci(mean(profit), *bootstrap_ci(profit, mean), pct=True)}"
          f"{'  SEM PODER' if len(profit) < MIN_BETS else ''}")


def main():
    t = pd.read_parquet(os.path.join(FOLDER, "moneyball_tabela.parquet"))
    t["price"] = t.game_id.map(market_prices())
    t = t[(t.season >= 2025) & t.price.between(.01, .99)]
    y, x, base = t.y.to_numpy(), t.inj_effect.to_numpy(), np.log(t.price / (1 - t.price)).to_numpy()
    rng = np.random.default_rng(42)
    slope = offset_slope(x, y, base)
    boots = [offset_slope(x[i], y[i], base[i]) for i in rng.integers(0, len(t), (2000, len(t)))]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    print(f"{len(t)} jogos com preço e desfalque medido")
    print(f"teste 1: coeficiente do desfalque além do preço {slope:+.4f} [{lo:+.4f}; {hi:+.4f}] por ponto "
          f"(negativo = o mercado exagera; positivo = reage de menos)")

    rows = [{"game_id": g, "price": p if e < 0 else 1 - p, "won": int((v == 1) == (e < 0)), "size": abs(e), "home": e < 0}
            for g, p, v, e in zip(t.game_id, t.price, t.y, t.inj_effect)]
    big = [r for r in rows if r["size"] >= BIG]
    report(f"teste 2: desfalque de {BIG:.0f}+ pontos", big)

    market = {m["game_id"]: m for m in read_csv(MARKET_CSV) if m["game_id"]}
    known = [r for r in big if r["game_id"] in market]
    with ThreadPoolExecutor(4) as pool:
        early = list(pool.map(lambda r: early_price(market[r["game_id"]]), known))
    for r, p in zip(known, early):
        r["move"] = None if p is None else r["price"] - (p if r["home"] else 1 - p)
    moved = [r for r in known if r["move"] is not None]
    print(f"com preço de 24 h antes: {len(moved)} jogos | movimento médio do time desfalcado "
          f"{mean([r['move'] for r in moved]) * 100:+.1f} centavos")
    report(f"teste 3: e o preço caiu {DROP * 100:.0f}+ centavos", [r for r in moved if r["move"] <= -DROP])


if __name__ == "__main__":
    main()
