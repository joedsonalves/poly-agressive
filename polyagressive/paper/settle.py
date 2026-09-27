"""Liquidação: quando um mercado onde tenho posição resolve no Kalshi, eu registro o pagamento final."""
from __future__ import annotations

from polyagressive import exchange
from polyagressive.apis import kalshi
from polyagressive.paper.ledger import Ledger
from polyagressive.util import pct, usd


def settle_resolved(ledger: Ledger, heartbeat: int | None = None) -> list[str]:
    state = ledger.state()
    if not state.positions:
        return []
    parsed = {p.token_id: kalshi.parse_token(p.token_id) for p in state.positions.values()}
    paid = exchange.payouts(sorted({t for t, _ in parsed.values() if t}))
    out = []
    for pos in list(state.positions.values()):
        ticker, side = parsed[pos.token_id] or ("", "")
        if ticker not in paid:
            continue
        payout = paid[ticker] if side == "yes" else round(1 - paid[ticker], 6)
        ledger.append({"type": "settle", "token_id": pos.token_id, "ticker": ticker, "payout": payout,
                       "shares": pos.shares, "heartbeat": heartbeat})
        pnl = pos.shares * payout - pos.cost + pos.realized
        roi = pnl / pos.invested if pos.invested else 0.0
        verdict = "BIG SHOT BATEU" if payout >= 0.99 else ("PERDI" if payout <= 0.01 else f"PAGOU {payout:g}")
        out.append(f"{verdict}: {pos.outcome} em '{pos.question}' → PnL {usd(pnl, sign=True)} ({pct(roi, 1, True)}) [{pos.strategy}]")
    return out
