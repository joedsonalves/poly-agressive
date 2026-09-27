"""A régua do big shot: de uma probabilidade do agente para "entra / não entra / a que preço".

1. Probabilidade usada = mistura da prob do agente com o preço do mercado (meio do spread do lado), com peso
   `agent.model_weight`. O Kalshi é bem calibrado no meio da faixa e o LLM tende a espalhar probabilidade para as
   caudas; até o laboratório provar que o agente sabe mais, o mercado segura parte da estimativa. Com prova dura
   (resultado já definido na fonte oficial) eu uso a prob do agente pura.
2. Filtros, todos líquidos de taxa: preço mínimo (viés de longshot), ROI mínimo se acertar (o que define big shot),
   edge absoluto e retorno esperado mínimo.
3. Preço máximo em que tudo ainda fecha — é o limite da compra a mercado e a sugestão para a ordem limitada.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from polyagressive import config, fees
from polyagressive.util import cents, pct


@dataclass
class Verdict:
    ok: bool
    reason: str
    prob_used: float
    price: float
    fee: float
    edge: float
    exp_roi: float
    roi_win: float
    max_price: float | None  # maior preço em que os filtros ainda passam (None se nenhum)


def blend(prob: float, market_price: float | None, weight: float | None = None) -> float:
    if market_price is None or not 0 < market_price < 1:
        return prob
    w = float(config.load().agent.get("model_weight", 0.5)) if weight is None else weight
    return w * prob + (1 - w) * market_price


def evaluate(prob_used: float, price: float, *, mult: float = 1.0, role: str = "taker", maker_fees: bool = False,
             hard: bool = False) -> Verdict:
    b = config.load().bigshot
    fee = fees.fee_per_contract(price, mult, role, maker_fees)
    e = fees.edge(prob_used, price, fee)
    er = fees.expected_roi(prob_used, price, fee)
    rw = fees.roi_if_win(price, fee)
    min_price = float(b.min_price_hard_evidence if hard else b.min_price)
    mp = max_ok_price(prob_used, mult=mult, role=role, maker_fees=maker_fees, hard=hard)
    if price < min_price - 1e-9:
        why = f"preço {cents(price)} abaixo do mínimo {cents(min_price)} (viés de longshot)"
    elif rw < float(b.min_roi) - 1e-9:
        why = f"não é big shot: acertando o retorno seria {pct(rw, 0)} (< {pct(float(b.min_roi), 0)})"
    elif e < float(b.min_edge) - 1e-9:
        why = f"edge {e:+.3f} abaixo do mínimo {float(b.min_edge):.3f} (prob usada {pct(prob_used)}, custo {cents(price + fee)})"
    elif er < float(b.min_edge_rel) - 1e-9:
        why = f"retorno esperado {pct(er, 1, True)} abaixo do mínimo {pct(float(b.min_edge_rel), 0)}"
    else:
        return Verdict(True, "ok", prob_used, price, fee, e, er, rw, mp)
    return Verdict(False, why, prob_used, price, fee, e, er, rw, mp)


def max_ok_price(prob_used: float, *, mult: float = 1.0, role: str = "taker", maker_fees: bool = False,
                 hard: bool = False) -> float | None:
    """Maior preço (em centavos inteiros) em que todos os filtros passam; None se nem o piso passa."""
    b = config.load().bigshot
    lo = float(b.min_price_hard_evidence if hard else b.min_price)
    best = None
    c = math.ceil(lo * 100 - 1e-9)
    while c <= 99:
        p = c / 100
        fee = fees.fee_per_contract(p, mult, role, maker_fees)
        if (fees.roi_if_win(p, fee) >= float(b.min_roi) - 1e-9 and fees.edge(prob_used, p, fee) >= float(b.min_edge) - 1e-9
                and fees.expected_roi(prob_used, p, fee) >= float(b.min_edge_rel) - 1e-9):
            best = p
        c += 1
    return best
