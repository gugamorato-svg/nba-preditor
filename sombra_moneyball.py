"""Sombra da fórmula com preço de jogadores (P3 de estudos/moneyball.md), ao lado do Elo do teste em papel.

A cada captura do paper_collect.py grava a previsão da P3 para os mesmos jogos em data/sombra_moneyball.csv.
Não altera o paper_log.csv, a previsão do Elo, a regra nem a contagem do PROTOCOLO.md. Não aposta.

Pesos congelados em data/moneyball_params.json, treinados em 2023-24, 2024-25 e 2025-26.

Diferença para o estudo: o arquivo oficial de lesões sai uma vez por dia, então ao vivo vale a lista da ESPN no
momento da captura, e o relatório oficial só completa quem não está nela.

Uso:  python sombra_moneyball.py            placar da sombra contra o Elo e o mercado
      python sombra_moneyball.py --congelar treina e grava os pesos (só se o arquivo ainda não existir)
"""
import argparse
import csv
import hashlib
import json
import os
import time
import urllib.request
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from estudos import moneyball as mb
from evaluate import bootstrap_ci, fmt_ci, mean, simulate_bets
from injuries import CURRENT_JSON
from nba_common import DATA, NICKNAME_TO_TEAM, TEAMS, parse_utc, read_csv, read_games

PARAMS = os.path.join(DATA, "moneyball_params.json")
SHADOW_CSV = os.path.join(DATA, "sombra_moneyball.csv")
COLUMNS = ["captured_utc", "game_id", "minutes_before", "home", "away", "p_sombra", "p_elo", "mid_home", "ask_home",
           "ask_away", "player", "inj_effect", "ridge", "lesoes", "box_ate", "versao"]
ESPN_CHANCE = {"Out": "Out", "Suspension": "Out", "Doubtful": "Doubtful", "Questionable": "Questionable",
               "Day-To-Day": "Questionable", "Probable": "Probable"}
TRAIN = (2023, 2024, 2025)
REFRESH_HOURS, ESPN_MAX_AGE_HOURS = 6, 2
MIN_GAMES = 1600  # PROTOCOLO.md


def freeze():
    if os.path.exists(PARAMS):
        raise SystemExit(f"{PARAMS} já existe: os pesos da sombra são congelados (PROTOCOLO.md)")
    from sklearn.linear_model import LogisticRegression
    t, columns = mb.build_table(), mb.VARIANTS["P3"]
    train = t[t.season.isin(TRAIN)]
    mu, sd = train[columns].mean(), train[columns].std()
    fit = LogisticRegression(C=1e3, max_iter=500).fit((train[columns] - mu) / sd, train.y)
    body = {"columns": columns, "mean": mu.round(8).tolist(), "std": sd.round(8).tolist(),
            "coef": fit.coef_[0].round(8).tolist(), "intercept": round(float(fit.intercept_[0]), 8),
            "train_seasons": list(TRAIN), "n_train": len(train),
            "regras": {"meia_vida_jogos": mb.HALF_LIFE_GAMES, "previo_min": mb.PRIOR_MIN, "reposicao": mb.REPLACEMENT,
                       "teto_min": mb.MAX_MIN, "chance": mb.PLAY_PROB, "espn": ESPN_CHANCE,
                       "ridge": [mb.RIDGE_HALF_LIFE_DAYS, mb.RIDGE_LAMBDA]}}
    body["version"] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:10]
    with open(PARAMS, "w", encoding="utf-8") as handle:
        json.dump(body, handle, indent=2, ensure_ascii=False)
    print("pesos congelados:", body["version"], dict(zip(columns, fit.coef_[0].round(3).tolist())))


def predict(table, params):
    x = (table[params["columns"]].to_numpy(float) - params["mean"]) / params["std"]
    return 1 / (1 + np.exp(-(params["intercept"] + x @ np.array(params["coef"]))))


def refresh_data():
    """Baixa os arquivos da temporada atual se tiverem mais de 6 h. Se falhar, fica o que já existe."""
    mb.download(refresh=False)
    for name, remote in (("player_box_2027.parquet", "espn_nba_player_boxscores/player_box_2027.parquet"),
                         ("injury_2027.parquet", "nba_stats_injury_report/injury_report_2027.parquet")):
        path = os.path.join(mb.FOLDER, name)
        if time.time() - os.path.getmtime(path) < REFRESH_HOURS * 3600:
            continue
        try:
            with urllib.request.urlopen(mb.RELEASES + remote, timeout=60) as response:
                body = response.read()
            if body[:4] == b"PAR1" and body[-4:] == b"PAR1":  # download inteiro
                with open(path + ".novo", "wb") as handle:
                    handle.write(body)
                os.replace(path + ".novo", path)
        except OSError:
            pass


