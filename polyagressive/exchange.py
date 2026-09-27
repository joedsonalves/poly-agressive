"""Ponte com o Kalshi para o resto do robô: livro por lado, preços em lote, mercado fresco e liquidação."""
from __future__ import annotations

from dataclasses import dataclass, field
import datetime as dt

from polyagressive.apis import kalshi
from polyagressive.models import Market
from polyagressive.util import utcnow


@dataclass
class Book:
    """Livro de UM lado (SIM ou NÃO): bids = quem compra esse lado; asks = de quem eu compro esse lado."""
    token_id: str
    bids: list[tuple[float, float]] = field(default_factory=list)  # (preço, contratos), melhor primeiro
    asks: list[tuple[float, float]] = field(default_factory=list)
    ts: dt.datetime | None = None

    @property
    def best_bid(self) -> float | None:
        return self.bids[0][0] if self.bids else None

    @property
    def best_ask(self) -> float | None:
        return self.asks[0][0] if self.asks else None

    def depth_usd(self, side: str, within: float = 0.02) -> float:
        """Dinheiro disponível até `within` do melhor preço (side BUY = asks, SELL = bids)."""
        levels = self.asks if side == "BUY" else self.bids
        if not levels:
            return 0.0
        best = levels[0][0]
        return sum(p * q for p, q in levels if abs(p - best) <= within + 1e-9)

    def size_at(self, price: float, side: str = "bids") -> float:
        levels = self.bids if side == "bids" else self.asks
        return sum(q for p, q in levels if abs(p - price) < 1e-9)


def book(token_id: str) -> Book:
    ticker, side = kalshi.parse_token(token_id) or (token_id, "yes")
    yes_bids, no_bids = kalshi.orderbook(ticker)
    # Comprar SIM = casar com quem compra NÃO (preço 1 − p), e vice-versa.
    if side == "yes":
        bids, asks = yes_bids, sorted((round(1 - p, 4), q) for p, q in no_bids)
    else:
        bids, asks = no_bids, sorted((round(1 - p, 4), q) for p, q in yes_bids)
    return Book(token_id=token_id, bids=bids, asks=asks, ts=utcnow())


def side_prices(raw: dict) -> dict[str, tuple[float | None, float | None]]:
    """(bid, ask) de cada lado a partir do JSON cru do mercado."""
    def clean(bid, ask):
        bid, ask = kalshi.num(bid), kalshi.num(ask)
        return (bid if bid else None, ask if ask and ask < 1 else None)

    return {
        kalshi.token(raw["ticker"], "yes"): clean(raw.get("yes_bid_dollars"), raw.get("yes_ask_dollars")),
        kalshi.token(raw["ticker"], "no"): clean(raw.get("no_bid_dollars"), raw.get("no_ask_dollars")),
    }


def top_of_book(token_ids: list[str]) -> dict[str, tuple[float | None, float | None]]:
    wanted = {t for t in token_ids if t}
    tickers = sorted({kalshi.parse_token(t)[0] for t in wanted if kalshi.parse_token(t)})
    out: dict[str, tuple[float | None, float | None]] = {}
    for raw in kalshi.markets_by_tickers(tickers):
        for tok, prices in side_prices(raw).items():
            if tok in wanted:
                out[tok] = prices
    return out


def fresh_market(ticker: str, catalog=None) -> Market | None:
    """Mercado fresco direto do Kalshi (estado, preço, regras), com série e evento para a taxa e o título."""
    ticker = ticker.strip()
    raw = kalshi.market(ticker)
    if not raw:
        return None
    if catalog is not None:
        ev_t = raw.get("event_ticker") or ""
        if ev_t and ev_t not in catalog.events_info():
            try:
                catalog.upsert_events([kalshi.event(ev_t, nested=False) or {"event_ticker": ev_t}])
            except Exception:
                pass
        m = catalog.to_markets([raw])[0]
        catalog.upsert([m])
        return m
    series = kalshi.series(kalshi.series_of(raw.get("event_ticker") or ticker))
    ev = None
    try:
        ev = kalshi.event(raw.get("event_ticker") or "", nested=False)
    except Exception:
        pass
    return Market.from_kalshi(raw, series, ev)


def payouts(tickers: list[str]) -> dict[str, float]:
    """Pagamento final do SIM dos mercados já liquidados (1, 0 ou fração); os abertos ficam de fora."""
    out: dict[str, float] = {}
    for raw in kalshi.markets_by_tickers(tickers):
        if (raw.get("status") or "").lower() not in ("settled", "finalized"):
            continue
        value = kalshi.num(raw.get("settlement_value_dollars"))
        if value is None:
            result = (raw.get("result") or "").lower()
            value = 1.0 if result == "yes" else 0.0 if result == "no" else None
        if value is not None:
            out[raw["ticker"]] = value
    return out
