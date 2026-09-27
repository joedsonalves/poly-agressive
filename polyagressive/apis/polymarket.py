"""Polymarket SÓ PARA LEITURA: preço do mesmo evento em outra bolsa é uma referência independente.

Operar no Polymarket a partir do Brasil é proibido (geobloqueio); ler dado público não é. Nunca há ordem aqui.
"""
from __future__ import annotations

from polyagressive import http

GAMMA = "https://gamma-api.polymarket.com"


def search(query: str, limit: int = 6) -> list[dict]:
    res = http.get(f"{GAMMA}/public-search", params={"q": query, "limit_per_type": limit, "events_status": "active"})
    return (res or {}).get("events") or []


def market_lines(event: dict, max_markets: int = 10) -> list[str]:
    """Linhas curtas 'opção: bid/ask' de um evento da busca (preço do primeiro outcome, normalmente o SIM)."""
    out = []
    for m in (event.get("markets") or [])[:max_markets]:
        if m.get("closed"):
            continue
        name = m.get("groupItemTitle") or m.get("question") or ""
        bid, ask, last = m.get("bestBid"), m.get("bestAsk"), m.get("lastTradePrice")
        out.append(f"  - {name}: bid {bid} / ask {ask} (último {last}) — slug {m.get('slug')}")
    return out
