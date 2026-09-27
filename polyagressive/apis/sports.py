"""Esportes: placar/odds da ESPN (sem chave) e consenso de casas da The Odds API (com chave, orçamento diário).

As probabilidades de referência saem das odds SEM a margem da casa. Eu tiro a margem pelo método da potência
(p_i^k somando 1), que corrige o viés favorito-zebra das próprias casas melhor que a normalização simples — a zebra
fica um pouco mais barata, que é exatamente o erro que eu não quero cometer.
"""
from __future__ import annotations

import datetime as dt
import json
import time

from polyagressive import envfile, http
from polyagressive.config import paths
from polyagressive.util import norm_name, parse_ts, utcnow

ESPN = "https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard"

# Série de vencedor do Kalshi → (liga na ESPN, esporte na The Odds API).
LEAGUES: dict[str, tuple[str, str | None]] = {
    "KXNFLGAME": ("football/nfl", "americanfootball_nfl"),
    "KXNCAAFGAME": ("football/college-football", "americanfootball_ncaaf"),
    "KXCFLGAME": ("football/cfl", "americanfootball_cfl"),
    "KXMLBGAME": ("baseball/mlb", "baseball_mlb"),
    "KXNBAGAME": ("basketball/nba", "basketball_nba"),
    "KXWNBAGAME": ("basketball/wnba", "basketball_wnba"),
    "KXNHLGAME": ("hockey/nhl", "icehockey_nhl"),
    "KXMLSGAME": ("soccer/usa.1", "soccer_usa_mls"),
    "KXNWSLGAME": ("soccer/usa.nwsl", None),
    "KXEPLGAME": ("soccer/eng.1", "soccer_epl"),
    "KXLALIGAGAME": ("soccer/esp.1", "soccer_spain_la_liga"),
    "KXLALIGA2GAME": ("soccer/esp.2", "soccer_spain_segunda_division"),
    "KXSERIEAGAME": ("soccer/ita.1", "soccer_italy_serie_a"),
    "KXBUNDESLIGAGAME": ("soccer/ger.1", "soccer_germany_bundesliga"),
    "KXLIGUE1GAME": ("soccer/fra.1", "soccer_france_ligue_one"),
    "KXUCLGAME": ("soccer/uefa.champions", "soccer_uefa_champs_league"),
    "KXUELGAME": ("soccer/uefa.europa", "soccer_uefa_europa_league"),
    "KXBRASILEIROGAME": ("soccer/bra.1", "soccer_brazil_campeonato"),
    "KXBRASILEIROBGAME": ("soccer/bra.2", "soccer_brazil_serie_b"),
    "KXLIGAMXGAME": ("soccer/mex.1", "soccer_mexico_ligamx"),
    "KXUEFANLGAME": ("soccer/uefa.nations", "soccer_uefa_nations_league"),
    "KXINTLFRIENDLYGAME": ("soccer/fifa.friendly", "soccer_international_friendly"),
    "KXCONCACAFNLGAME": ("soccer/concacaf.nations.league", None),
    "KXCOPADELREYGAME": ("soccer/esp.copa_del_rey", "soccer_spain_copa_del_rey"),
    "KXUFCFIGHT": ("mma/ufc", "mma_mixed_martial_arts"),
}


def _cache(name: str, ttl: float, fn):
    folder = paths.cache / "sports"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        if time.time() - data.get("_ts", 0) < ttl:
            return data["v"]
    except (OSError, ValueError, KeyError):
        pass
    value = fn()
    f.write_text(json.dumps({"_ts": time.time(), "v": value}), encoding="utf-8")
    return value


# ---------------------------------------------------------------- odds
def american_to_prob(odds) -> float | None:
    try:
        o = float(str(odds).replace("+", ""))
    except (TypeError, ValueError):
        return None
    if o == 0:
        return None
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def decimal_to_prob(price) -> float | None:
    try:
        p = float(price)
    except (TypeError, ValueError):
        return None
    return 1 / p if p > 1 else None


def devig_power(probs: list[float]) -> list[float]:
    """Tiro a margem resolvendo Σ p_i^k = 1 (método da potência)."""
    ps = [p for p in probs if p and 0 < p < 1]
    if len(ps) != len(probs) or not ps:
        return probs
    lo, hi = 0.5, 3.0
    for _ in range(60):
        k = (lo + hi) / 2
        s = sum(p ** k for p in ps)
        if s > 1:
            lo = k
        else:
            hi = k
    k = (lo + hi) / 2
    out = [p ** k for p in ps]
    total = sum(out)
    return [p / total for p in out]


