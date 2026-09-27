"""Kalshi: API pública (sem autenticação) para catálogo, eventos, livro de ofertas, negócios e liquidação.

Preços chegam em dólares como texto ("0.4200") e quantidades com sufixo _fp ("12.00"). O livro só lista ofertas de
COMPRA dos dois lados: o ask do SIM é 1 − melhor bid do NÃO (e vice-versa). Os tokens que eu uso no ledger têm o
formato "<ticker>:yes" / "<ticker>:no".
"""
from __future__ import annotations

import time
from collections.abc import Iterator
from urllib.parse import quote

from polyagressive import http

BASE = "https://api.elections.kalshi.com/trade-api/v2"


def num(x) -> float | None:
    try:
        return None if x is None or x == "" else float(x)
    except (TypeError, ValueError):
        return None


def _get(path: str, params: dict | None = None, retries: int = 3):
    return http.get(f"{BASE}{path}", params=params, retries=retries)


def throttle() -> None:
    # Sem chave eu fico bem abaixo do limite básico (~20 leituras/s) nas varreduras longas.
    time.sleep(0.08)


def iter_markets(**params) -> Iterator[dict]:
    """Percorro /markets seguindo o cursor. Os combos multivariados (parlays) ficam de fora."""
    p = {"limit": 1000, "mve_filter": "exclude", **{k: v for k, v in params.items() if v is not None}}
    cursor = None
    while True:
        if cursor:
            p["cursor"] = cursor
        page = _get("/markets", p) or {}
        markets = page.get("markets") or []
        yield from markets
        cursor = page.get("cursor")
        if not cursor or not markets:
            return
        throttle()


def market(ticker: str) -> dict | None:
    try:
        return (_get(f"/markets/{quote(ticker)}") or {}).get("market")
    except http.HttpError as exc:
        if exc.status == 404:
            return None
        raise


def markets_by_tickers(tickers: list[str]) -> list[dict]:
    out: list[dict] = []
    ids = list(dict.fromkeys(t for t in tickers if t))
    for i in range(0, len(ids), 50):  # URL curta o bastante
        out += list(iter_markets(tickers=",".join(ids[i : i + 50])))
    return out


def event(event_ticker: str, nested: bool = True) -> dict | None:
    """Evento com os mercados dentro (todos os buckets/lados do mesmo acontecimento)."""
    try:
        raw = _get(f"/events/{quote(event_ticker)}", {"with_nested_markets": "true" if nested else "false"}) or {}
    except http.HttpError as exc:
        if exc.status == 404:
            return None
        raise
    ev = raw.get("event") or {}
    if nested and not ev.get("markets") and raw.get("markets"):
        ev["markets"] = raw["markets"]
    return ev or None


def iter_events(**params) -> Iterator[dict]:
    p = {"limit": 200, **{k: v for k, v in params.items() if v is not None}}
    cursor = None
    while True:
        if cursor:
            p["cursor"] = cursor
        page = _get("/events", p) or {}
        events = page.get("events") or []
        yield from events
        cursor = page.get("cursor")
        if not cursor or not events:
            return
        throttle()


def orderbook(ticker: str, depth: int | None = None) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """(bids do SIM, bids do NÃO), cada um do melhor para o pior preço."""
    raw = _get(f"/markets/{quote(ticker)}/orderbook", {"depth": depth} if depth else None) or {}
    ob = raw.get("orderbook_fp") or {}
    if ob:
        yes = [(float(p), float(q)) for p, q in ob.get("yes_dollars") or []]
        no = [(float(p), float(q)) for p, q in ob.get("no_dollars") or []]
    else:  # formato antigo, em centavos
        ob = raw.get("orderbook") or {}
        yes = [(p / 100, float(q)) for p, q in ob.get("yes") or []]
        no = [(p / 100, float(q)) for p, q in ob.get("no") or []]
    return sorted(yes, key=lambda x: -x[0]), sorted(no, key=lambda x: -x[0])


def trades(ticker: str, min_ts: int | None = None, max_pages: int = 10) -> list[dict]:
    """Negócios públicos do mercado (mais novos primeiro), desde `min_ts` (epoch em segundos)."""
    out: list[dict] = []
    p: dict = {"ticker": ticker, "limit": 1000}
    if min_ts:
        p["min_ts"] = int(min_ts)
    cursor = None
    for _ in range(max_pages):
        if cursor:
            p["cursor"] = cursor
        page = _get("/markets/trades", p) or {}
        rows = page.get("trades") or []
        out += rows
        cursor = page.get("cursor")
        if not cursor or not rows:
            break
        throttle()
    return out


_SERIES: dict[str, dict] = {}


def series(ticker: str) -> dict:
    """Metadados da série (categoria, tipo de taxa, multiplicador); guardo em memória, mudam muito pouco."""
    if ticker not in _SERIES:
        try:
            _SERIES[ticker] = (_get(f"/series/{quote(ticker)}") or {}).get("series") or {}
        except http.HttpError:
            _SERIES[ticker] = {}
    return _SERIES[ticker]


def series_list() -> list[dict]:
    return (_get("/series", {"limit": 1000}) or {}).get("series") or []


def candlesticks(series_ticker: str, ticker: str, start_ts: int, end_ts: int, period: int = 60) -> list[dict]:
    """Candles do mercado (bid/ask/preço do SIM por período de `period` minutos: 1, 60 ou 1440)."""
    raw = _get(f"/series/{quote(series_ticker)}/markets/{quote(ticker)}/candlesticks",
               {"start_ts": start_ts, "end_ts": end_ts, "period_interval": period}) or {}
    return raw.get("candlesticks") or []


def exchange_status() -> dict:
    return _get("/exchange/status") or {}


# ---------------------------------------------------------------- tokens
def token(ticker: str, side: str) -> str:
    return f"{ticker}:{side.lower()}"


def parse_token(token_id: str) -> tuple[str, str] | None:
    """'KXHIGHNY-26SEP28-T71:no' → ('KXHIGHNY-26SEP28-T71', 'no')."""
    ticker, _, side = str(token_id).rpartition(":")
    return (ticker, side) if ticker and side in ("yes", "no") else None


def series_of(ticker_or_event: str) -> str:
    return (ticker_or_event or "").split("-")[0]


def looks_like_ticker(ref: str) -> bool:
    """Tickers do Kalshi são MAIÚSCULOS com hífens."""
    ref = ref.strip()
    return bool(ref) and ref == ref.upper() and any(c.isalpha() for c in ref) and ref[:2].isalpha()
