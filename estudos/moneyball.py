"""Precificação de jogadores (moneyball) e variantes de fórmula. Regras em estudos/moneyball.md.

Uso:  python estudos/moneyball.py            (usa o cache; monta as features em ~1 min)
      python estudos/moneyball.py --baixar   (baixa de novo a temporada atual)

Precisa de numpy, pandas, pyarrow e scikit-learn (só este estudo; o resto do projeto é stdlib).
"""
import argparse
import os
import sys
import unicodedata
import urllib.request
from collections import defaultdict, deque

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from model import load_params, walk_forward  # noqa: E402
from nba_common import CACHE, MARKET_CSV, PAPER_CSV, TEAMS, game_day, index_by_pair, match_game, read_csv, read_games  # noqa: E402

FOLDER = os.path.join(CACHE, "players")
RELEASES = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
FIRST_TEST, TRAIN_SEASONS = 2021, 3
HALF_LIFE_GAMES, PRIOR_MIN, REPLACEMENT = 40.0, 400.0, -2.5
PM_PRIOR_MIN, MAX_MIN, INJURY_LEAD_MIN = 3000.0, 40.0, 90
RIDGE_HALF_LIFE_DAYS, RIDGE_LAMBDA = 60.0, 7.7
PLAY_PROB = {"Out": 0.0, "Doubtful": 0.05, "Questionable": 0.5, "Probable": 0.9, "Available": 0.9}
# Estimated RAPTOR só de box score (ataque + defesa), Neil Paine: por 100 posses, mais minutos por jogo.
STATS = ["pts", "tsa", "ast", "tov", "orb", "drb", "stl", "blk", "pf"]
COEF = np.array([0.695515 + 0.03021, -0.593825 - 0.03421, 0.447521 + 0.012358, -0.754827 - 0.285614,
                 0.497774 - 0.068515, -0.112898 + 0.238577, 0.42115 + 1.371489, -0.186495 + 0.609386,
                 -0.098824 + 0.004516])
INTERCEPT, COEF_MPG = -4.716102 - 4.045701, 0.045769 + 0.026576


def download(refresh):
    os.makedirs(FOLDER, exist_ok=True)
    wanted = [(f"player_box_{y}.parquet", f"espn_nba_player_boxscores/player_box_{y}.parquet") for y in range(2018, 2028)]
    wanted += [(f"injury_{y}.parquet", f"nba_stats_injury_report/injury_report_{y}.parquet") for y in range(2019, 2028)]
    for name, remote in wanted:
        path = os.path.join(FOLDER, name)
        if not os.path.exists(path) or (refresh and "2027" in name):
            urllib.request.urlretrieve(RELEASES + remote, path)


