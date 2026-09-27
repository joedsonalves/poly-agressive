"""Motor determinístico do heartbeat (não gasta token):
catálogo → liquidação → ordens limitadas → marcação → saídas automáticas → laboratório → radar → pontos de atenção.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field

from polyagressive import config, lab, risk
from polyagressive.catalog import Catalog
from polyagressive.config import paths
from polyagressive.fees import fee_per_contract
from polyagressive.paper.broker import PaperBroker
from polyagressive.paper.ledger import Ledger
from polyagressive.paper.orders import process_orders
from polyagressive.paper.settle import settle_resolved
from polyagressive.portfolio import Summary, bid_marks, position_marks, summarize
from polyagressive.scanners import radar
from polyagressive.state import load_state, save_state
from polyagressive.util import hours_until, iso, parse_ts, utcnow

log = logging.getLogger(__name__)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0)


@dataclass
class HeartbeatReport:
    heartbeat: int
    started: dt.datetime
    catalog: dict = field(default_factory=dict)
    settlements: list[str] = field(default_factory=list)
    order_events: list[str] = field(default_factory=list)
    exits: list[str] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)
    attention: list[str] = field(default_factory=list)
    radar: radar.RadarReport | None = None
    summary: Summary | None = None
    marks: dict = field(default_factory=dict)
    lab: dict = field(default_factory=dict)
    breaker: str | None = None
    stake: float = 0.0
    seconds: float = 0.0

    @property
    def eventful(self) -> bool:
        return bool(self.settlements or self.order_events or self.exits)


def sweep_running() -> bool:
    lock = paths.data / "sweep.lock"
    return lock.exists() and utcnow().timestamp() - lock.stat().st_mtime < 30 * 60


def spawn_background_sweep() -> None:
    """Disparo a varredura completa num processo separado para não travar o heartbeat."""
    exe = sys.executable
    pyw = exe.replace("python.exe", "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    subprocess.Popen([exe, "-m", "polyagressive", "catalog", "--full"], cwd=paths.root,
                     creationflags=NO_WINDOW | DETACHED, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


def run_engine(execute: bool = True, with_radar: bool = True) -> HeartbeatReport:
    paths.ensure()
    cfg = config.load()
    st = load_state()
    hb = int(st.get("heartbeat", 0)) + 1
    rep = HeartbeatReport(heartbeat=hb, started=utcnow())
    ledger = Ledger()
    ledger.ensure_init()
    broker = PaperBroker(ledger)
    cat = Catalog()
    try:
        # 1) Catálogo: varredura completa só se vazio (bloqueia) ou vencida (em segundo plano).
        try:
            if cat.is_empty():
                rep.catalog["completa"] = cat.full_sweep()
            elif cat.full_sweep_due() and not sweep_running():
                spawn_background_sweep()
                rep.catalog["completa"] = "disparada em segundo plano"
            rep.catalog["prioritárias"] = cat.refresh_series_markets(cat.priority_series())
            state = ledger.state()
            mine = {p.ticker for p in state.positions.values()} | {o.ticker for o in state.orders.values()}
            if mine:
                rep.catalog["minhas"] = cat.refresh_tickers(sorted(mine))
            rep.catalog["abertos"] = cat.count_open()
        except Exception as exc:
            rep.alerts.append(f"catálogo: {exc}")

        # 2) Liquidação e 3) ordens limitadas (preenchimento simulado e validade).
        if execute:
            try:
                rep.settlements = settle_resolved(ledger, heartbeat=hb)
            except Exception as exc:
                rep.alerts.append(f"liquidação: {exc}")
            try:
                rep.order_events = process_orders(ledger, heartbeat=hb)
            except Exception as exc:
                rep.alerts.append(f"ordens: {exc}")

        # 4) Marcação, pico do patrimônio e disjuntor.
        state = ledger.state()
        try:
            rep.marks = position_marks(state)
            cat.add_marks(rep.marks)
        except Exception as exc:
            rep.alerts.append(f"marcação: {exc}")
        eq = risk.equity_of(state, bid_marks(rep.marks))
        risk.update_peak(eq)
        rep.breaker = risk.breaker(eq)
        if rep.breaker:
            rep.alerts.append(rep.breaker)

        # 5) Saídas automáticas: realizo quando o mercado passou a pagar mais do que eu acho que vale.
        if execute:
            _auto_exits(rep, broker, cat, state, cfg, hb)

        # 6) Laboratório: anexo o resultado dos mercados que liquidaram.
        try:
            rep.lab = lab.resolve()
        except Exception as exc:
            rep.alerts.append(f"laboratório: {exc}")

        # 7) Radar de big shots.
        state = ledger.state()
        if with_radar:
            try:
                rep.radar = radar.run(cat, utcnow(), state)
            except Exception as exc:
                log.exception("radar falhou")
                rep.alerts.append(f"radar: {exc}")

        rep.marks = position_marks(state) if state.positions else {}
        rep.summary = summarize(state, rep.marks)
        rep.stake = risk.stake_usd(risk.exposure(state, bid_marks(rep.marks)))
        rep.attention = _attention(state, rep.marks, utcnow())
    finally:
        cat.close()
    rep.seconds = round((utcnow() - rep.started).total_seconds(), 1)
    save_state(heartbeat=hb, last_engine=iso(), equity=round(rep.summary.equity, 2))
    return rep


def _auto_exits(rep: HeartbeatReport, broker: PaperBroker, cat: Catalog, state, cfg, hb: int) -> None:
    margin = float(cfg.risk.get("exit_margin", 0.05))
    for pos in list(state.positions.values()):
        if pos.prob_used is None:
            continue
        bid = (rep.marks.get(pos.token_id) or (None, None))[0]
        m = cat.get(pos.ticker)
        if bid is None or m is None or not m.is_open:
            continue
        net = bid - fee_per_contract(bid, m.fee_multiplier)
        if net > pos.prob_used + margin:
            res = broker.sell(m, pos.side, reason=f"realizo: bid líquido {net:.0%} passou da minha prob {pos.prob_used:.0%} + margem",
                              heartbeat=hb, source="motor")
            (rep.exits if res.ok else rep.alerts).append(res.message)


def _attention(state, marks, now) -> list[str]:
    """Posições e ordens que o agente precisa olhar neste heartbeat."""
    out = []
    for p in state.positions.values():
        bid = (marks.get(p.token_id) or (None, None))[0]
        h = hours_until(parse_ts(p.resolves_at), now)
        tag = f"[{p.strategy}] `{p.ticker}` {p.side.upper()}"
        if bid is not None and p.entry_price:
            if bid >= p.entry_price + 0.15:
                out.append(f"{p.question[:80]} {tag}: subiu de {p.entry_price * 100:.0f}¢ para {bid * 100:.0f}¢ — a tese já foi precificada? realizar parte?")
            elif bid <= p.entry_price - 0.12:
                out.append(f"{p.question[:80]} {tag}: caiu de {p.entry_price * 100:.0f}¢ para {bid * 100:.0f}¢ — a tese quebrou ou o mercado está errado?")
        if h is not None and 0 < h < 12:
            out.append(f"{p.question[:80]} {tag}: resolve em {h:.1f} h — alguma informação nova antes do fim?")
    for o in state.orders.values():
        h = hours_until(parse_ts(o.expires), now)
        if h is not None and h < 3:
            out.append(f"Ordem {o.order_id} ({o.question[:70]}, {o.side.upper()} a {o.limit * 100:.0f}¢) expira em {h:.1f} h — renovar, ajustar ou deixar morrer?")
    return out