def espn_now(now):
    """{time: {jogador: status}} da lista atual da ESPN, ou {} se ela não foi lida nas últimas 2 h."""
    try:
        with open(CURRENT_JSON, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    if (now - parse_utc(data["captured_utc"])).total_seconds() > ESPN_MAX_AGE_HOURS * 3600:
        return {}
    out = {}
    for r in data["rows"]:
        team = r["team"] if r["team"] in TEAMS else NICKNAME_TO_TEAM.get(r["team"].replace("Los Angeles ", ""))
        if team and r["status"] in ESPN_CHANCE:
            out.setdefault(team, {})[mb.norm_name(r["player"])] = ESPN_CHANCE[r["status"]]
    return out


def add_espn(reports, espn, games):
    """Coloca a lista da ESPN como a última versão conhecida do relatório de cada jogo."""
    for g in games:
        et = pd.Timestamp(g["start_utc"]).tz_convert("America/New_York")
        when = np.datetime64((et - pd.Timedelta(minutes=mb.INJURY_LEAD_MIN)).tz_localize(None), "s")
        for team in (g["home"], g["away"]):
            now = espn.get(team, {})
            old = reports.get((team, et.date()), (np.array([], "datetime64[s]"), np.array([], object), np.array([], object)))
            keep = old[0] <= when
            reports[(team, et.date())] = (np.append(old[0][keep], np.full(len(now), when)),
                                          np.append(old[1][keep], np.array(list(now), object)),
                                          np.append(old[2][keep], np.array(list(now.values()), object)))
    return reports


def live_table(games, wanted, now):
    boxes = mb.load_boxes()
    espn = espn_now(now)
    reports = add_espn(mb.load_injuries(first=2027), espn, [g for g in games if g["game_id"] in wanted])
    t = mb.feature_table(games, mb.player_features(games, boxes, reports, wanted))
    return t, "espn+oficial" if espn else "so oficial", str(boxes.t.max())[:10]


def capture(paper_rows, now=None):
    now = now or datetime.now(timezone.utc)
    if not paper_rows:
        return "sombra moneyball: nenhum jogo para prever"
    with open(PARAMS, encoding="utf-8") as handle:
        params = json.load(handle)
    refresh_data()
    wanted = {r["game_id"] for r in paper_rows}
    t, source, last_box = live_table(read_games(), wanted, now)
    p = dict(zip(t.game_id, predict(t, params)))
    info = t.set_index("game_id")
    rows = [{"captured_utc": r["captured_utc"], "game_id": r["game_id"], "minutes_before": r["minutes_before"],
             "home": r["home"], "away": r["away"], "p_sombra": round(float(p[r["game_id"]]), 4), "p_elo": r["p_model"],
             "mid_home": r["mid_home"], "ask_home": r["ask_home"], "ask_away": r["ask_away"],
             **{c: round(float(info.at[r["game_id"], c]), 3) for c in ("player", "inj_effect", "ridge")},
             "lesoes": source, "box_ate": last_box, "versao": params["version"]}
            for r in paper_rows if r["game_id"] in p]
    new_file = not os.path.exists(SHADOW_CSV)
    with open(SHADOW_CSV, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        if new_file:
            writer.writeheader()
        writer.writerows(rows)
    return f"sombra moneyball: {len(rows)} jogos ({source}, box score até {last_box}, versão {params['version']})"


def settled(rows, games):
    """Última captura de cada jogo com 30+ min de antecedência, ask dos dois lados e resultado conhecido."""
    results = {g["game_id"]: g for g in games if g["home_pts"] is not None}
    best = {}
    for r in rows:
        minutes = float(r["minutes_before"])
        if r["game_id"] in results and minutes >= 30 and r["ask_home"] and r["ask_away"] and r["mid_home"]:
            if r["game_id"] not in best or minutes < float(best[r["game_id"]]["minutes_before"]):
                best[r["game_id"]] = r
    return [{"y": int(results[k]["home_pts"] > results[k]["away_pts"]), "sombra": float(r["p_sombra"]),
             "elo": float(r["p_elo"]), "p_market": float(r["mid_home"])} for k, r in best.items()]


def scoreboard():
    if not os.path.exists(SHADOW_CSV):
        print("ainda não há captura da sombra")
        return
    log = read_csv(SHADOW_CSV)
    rows = settled(log, read_games())
    print(f"sombra moneyball: {len(rows)} jogos encerrados de {MIN_GAMES}; versões {sorted({r['versao'] for r in log})}")
    if len(rows) < 2:
        return
    y = np.array([r["y"] for r in rows], float)
    loss = {k: mb.losses(np.array([r[k] for r in rows]), y) for k in ("sombra", "elo", "p_market")}
    print("log loss: " + "  ".join(f"{n} {loss[k].mean():.4f}" for k, n in (("sombra", "sombra"), ("elo", "Elo"),
                                                                            ("p_market", "mercado"))))
    for other, name in (("elo", "Elo"), ("p_market", "mercado")):
        diff = list(loss["sombra"] - loss[other])
        print(f"sombra − {name}: {fmt_ci(mean(diff), *bootstrap_ci(diff, mean))}")
    for key, name in (("sombra", "sombra"), ("elo", "Elo")):
        bets = simulate_bets(rows, key, 0.03)
        if len(bets) > 1:
            print(f"regra de 3 pontos com {name}: {len(bets)} apostas, ROI "
                  f"{fmt_ci(mean(bets), *bootstrap_ci(bets, mean), pct=True)}")
    if len(rows) < MIN_GAMES:
        print("Ainda sem veredito: a decisão é uma só, no fim da amostra (PROTOCOLO.md).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--congelar", action="store_true")
    if parser.parse_args().congelar:
        freeze()
    else:
        scoreboard()


if __name__ == "__main__":
    main()
