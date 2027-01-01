"""O preço da Polymarket anda na direção do modelo até o jogo? Regras em estudos/preco_anda.md.

Uso:  python estudos/preco_anda.py        fórmula com preço dos jogadores; até 400 jogos mostra só a contagem
      python estudos/preco_anda.py --elo  refaz o estudo do Elo, já decidido, com os dados até 01/01/2027
"""
import argparse
import os
import random
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evaluate import EDGE_THRESHOLD, mean, percentile  # noqa: E402
from nba_common import DATA, PAPER_CSV, parse_utc, read_csv, taker_cost  # noqa: E402

SHADOW_CSV = os.path.join(DATA, "sombra_moneyball.csv")
VERSION = "f897d71971"                          # pesos congelados da sombra
BEGIN = parse_utc("2027-01-02T00:00:00+00:00")  # só vale preço inicial capturado depois do registro
ELO_END = parse_utc("2027-01-01T16:06:00+00:00")
MIN_GAMES, MIN_Z, REPS = 400, 3.0, 5000
FINAL = (30, 90)                                # minutos antes do jogo: vale a última captura
OPENINGS = {"12 h": (480, 960, 720), "24 h": (1080, 1800, 1440), "4 h": (180, 300, 240)}
MAIN = "12 h"


def pairs(rows, key, opening, now, begin=None):
    """Um registro por jogo já iniciado: captura inicial mais próxima do alvo e última captura de 30 a 90 min antes."""
    low, high, target = opening
    first, last, minutes = {}, {}, lambda r: float(r["minutes_before"])
    for r in rows:
        if not (r["mid_home"] and r["ask_home"] and r["ask_away"] and r[key]):
            continue
        game = r["game_id"]
        if low <= minutes(r) <= high and (begin is None or parse_utc(r["captured_utc"]) >= begin):
            if game not in first or abs(minutes(r) - target) < abs(minutes(first[game]) - target):
                first[game] = r
        if FINAL[0] <= minutes(r) <= FINAL[1] and (game not in last or minutes(r) < minutes(last[game])):
            last[game] = r
    out = []
    for game in first.keys() & last.keys():
        a, b = first[game], last[game]
        start = parse_utc(b["captured_utc"]) + timedelta(minutes=minutes(b))
        if start >= now:
            continue
        p0, p1, model = float(a["mid_home"]), float(b["mid_home"]), float(a[key])
        edge = {"home": model - taker_cost(float(a["ask_home"])), "away": 1 - model - taker_cost(float(a["ask_away"]))}
        side = max(edge, key=edge.get)
        final = p1 if side == "home" else 1 - p1
        out.append({"game_id": game, "start": start, "day": (start - timedelta(hours=8)).date(), "gap": model - p0,
                    "move": (p1 - p0) * ((model > p0) - (model < p0)),
                    "net": final - taker_cost(float(a[f"ask_{side}"])) if edge[side] >= EDGE_THRESHOLD else None})
    return sorted(out, key=lambda r: (r["start"], r["game_id"]))


def by_day(rows, key, seed=42):
    """Média, IC95 e z. O bootstrap sorteia dias inteiros: jogos do mesmo dia não são independentes."""
    days = defaultdict(list)
    for r in rows:
        days[r["day"]].append(r[key])
    groups = [(sum(v), len(v)) for v in days.values()]
    rng, draws = random.Random(seed), []
    for _ in range(REPS):
        sample = rng.choices(groups, k=len(groups))
        draws.append(sum(s for s, _ in sample) / sum(n for _, n in sample))
    center, average = mean([r[key] for r in rows]), mean(draws)
    error = mean([(d - average) ** 2 for d in draws]) ** 0.5
    draws.sort()
    return center, percentile(draws, 0.025), percentile(draws, 0.975), center / error if error else 0.0


def halves(rows):
    days = sorted({r["day"] for r in rows})
    early = set(days[:len(days) // 2])
    return [r for r in rows if r["day"] in early], [r for r in rows if r["day"] not in early]


def verdict(rows):
    """(antecipa o preço?, vale dinheiro?) pelas regras de estudos/preco_anda.md."""
    center, _, _, z = by_day(rows, "move")
    same_sign = all(half and mean([r["move"] for r in half]) > 0 for half in halves(rows))
    ahead = center > 0 and z >= MIN_Z and same_sign
    bets = [r for r in rows if r["net"] is not None]
    return ahead, ahead and len(bets) >= 30 and by_day(bets, "net")[1] > 0


def line(label, rows, key):
    if len({r["day"] for r in rows}) < 2:
        return f"{label}: {len(rows)} jogos, sem conta possível"
    center, low, high, z = by_day(rows, key)
    return f"{label}: {len(rows)} jogos, {100 * center:+.2f} centavo (IC95 {100 * low:+.2f} a {100 * high:+.2f}; z {z:+.2f})"


def report(rows, others):
    print(line("principal, 12 h antes", rows, "move"))
    for name, half in zip(("1ª metade", "2ª metade"), halves(rows)):
        print(line(f"  {name}", half, "move"))
    for gap in (0.03, 0.10):
        print(line(f"  discordância de {gap:.0%} ou mais", [r for r in rows if abs(r["gap"]) >= gap], "move"))
    for name, other in others.items():
        print(line(f"  começando {name} antes", other, "move"))
    print(line("valor final menos custo, regra de 3 pontos", [r for r in rows if r["net"] is not None], "net"))
    ahead, money = verdict(rows)
    print(f"antecipa o preço: {'SIM' if ahead else 'NÃO'}   vale dinheiro: {'SIM' if money else 'NÃO'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--elo", action="store_true")
    if parser.parse_args().elo:
        log = [r for r in read_csv(PAPER_CSV) if parse_utc(r["captured_utc"]) <= ELO_END]
        sets = {name: pairs(log, "p_model", opening, ELO_END) for name, opening in OPENINGS.items()}
        report(sets.pop(MAIN), sets)
        return
    now = datetime.now(timezone.utc)
    log = [r for r in read_csv(SHADOW_CSV) if r["versao"] == VERSION] if os.path.exists(SHADOW_CSV) else []
    sets = {name: pairs(log, "p_sombra", opening, now, BEGIN) for name, opening in OPENINGS.items()}
    rows = sets.pop(MAIN)[:MIN_GAMES]
    if len(rows) < MIN_GAMES:
        print(f"{len(rows)} de {MIN_GAMES} jogos. Sem resultado parcial: a decisão é uma só (estudos/preco_anda.md).")
        return
    report(rows, {name: [r for r in other if r["start"] <= rows[-1]["start"]] for name, other in sets.items()})


if __name__ == "__main__":
    main()
