"""Execução simulada no Kalshi: compra a mercado (taker) andando pelo book real, venda, e ordens limitadas (maker).

A compra sempre tem o mesmo tamanho: `stake.pct` do patrimônio marcado a mercado. O que decide se entra é a régua do
big shot (decision.py) aplicada ao preço real de execução, líquido de taxa.
"""
from __future__ import annotations

import datetime as dt
import math
import uuid
from dataclasses import dataclass

from polyagressive import config, decision, exchange, fees, risk
from polyagressive.exchange import Book
from polyagressive.models import Market
from polyagressive.paper.ledger import Ledger, LedgerState
from polyagressive.util import cents, hours_until, iso, pct, usd, utcnow


@dataclass
class Fill:
    side: str
    shares: float
    avg_price: float
    fee: float
    best: float
    worst: float
    levels: int

    @property
    def notional(self) -> float:
        return self.shares * self.avg_price

    @property
    def cash(self) -> float:
        """Quanto sai (compra) ou entra (venda) do caixa, já com a taxa."""
        return self.notional + self.fee if self.side == "BUY" else self.notional - self.fee


@dataclass
class OrderResult:
    ok: bool
    message: str
    fill: Fill | None = None
    event: dict | None = None


def _floor2(x: float) -> float:
    return math.floor(x * 100 + 1e-9) / 100


def _walk(levels, *, budget: float | None, shares: float | None, limit: float | None, buy: bool,
          mult: float = 1.0) -> tuple[float, float, float, float | None, float | None, int]:
    """Caminho pelo book: devolvo (contratos, notional, soma de P·(1−P)·C, melhor, pior, níveis)."""
    got = spent = pq = 0.0
    best = worst = None
    n = 0
    for price, size in levels:
        if limit is not None and ((buy and price > limit + 1e-9) or (not buy and price < limit - 1e-9)):
            break
        take = size
        if shares is not None:
            take = min(take, shares - got)
        if budget is not None:
            # A taxa entra no orçamento pela conta sem arredondar; o centavo do arredondamento eu acerto depois.
            rate = fees.TAKER_RATE * mult
            unit = price + rate * price * (1 - price)
            take = min(take, (budget - spent - rate * pq) / unit)
        take = _floor2(take)
        if take <= 0:
            break
        got += take
        spent += take * price
        pq += take * price * (1 - price)
        n += 1
        best = price if best is None else best
        worst = price
    return got, spent, pq, best, worst, n


def simulate_buy(asks, *, usd_amount: float | None = None, shares: float | None = None, limit: float | None = None,
                 mult: float = 1.0) -> Fill | None:
    """Compro subindo pelo book de venda até gastar `usd_amount` (com taxa arredondada) ou juntar `shares`."""
    budget = usd_amount
    for _ in range(4):
        got, spent, pq, best, worst, n = _walk(asks, budget=budget, shares=shares, limit=limit, buy=True, mult=mult)
        if got <= 0:
            return None
        fee = math.ceil(fees.TAKER_RATE * mult * pq * 100 - 1e-9) / 100
        if usd_amount is None or spent + fee <= usd_amount + 1e-9:
            return Fill("BUY", round(got, 2), spent / got, round(fee, 2), best, worst, n)
        budget = (budget or usd_amount) - (spent + fee - usd_amount) - 0.01  # o centavo arredondado estourou: encolho
    return None


def simulate_sell(bids, *, shares: float, limit: float | None = None, mult: float = 1.0) -> Fill | None:
    """Vendo descendo pelo book de compra até zerar `shares` ou bater no preço mínimo."""
    got, spent, pq, best, worst, n = _walk(bids, budget=None, shares=shares, limit=limit, buy=False, mult=mult)
    if got <= 0:
        return None
    fee = math.ceil(fees.TAKER_RATE * mult * pq * 100 - 1e-9) / 100
    return Fill("SELL", round(got, 2), spent / got, round(fee, 2), best, worst, n)


def market_price(book: Book) -> float | None:
    """Referência do mercado para a mistura: meio do spread do lado (ou o ask, se não houver bid)."""
    if book.best_bid is not None and book.best_ask is not None:
        return round((book.best_bid + book.best_ask) / 2, 4)
    return book.best_ask


