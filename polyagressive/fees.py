"""Taxas do Kalshi e a matemática do big shot.

- Taker: ceil(0,07 × mult × C × P × (1 − P)) no centavo, por ordem.
- Maker: ceil(0,0175 × mult × C × P × (1 − P)) só nas séries `quadratic_with_maker_fees`; nas outras, zero.

O edge e o ROI eu calculo por contrato com a taxa sem arredondar; o arredondamento entra na execução (é por ordem,
então pesa mais em ordem pequena — por isso o stake mínimo).
"""
from __future__ import annotations

import math

TAKER_RATE = 0.07
MAKER_RATE = 0.0175


def fee_per_contract(price: float, mult: float = 1.0, role: str = "taker", maker_fees: bool = False) -> float:
    if price <= 0 or price >= 1:
        return 0.0
    if role == "maker":
        return MAKER_RATE * mult * price * (1 - price) if maker_fees else 0.0
    return TAKER_RATE * mult * price * (1 - price)


def order_fee(count: float, price: float, mult: float = 1.0, role: str = "taker", maker_fees: bool = False) -> float:
    """Taxa de uma ordem inteira, arredondada para cima no centavo como o Kalshi cobra."""
    raw = count * fee_per_contract(price, mult, role, maker_fees)
    return math.ceil(raw * 100 - 1e-9) / 100 if raw > 0 else 0.0


def roi_if_win(price: float, fee: float) -> float:
    """Retorno líquido se o contrato pagar US$ 1: (1 − custo) / custo."""
    cost = price + fee
    return (1 - cost) / cost if 0 < cost < 1 else -1.0


def max_price_for_roi(min_roi: float, mult: float = 1.0, role: str = "taker", maker_fees: bool = False) -> float:
    """Maior preço em que, acertando, ainda ganho `min_roi` líquido (busca binária no centavo fracionado)."""
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if roi_if_win(mid, fee_per_contract(mid, mult, role, maker_fees)) >= min_roi:
            lo = mid
        else:
            hi = mid
    return math.floor(lo * 100) / 100  # o Kalshi negocia em centavos inteiros


def edge(prob: float, price: float, fee: float) -> float:
    """Edge líquido por contrato: minha probabilidade − (preço + taxa)."""
    return prob - price - fee


def expected_roi(prob: float, price: float, fee: float) -> float:
    """Retorno esperado por dólar: prob / (preço + taxa) − 1."""
    cost = price + fee
    return prob / cost - 1 if cost > 0 else -1.0
