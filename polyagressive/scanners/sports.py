"""Zebras de esporte: o azarão que o Kalshi vende mais barato do que as casas (sem margem) acham justo.

Só mercados de vencedor (jogo, luta, partida) antes de começar — ao vivo, o preço do time perdendo nos minutos
finais costuma ficar caro demais ("it ain't over till it's over"), o oposto do que eu quero. Para cada evento eu
acho o jogo na ESPN (e na The Odds API, se houver chave), tiro a margem das odds e comparo com o ask de cada lado:
- SIM no azarão, ou
- NÃO no favorito (paga se o azarão vencer ou, no futebol, se empatar).
Vira candidato o lado com preço até `max_underdog_price` e referência − preço − taxa ≥ `min_edge_vs_ref`.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

from polyagressive import config
from polyagressive.apis import sports as sp
from polyagressive.catalog import Catalog
from polyagressive.models import Market
from polyagressive.scanners.base import Candidate, ScanResult, in_zone
from polyagressive.util import norm_name, parse_ts


def _tokens(s: str) -> list[str]:
    return norm_name(s).split()


def name_matches(kalshi_name: str, team: dict) -> bool:
    """'Chicago C' ~ 'Chicago Cubs'; 'Atlanta' ~ location; 'NO' ~ abreviação; 'Chicago WS' ~ 'White Sox'."""
    k = norm_name(kalshi_name)
    if not k:
        return False
    cands = [norm_name(team.get(x, "")) for x in ("name", "location", "short", "abbr")]
    if k in cands or k == norm_name(team.get("abbr", "")):
        return True
    kt = k.split()
    for c in cands:
        ct = c.split()
        if not ct:
            continue
        if " ".join(ct[: len(kt)]) == k:
            return True
        # prefixo por palavra: 'chicago c' → 'chicago cubs'
        if len(kt) <= len(ct) and all(ct[i].startswith(kt[i]) for i in range(len(kt))):
            return True
        # iniciais depois da cidade: 'chicago ws' → 'chicago white sox'
        if len(kt) == 2 and ct and ct[0] == kt[0] and "".join(w[0] for w in ct[1:]) == kt[1]:
            return True
    return False


def match_event(markets: list[Market], espn_events: list[dict]) -> dict | None:
    """Acho o jogo da ESPN em que os dois times do evento do Kalshi aparecem."""
    names = [m.yes_sub_title for m in markets if norm_name(m.yes_sub_title) not in ("tie", "draw")]
    if len(names) < 2:
        return None
    for e in espn_events:
        teams = e.get("teams") or []
        if all(any(name_matches(n, t) for t in teams) for n in names):
            return e
    return None


def team_for(m: Market, event: dict) -> dict | None:
    for t in event.get("teams") or []:
        if name_matches(m.yes_sub_title, t):
            return t
    return None


class SportsScanner:
    name = "sports"

    def run(self, cat: Catalog, now: dt.datetime) -> ScanResult:
        s = config.load().scanners.sports
        res = ScanResult(self.name)
        horizon = now + dt.timedelta(hours=float(s.max_hours_ahead))
        series = list(sp.LEAGUES)
        marks = ",".join("?" * len(series))
        ms = cat.open_markets(f"series_ticker IN ({marks}) AND occurrence IS NOT NULL", tuple(series))
        events: dict[str, list[Market]] = defaultdict(list)
        for m in ms:
            start = m.occurrence
            if start is None or start <= now + dt.timedelta(minutes=10) or start > horizon:
                continue
            events[m.event_ticker].append(m)
        res.stats["eventos"] = len(events)
        fetched: dict[tuple[str, dt.date], list[dict]] = {}
        odds_cache: dict[str, list[dict]] = {}
        matched = 0
        for ev_t, group in events.items():
            league = sp.LEAGUES.get(group[0].series_ticker)
            if not league:
                continue
            path, odds_key = league
            start = group[0].occurrence
            espn: list[dict] = []
            if s.get("use_espn", True):
                for day in {start.date(), (start - dt.timedelta(hours=12)).date()}:
                    key = (path, day)
                    if key not in fetched:
                        try:
                            fetched[key] = sp.espn_events(path, day)
                        except Exception as exc:
                            fetched[key] = []
                            res.errors.append(f"ESPN {path} {day}: {exc}")
                    espn += fetched[key]
            e = match_event(group, espn)
            refs: dict[str, float] = {}   # ticker → prob de referência do SIM daquele mercado
            sources = []
            if e:
                probs = sp.espn_probs(e)
                if probs:
                    for m in group:
                        if norm_name(m.yes_sub_title) in ("tie", "draw"):
                            if "DRAW" in probs:
                                refs[m.ticker] = probs["DRAW"]
                            continue
                        t = team_for(m, e)
                        if t and t["abbr"] in probs:
                            refs[m.ticker] = probs[t["abbr"]]
                    if refs:
                        sources.append(f"ESPN/{e.get('provider') or 'casa'}")
            if odds_key and s.get("use_odds_api", True):
                if odds_key not in odds_cache:
                    try:
                        odds_cache[odds_key] = sp.odds_api(odds_key)
                    except Exception as exc:
                        odds_cache[odds_key] = []
                        res.errors.append(f"The Odds API {odds_key}: {exc}")
                cons = self._consensus_for(group, odds_cache[odds_key])
                if cons:
                    for tk, p in cons.items():
                        refs[tk] = (refs[tk] + p) / 2 if tk in refs else p
                    sources.append("consenso The Odds API")
            if not refs:
                continue
            matched += 1
            self._candidates(group, refs, " + ".join(sources), now, s, res)
        res.stats["casados"] = matched
        res.candidates.sort(key=lambda c: -(c.edge_ref or 0))
        return res

    def _consensus_for(self, group: list[Market], odds_events: list[dict]) -> dict[str, float]:
        start = group[0].occurrence
        for ev in odds_events:
            t0 = sp.start_of(ev)
            if t0 is None or start is None or abs((t0 - start).total_seconds()) > 12 * 3600:
                continue
            teams = [{"name": ev.get("home_team", ""), "abbr": ""}, {"name": ev.get("away_team", ""), "abbr": ""}]
            names = [m.yes_sub_title for m in group if norm_name(m.yes_sub_title) not in ("tie", "draw")]
            if not all(any(name_matches(n, t) for t in teams) for n in names):
                continue
            cons = sp.consensus(ev)
            out = {}
            for m in group:
                if norm_name(m.yes_sub_title) in ("tie", "draw"):
                    if "draw" in cons:
                        out[m.ticker] = cons["draw"]
                    continue
                for t in teams:
                    if name_matches(m.yes_sub_title, t) and norm_name(t["name"]) in cons:
                        out[m.ticker] = cons[norm_name(t["name"])]
            return out
        return {}

    def _candidates(self, group: list[Market], refs: dict[str, float], source: str, now, s, res: ScanResult) -> None:
        max_dog = float(s.max_underdog_price)
        min_edge = float(s.min_edge_vs_ref)
        for m in group:
            p_yes = refs.get(m.ticker)
            if p_yes is None:
                continue
            for side, p in (("yes", p_yes), ("no", 1 - p_yes)):
                ask = in_zone(m, side, now)
                if ask is None or ask > max_dog:
                    continue
                c = Candidate(m, side, self.name, ask, ref_prob=p, ref_source=source)
                if (c.edge_ref or 0) < min_edge:
                    continue
                who = m.yes_sub_title if side == "yes" else f"não-{m.yes_sub_title}"
                c.reason = (f"zebra: {who} a {ask * 100:.0f}¢ no Kalshi vs {p:.0%} nas casas sem margem ({source}); "
                            f"começa {m.occurrence:%d/%m %H:%M} UTC")
                c.details = {"start": m.occurrence.isoformat() if m.occurrence else None}
                res.candidates.append(c)
