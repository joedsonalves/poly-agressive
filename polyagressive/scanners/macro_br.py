"""Macro Brasil: Copom, IPCA, PIB, desemprego, CAGED, Ibovespa e dólar — o que eu posso operar de verdade pela Clear.

Referências com modelo (v1):
- Copom (KXCBDECISIONBRAZIL): Focus para a Selic depois da reunião (média, desvio) contra a Selic atual (SGS 432),
  discretizado em passos de 25 bp. A referência mais afiada são as opções de Copom da B3 — o agente confere no
  painel público.
- IPCA em 12 meses (KXBRAZILINF-…): os 11 meses já publicados (SGS 433) compostos com o Focus do mês de
  referência (mediana, desvio) → P(IPCA 12m > strike).
O resto da categoria entra na fila pela descoberta (o peso da categoria já o coloca na frente).

Esses mercados são finos (spread largo, volume quase zero): o candidato sai marcado como "maker" e a ação certa é
uma ordem limitada no preço em que o edge fecha, não comprar o ask.
"""
from __future__ import annotations

import datetime as dt
import math
import re
from collections import defaultdict

from polyagressive import config, fees
from polyagressive.apis import bcb
from polyagressive.catalog import Catalog
from polyagressive.models import Market
from polyagressive.scanners.base import Candidate, ScanResult, max_days_for
from polyagressive.scanners.weather import event_date, norm_cdf

COPOM_BINS = {  # opção do Kalshi → (limite inferior, superior) da variação em pontos percentuais
    "HOLD": (-0.125, 0.125), "C25": (-0.375, -0.125), "C25P": (-9.0, -0.375), "H25": (0.125, 0.375), "H25P": (0.375, 9.0),
}
MONTH_RE = re.compile(r"-(\d{2})([A-Z]{3})-")
MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def copom_probs(current: float, mean: float, sd: float) -> dict[str, float]:
    sd = max(sd, 0.08)
    out = {}
    for opt, (lo, hi) in COPOM_BINS.items():
        out[opt] = norm_cdf((current + hi - mean) / sd) - norm_cdf((current + lo - mean) / sd)
    total = sum(out.values())
    return {k: v / total for k, v in out.items()}


def ipca_yoy_prob(prior11: list[float], med: float, sd: float, strike: float) -> float:
    """P(IPCA 12 meses > strike) com os 11 meses já publicados (em %) e o mês de referência ~ N(med, sd)."""
    acc = math.prod(1 + x / 100 for x in prior11)
    thr = ((1 + strike / 100) / acc - 1) * 100
    return 1 - norm_cdf((thr - med) / max(sd, 0.05))


