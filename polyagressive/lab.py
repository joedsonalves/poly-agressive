"""Laboratório de calibração: toda estimativa do agente (operada ou não) vira uma linha, e eu meço se ele enxerga
melhor que o mercado.

- `forecast`: prob do agente (bruta), a da segunda opinião cega (quando houver), a usada (misturada) e o preço do
  mercado no momento, para o lado avaliado.
- `resolution`: o resultado oficial do mercado, anexado quando ele liquida.

Métricas (última estimativa de cada mercado/lado antes do resultado): Brier e log-loss do agente bruto, do cego,
do misturado e do mercado; habilidade = 1 − Brier(misturado) / Brier(mercado); e o peso ótimo do agente na mistura
por categoria (é daqui que sai o ajuste de `agent.model_weight`).
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

from polyagressive import exchange
from polyagressive.config import paths
from polyagressive.util import iso, pct, table

BUCKETS = [(0.0, 0.10, "< 10¢"), (0.10, 0.25, "10–25¢"), (0.25, 0.45, "25–45¢"), (0.45, 0.67, "45–67¢"), (0.67, 1.01, "> 67¢")]


def _path() -> Path:
    return paths.forecasts


def rows() -> list[dict]:
    p = _path()
    if not p.exists():
        return []
    out = []
    with open(p, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    return out


def _append(obj: dict) -> dict:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    obj = {"ts": iso(), **obj}
    with open(p, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False) + "\n")
    return obj


def record(*, ticker: str, event_ticker: str, side: str, category: str, prob_raw: float, prob_used: float | None,
           market_price: float | None, ask: float | None, hours: float | None, source: str, strategy: str = "",
           prob_blind: float | None = None, heartbeat: int | None = None, note: str = "") -> dict:
    return _append({
        "type": "forecast", "ticker": ticker, "event_ticker": event_ticker, "side": side, "category": category,
        "prob_raw": round(prob_raw, 4), "prob_blind": round(prob_blind, 4) if prob_blind is not None else None,
        "prob_used": round(prob_used, 4) if prob_used is not None else None,
        "market_price": round(market_price, 4) if market_price is not None else None,
        "ask": ask, "hours": round(hours, 2) if hours is not None else None, "source": source, "strategy": strategy,
        "heartbeat": heartbeat, "note": note[:300],
    })


def resolve(limit: int = 1500) -> dict:
    """Anexo o resultado dos mercados já liquidados que ainda não têm resolução no registro."""
    data = rows()
    done = {r["ticker"] for r in data if r.get("type") == "resolution"}
    pending = sorted({r["ticker"] for r in data if r.get("type") == "forecast" and r["ticker"] not in done})[:limit]
    if not pending:
        return {"pendentes": 0, "resolvidos": 0}
    paid = exchange.payouts(pending)
    for t, v in paid.items():
        _append({"type": "resolution", "ticker": t, "value": v})
    return {"pendentes": len(pending), "resolvidos": len(paid)}


def _last_forecasts(data: list[dict]) -> list[dict]:
    """Última estimativa de cada (mercado, lado) com o resultado anexado."""
    res = {r["ticker"]: float(r["value"]) for r in data if r.get("type") == "resolution"}
    last: dict[tuple[str, str], dict] = {}
    for r in data:
        if r.get("type") == "forecast" and r["ticker"] in res:
            last[(r["ticker"], r["side"])] = r
    out = []
    for (t, side), r in last.items():
        v = res[t]
        y = v if side == "yes" else 1 - v
        if y not in (0.0, 1.0):
            continue  # liquidação fracionada não entra no Brier
        out.append({**r, "y": y})
    return out


def _brier(ps: list[float], ys: list[float]) -> float:
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ps)


def _logloss(ps: list[float], ys: list[float]) -> float:
    eps = 1e-4
    return -sum(y * math.log(min(max(p, eps), 1 - eps)) + (1 - y) * math.log(1 - min(max(p, eps), 1 - eps)) for p, y in zip(ps, ys)) / len(ps)


def _best_weight(items: list[dict]) -> float | None:
    """Peso do agente (0..1, passo 0,05) que minimiza o Brier da mistura com o mercado."""
    pairs = [(r["prob_raw"], r["market_price"], r["y"]) for r in items if r.get("market_price") is not None]
    if len(pairs) < 20:
        return None
    best_w, best_b = None, None
    for k in range(21):
        w = k / 20
        b = sum((w * p + (1 - w) * m - y) ** 2 for p, m, y in pairs) / len(pairs)
        if best_b is None or b < best_b - 1e-12:
            best_w, best_b = w, b
    return best_w


def scores(data: list[dict] | None = None) -> list[dict]:
    items = _last_forecasts(rows() if data is None else data)
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in items:
        groups["todas"].append(r)
        groups[f"cat:{r.get('category') or '?'}"].append(r)
        mp = r.get("market_price")
        if mp is not None:
            for lo, hi, name in BUCKETS:
                if lo <= mp < hi:
                    groups[f"preço:{name}"].append(r)
                    break
    out = []
    for key, its in sorted(groups.items(), key=lambda kv: (kv[0] != "todas", kv[0])):
        with_mkt = [r for r in its if r.get("market_price") is not None]
        if not with_mkt:
            continue
        ys = [r["y"] for r in with_mkt]
        raw = [r["prob_raw"] for r in with_mkt]
        used = [r["prob_used"] if r.get("prob_used") is not None else r["prob_raw"] for r in with_mkt]
        mkt = [r["market_price"] for r in with_mkt]
        blind = [(r["prob_blind"], r["y"]) for r in with_mkt if r.get("prob_blind") is not None]
        b_used, b_mkt = _brier(used, ys), _brier(mkt, ys)
        out.append({
            "grupo": key, "n": len(with_mkt), "acerto_mercado_base": sum(ys) / len(ys),
            "brier_agente": _brier(raw, ys), "brier_cego": _brier([p for p, _ in blind], [y for _, y in blind]) if blind else None,
            "brier_usado": b_used, "brier_mercado": b_mkt,
            "logloss_usado": _logloss(used, ys), "logloss_mercado": _logloss(mkt, ys),
            "habilidade": 1 - b_used / b_mkt if b_mkt > 0 else None,
            "peso_otimo": _best_weight(with_mkt),
        })
    return out


def lab_view() -> str:
    data = rows()
    n_f = sum(1 for r in data if r.get("type") == "forecast")
    n_r = sum(1 for r in data if r.get("type") == "resolution")
    lines = ["# Laboratório de calibração", f"{n_f} estimativas registradas, {n_r} mercados resolvidos.", ""]
    sc = scores(data)
    if not sc:
        lines.append("Ainda sem estimativas resolvidas. O Brier começa a aparecer quando os primeiros mercados liquidarem.")
        return "\n".join(lines)
    rows_ = [[s["grupo"], s["n"], f"{s['brier_agente']:.4f}", f"{s['brier_cego']:.4f}" if s["brier_cego"] is not None else "-",
              f"{s['brier_usado']:.4f}", f"{s['brier_mercado']:.4f}",
              pct(s["habilidade"], 1, True) if s["habilidade"] is not None else "-",
              f"{s['peso_otimo']:.2f}" if s["peso_otimo"] is not None else "-"] for s in sc]
    lines.append(table(rows_, ["Grupo", "N", "Brier agente", "Brier cego", "Brier usado", "Brier mercado", "Habilidade", "Peso ótimo"]))
    lines += [
        "",
        "- **Habilidade** = 1 − Brier(usado) / Brier(mercado). Positiva: a mistura agente × mercado previu melhor que o preço.",
        "- **Peso ótimo**: o `agent.model_weight` que teria minimizado o Brier nesse grupo (aparece com ≥ 20 casos).",
        "- A estimativa **cega** é a do subagente que não vê o preço; se ela for melhor que a bruta, o agente está ancorando.",
    ]
    return "\n".join(lines)
