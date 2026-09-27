"""Preenchimento simulado das minhas ordens limitadas (maker) contra os negócios públicos do Kalshi.

Uma ordem de compra do SIM a L fica no book de bids do SIM. Ela é executada quando um taker vende SIM (no Kalshi
isso aparece como negócio com taker_side = "no") a L ou abaixo:
- negócio abaixo de L → o fluxo atravessou o meu preço, então eu teria sido executado primeiro;
- negócio exatamente em L → consome primeiro a fila que já estava na minha frente quando coloquei a ordem;
- ask do meu lado chegando a L ou abaixo → alguém ofertou no meu preço, o que casaria comigo na hora.
O espelho vale para ordens de NÃO (hit por taker_side = "yes", preço do NÃO = 1 − preço do SIM).

Execução a L como maker; taxa maker só nas séries que cobram. O progresso de cada ordem (até onde já conferi os
negócios e quanto da fila sobrou) fica em data/, fora do ledger, para não virar commit a cada heartbeat.
"""
from __future__ import annotations

import json
import logging
import math

from polyagressive import config, fees
from polyagressive.apis import kalshi
from polyagressive.config import paths
from polyagressive.paper.ledger import Ledger, Order
from polyagressive.util import cents, iso, parse_ts, utcnow

log = logging.getLogger(__name__)
PROGRESS = "orders_progress.json"


def _progress_path():
    return paths.data / PROGRESS


def load_progress() -> dict:
    try:
        return json.loads(_progress_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_progress(data: dict) -> None:
    paths.ensure()
    _progress_path().write_text(json.dumps(data, indent=1), encoding="utf-8")


def _side_price(trade: dict, side: str) -> float | None:
    yes = kalshi.num(trade.get("yes_price_dollars"))
    if yes is None:
        return None
    return yes if side == "yes" else round(1 - yes, 4)


def fillable(order: Order, trades: list[dict], queue_ahead: float, fill_at_touch: bool = True) -> tuple[float, float]:
    """Quanto dos negócios (depois do último check) teria executado a minha ordem; devolvo (volume, fila restante)."""
    hitter = "no" if order.side == "yes" else "yes"  # quem vende o meu lado aparece comprando o outro
    through = at = 0.0
    for t in trades:
        if t.get("taker_side") != hitter:
            continue
        px = _side_price(t, order.side)
        qty = kalshi.num(t.get("count_fp")) or 0.0
        if px is None or qty <= 0:
            continue
        if px < order.limit - 1e-9:
            through += qty
        elif abs(px - order.limit) < 1e-9:
            at += qty
    used = min(queue_ahead, at)
    available = through + ((at - used) if fill_at_touch else 0.0)
    return available, queue_ahead - used


def process_orders(ledger: Ledger | None = None, heartbeat: int | None = None) -> list[str]:
    """Confiro todas as ordens pendentes: executo o que o fluxo público permitiria e expiro o que venceu."""
    ledger = ledger or Ledger()
    state = ledger.state()
    if not state.orders:
        return []
    cfg = config.load()
    touch = bool(cfg.orders.get("fill_at_touch", True))
    progress = load_progress()
    now = utcnow()
    tickers = sorted({o.ticker for o in state.orders.values()})
    raws = {r["ticker"]: r for r in kalshi.markets_by_tickers(tickers)}
    out: list[str] = []
    for o in list(state.orders.values()):
        raw = raws.get(o.ticker)
        status = (raw or {}).get("status", "").lower()
        prog = progress.get(o.order_id) or {"checked_at": o.placed_at, "queue_ahead": o.queue_ahead}
        exp = parse_ts(o.expires)
        if raw is None or status not in ("active", "open"):
            ledger.append({"type": "order", "action": "expire", "order_id": o.order_id, "ticker": o.ticker,
                           "reason": f"mercado {status or 'sumiu'}", "heartbeat": heartbeat})
            progress.pop(o.order_id, None)
            out.append(f"Ordem {o.order_id} expirada: mercado {status or 'sumiu'} ({o.question[:60]})")
            continue
        since = parse_ts(prog.get("checked_at")) or parse_ts(o.placed_at) or now
        try:
            trades = [t for t in kalshi.trades(o.ticker, min_ts=int(since.timestamp()), max_pages=5)
                      if (parse_ts(t.get("created_time")) or now) > since]
        except Exception as exc:
            log.warning("negócios de %s: %s", o.ticker, exc)
            trades = []
        available, queue_left = fillable(o, trades, float(prog.get("queue_ahead", o.queue_ahead)), touch)
        ask_key = "yes_ask_dollars" if o.side == "yes" else "no_ask_dollars"
        ask = kalshi.num(raw.get(ask_key))
        crossed = ask is not None and 0 < ask <= o.limit + 1e-9
        qty = o.remaining if crossed else min(o.remaining, math.floor(available * 100) / 100)
        if qty >= 0.01:
            fee = fees.order_fee(qty, o.limit, o.fee_multiplier, "maker", o.maker_fees)
            ledger.append({
                "type": "fill", "side": "BUY", "order_id": o.order_id, "token_id": o.token_id, "ticker": o.ticker,
                "event_ticker": o.event_ticker, "category": o.category, "question": o.question, "outcome": o.outcome,
                "side_outcome": o.side, "resolves_at": o.resolves_at, "strategy": o.strategy, "shares": round(qty, 2),
                "price": o.limit, "fee": fee, "usd": round(qty * o.limit + fee, 4), "role": "maker",
                "prob_raw": o.prob_raw, "prob_used": o.prob_used, "market_price": o.market_price, "thesis": o.thesis,
                "heartbeat": heartbeat, "source": "ordem", "fill_reason": "ask cruzou o limite" if crossed else f"{available:g} contratos no fluxo",
            })
            out.append(f"Ordem {o.order_id} executada: {qty:g} {o.side.upper()} a {cents(o.limit)} em '{o.question[:70]}'"
                       + (" (ask cruzou)" if crossed else ""))
        if o.remaining - qty > 0.009 and exp and now >= exp:
            ledger.append({"type": "order", "action": "expire", "order_id": o.order_id, "ticker": o.ticker,
                           "reason": "validade", "heartbeat": heartbeat})
            progress.pop(o.order_id, None)
            out.append(f"Ordem {o.order_id} expirou sem completar ({o.filled + qty:g}/{o.shares:g})")
            continue
        progress[o.order_id] = {"checked_at": iso(now), "queue_ahead": queue_left}
    live = {oid for oid in ledger.state().orders}
    save_progress({k: v for k, v in progress.items() if k in live})
    return out
