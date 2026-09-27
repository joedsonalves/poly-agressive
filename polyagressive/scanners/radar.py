"""O radar junta os scanners, atualiza o preço dos melhores candidatos e monta a fila de pesquisa do agente.

Ordem de prioridade:
1. prova dura (a observação/fonte já decidiu e o preço ainda não) — é o big shot mais barato de achar;
2. referência independente discordando do preço (esporte, clima, macro Brasil) — pelo retorno esperado;
3. descoberta (movers, mercados novos, faixa disputada) — pela chance de a pesquisa mudar a probabilidade.
Pesos por categoria (`radar.weights`), um item por evento, teto por categoria e carência de pesquisa recente.
"""
from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field

from polyagressive import config, lab
from polyagressive.catalog import Catalog
from polyagressive.paper.ledger import LedgerState
from polyagressive.scanners.base import Candidate, ScanResult, in_zone
from polyagressive.scanners.discovery import DiscoveryScanner
from polyagressive.scanners.macro_br import MacroBrScanner
from polyagressive.scanners.sports import SportsScanner
from polyagressive.scanners.weather import WeatherScanner
from polyagressive.util import parse_ts

log = logging.getLogger(__name__)


@dataclass
class RadarReport:
    queue: list[Candidate] = field(default_factory=list)
    results: list[ScanResult] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


def scanners() -> list:
    cfg = config.load().scanners
    out = []
    for cls in (WeatherScanner, SportsScanner, MacroBrScanner, DiscoveryScanner):
        if cfg.get(cls.name, {}).get("enabled", True):
            out.append(cls())
    return out


def recent_research(now: dt.datetime) -> dict[str, tuple[dt.datetime, float | None]]:
    """evento → (quando foi a última estimativa, preço do mercado naquela hora)."""
    out: dict[str, tuple[dt.datetime, float | None]] = {}
    for r in lab.rows():
        if r.get("type") != "forecast":
            continue
        ts = parse_ts(r.get("ts"))
        if ts is None:
            continue
        key = r.get("event_ticker") or r.get("ticker")
        prev = out.get(key)
        if prev is None or ts > prev[0]:
            out[key] = (ts, r.get("market_price"))
    return out


# Quanto eu confio na referência de cada scanner (casas afiadas > Focus > meu modelo simples de clima).
RELIABILITY = {"sports": 1.0, "macro_br": 0.85, "weather": 0.6, "discovery": 1.0}


def longshot_penalty(price: float) -> float:
    """Contrato barato no Kalshi perde muito em média (viés favorito-zebra): só sobe na fila com motivo forte."""
    if price < 0.10:
        return 0.35
    if price < 0.15:
        return 0.7
    return 1.0


def score(c: Candidate) -> float:
    w = float(config.load().radar.weights.get(c.market.category, config.load().radar.weights.get("other", 0.7)))
    if c.ref_prob is not None:
        cost = c.price + c.fee
        ev = min(c.ref_prob / cost - 1 if cost > 0 else 0.0, 2.5)
        if c.evidence == "hard":
            return w * (3.0 + max(ev, 0.0))
        return w * RELIABILITY.get(c.strategy, 0.8) * longshot_penalty(c.price) * (0.5 + max(ev, 0.0))
    return w * longshot_penalty(c.price) * c.score


def interleave(queue: list[Candidate]) -> list[Candidate]:
    """Prova dura primeiro; depois uma rodada por categoria (na ordem do melhor score de cada uma), para o topo da
    fila — o que o agente pesquisa a fundo — não ficar todo numa categoria só."""
    hard = [c for c in queue if c.evidence == "hard"]
    rest = [c for c in queue if c.evidence != "hard"]
    groups: dict[str, list[Candidate]] = {}
    for c in rest:
        groups.setdefault(c.market.category, []).append(c)
    order = sorted(groups, key=lambda k: -groups[k][0].score)
    out = list(hard)
    while any(groups.values()):
        for k in order:
            if groups[k]:
                out.append(groups[k].pop(0))
    return out


def run(cat: Catalog, now: dt.datetime, state: LedgerState | None = None) -> RadarReport:
    cfg = config.load()
    rep = RadarReport()
    excluded = set(cfg.radar.exclude_categories)
    cands: list[Candidate] = []
    for sc in scanners():
        try:
            r = sc.run(cat, now)
        except Exception as exc:  # um scanner quebrado não derruba o radar
            log.exception("scanner %s falhou", sc.name)
            r = ScanResult(sc.name, errors=[f"{type(exc).__name__}: {exc}"])
        rep.results.append(r)
        cands += [c for c in r.candidates if c.market.category not in excluded]
    held = set()
    if state is not None:
        held = {p.ticker for p in state.positions.values()} | {o.ticker for o in state.orders.values()}
    cands = [c for c in cands if c.market.ticker not in held]
    for c in cands:
        c.score = score(c)
    cands.sort(key=lambda c: -c.score)

    # Preço fresco para os melhores antes da decisão final (o catálogo completo pode ter até algumas horas).
    top = cands[: int(cfg.catalog.max_markets_refresh)]
    try:
        cat.refresh_tickers([c.market.ticker for c in top])
    except Exception as exc:
        log.warning("refresh do radar: %s", exc)
    fresh: list[Candidate] = []
    for c in top:
        m = cat.get(c.market.ticker) or c.market
        c.market = m
        if c.details.get("maker"):
            fresh.append(c)
            continue
        ask = in_zone(m, c.side, now, hard=c.evidence == "hard")
        if ask is None:
            continue
        c.price = ask
        c.score = score(c)
        fresh.append(c)
    fresh.sort(key=lambda c: -c.score)

    recent = recent_research(now)
    cool = dt.timedelta(hours=float(cfg.radar.research_cooldown_hours))
    cap = int(cfg.radar.per_category_cap)
    seen_events: set[str] = set()
    per_cat: dict[str, int] = {}
    skipped_recent = 0
    for c in fresh:
        ev = c.market.event_ticker or c.market.ticker
        if ev in seen_events:
            continue
        last = recent.get(ev)
        if last and now - last[0] < cool and c.evidence != "hard":
            then = last[1]
            mid = c.market.mid(c.side)
            if then is None or mid is None or abs(mid - then) < 0.03:
                skipped_recent += 1
                continue
        if per_cat.get(c.market.category, 0) >= cap:
            continue
        seen_events.add(ev)
        per_cat[c.market.category] = per_cat.get(c.market.category, 0) + 1
        rep.queue.append(c)
        if len(rep.queue) >= int(cfg.radar.queue_size):
            break
    rep.queue = interleave(rep.queue)
    rep.stats = {"candidatos": len(cands), "frescos": len(fresh), "fila": len(rep.queue),
                 "pesquisados_recentemente": skipped_recent, "por_categoria": per_cat}
    return rep
