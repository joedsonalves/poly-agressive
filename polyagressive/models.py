"""Mercado do Kalshi normalizado: o que o catálogo guarda, o radar lê e o broker executa."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass

from polyagressive.apis import kalshi
from polyagressive.util import hours_until, parse_ts

# Categoria das séries do Kalshi → as categorias que o robô usa (pesos, limites e playbooks são por elas).
KALSHI_CATEGORIES = {
    "Sports": "sports", "Politics": "politics", "Elections": "politics", "Entertainment": "entertainment",
    "Social": "entertainment", "Culture": "entertainment", "Mentions": "mentions", "Economics": "economics",
    "Financials": "financials", "Companies": "companies", "Business": "companies", "Climate and Weather": "weather",
    "Crypto": "crypto", "Commodities": "commodities", "Science and Technology": "science", "AI": "science",
    "World": "world", "Health": "other", "Transportation": "other", "Exotics": "other", "Education": "other",
}

# Macro Brasil: é o que eu posso operar de verdade pela Clear (Selic, IPCA, PIB, emprego, Ibovespa, dólar).
MACRO_BR_SERIES = {
    "KXCBDECISIONBRAZIL", "KXBRAZILINF", "KXBRINFHIGH", "KXBRRATECUT", "KXBRAZILGDP", "KXBRAZILU",
    "KXBRAZILJOBS", "KXIBOV", "KXIBOVPOS", "KXUSDBRLMAX", "KXUSDBRLMAXM", "KXBRAZILGRAIN",
}
MACRO_BR_RE = re.compile(r"\b(brazil|brasil|selic|ipca|ibovespa|bovespa|usd/brl|brl|copom|caged)\b", re.I)
MACRO_KALSHI_CATS = {"Economics", "Financials", "Commodities"}


def category_for(series_ticker: str, kalshi_category: str, series_title: str = "") -> str:
    if series_ticker in MACRO_BR_SERIES or (kalshi_category in MACRO_KALSHI_CATS and MACRO_BR_RE.search(series_title or "")):
        return "macro_br"
    return KALSHI_CATEGORIES.get(kalshi_category or "", "other")


@dataclass
class Market:
    ticker: str
    event_ticker: str = ""
    series_ticker: str = ""
    title: str = ""
    yes_sub_title: str = ""
    no_sub_title: str = ""
    event_title: str = ""
    category: str = "other"
    kalshi_category: str = ""
    competition: str = ""
    status: str = ""
    market_type: str = "binary"
    open_time: dt.datetime | None = None
    close_time: dt.datetime | None = None
    expected_expiration: dt.datetime | None = None
    occurrence: dt.datetime | None = None
    created_time: dt.datetime | None = None
    yes_bid: float | None = None
    yes_ask: float | None = None
    no_bid: float | None = None
    no_ask: float | None = None
    yes_bid_size: float | None = None
    yes_ask_size: float | None = None
    last_price: float | None = None
    prev_price: float | None = None
    volume: float = 0.0
    volume_24h: float = 0.0
    open_interest: float = 0.0
    strike_type: str = ""
    floor_strike: float | None = None
    cap_strike: float | None = None
    rules: str = ""
    settlement_sources: str = ""
    fee_multiplier: float = 1.0
    maker_fees: bool = False
    result: str = ""
    settlement_value: float | None = None
    can_close_early: bool = False

    # ------------------------------------------------------------ construção
    @classmethod
    def from_kalshi(cls, m: dict, series_info: dict | None = None, event_info: dict | None = None) -> "Market":
        info = series_info or {}
        ev = event_info or {}
        ticker = m.get("ticker") or ""
        event_ticker = m.get("event_ticker") or ""
        series = kalshi.series_of(event_ticker or ticker)
        kcat = info.get("category") or ev.get("category") or ""
        bid, ask = kalshi.num(m.get("yes_bid_dollars")), kalshi.num(m.get("yes_ask_dollars"))
        nbid, nask = kalshi.num(m.get("no_bid_dollars")), kalshi.num(m.get("no_ask_dollars"))
        # Sem oferta o Kalshi manda 0 no bid e 1 (ou 0) no ask: eu trato como "sem preço".
        bid = bid if bid else None
        ask = ask if ask and ask < 1 else None
        nbid = nbid if nbid else (round(1 - ask, 4) if ask else None)
        nask = nask if nask and nask < 1 else (round(1 - bid, 4) if bid else None)
        mult = kalshi.num(info.get("fee_multiplier"))
        status = (m.get("status") or "").lower()
        meta = ev.get("product_metadata") or {}
        return cls(
            ticker=ticker,
            event_ticker=event_ticker,
            series_ticker=series,
            title=(m.get("title") or "").strip(),
            yes_sub_title=(m.get("yes_sub_title") or m.get("subtitle") or "").strip(),
            no_sub_title=(m.get("no_sub_title") or "").strip(),
            event_title=(ev.get("title") or "").strip(),
            category=category_for(series, kcat, info.get("title") or ""),
            kalshi_category=kcat,
            competition=str(meta.get("competition") or ""),
            status=status,
            market_type=m.get("market_type") or "binary",
            open_time=parse_ts(m.get("open_time")),
            close_time=parse_ts(m.get("close_time")),
            expected_expiration=parse_ts(m.get("expected_expiration_time")),
            occurrence=parse_ts(m.get("occurrence_datetime")),
            created_time=parse_ts(m.get("created_time")),
            yes_bid=bid,
            yes_ask=ask,
            no_bid=nbid,
            no_ask=nask,
            yes_bid_size=kalshi.num(m.get("yes_bid_size_fp")),
            yes_ask_size=kalshi.num(m.get("yes_ask_size_fp")),
            last_price=kalshi.num(m.get("last_price_dollars")) or None,
            prev_price=kalshi.num(m.get("previous_price_dollars")) or None,
            volume=kalshi.num(m.get("volume_fp")) or 0.0,
            volume_24h=kalshi.num(m.get("volume_24h_fp")) or 0.0,
            open_interest=kalshi.num(m.get("open_interest_fp")) or 0.0,
            strike_type=m.get("strike_type") or "",
            floor_strike=kalshi.num(m.get("floor_strike")),
            cap_strike=kalshi.num(m.get("cap_strike")),
            rules="\n\n".join(x for x in (m.get("rules_primary"), m.get("rules_secondary")) if x),
            settlement_sources=", ".join(
                s.get("url", "") for s in (info.get("settlement_sources") or ev.get("settlement_sources") or []) if s.get("url")
            ),
            fee_multiplier=mult if mult is not None else 1.0,
            maker_fees=str(info.get("fee_type") or "").startswith("quadratic_with_maker"),
            result=(m.get("result") or "").lower(),
            settlement_value=kalshi.num(m.get("settlement_value_dollars")),
            can_close_early=bool(m.get("can_close_early")),
        )

    # ------------------------------------------------------------ leitura
    @property
    def is_open(self) -> bool:
        return self.status in ("active", "open")

    @property
    def is_settled(self) -> bool:
        return self.status in ("settled", "finalized")

    @property
    def resolves_at(self) -> dt.datetime | None:
        """Quando o resultado sai: a expiração esperada (o close_time do esporte fica dias depois do jogo)."""
        return self.expected_expiration or self.close_time

    def hours_to_resolution(self, now: dt.datetime | None = None) -> float | None:
        return hours_until(self.resolves_at, now)

    def ask(self, side: str) -> float | None:
        return self.yes_ask if side == "yes" else self.no_ask

    def bid(self, side: str) -> float | None:
        return self.yes_bid if side == "yes" else self.no_bid

    def mid(self, side: str) -> float | None:
        b, a = self.bid(side), self.ask(side)
        if b is None or a is None:
            return a if a is not None else b
        return (a + b) / 2

    def spread(self) -> float | None:
        if self.yes_bid is None or self.yes_ask is None:
            return None
        return self.yes_ask - self.yes_bid

    def outcome_label(self, side: str) -> str:
        name = self.yes_sub_title or self.title
        return name if side == "yes" else f"NÃO — {name}"

    @property
    def label(self) -> str:
        """Nome curto: evento → opção (ex.: 'Highest temperature in NYC on Sep 28? → 72° or above')."""
        head = self.event_title or self.title
        if self.yes_sub_title and self.yes_sub_title not in head:
            return f"{head} → {self.yes_sub_title}"
        return head

    @property
    def url(self) -> str:
        return f"https://kalshi.com/markets/{self.series_ticker.lower()}"

    def token(self, side: str) -> str:
        return kalshi.token(self.ticker, side)

    def to_row(self) -> dict:
        d = asdict(self)
        for k, v in d.items():
            if isinstance(v, dt.datetime):
                d[k] = v.isoformat()
        return d
