"""Peças comuns dos scanners: o candidato a big shot e a checagem de que um lado está na zona."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from polyagressive import config, fees
from polyagressive.models import Market


@dataclass
class Candidate:
    market: Market
    side: str                       # yes | no
    strategy: str                   # sports | weather | macro_br | discovery
    price: float                    # ask do lado (antes da taxa)
    ref_prob: float | None = None   # probabilidade de referência (casas, modelo, Focus…)
    ref_source: str = ""
    evidence: str = "normal"        # hard = resultado já definido pela observação/fonte
    reason: str = ""
    score: float = 0.0
    role: str = "taker"             # maker quando o caminho é ordem limitada (mercado fino)
    details: dict = field(default_factory=dict)

    @property
    def fee(self) -> float:
        return fees.fee_per_contract(self.price, self.market.fee_multiplier, self.role, self.market.maker_fees)

    @property
    def roi_win(self) -> float:
        return fees.roi_if_win(self.price, self.fee)

    @property
    def edge_ref(self) -> float | None:
        return None if self.ref_prob is None else self.ref_prob - self.price - self.fee

    @property
    def key(self) -> str:
        return f"{self.market.ticker}:{self.side}"


@dataclass
class ScanResult:
    name: str
    candidates: list[Candidate] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


MACRO_CATEGORIES = ("macro_br", "economics")


def max_days_for(m: Market) -> float:
    b = config.load().bigshot
    if m.category in MACRO_CATEGORIES:
        return float(b.get("max_days_macro", b.max_days))
    return float(b.max_days)


def in_zone(m: Market, side: str, now: dt.datetime, hard: bool = False) -> float | None:
    """Ask do lado se ele é um big shot possível agora (preço, ROI, prazo e spread); None caso contrário."""
    b = config.load().bigshot
    ask = m.ask(side)
    if ask is None:
        return None
    min_p = float(b.min_price_hard_evidence if hard else b.min_price)
    if not min_p <= ask <= fees.max_price_for_roi(float(b.min_roi), m.fee_multiplier):
        return None
    h = m.hours_to_resolution(now)
    if h is None or h > max_days_for(m) * 24 or (h < float(b.min_hours) and not hard):
        return None
    bid = m.bid(side)
    if bid is not None and ask - bid > float(b.max_spread) + 1e-9:
        return None
    return ask