def norm_name(text):
    """'Porter Jr., Michael' e 'Michael Porter Jr.' viram a mesma chave."""
    if "," in text:
        last, first = text.split(",", 1)
        text = f"{first} {last}"
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    words = "".join(c if c.isalnum() or c == " " else "" for c in text.replace("-", " ")).split()
    return " ".join(w for w in words if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def load_boxes():
    cols = ["game_id", "season_type", "game_date_time", "athlete_id", "athlete_display_name", "team_display_name",
            "home_away", "minutes", "plus_minus", "points", "field_goals_attempted", "free_throws_attempted", "assists",
            "turnovers", "offensive_rebounds", "defensive_rebounds", "steals", "blocks", "fouls", "team_score",
            "opponent_team_display_name"]
    frames = [pd.read_parquet(os.path.join(FOLDER, f"player_box_{y}.parquet"), columns=cols) for y in range(2018, 2028)]
    d = pd.concat(frames, ignore_index=True)
    d = d[d.season_type.isin([2, 3, 5]) & d.team_display_name.isin(TEAMS) & (d.minutes > 0)].copy()
    d["plus_minus"] = pd.to_numeric(d.plus_minus, errors="coerce").fillna(0.0)
    d["t"] = pd.to_datetime(d.game_date_time, utc=True)
    d = d.rename(columns={"points": "pts", "assists": "ast", "turnovers": "tov", "offensive_rebounds": "orb",
                          "defensive_rebounds": "drb", "steals": "stl", "blocks": "blk", "fouls": "pf"})
    d["tsa"] = d.field_goals_attempted + 0.44 * d.free_throws_attempted
    d[STATS] = d[STATS].astype(float).fillna(0.0)
    team = d.groupby(["game_id", "team_display_name"]).agg(tsa=("tsa", "sum"), orb=("orb", "sum"), tov=("tov", "sum"),
                                                           mins=("minutes", "sum"))
    poss = (team.tsa - team.orb + team.tov).groupby("game_id").mean()
    d["poss"] = d.game_id.map(poss) * d.minutes / (d.game_id.map(team.mins.groupby("game_id").mean()) / 5)
    return d.sort_values(["t", "game_id"])


def load_injuries(first=2019):
    """(time, data do jogo) -> lista de (horário ET, nome, status) em ordem de horário."""
    frames = [pd.read_parquet(os.path.join(FOLDER, f"injury_{y}.parquet"),
                              columns=["report_datetime", "game_date", "team", "report_player_name", "current_status"])
              for y in range(first, 2028)]
    d = pd.concat(frames, ignore_index=True).dropna(subset=["report_player_name", "current_status", "team"])
    names = {n: norm_name(n) for n in d.report_player_name.unique()}
    d["name"] = d.report_player_name.map(names)
    reports = {}
    for key, g in d.sort_values("report_datetime").groupby(["team", "game_date"]):
        reports[key] = (g.report_datetime.to_numpy("datetime64[s]"), g["name"].to_numpy(), g.current_status.to_numpy())
    return reports


class Player:
    __slots__ = ("name", "sums", "mins", "games", "poss", "pm", "recent", "team")

    def __init__(self, name):
        self.name, self.team = name, None
        self.sums, self.mins, self.games, self.poss, self.pm = np.zeros(len(STATS)), 0.0, 0.0, 0.0, 0.0
        self.recent = deque(maxlen=5)

    def price(self):
        raw = INTERCEPT + COEF_MPG * self.mins / self.games + float(COEF @ (self.sums * 100 / max(self.poss, 1.0)))
        return (self.mins * raw + PRIOR_MIN * REPLACEMENT) / (self.mins + PRIOR_MIN)

    def pm_rate(self):
        return self.mins * (self.pm * 100 / max(self.poss, 1.0)) / (self.mins + PM_PRIOR_MIN)

    def expected_minutes(self):
        return 0.6 * float(np.mean(self.recent)) + 0.4 * self.mins / self.games

    def add(self, row_stats, minutes, poss, pm, team):
        decay = 0.5 ** (1 / HALF_LIFE_GAMES)
        self.sums = self.sums * decay + row_stats
        self.mins, self.games = self.mins * decay + minutes, self.games * decay + 1
        self.poss, self.pm = self.poss * decay + poss, self.pm * decay + pm
        self.recent.append(minutes)
        self.team = team


def team_value(rows):
    """rows = [(minutos esperados x chance, preço, +/-)] -> (valor, +/-) em pontos por 100 posses, 240 minutos."""
    minutes = np.array([r[0] for r in rows])
    if minutes.sum() <= 0:
        return 5 * REPLACEMENT, 0.0
    for _ in range(4):  # distribui os minutos que faltam (ou sobram), com teto por jogador
        minutes = np.minimum(minutes * 240 / minutes.sum(), MAX_MIN)
    missing = max(0.0, 240 - minutes.sum())
    value = float(minutes @ np.array([r[1] for r in rows])) + missing * REPLACEMENT
    return value / 48, float(minutes @ np.array([r[2] for r in rows])) / 48


def player_features(games, boxes, reports, wanted=None):
    """Features de elenco por jogo. `wanted` limita os jogos calculados (a sombra ao vivo só quer os próximos)."""
    by_game = {gid: g for gid, g in boxes.groupby("game_id", sort=False)}
    first = boxes.drop_duplicates("game_id")
    pairs = index_by_pair(games)
    targets = {}   # game_id da ESPN -> jogo do projeto
    for r in first.itertuples():
        game = match_game(pairs, r.team_display_name, r.opponent_team_display_name, r.t.to_pydatetime())
        if game and r.season_type == 2:
            targets[r.game_id] = game
    schedule = [(r.t, r.game_id, None) for r in first.itertuples()]
    done = {g["game_id"] for g in targets.values()}
    schedule += [(pd.Timestamp(g["start_utc"]), None, g) for g in games
                 if g["game_id"] not in done and g["home_pts"] is None]
    schedule.sort(key=lambda x: (x[0], str(x[1])))

    players, team_log = {}, defaultdict(lambda: deque(maxlen=5))
    roster = defaultdict(dict)      # time -> {jogador: nº do último jogo do time em que entrou}
    count = defaultdict(int)
    out, pending, names_seen = {}, [], [0, 0]

    def flush(day):
        """Só libera resultados de dias anteriores (nunca o do mesmo dia)."""
        while pending and pending[0][0] < day:
            _, box = pending.pop(0)
            for team, g in box.groupby("team_display_name", sort=False):
                count[team] += 1
                stats = g[STATS].to_numpy()
                ids = g.athlete_id.to_numpy()
                team_log[team].append(set(ids))
                for k, pid in enumerate(ids):
                    p = players.get(pid)
                    if p is None:
                        p = players[pid] = Player(norm_name(g.athlete_display_name.iat[k]))
                    if p.team and p.team != team:
                        roster[p.team].pop(pid, None)
                    p.add(stats[k], g.minutes.iat[k], g.poss.iat[k], g.plus_minus.iat[k], team)
                    roster[team][pid] = count[team]

    def side(team, start):
        log = team_log[team]
        active = {pid: players[pid] for pid, n in roster[team].items() if count[team] - n < 40}
        status = {}
        et = start.tz_convert("America/New_York")
        rep = reports.get((team, et.date()))
        if rep is not None:
            cutoff = np.datetime64((et - pd.Timedelta(minutes=INJURY_LEAD_MIN)).tz_localize(None), "s")
            for when, name, value in zip(*rep):
                if when > cutoff:
                    break
                status[name] = value
        known = {p.name for p in active.values()}
        names_seen[0] += sum(1 for n in status if n in known)
        names_seen[1] += len(status)
        base, injured, lost = [], [], 0.0
        for pid, p in active.items():
            share = sum(1 for s in log if pid in s) / max(len(log), 1)
            minutes, price, pm = p.expected_minutes(), p.price(), p.pm_rate()
            chance = PLAY_PROB.get(status.get(p.name), share)
            base.append((minutes * share, price, pm))
            injured.append((minutes * chance, price, pm))
            lost += minutes * max(0.0, share - chance)
        return team_value(base) + team_value(injured) + (lost,)

    for start, gid, future in schedule:
        day = game_day(start)
        flush(day)
        game = future if gid is None else targets.get(gid)
        if game is not None and (wanted is None or game["game_id"] in wanted) and all(count[t] >= 5 for t in (game["home"], game["away"])):
            h, a = side(game["home"], start), side(game["away"], start)
            out[game["game_id"]] = {"player": h[0] - a[0], "player_inj": h[2] - a[2], "pm_inj": h[3] - a[3],
                                    "lost": h[4] - a[4]}
        if gid is not None:
            pending.append((day, by_game[gid]))
    print(f"jogadores: {len(players)} | jogos com preço de elenco: {len(out)} | nomes do relatório de lesões que são do "
          f"elenco recente: {names_seen[0] / max(names_seen[1], 1):.1%}")
    return out


def ridge_ratings(games):
    """Rating de margem por ridge com peso recente, refeito a cada dia só com dias anteriores."""
    teams = {t: i for i, t in enumerate(TEAMS)}
    rows = [(game_day(g["start_utc"]).toordinal(), teams[g["home"]], teams[g["away"]],
             None if g["home_pts"] is None else g["home_pts"] - g["away_pts"], g["game_id"]) for g in games]
    played = [r for r in rows if r[3] is not None]
    days = np.array([r[0] for r in played])
    x = np.zeros((len(played), 31))
    for k, r in enumerate(played):
        x[k, r[1]], x[k, r[2]], x[k, 30] = 1, -1, 1
    y = np.array([r[3] for r in played], float)
    penalty = np.diag([RIDGE_LAMBDA] * 30 + [1e-6])
    out, cache = {}, {}
    for day, h, a, _, gid in rows:
        if day not in cache:
            n = int(np.searchsorted(days, day))
            lo = int(np.searchsorted(days, day - 420))
            if n - lo < 60:
                cache[day] = None
            else:
                w = 0.5 ** ((day - days[lo:n]) / RIDGE_HALF_LIFE_DAYS)
                xw = x[lo:n] * w[:, None]
                cache[day] = np.linalg.solve(xw.T @ x[lo:n] + penalty, xw.T @ y[lo:n])
        beta = cache[day]
        if beta is not None:
            out[gid] = float(beta[h] - beta[a])
    return out


def build_table():
    games = read_games()
    t = feature_table(games, player_features(games, load_boxes(), load_injuries()))
    return t.dropna(subset=["y"]).reset_index(drop=True)


def feature_table(games, players):
    """Uma linha por jogo com features de elenco; `y` fica vazio nos jogos ainda não disputados."""
    ridge = ridge_ratings(games)
    params = load_params()
    elo = {g["game_id"]: p for g, p in walk_forward(games, params)[0]}
    no_b2b = {g["game_id"]: p for g, p in walk_forward(games, dict(params, b2b=0.0))[0]}
    last, rows = {}, []
    for g in games:
        day = game_day(g["start_utc"])
        flags = {t: float(t in last and (day - last[t]).days == 1) for t in (g["home"], g["away"])}
        last[g["home"]] = last[g["away"]] = day
        if g["game_id"] not in players or g["game_id"] not in ridge:
            continue
        p = no_b2b[g["game_id"]]
        rows.append({"game_id": g["game_id"], "season": g["season"],
                     "y": np.nan if g["home_pts"] is None else float(g["home_pts"] > g["away_pts"]),
                     "p_elo": elo[g["game_id"]], "z_elo": np.log(p / (1 - p)), "ridge": ridge[g["game_id"]],
                     "b2b_h": flags[g["home"]], "b2b_a": flags[g["away"]], **players[g["game_id"]]})
    t = pd.DataFrame(rows)
    t["inj_effect"] = t.player_inj - t.player
    return t


B2B = ["b2b_h", "b2b_a"]
VARIANTS = {
    "V1": ["z_elo"] + B2B,
    "V2": ["ridge"] + B2B,
    "V3": ["z_elo", "ridge"] + B2B,
    "C1": ["z_elo", "ridge", "lost"] + B2B,
    "P1": ["player"] + B2B,
    "P2": ["player_inj"] + B2B,
    "P3": ["z_elo", "ridge", "player", "inj_effect"] + B2B,
    "P4": ["z_elo", "ridge", "player", "inj_effect", "pm_inj"] + B2B,
}


def predict_walk_forward(t, columns):
    from sklearn.linear_model import LogisticRegression  # só o treino precisa do scikit-learn
    p = np.full(len(t), np.nan)
    last = None
    for season in range(FIRST_TEST, int(t.season.max()) + 1):
        train = t[(t.season < season) & (t.season >= season - TRAIN_SEASONS)]
        test = t.season == season
        mu, sd = train[columns].mean(), train[columns].std().replace(0, 1)
        fit = LogisticRegression(C=1e3, max_iter=500).fit((train[columns] - mu) / sd, train.y)
        p[test.to_numpy()] = fit.predict_proba((t.loc[test, columns] - mu) / sd)[:, 1]
        last = dict(zip(columns, fit.coef_[0].round(3)))
    return p, last


def losses(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def paired(diff, seed=42, reps=2000):
    rng = np.random.default_rng(seed)
    boots = diff[rng.integers(0, len(diff), (reps, len(diff)))].mean(axis=1)
    return diff.mean(), np.percentile(boots, 2.5), np.percentile(boots, 97.5), diff.mean() / boots.std()


def show(label, diff):
    m, lo, hi, z = paired(np.asarray(diff))
    return f"{label}{m * 1000:+6.2f} [{lo * 1000:+6.2f};{hi * 1000:+6.2f}] z {z:+5.2f}"


def market_prices():
    prices = {m["game_id"]: float(m["p_home"]) for m in read_csv(MARKET_CSV) if m["game_id"]}
    best = {}
    for r in read_csv(PAPER_CSV):
        minutes = float(r["minutes_before"])
        if r["mid_home"] and 30 <= minutes <= 90 and r["game_id"] not in prices:
            if r["game_id"] not in best or minutes < best[r["game_id"]][0]:
                best[r["game_id"]] = (minutes, float(r["mid_home"]))
    return {**prices, **{k: v[1] for k, v in best.items()}}


def main():
    from sklearn.linear_model import LogisticRegression
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baixar", action="store_true")
    download(parser.parse_args().baixar)
    t = build_table()
    y_all = t.y.to_numpy()
    preds, coefs = {"V0": t.p_elo.to_numpy()}, {}
    for name, columns in VARIANTS.items():
        preds[name], coefs[name] = predict_walk_forward(t, columns)
    test = (t.season >= FIRST_TEST).to_numpy()
    hold = (t.season >= 2025).to_numpy()
    loss = {k: losses(p, y_all) for k, p in preds.items()}
    print(f"\navaliação: {test.sum()} jogos de {FIRST_TEST}-{FIRST_TEST + 1 - 2000} até hoje | 2025-26 + 2026-27: {hold.sum()}")
    print("diferença contra a V0 em milésimos de log loss (negativo = melhor)\n")
    approved = []
    for name in preds:
        line = f"{name}  LL {loss[name][test].mean():.4f}  acerto {np.mean((preds[name][test] > .5) == (y_all[test] > .5)):.1%}"
        if name != "V0":
            d, h = (loss[name] - loss["V0"])[test], (loss[name] - loss["V0"])[hold]
            m, _, _, z = paired(d)
            ok = z < -3 and h.mean() < 0
            approved += [name] if ok else []
            line += " | " + show("tudo ", d) + " | " + show("2025-27 ", h) + (" -> PASSA" if ok else " -> não passa")
        print(line)
    print("\n" + show("P3 contra C1 (preço vale mais que contar minutos?)  tudo ", (loss["P3"] - loss["C1"])[test]))
    print(show("                                                    2025-27 ", (loss["P3"] - loss["C1"])[hold]))
    print("\npor temporada, diferença contra a V0 (milésimos):")
    for s in range(FIRST_TEST, int(t.season.max()) + 1):
        k = (t.season == s).to_numpy()
        print(f"  {s}-{s + 1 - 2000} n={k.sum():4d} V0 {loss['V0'][k].mean():.4f} | " +
              "  ".join(f"{n} {(loss[n] - loss['V0'])[k].mean() * 1000:+.1f}" for n in VARIANTS))
    print("\npesos da última temporada (features padronizadas): P3", coefs["P3"], "\n  P4", coefs["P4"])

    best = min(approved or VARIANTS, key=lambda n: loss[n][test].mean())
    prices = market_prices()
    m = t.assign(p=preds[best], price=t.game_id.map(prices)).dropna(subset=["price"])
    m = m[m.season >= 2025]
    y, price = m.y.to_numpy(), m.price.clip(.01, .99).to_numpy()
    lm, lp = losses(price, y), losses(m.p.to_numpy(), y)
    print(f"\n== Contra a Polymarket ({best}{'' if approved else ', nenhuma aprovada: só descritivo'}), {len(m)} jogos ==")
    print(f"log loss: mercado {lm.mean():.4f} | {best} {lp.mean():.4f} | Elo atual {losses(m.p_elo.to_numpy(), y).mean():.4f}")
    print(show(f"{best} − mercado ", lp - lm))
    logit = lambda q: np.log(q / (1 - q))  # noqa: E731
    x = np.column_stack([logit(price), logit(m.p.to_numpy())])
    tr, te = (m.season == 2025).to_numpy(), (m.season == 2026).to_numpy()
    fit = LogisticRegression(C=1e3).fit(x[tr], y[tr])
    print(f"mistura ajustada em 2025-26: peso do preço {fit.coef_[0][0]:.2f}, do modelo {fit.coef_[0][1]:+.2f}")
    lb = losses(fit.predict_proba(x[te])[:, 1], y[te])
    print(show(f"mistura − mercado em 2026-27 (n={te.sum()}) ", lb - lm[te]))
    t.assign(**{f"p_{k}": v for k, v in preds.items()}).to_parquet(os.path.join(FOLDER, "moneyball_tabela.parquet"))


if __name__ == "__main__":
    main()