class PaperBroker:
    def __init__(self, ledger: Ledger | None = None):
        self.ledger = ledger or Ledger()
        self.ledger.ensure_init()

    # ------------------------------------------------------------ utilidades
    def _bids(self, state: LedgerState) -> dict[str, float]:
        tokens = list(state.positions)
        if not tokens:
            return {}
        marks = exchange.top_of_book(tokens)
        return {t: b for t, (b, _a) in marks.items() if b is not None}

    def _base_event(self, market: Market, side: str) -> dict:
        return {
            "token_id": market.token(side), "ticker": market.ticker, "event_ticker": market.event_ticker,
            "category": market.category, "question": market.label, "outcome": market.outcome_label(side),
            "side_outcome": side, "resolves_at": iso(market.resolves_at) if market.resolves_at else None,
        }

    def _check_time(self, market: Market, hard: bool) -> str | None:
        b = config.load().bigshot
        h = market.hours_to_resolution()
        if h is not None and h < float(b.min_hours) and not hard:
            return f"resolve em {h * 60:.0f} min (mínimo {float(b.min_hours) * 60:.0f} min sem prova dura)"
        from polyagressive.scanners.base import max_days_for

        limit_days = max_days_for(market)
        if h is not None and h > limit_days * 24:
            return f"resolve em {h / 24:.1f} dias (máximo {limit_days:g} dias para {market.category})"
        return None

    # ------------------------------------------------------------ compra a mercado (taker)
    def buy(self, market: Market, side: str, *, prob: float, strategy: str, thesis: str = "", evidence: str = "normal",
            max_price: float | None = None, heartbeat: int | None = None, book: Book | None = None,
            bids: dict[str, float] | None = None, source: str = "agent", extra: dict | None = None) -> OrderResult:
        side = side.lower()
        hard = evidence == "hard"
        if side not in ("yes", "no"):
            return OrderResult(False, "lado precisa ser yes ou no")
        if not 0 < prob < 1:
            return OrderResult(False, "a probabilidade precisa estar entre 0 e 1 (exclusive)")
        if not market.is_open:
            return OrderResult(False, f"mercado não está aberto (status {market.status})")
        if why := self._check_time(market, hard):
            return OrderResult(False, why)
        book = book or exchange.book(market.token(side))
        if not book.asks:
            return OrderResult(False, "book sem ofertas de venda nesse lado")
        best = book.best_ask
        ref = market_price(book)
        p_used = prob if hard else decision.blend(prob, ref)
        v = decision.evaluate(p_used, best, mult=market.fee_multiplier, hard=hard)
        if not v.ok:
            hint = f" — ordem limitada até {cents(v.max_price)} fecharia" if v.max_price else ""
            return OrderResult(False, v.reason + hint)

        state = self.ledger.state()
        bids = self._bids(state) if bids is None else bids
        exp = risk.exposure(state, bids)
        stake = risk.stake_usd(exp)
        min_usd = float(config.load().stake.min_usd)
        if stake < min_usd:
            return OrderResult(False, f"stake de {usd(stake)} abaixo do mínimo {usd(min_usd)}")
        events = self.ledger.events()
        if why := risk.check_entry(state, exp, ticker=market.ticker, event_ticker=market.event_ticker,
                                   category=market.category, usd_amount=stake, events=events, heartbeat=heartbeat, hard=hard):
            return OrderResult(False, why)

        limit = min(best + float(config.load().risk.max_slippage), v.max_price or best)
        if max_price is not None:
            limit = min(limit, max_price)
        fill = simulate_buy(book.asks, usd_amount=stake, limit=limit, mult=market.fee_multiplier)
        if fill is None or fill.shares < 1:
            got = fill.shares if fill else 0
            return OrderResult(False, f"só {got:g} contrato(s) dentro do limite {cents(limit)} com stake {usd(stake)}")
        fpc = fill.fee / fill.shares
        v_exec = decision.evaluate(p_used, fill.avg_price, mult=market.fee_multiplier, hard=hard)
        event = self.ledger.append({
            "type": "fill", "side": "BUY", **self._base_event(market, side), "strategy": strategy,
            "shares": fill.shares, "price": round(fill.avg_price, 5), "fee": fill.fee, "usd": round(fill.cash, 4),
            "role": "taker", "best_bid": book.best_bid, "best_ask": best, "prob_raw": round(prob, 4),
            "prob_used": round(p_used, 4), "market_price": ref, "edge": round(p_used - fill.avg_price - fpc, 4),
            "exp_roi": round(v_exec.exp_roi, 4), "roi_win": round(fees.roi_if_win(fill.avg_price, fpc), 4),
            "stake": stake, "thesis": thesis, "evidence": evidence, "heartbeat": heartbeat, "source": source, **(extra or {}),
        })
        msg = (f"COMPREI {fill.shares:g} {side.upper()} de '{market.label}' a {cents(fill.avg_price)} "
               f"({usd(fill.cash)} com taxa {usd(fill.fee)}; prob sua {pct(prob)} → usada {pct(p_used)} vs mercado {cents(ref)}; "
               f"se acertar {pct(event['roi_win'], 0)}; retorno esperado {pct(event['exp_roi'], 0, True)})")
        return OrderResult(True, msg, fill, event)

    # ------------------------------------------------------------ venda (taker)
    def sell(self, market: Market, side: str, *, shares: float | None = None, reason: str = "",
             min_price: float | None = None, heartbeat: int | None = None, book: Book | None = None,
             source: str = "agent") -> OrderResult:
        side = side.lower()
        token = market.token(side)
        pos = self.ledger.state().positions.get(token)
        if pos is None:
            return OrderResult(False, "não tenho posição nesse lado do mercado")
        qty = min(shares or pos.shares, pos.shares)
        book = book or exchange.book(token)
        if not book.bids:
            return OrderResult(False, "book sem ofertas de compra nesse lado")
        limit = book.best_bid - float(config.load().risk.max_slippage)
        if min_price is not None:
            limit = max(limit, min_price)
        fill = simulate_sell(book.bids, shares=qty, limit=limit, mult=market.fee_multiplier)
        if fill is None:
            return OrderResult(False, f"nenhuma oferta de compra acima de {cents(limit)}")
        event = self.ledger.append({
            "type": "fill", "side": "SELL", **self._base_event(market, side), "strategy": pos.strategy,
            "shares": fill.shares, "price": round(fill.avg_price, 5), "fee": fill.fee, "usd": round(fill.cash, 4),
            "role": "taker", "best_bid": book.best_bid, "best_ask": book.best_ask, "reason": reason,
            "heartbeat": heartbeat, "source": source,
        })
        pnl = fill.cash - pos.avg_cost * fill.shares
        return OrderResult(True, f"VENDI {fill.shares:g} {side.upper()} de '{market.label}' a {cents(fill.avg_price)} "
                                 f"({usd(fill.cash)}; PnL {usd(pnl, sign=True)})", fill, event)

    # ------------------------------------------------------------ ordem limitada (maker)
    def place_order(self, market: Market, side: str, *, limit: float, prob: float, strategy: str, thesis: str = "",
                    ttl_hours: float | None = None, evidence: str = "normal", heartbeat: int | None = None,
                    book: Book | None = None, bids: dict[str, float] | None = None, source: str = "agent") -> OrderResult:
        side = side.lower()
        hard = evidence == "hard"
        limit = round(limit, 2)
        if side not in ("yes", "no") or not 0 < limit < 1:
            return OrderResult(False, "lado yes/no e preço limite entre 0,01 e 0,99")
        if not 0 < prob < 1:
            return OrderResult(False, "a probabilidade precisa estar entre 0 e 1 (exclusive)")
        if not market.is_open:
            return OrderResult(False, f"mercado não está aberto (status {market.status})")
        if why := self._check_time(market, hard):
            return OrderResult(False, why)
        book = book or exchange.book(market.token(side))
        if book.best_ask is not None and limit >= book.best_ask - 1e-9:
            # Ordem que cruza o book é execução imediata: vira compra a mercado até o meu limite (taxa de taker).
            res = self.buy(market, side, prob=prob, strategy=strategy, thesis=thesis, evidence=evidence, max_price=limit,
                           heartbeat=heartbeat, book=book, bids=bids, source=source)
            res.message = "(o limite cruzava o book: executei como taker) " + res.message
            return res
        ref = market_price(book)
        p_used = prob if hard else decision.blend(prob, ref)
        v = decision.evaluate(p_used, limit, mult=market.fee_multiplier, role="maker", maker_fees=market.maker_fees, hard=hard)
        if not v.ok:
            hint = f" — o limite precisa ser no máximo {cents(v.max_price)}" if v.max_price else ""
            return OrderResult(False, v.reason + hint)

        cfg = config.load()
        state = self.ledger.state()
        if len(state.orders) >= int(cfg.orders.max_open_orders):
            return OrderResult(False, f"já tenho {len(state.orders)} ordens pendentes (máximo {cfg.orders.max_open_orders})")
        bids = self._bids(state) if bids is None else bids
        exp = risk.exposure(state, bids)
        stake = risk.stake_usd(exp)
        per_share = limit + fees.fee_per_contract(limit, market.fee_multiplier, "maker", market.maker_fees)
        shares = _floor2(stake / per_share)
        if shares < 1:
            return OrderResult(False, f"stake de {usd(stake)} não compra 1 contrato a {cents(limit)}")
        need = shares * per_share
        events = self.ledger.events()
        if why := risk.check_entry(state, exp, ticker=market.ticker, event_ticker=market.event_ticker,
                                   category=market.category, usd_amount=need, events=events, heartbeat=heartbeat, hard=hard):
            return OrderResult(False, why)
        ttl = float(ttl_hours if ttl_hours is not None else cfg.orders.default_ttl_hours)
        expires = utcnow() + dt.timedelta(hours=ttl)
        if market.close_time and market.close_time < expires:
            expires = market.close_time
        oid = uuid.uuid4().hex[:8]
        event = self.ledger.append({
            "type": "order", "action": "place", "order_id": oid, **self._base_event(market, side), "strategy": strategy,
            "limit": limit, "shares": shares, "queue_ahead": book.size_at(limit, "bids"), "expires": iso(expires),
            "reserve_per_share": round(per_share, 5), "maker_fees": market.maker_fees, "fee_multiplier": market.fee_multiplier,
            "prob_raw": round(prob, 4), "prob_used": round(p_used, 4), "market_price": ref,
            "edge": round(v.edge, 4), "exp_roi": round(v.exp_roi, 4), "roi_win": round(v.roi_win, 4), "stake": stake,
            "best_bid": book.best_bid, "best_ask": book.best_ask, "thesis": thesis, "evidence": evidence,
            "heartbeat": heartbeat, "source": source,
        })
        h = hours_until(expires)
        msg = (f"ORDEM {oid}: compro {shares:g} {side.upper()} de '{market.label}' a {cents(limit)} (maker) — "
               f"book agora {cents(book.best_bid)}/{cents(book.best_ask)}, {book.size_at(limit, 'bids'):g} na fila à minha frente; "
               f"prob sua {pct(prob)} → usada {pct(p_used)}; se acertar {pct(v.roi_win, 0)}; vale por {h:.1f} h")
        return OrderResult(True, msg, None, event)

    def cancel_order(self, order_id: str, reason: str = "", heartbeat: int | None = None) -> OrderResult:
        state = self.ledger.state()
        o = state.orders.get(order_id)
        if o is None:
            return OrderResult(False, f"não achei ordem pendente {order_id}")
        event = self.ledger.append({"type": "order", "action": "cancel", "order_id": order_id, "ticker": o.ticker,
                                    "reason": reason, "heartbeat": heartbeat, "filled": o.filled})
        return OrderResult(True, f"CANCELEI a ordem {order_id} ({o.outcome} a {cents(o.limit)}; preenchido {o.filled:g}/{o.shares:g})", None, event)
