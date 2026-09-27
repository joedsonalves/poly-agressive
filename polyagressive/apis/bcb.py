"""Banco Central do Brasil: expectativas do Focus (API Olinda) e séries do SGS. Tudo público e sem chave.

É a referência do meu scanner de macro Brasil — a categoria que eu posso operar de verdade pela Clear.
"""
from __future__ import annotations

import datetime as dt
from urllib.parse import quote

from polyagressive import http

OLINDA = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata"
SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados/ultimos/{n}?formato=json"

# Reuniões do Copom (2º dia = dia da decisão). Fonte: calendário divulgado pelo BC; conferir na virada do ano.
COPOM = {
    2026: ["2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-08-05", "2026-09-16", "2026-11-04", "2026-12-09"],
}


def copom_meeting_code(day: dt.date) -> str | None:
    """'R7/2026' para a reunião que decide em `day` (o código que o Focus usa)."""
    dates = COPOM.get(day.year) or []
    iso = day.isoformat()
    return f"R{dates.index(iso) + 1}/{day.year}" if iso in dates else None


def next_copom(after: dt.date) -> dt.date | None:
    for year in sorted(COPOM):
        for d in COPOM[year]:
            day = dt.date.fromisoformat(d)
            if day >= after:
                return day
    return None


def _olinda(resource: str, filt: str, top: int = 20, order: str = "Data desc") -> list[dict]:
    url = f"{OLINDA}/{resource}?$top={top}&$filter={quote(filt)}&$orderby={quote(order)}&$format=json"
    return (http.get(url) or {}).get("value") or []


def selic_expectation(meeting: str) -> dict | None:
    """Última pesquisa Focus para a Selic depois da reunião `meeting` (ex.: 'R7/2026'); base de cálculo 0 (todos)."""
    rows = _olinda("ExpectativasMercadoSelic", f"Reuniao eq '{meeting}' and baseCalculo eq 0", top=1)
    return rows[0] if rows else None


def monthly_expectation(indicator: str, ref_month: str) -> dict | None:
    """Focus mensal, ex.: indicator='IPCA', ref_month='09/2026'."""
    rows = _olinda("ExpectativaMercadoMensais", f"Indicador eq '{indicator}' and DataReferencia eq '{ref_month}' and baseCalculo eq 0", top=1)
    return rows[0] if rows else None


def quarterly_expectation(indicator: str, ref_quarter: str) -> dict | None:
    """Focus trimestral, ex.: indicator='PIB Total', ref_quarter='3/2026'."""
    rows = _olinda("ExpectativasMercadoTrimestrais", f"Indicador eq '{indicator}' and DataReferencia eq '{ref_quarter}' and baseCalculo eq 0", top=1)
    return rows[0] if rows else None


def annual_expectation(indicator: str, year: int) -> dict | None:
    rows = _olinda("ExpectativasMercadoAnuais", f"Indicador eq '{indicator}' and DataReferencia eq '{year}' and baseCalculo eq 0", top=1)
    return rows[0] if rows else None


def sgs(code: int, n: int = 5) -> list[tuple[str, float]]:
    """Últimos valores de uma série do SGS: 432 = meta Selic, 433 = IPCA mensal, 1 = dólar (venda), 7478 = IPCA-15."""
    rows = http.get(SGS.format(code=code, n=n)) or []
    out = []
    for r in rows:
        try:
            out.append((r["data"], float(str(r["valor"]).replace(",", "."))))
        except (KeyError, ValueError):
            continue
    return out


def current_selic() -> float | None:
    today = dt.date.today()
    vals = [(dt.datetime.strptime(d, "%d/%m/%Y").date(), v) for d, v in sgs(432, 20)]
    past = [v for d, v in vals if d <= today]
    return past[-1] if past else (vals[-1][1] if vals else None)