class MacroBrScanner:
    name = "macro_br"

    def run(self, cat: Catalog, now: dt.datetime) -> ScanResult:
        s = config.load().scanners.macro_br
        res = ScanResult(self.name)
        ms = cat.open_markets("category='macro_br'")
        by_event: dict[str, list[Market]] = defaultdict(list)
        for m in ms:
            by_event[m.event_ticker].append(m)
        res.stats["eventos"] = len(by_event)
        refs: dict[str, tuple[float, str]] = {}
        for ev, group in by_event.items():
            try:
                if group[0].series_ticker == "KXCBDECISIONBRAZIL":
                    refs.update(self._copom(ev, group))
                elif group[0].series_ticker == "KXBRAZILINF":
                    refs.update(self._ipca(ev, group))
            except Exception as exc:
                res.errors.append(f"{ev}: {type(exc).__name__}: {exc}")
        res.stats["com_referencia"] = len(refs)
        b = config.load().bigshot
        min_edge = float(s.min_edge_vs_ref)
        for m in ms:
            if m.ticker not in refs:
                continue
            p_yes, src = refs[m.ticker]
            if not 0.08 <= p_yes <= 0.92:
                continue  # resultado quase certo em mercado fino: ninguém vai me vender barato, não vale a fila
            h = m.hours_to_resolution(now)
            if h is None or h < float(b.min_hours) or h > max_days_for(m) * 24:
                continue
            for side, p in (("yes", p_yes), ("no", 1 - p_yes)):
                max_p = fees.max_price_for_roi(float(b.min_roi), m.fee_multiplier)
                ask = m.ask(side)
                # Mercado fino: o ask pode estar longe; o que interessa é se existe um preço de big shot com edge.
                fair_limit = self._maker_limit(p, m, min_edge)
                if fair_limit is None or fair_limit < float(b.min_price):
                    continue
                price = ask if ask is not None and ask <= min(max_p, fair_limit) else fair_limit
                c = Candidate(m, side, self.name, price, ref_prob=p, ref_source=src, role="maker" if price != ask else "taker")
                c.details = {"maker": price != ask, "limit": fair_limit, "ask": ask, "bid": m.bid(side)}
                who = m.yes_sub_title if side == "yes" else f"NÃO {m.yes_sub_title}"
                c.reason = (f"{who}: referência {p:.0%} ({src}); " + (f"ask {ask * 100:.0f}¢" if ask else "sem ask")
                            + (f" — mercado fino: ordem limitada até {fair_limit * 100:.0f}¢" if c.details["maker"] else ""))
                res.candidates.append(c)
        res.candidates.sort(key=lambda c: -(c.edge_ref or 0))
        return res

    @staticmethod
    def _maker_limit(p: float, m: Market, min_edge: float) -> float | None:
        """Maior preço (centavo inteiro) com ROI ≥ mínimo e edge ≥ min_edge usando a referência pura."""
        b = config.load().bigshot
        best = None
        for c in range(1, 100):
            price = c / 100
            fee = fees.fee_per_contract(price, m.fee_multiplier, "maker", m.maker_fees)
            if fees.roi_if_win(price, fee) >= float(b.min_roi) and p - price - fee >= min_edge:
                best = price
        return best

    def _copom(self, event_ticker: str, group: list[Market]) -> dict[str, tuple[float, str]]:
        day = event_date(event_ticker)
        code = bcb.copom_meeting_code(day) if day else None
        if not code:
            return {}
        exp = bcb.selic_expectation(code)
        cur = bcb.current_selic()
        if not exp or cur is None:
            return {}
        probs = copom_probs(cur, float(exp["Media"]), float(exp["DesvioPadrao"]))
        src = f"Focus {exp['Data']} {code}: mediana {exp['Mediana']}, média {exp['Media']:.3f}, desvio {exp['DesvioPadrao']:.2f}; Selic {cur}"
        out = {}
        for m in group:
            opt = m.ticker.rsplit("-", 1)[-1]
            if opt in probs:
                out[m.ticker] = (probs[opt], src)
        return out

    def _ipca(self, event_ticker: str, group: list[Market]) -> dict[str, tuple[float, str]]:
        mm = MONTH_RE.search(event_ticker + "-")
        if not mm or mm.group(2) not in MONTHS:
            return {}
        year, month = 2000 + int(mm.group(1)), MONTHS[mm.group(2)]
        today = dt.date.today()
        if not -1 <= (year - today.year) * 12 + month - today.month <= 2:
            return {}  # o Focus mensal só ajuda perto do mês de referência
        ref = f"{month:02d}/{year}"
        exp = bcb.monthly_expectation("IPCA", ref)
        if not exp:
            return {}
        hist = bcb.sgs(433, 14)
        target = dt.date(year, month, 1)
        prior = [v for d, v in hist if dt.datetime.strptime(d, "%d/%m/%Y").date() < target][-11:]
        if len(prior) < 11:
            return {}
        src = f"Focus {exp['Data']} IPCA {ref}: mediana {exp['Mediana']}%, desvio {exp['DesvioPadrao']}; 11 meses do SGS"
        out = {}
        for m in group:
            if m.strike_type == "greater" and m.floor_strike is not None:
                out[m.ticker] = (ipca_yoy_prob(prior, float(exp["Mediana"]), float(exp["DesvioPadrao"]), m.floor_strike), src)
        return out
