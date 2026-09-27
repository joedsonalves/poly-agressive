"""Visão do portfólio de paper trading: posições marcadas a mercado, ordens pendentes e resumo do patrimônio."""
from __future__ import annotations

from dataclasses import dataclass

from polyagressive import exchange
from polyagressive.paper.ledger import LedgerState
from polyagressive.util import cents, hours_until, parse_ts, pct, table, usd


def position_marks(state: LedgerState) -> dict[str, tuple[float | None, float | None]]:
    tokens = list(state.positions)
    return exchange.top_of_book(tokens) if tokens else {}


def bid_marks(marks: dict[str, tuple[float | None, float | None]]) -> dict[str, float]:
    return {t: b for t, (b, _a) in marks.items() if b is not None}


@dataclass
class Summary:
    equity: float
    cash: float
    free_cash: float
    reserved: float
    positions_value: float
    unrealized: float
    realized: float
    deposits: float
    fees: float

    @property
    def roi(self) -> float:
        return (self.equity - self.deposits) / self.deposits if self.deposits else 0.0


def summarize(state: LedgerState, marks: dict[str, tuple[float | None, float | None]]) -> Summary:
    value = 0.0
    for p in state.positions.values():
        bid = (marks.get(p.token_id) or (None, None))[0]
        value += p.shares * bid if bid is not None else p.cost
    return Summary(
        equity=state.cash + value, cash=state.cash, free_cash=state.free_cash, reserved=state.reserved,
        positions_value=value, unrealized=value - state.open_cost, realized=state.realized,
        deposits=state.deposits, fees=state.fees,
    )


def portfolio_view(state: LedgerState, marks: dict[str, tuple[float | None, float | None]]) -> str:
    s = summarize(state, marks)
    lines = [
        "# Portfólio (PAPER)",
        f"Patrimônio {usd(s.equity)} ({pct(s.roi, sign=True)}) | caixa {usd(s.cash)} (livre {usd(s.free_cash)}, "
        f"reservado em ordens {usd(s.reserved)}) | posições {usd(s.positions_value)} | PnL realizado {usd(s.realized, sign=True)} "
        f"| não realizado {usd(s.unrealized, sign=True)} | taxas {usd(s.fees)}",
    ]
    if not state.positions:
        lines.append("\nSem posições abertas.")
    else:
        rows = []
        for p in sorted(state.positions.values(), key=lambda x: x.resolves_at or ""):
            bid, ask = marks.get(p.token_id) or (None, None)
            val = p.shares * bid if bid is not None else None
            pnl = (val - p.cost) if val is not None else None
            h = hours_until(parse_ts(p.resolves_at))
            rows.append([
                p.question[:70], p.side.upper(), f"{p.shares:g}", cents(p.avg_cost), f"{cents(bid)}/{cents(ask)}",
                usd(pnl, sign=True) if pnl is not None else "-",
                f"{p.prob_raw:.2f}→{p.prob_used:.2f}" if p.prob_raw is not None and p.prob_used is not None else "-",
                p.strategy, f"{h:.0f}h" if h is not None else "-", p.ticker,
            ])
        lines.append("")
        lines.append(table(rows, ["Mercado", "Lado", "Contratos", "Custo médio", "Bid/Ask", "PnL", "Prob agente→usada",
                                  "Estratégia", "Resolve", "ticker"]))
    if state.orders:
        lines.append("\n## Ordens limitadas pendentes")
        rows = [[o.order_id, o.question[:60], o.side.upper(), cents(o.limit), f"{o.filled:g}/{o.shares:g}",
                 f"{o.queue_ahead:g}", o.expires[:16].replace("T", " "), o.strategy] for o in state.orders.values()]
        lines.append(table(rows, ["id", "Mercado", "Lado", "Limite", "Preenchido", "Fila inicial", "Expira (UTC)", "Estratégia"]))
    if state.closed:
        lines.append("\n## Últimas operações encerradas")
        rows = [[t.closed_at[:16].replace("T", " "), t.question[:60], t.side.upper(), "liquidação" if t.how == "settle" else "venda",
                 f"{cents(t.entry_price)} → {cents(t.exit_price)}", usd(t.invested), usd(t.pnl, sign=True), pct(t.roi, 1, True), t.strategy]
                for t in state.closed[-12:][::-1]]
        lines.append(table(rows, ["Encerrada (UTC)", "Mercado", "Lado", "Como", "Entrada → saída", "Investido", "PnL", "ROI", "Estratégia"]))
    return "\n".join(lines)