# ---------------------------------------------------------------- ESPN
def espn_events(path: str, day: dt.date) -> list[dict]:
    """Jogos de uma liga num dia, já normalizados: início, times e moneyline (americana) quando houver."""
    def fetch():
        raw = http.get(ESPN.format(path=path), params={"dates": day.strftime("%Y%m%d")}, retries=1) or {}
        out = []
        for e in raw.get("events") or []:
            comp = (e.get("competitions") or [{}])[0]
            teams = []
            for t in comp.get("competitors") or []:
                team = t.get("team") or t.get("athlete") or {}
                teams.append({
                    "home_away": t.get("homeAway"), "abbr": team.get("abbreviation") or "",
                    "name": team.get("displayName") or team.get("fullName") or "", "location": team.get("location") or "",
                    "short": team.get("shortDisplayName") or team.get("name") or "",
                })
            odds = next((o for o in comp.get("odds") or [] if isinstance(o, dict)), None) or {}
            ml = odds.get("moneyline") or {}

            def pick(side):
                v = ml.get(side) or {}
                if isinstance(v, dict):
                    c = v.get("close") or v.get("open") or {}
                    return c.get("odds") if isinstance(c, dict) else c
                return v

            out.append({
                "id": e.get("id"), "name": e.get("name"), "start": e.get("date"),
                "status": ((e.get("status") or {}).get("type") or {}).get("state"),
                "teams": teams, "provider": (odds.get("provider") or {}).get("name"),
                "ml": {"home": pick("home"), "away": pick("away"), "draw": pick("draw") or odds.get("drawOdds", {}).get("moneyLine") if isinstance(odds.get("drawOdds"), dict) else pick("draw")},
            })
        return out

    return _cache(f"espn_{path.replace('/', '_')}_{day.isoformat()}.json", 1800, fetch)


def espn_probs(event: dict) -> dict[str, float] | None:
    """{abreviação: prob sem margem} (+ 'DRAW' no futebol) a partir da moneyline da ESPN."""
    ml = event.get("ml") or {}
    teams = {t["home_away"]: t for t in event.get("teams") or []}
    if "home" not in teams or "away" not in teams:
        return None
    keys, raw = [], []
    for side in ("home", "away", "draw"):
        p = american_to_prob(ml.get(side)) if ml.get(side) not in (None, "") else None
        if p is None:
            if side == "draw":
                continue
            return None
        keys.append(teams[side]["abbr"] if side != "draw" else "DRAW")
        raw.append(p)
    return dict(zip(keys, devig_power(raw)))


# ---------------------------------------------------------------- The Odds API (com orçamento)
def _odds_usage():
    return paths.data / "oddsapi_usage.json"


def odds_api_used_today() -> int:
    try:
        u = json.loads(_odds_usage().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return int(u.get("used", 0)) if u.get("day") == utcnow().date().isoformat() else 0


def odds_api(sport_key: str, budget: int = 15) -> list[dict]:
    """Moneyline (h2h) de várias casas; 1 crédito por pedido (mercado h2h, região eu+us conta 2). Cache de 3 h."""
    key = envfile.get("ODDS_API_KEY")
    if not key:
        return []

    def fetch():
        if odds_api_used_today() >= budget:
            raise RuntimeError(f"orçamento diário da The Odds API esgotado ({budget})")
        data = http.get(f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds",
                        params={"apiKey": key, "regions": "eu,us", "markets": "h2h", "oddsFormat": "decimal"}, retries=1) or []
        paths.ensure()
        _odds_usage().write_text(json.dumps({"day": utcnow().date().isoformat(), "used": odds_api_used_today() + 2}), encoding="utf-8")
        return data

    return _cache(f"oddsapi_{sport_key}.json", 3 * 3600, fetch)


def consensus(event: dict) -> dict[str, float]:
    """{nome normalizado do time (ou 'draw'): mediana entre as casas da prob sem margem}."""
    per: dict[str, list[float]] = {}
    for b in event.get("bookmakers") or []:
        for m in b.get("markets") or []:
            if m.get("key") != "h2h":
                continue
            outs = m.get("outcomes") or []
            probs = [decimal_to_prob(o.get("price")) for o in outs]
            if any(p is None for p in probs):
                continue
            for o, p in zip(outs, devig_power(probs)):
                per.setdefault(norm_name(o.get("name") or ""), []).append(p)
    out = {}
    for k, vals in per.items():
        vals.sort()
        n = len(vals)
        out[k] = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2
    return out


def start_of(event: dict) -> dt.datetime | None:
    return parse_ts(event.get("start") or event.get("commence_time"))
