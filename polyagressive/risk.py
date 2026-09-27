"""Risco do modo agressivo: stake fixa de X% do patrimônio e limites que impedem uma sequência ruim de me quebrar.

O tamanho não depende da confiança (isso é o Poly-Predictor com Kelly): aqui cada big shot leva a mesma fração do
patrimônio, então o patrimônio cresce ou encolhe junto com a assertividade medida.
"""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass, field

from polyagressive import config
from polyagressive.paper.ledger import LedgerState
from polyagressive.state import load_state, save_state
from polyagressive.util import iso, parse_ts, utcnow


@dataclass
class Exposure:
    equity: float
    cash: float
    free_cash: float
    positions_cost: float
    reserved: float
    by_event: dict[str, int] = field(default_factory=dict)          # posições + ordens pendentes por evento
    by_category: dict[str, float] = field(default_factory=dict)     # custo aberto + reservas por categoria

    @property
    def committed(self) -> float:
        return self.positions_cost + self.reserved


def equity_of(state: LedgerState, bids: dict[str, float] | None = None) -> float:
    """Patrimônio = caixa + posições marcadas no bid (no custo, se não houver bid)."""
    bids = bids or {}
    value = 0.0
    for p in state.positions.values():
        b = bids.get(p.token_id)
        value += p.shares * b if b is not None else p.cost
    return state.cash + value


def exposure(state: LedgerState, bids: dict[str, float] | None = None) -> Exposure:
    by_event: dict[str, int] = {}
    by_cat: dict[str, float] = {}
    for p in state.positions.values():
        if p.event_ticker:
            by_event[p.event_ticker] = by_event.get(p.event_ticker, 0) + 1
        by_cat[p.category] = by_cat.get(p.category, 0.0) + p.cost
    for o in state.orders.values():
        if o.event_ticker:
            by_event[o.event_ticker] = by_event.get(o.event_ticker, 0) + 1
        by_cat[o.category] = by_cat.get(o.category, 0.0) + o.reserve
    return Exposure(
        equity=equity_of(state, bids), cash=state.cash, free_cash=state.free_cash, positions_cost=state.open_cost,
        reserved=state.reserved, by_event=by_event, by_category=by_cat,
    )


def stake_usd(exp: Exposure) -> float:
    s = config.load().stake
    return round(float(s.pct) * exp.equity, 2)


def current_heartbeat() -> int | None:
    """O runner exporta o número do heartbeat para o agente; fora dele eu uso o último registrado."""
    env = os.environ.get("POLYAGRESSIVE_HB")
    if env and env.isdigit():
        return int(env)
    hb = load_state().get("heartbeat")
    return int(hb) if hb else None


# ---------------------------------------------------------------- disjuntor de drawdown
def update_peak(equity: float) -> float:
    st = load_state()
    peak = float(st.get("peak_equity") or 0.0)
    if equity > peak:
        save_state(peak_equity=round(equity, 2), peak_at=iso())
        return equity
    return peak


def breaker(equity: float) -> str | None:
    """Motivo do bloqueio se o patrimônio caiu mais que `risk.drawdown_pause_pct` do pico (None se liberado)."""
    dd = float(config.load().risk.get("drawdown_pause_pct", 0.5))
    if dd <= 0:
        return None
    peak = float(load_state().get("peak_equity") or 0.0)
    if peak > 0 and equity < (1 - dd) * peak:
        return (f"disjuntor: patrimônio ${equity:,.2f} caiu mais de {dd:.0%} do pico ${peak:,.2f} — "
                "entradas novas suspensas até eu rodar `pa breaker reset`")
    return None


def reset_breaker(equity: float) -> None:
    save_state(peak_equity=round(equity, 2), peak_at=iso(), breaker_reset_at=iso())


# ---------------------------------------------------------------- checagem de entrada
def check_entry(state: LedgerState, exp: Exposure, *, ticker: str, event_ticker: str, category: str, usd_amount: float,
                events: list[dict] | None = None, heartbeat: int | None = None, hard: bool = False) -> str | None:
    """Devolvo o motivo da recusa (None = pode entrar)."""
    r = config.load().risk
    why = breaker(exp.equity)
    if why:
        return why
    if usd_amount > exp.free_cash + 1e-9:
        return f"caixa livre ${exp.free_cash:,.2f} não cobre ${usd_amount:,.2f}"
    if exp.committed + usd_amount > float(r.max_total_exposure_pct) * exp.equity + 1e-9:
        return (f"exposição total passaria de {float(r.max_total_exposure_pct):.0%} do patrimônio "
                f"(${exp.committed:,.2f} + ${usd_amount:,.2f} de ${exp.equity:,.2f})")
    cat_now = exp.by_category.get(category, 0.0)
    if cat_now + usd_amount > float(r.max_category_pct) * exp.equity + 1e-9:
        return f"categoria {category} passaria de {float(r.max_category_pct):.0%} do patrimônio (já tem ${cat_now:,.2f})"
    held_same = any(p.ticker == ticker for p in state.positions.values()) or any(o.ticker == ticker for o in state.orders.values())
    if event_ticker and exp.by_event.get(event_ticker, 0) >= int(r.max_positions_per_event) and not held_same:
        return f"já tenho {exp.by_event[event_ticker]} posição(ões)/ordem(ns) no evento {event_ticker}"
    events = events if events is not None else []
    if heartbeat is not None:
        new = sum(1 for e in events if e.get("heartbeat") == heartbeat and (
            (e.get("type") == "fill" and e.get("side") == "BUY") or (e.get("type") == "order" and e.get("action") == "place")))
        if new >= int(r.max_new_positions_per_heartbeat):
            return f"teto de {r.max_new_positions_per_heartbeat} entradas neste heartbeat atingido"
    cool = float(r.get("reentry_cooldown_hours", 0))
    if cool > 0 and not hard:
        since = utcnow() - dt.timedelta(hours=cool)
        for e in reversed(events):
            if e.get("type") == "fill" and e.get("side") == "SELL" and e.get("ticker") == ticker:
                when = parse_ts(e.get("ts"))
                if when and when >= since:
                    return f"saí deste mercado há menos de {cool:g} h (carência de reentrada)"
                break
    return None
