"""Performance por estratégia e por categoria: é daqui que sai a decisão de colocar dinheiro real ou não.

Além de PnL e ROI, olho o que importa para big shot: preço médio de entrada, taxa de acerto contra a taxa que o
preço implicava (se eu compro a 25¢ e acerto 25%, não tenho edge nenhum), múltiplo médio dos acertos e Brier da
minha probabilidade usada contra o do mercado na entrada.
"""
from __future__ import annotations

from collections import defaultdict

from polyagressive.paper.ledger import LedgerState
from polyagressive.util import pct, table, usd

CRITERIA = {"min_closed": 50}
LEGAL_REAL = {"macro_br", "economics", "financials", "commodities", "sports"}  # sports só pela Betfair/casas licenciadas


def _rows(state: LedgerState, marks: dict, key) -> list[dict]:
    by = defaultdict(lambda: {"n": 0, "wins": 0, "pnl": 0.0, "invested": 0.0, "entry": [], "bm": [], "bk": [],
                              "open": 0, "open_cost": 0.0, "unreal": 0.0, "clv": [], "win_mult": []})
    for t in state.closed:
        d = by[key(t) or "?"]
        d["n"] += 1
        d["wins"] += t.pnl > 0
        d["pnl"] += t.pnl
        d["invested"] += t.invested
        if t.entry_price is not None:
            d["entry"].append(t.entry_price)
            d["clv"].append(t.exit_price - t.entry_price)
        if t.pnl > 0 and t.invested > 0:
            d["win_mult"].append((t.pnl + t.invested) / t.invested)
        if t.how == "settle" and t.exit_price in (0.0, 1.0):
            y = t.exit_price
            if t.prob_used is not None:
                d["bm"].append((t.prob_used - y) ** 2)
            ref = t.market_price if t.market_price is not None else t.entry_price
            if ref is not None:
                d["bk"].append((ref - y) ** 2)
    for p in state.positions.values():
        d = by[key(p) or "?"]
        d["open"] += 1
        d["open_cost"] += p.cost
        bid = (marks.get(p.token_id) or (None, None))[0]
        if bid is not None:
            d["unreal"] += p.shares * bid - p.cost
            if p.entry_price is not None:
                d["clv"].append(bid - p.entry_price)
    out = []
    for name, d in sorted(by.items(), key=lambda kv: -kv[1]["pnl"]):
        n = d["n"]
        brier_m = sum(d["bm"]) / len(d["bm"]) if d["bm"] else None
        brier_k = sum(d["bk"]) / len(d["bk"]) if d["bk"] else None
        clv = sum(d["clv"]) / len(d["clv"]) if d["clv"] else None
        roi = d["pnl"] / d["invested"] if d["invested"] else None
        avg_entry = sum(d["entry"]) / len(d["entry"]) if d["entry"] else None
        out.append({
            "name": name, "closed": n, "hit_rate": d["wins"] / n if n else None, "implied_hit": avg_entry,
            "pnl": d["pnl"], "roi": roi, "avg_entry": avg_entry,
            "win_multiple": sum(d["win_mult"]) / len(d["win_mult"]) if d["win_mult"] else None,
            "brier_model": brier_m, "brier_market": brier_k, "clv": clv,
            "open": d["open"], "open_cost": d["open_cost"], "unrealized": d["unreal"],
            "ready": bool(n >= CRITERIA["min_closed"] and (roi or 0) > 0 and clv is not None and clv > 0
                          and brier_m is not None and brier_k is not None and brier_m < brier_k),
        })
    return out


def performance_rows(state: LedgerState, marks: dict, by: str = "strategy") -> list[dict]:
    if by == "category":
        return _rows(state, marks, lambda x: getattr(x, "category", ""))
    return _rows(state, marks, lambda x: getattr(x, "strategy", ""))


def _table(rows: list[dict], label: str) -> str:
    body = [[
        r["name"], r["closed"], pct(r["hit_rate"]) if r["hit_rate"] is not None else "-",
        pct(r["implied_hit"]) if r["implied_hit"] is not None else "-", usd(r["pnl"], sign=True),
        pct(r["roi"], 1, True) if r["roi"] is not None else "-",
        f"{r['win_multiple']:.1f}x" if r["win_multiple"] is not None else "-",
        f"{r['brier_model']:.3f}" if r["brier_model"] is not None else "-",
        f"{r['brier_market']:.3f}" if r["brier_market"] is not None else "-",
        f"{r['clv'] * 100:+.1f}¢" if r["clv"] is not None else "-", r["open"], usd(r["unrealized"], sign=True),
        "SIM" if r["ready"] else "não",
    ] for r in rows]
    return table(body, [label, "Encerradas", "Acerto", "Acerto implícito", "PnL", "ROI", "Múltiplo dos acertos",
                        "Brier meu", "Brier mercado", "CLV", "Abertas", "Não realizado", "Pronta p/ real"])


def performance_view(state: LedgerState, marks: dict) -> str:
    lines = ["# Performance (PAPER)", ""]
    s_rows = performance_rows(state, marks, "strategy")
    if not s_rows:
        lines.append("Ainda sem operações.")
        return "\n".join(lines)
    lines += ["## Por estratégia", _table(s_rows, "Estratégia"), "", "## Por categoria", _table(performance_rows(state, marks, "category"), "Categoria")]
    lines += [
        "",
        "- **Acerto × acerto implícito**: comprando a 25¢ eu preciso acertar mais de 25% (mais a taxa) para ganhar. É a",
        "  primeira coisa que mostra se o big shot tem fundamento ou é bilhete de loteria.",
        "- **Brier** (menor é melhor): minha probabilidade usada contra o preço do mercado na entrada, nas liquidadas.",
        "- **CLV**: quanto o preço andou a meu favor depois da entrada. Positivo e consistente é o melhor sinal precoce.",
        f"- Critério para dinheiro real: ≥ {CRITERIA['min_closed']} encerradas, ROI > 0, Brier meu < Brier do mercado, CLV > 0 "
        "— e só em categoria com caminho legal no Brasil (macro pela Clear; esporte pela Betfair/casas licenciadas).",
    ]
    return "\n".join(lines)


def closed_table(state: LedgerState, limit: int = 40) -> str:
    """As operações encerradas no mesmo formato da tabela do Poly-Predictor que eu uso para acompanhar."""
    rows = [[
        (t.closed_at or "")[:16].replace("T", " "), f"{t.question[:80]}", t.side.upper(),
        "liquidação" if t.how == "settle" else "venda",
        f"{(t.entry_price or 0) * 100:.1f}¢ → {t.exit_price * 100:.1f}¢", usd(t.invested), usd(t.pnl, sign=True),
        pct(t.roi, 1, True), t.strategy,
    ] for t in state.closed[-limit:][::-1]]
    return table(rows, ["Encerrada (UTC)", "Mercado", "Lado", "Como", "Entrada → saída", "Investido", "PnL", "ROI", "Estratégia"])
