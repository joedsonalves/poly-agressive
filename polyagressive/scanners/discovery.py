"""Descoberta: o resto do Kalshi (economia, política, entretenimento, mentions, ciência, commodities, financeiro…).

Sem modelo de referência, eu ordeno por onde a pesquisa tem mais chance de achar preço errado:
- movers: salto grande em 24 h (notícia nova que o preço exagerou ou ainda não terminou de absorver);
- mercados novos: preço inicial mal calibrado;
- faixa disputada: lado entre 15¢ e 50¢ com volume e resolução próxima (onde o viés de longshot é menor e uma
  pesquisa boa muda a probabilidade).
Esporte, clima (buckets diários) e macro Brasil com referência têm scanner próprio e ficam de fora daqui.
"""
from __future__ import annotations

import datetime as dt
import math

from polyagressive import config
from polyagressive.catalog import Catalog
from polyagressive.scanners.base import Candidate, ScanResult, in_zone

SKIP_CATEGORIES = {"sports"}


class DiscoveryScanner:
    name = "discovery"

    def run(self, cat: Catalog, now: dt.datetime) -> ScanResult:
        cfg = config.load()
        s = cfg.scanners.discovery
        excluded = set(cfg.radar.exclude_categories) | SKIP_CATEGORIES
        res = ScanResult(self.name)
        min_vol = float(cfg.bigshot.min_volume_24h)
        new_since = now - dt.timedelta(hours=float(s.new_market_hours))
        ms = cat.open_markets("volume_24h >= ? OR created_time >= ?", (min_vol, new_since.isoformat()))
        res.stats["universo"] = len(ms)
        for m in ms:
            if m.category in excluded:
                continue
            if m.category == "weather" and (m.series_ticker.startswith("KXHIGH") or m.series_ticker.startswith("KXLOW")):
                continue
            sides = [(side, ask) for side in ("yes", "no") if (ask := in_zone(m, side, now)) is not None]
            if not sides:
                continue
            side, ask = min(sides, key=lambda x: x[1])  # o lado mais barato é o "zebra"; o agente decide o lado
            move = abs((m.last_price or 0) - (m.prev_price or 0)) if m.last_price and m.prev_price else 0.0
            is_new = m.created_time is not None and m.created_time >= new_since
            h = m.hours_to_resolution(now) or 0.0
            tf = 1.0 if h <= 72 else (0.75 if h <= 7 * 24 else 0.55)
            pf = 1.0 if 0.15 <= ask <= 0.50 else (0.8 if ask > 0.50 else 0.6)
            activity = math.log10(1 + m.volume_24h)
            triggers = []
            bonus = 0.0
            if move >= float(s.min_move_24h):
                triggers.append(f"mexeu {move * 100:+.0f}¢ em 24 h")
                bonus += 2.0
            if is_new:
                triggers.append("mercado novo")
                bonus += 1.5
            if 0.15 <= ask <= 0.50 and m.volume_24h >= 10 * min_vol:
                triggers.append("faixa disputada com volume")
                bonus += 0.5
            if not triggers:
                continue
            c = Candidate(m, side, self.name, ask)
            c.score = tf * pf * (activity + bonus) / 10
            other = [f"{sd.upper()} {a * 100:.0f}¢" for sd, a in sides if sd != side]
            c.reason = (f"{', '.join(triggers)}; {side.upper()} a {ask * 100:.0f}¢" + (f" (também {other[0]})" if other else "")
                        + f", vol 24 h {m.volume_24h:,.0f}, resolve em {h:.0f} h")
            c.details = {"move": move, "new": is_new}
            res.candidates.append(c)
        res.candidates.sort(key=lambda c: -c.score)
        res.candidates = res.candidates[: int(s.top_n) * 4]
        return res
