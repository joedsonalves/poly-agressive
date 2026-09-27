"""Ledger de paper trading: log de eventos JSONL (só acrescento linhas) que eu reproduzo para obter o estado.

Eventos:
- init:   {"type": "init", "bankroll": 100}
- fill:   {"type": "fill", "side": "BUY"|"SELL", "token_id", "shares", "price", "fee", "role": "taker"|"maker", ...}
- settle: {"type": "settle", "token_id", "payout", "shares"}
- order:  {"type": "order", "action": "place"|"cancel"|"expire", "order_id", ...} — ordem limitada (maker)

O dinheiro de uma ordem limitada pendente fica reservado (não sai do caixa, mas não pode ser usado de novo).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from polyagressive import config
from polyagressive.config import paths
from polyagressive.util import iso

EPS = 1e-6


@dataclass
class Position:
    token_id: str
    ticker: str = ""
    event_ticker: str = ""
    category: str = ""
    question: str = ""
    outcome: str = ""
    side: str = ""
    strategy: str = ""
    opened_at: str = ""
    resolves_at: str | None = None
    shares: float = 0.0
    cost: float = 0.0          # custo ainda aberto (inclui taxas)
    invested: float = 0.0      # tudo que já comprei nesta posição
    fees: float = 0.0
    realized: float = 0.0      # PnL de vendas parciais
    prob_raw: float | None = None
    prob_used: float | None = None
    entry_price: float | None = None
    market_price: float | None = None  # meio do spread do lado quando entrei (referência do mercado)
    thesis: str = ""
    heartbeat: int | None = None

    @property
    def avg_cost(self) -> float:
        return self.cost / self.shares if self.shares > EPS else 0.0


@dataclass
class ClosedTrade:
    token_id: str
    ticker: str
    event_ticker: str
    category: str
    question: str
    outcome: str
    side: str
    strategy: str
    opened_at: str
    closed_at: str
    how: str                   # settle | sell
    invested: float
    pnl: float
    exit_price: float
    prob_raw: float | None
    prob_used: float | None
    entry_price: float | None
    market_price: float | None

    @property
    def roi(self) -> float:
        return self.pnl / self.invested if self.invested > EPS else 0.0


@dataclass
class Order:
    order_id: str
    token_id: str
    ticker: str = ""
    event_ticker: str = ""
    category: str = ""
    question: str = ""
    outcome: str = ""
    side: str = ""
    strategy: str = ""
    limit: float = 0.0
    shares: float = 0.0        # tamanho original
    filled: float = 0.0
    queue_ahead: float = 0.0   # contratos na minha frente no mesmo preço quando coloquei
    placed_at: str = ""
    expires: str = ""
    checked_at: str = ""
    reserve_per_share: float = 0.0  # preço limite + taxa maker estimada: o que cada contrato pendente segura do caixa
    prob_raw: float | None = None
    prob_used: float | None = None
    market_price: float | None = None
    maker_fees: bool = False
    fee_multiplier: float = 1.0
    thesis: str = ""
    heartbeat: int | None = None
    resolves_at: str | None = None

    @property
    def remaining(self) -> float:
        return max(0.0, self.shares - self.filled)

    @property
    def reserve(self) -> float:
        """Caixa reservado para o que falta preencher."""
        return self.remaining * self.reserve_per_share


@dataclass
class LedgerState:
    cash: float = 0.0
    deposits: float = 0.0
    fees: float = 0.0
    positions: dict[str, Position] = field(default_factory=dict)
    closed: list[ClosedTrade] = field(default_factory=list)
    orders: dict[str, Order] = field(default_factory=dict)       # pendentes
    order_log: list[dict] = field(default_factory=list)          # colocadas/canceladas/expiradas (histórico)
    fills: int = 0

    @property
    def realized(self) -> float:
        return sum(t.pnl for t in self.closed) + sum(p.realized for p in self.positions.values())

    @property
    def open_cost(self) -> float:
        return sum(p.cost for p in self.positions.values())

    @property
    def reserved(self) -> float:
        return sum(o.reserve for o in self.orders.values())

    @property
    def free_cash(self) -> float:
        return self.cash - self.reserved


class Ledger:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or paths.ledger)

    def events(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        with open(self.path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out

    def append(self, event: dict) -> dict:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        event = {"ts": iso(), "mode": "paper", **event}
        with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def ensure_init(self) -> None:
        if not any(e.get("type") == "init" for e in self.events()):
            self.append({"type": "init", "bankroll": float(config.load().paper.starting_bankroll)})

    def state(self) -> LedgerState:
        return replay(self.events())


def replay(events: list[dict]) -> LedgerState:
    st = LedgerState()
    for e in events:
        kind = e.get("type")
        if kind == "init":
            st.cash += e["bankroll"]
            st.deposits += e["bankroll"]
        elif kind == "fill":
            _apply_fill(st, e)
        elif kind == "settle":
            _apply_settle(st, e)
        elif kind == "order":
            _apply_order(st, e)
    return st


def _apply_order(st: LedgerState, e: dict) -> None:
    action = e.get("action")
    oid = e.get("order_id", "")
    if action == "place":
        o = Order(
            order_id=oid, token_id=e["token_id"], ticker=e.get("ticker", ""), event_ticker=e.get("event_ticker", ""),
            category=e.get("category", ""), question=e.get("question", ""), outcome=e.get("outcome", ""),
            side=e.get("side_outcome", ""), strategy=e.get("strategy", ""), limit=float(e["limit"]),
            shares=float(e["shares"]), queue_ahead=float(e.get("queue_ahead", 0.0)), placed_at=e.get("ts", ""),
            expires=e.get("expires", ""), checked_at=e.get("ts", ""), prob_raw=e.get("prob_raw"),
            prob_used=e.get("prob_used"), market_price=e.get("market_price"), maker_fees=bool(e.get("maker_fees")),
            fee_multiplier=float(e.get("fee_multiplier", 1.0)), thesis=e.get("thesis", ""), heartbeat=e.get("heartbeat"),
            reserve_per_share=float(e.get("reserve_per_share", e["limit"])), resolves_at=e.get("resolves_at"),
        )
        st.orders[oid] = o
        st.order_log.append({**e, "status": "aberta"})
    elif action in ("cancel", "expire"):
        o = st.orders.pop(oid, None)
        st.order_log.append({**e, "status": "cancelada" if action == "cancel" else "expirada",
                             "filled": o.filled if o else None})
    elif action == "checked":
        o = st.orders.get(oid)
        if o:
            o.checked_at = e.get("ts", o.checked_at)
            if e.get("queue_ahead") is not None:
                o.queue_ahead = float(e["queue_ahead"])


def _apply_fill(st: LedgerState, e: dict) -> None:
    st.fills += 1
    token = e["token_id"]
    shares, price, fee = float(e["shares"]), float(e["price"]), float(e.get("fee", 0.0))
    st.fees += fee
    if e["side"] == "BUY":
        cost = shares * price + fee
        st.cash -= cost
        oid = e.get("order_id")
        if oid and oid in st.orders:
            o = st.orders[oid]
            o.filled += shares
            if o.remaining <= EPS:
                st.orders.pop(oid, None)
                st.order_log.append({"ts": e.get("ts"), "order_id": oid, "action": "filled", "status": "executada"})
        pos = st.positions.get(token)
        if pos is None:
            pos = Position(
                token_id=token, ticker=e.get("ticker", ""), event_ticker=e.get("event_ticker", ""),
                category=e.get("category", ""), question=e.get("question", ""), outcome=e.get("outcome", ""),
                side=e.get("side_outcome", ""), strategy=e.get("strategy", ""), opened_at=e.get("ts", ""),
                resolves_at=e.get("resolves_at"), thesis=e.get("thesis", ""), heartbeat=e.get("heartbeat"),
            )
            st.positions[token] = pos
        prev = pos.shares
        pos.shares += shares
        pos.cost += cost
        pos.invested += cost
        pos.fees += fee
        pos.entry_price = ((pos.entry_price or 0.0) * prev + price * shares) / pos.shares
        for k in ("prob_raw", "prob_used", "market_price"):
            if e.get(k) is not None:
                setattr(pos, k, float(e[k]))
        if e.get("thesis"):
            pos.thesis = e["thesis"]
    else:
        pos = st.positions.get(token)
        if pos is None or pos.shares < EPS:
            return
        shares = min(shares, pos.shares)
        proceeds = shares * price - fee
        basis = pos.cost * (shares / pos.shares)
        st.cash += proceeds
        pos.shares -= shares
        pos.cost -= basis
        pos.fees += fee
        pos.realized += proceeds - basis
        if pos.shares < 0.01:
            _close(st, pos, e.get("ts", ""), "sell", price)


def _apply_settle(st: LedgerState, e: dict) -> None:
    pos = st.positions.get(e["token_id"])
    if pos is None:
        return
    payout = float(e["payout"])
    proceeds = pos.shares * payout
    st.cash += proceeds
    pos.realized += proceeds - pos.cost
    pos.cost = 0.0
    _close(st, pos, e.get("ts", ""), "settle", payout)


def _close(st: LedgerState, pos: Position, ts: str, how: str, exit_price: float) -> None:
    st.closed.append(ClosedTrade(
        token_id=pos.token_id, ticker=pos.ticker, event_ticker=pos.event_ticker, category=pos.category,
        question=pos.question, outcome=pos.outcome, side=pos.side, strategy=pos.strategy, opened_at=pos.opened_at,
        closed_at=ts, how=how, invested=pos.invested, pnl=pos.realized, exit_price=exit_price,
        prob_raw=pos.prob_raw, prob_used=pos.prob_used, entry_price=pos.entry_price, market_price=pos.market_price,
    ))
    st.positions.pop(pos.token_id, None)
