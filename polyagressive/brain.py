"""Ponte com o cérebro Obsidian (`brain/`): notas por evento, diário e painéis gerados pelo motor."""
from __future__ import annotations

from pathlib import Path

from polyagressive.config import paths
from polyagressive.models import Market
from polyagressive.util import fmt_local, iso, local_tz, utcnow

MARKETS_DIR = "03 - Mercados"
JOURNAL_DIR = "04 - Diário"
PANEL_DIR = "07 - Painel"


def parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    meta = {}
    for line in text[3:end].splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta


def market_notes() -> dict[str, dict]:
    """evento → frontmatter de cada nota em 03 - Mercados."""
    out: dict[str, dict] = {}
    folder = paths.brain / MARKETS_DIR
    if not folder.exists():
        return out
    for f in folder.glob("*.md"):
        try:
            meta = parse_frontmatter(f.read_text(encoding="utf-8"))
        except OSError:
            continue
        meta["_arquivo"] = f"{MARKETS_DIR}/{f.name}"
        out[meta.get("evento") or f.stem] = meta
    return out


def note_path(event_ticker: str) -> Path:
    return paths.brain / MARKETS_DIR / f"{event_ticker}.md"


def create_market_note(m: Market, price: float | None) -> tuple[Path, bool]:
    path = note_path(m.event_ticker or m.ticker)
    if path.exists():
        return path, False
    now = iso()
    rules = (m.rules or "").strip().replace("\n\n", "\n")
    rules = rules[:1800] + ("…" if len(rules) > 1800 else "")
    title = (m.event_title or m.title).replace('"', "'")
    content = f"""---
evento: {m.event_ticker or m.ticker}
ticker: {m.ticker}
titulo: "{title}"
categoria: {m.category}
serie: {m.series_ticker}
link: {m.url}
resolve: {iso(m.resolves_at) if m.resolves_at else ''}
criado: {now}
atualizado: {now}
preco_na_analise: {price if price is not None else ''}
lado:
prob_agente:
prob_cega:
prob_usada:
decisao: pendente
revisar_apos:
tags: [mercado, {m.category}]
---

# {m.event_title or m.title}

> [!info] Regras de resolução (Kalshi)
> {rules.replace(chr(10), chr(10) + '> ')}
> Fonte: {m.settlement_sources or '-'}

## A pergunta numa frase
- O que faz resolver SIM, qual a fonte oficial e o prazo (com fuso):

## Taxa-base (visão de fora)
-

## Fatos datados (com fonte e data de publicação)
-

## Visão de dentro (o que é específico deste caso)
-

## Segunda opinião cega (subagente sem o preço)
-

## Por que o mercado pode estar certo
-

## Estimativa final e decisão
- Lado:
- Minha probabilidade:
- Preço / prob usada / edge:
- Decisão (comprei | ordem | passar | vendi | monitorar):

## Histórico
- {fmt_local(utcnow())}: nota criada com {m.yes_sub_title or 'SIM'} a {f'{price * 100:.1f}¢' if price is not None else '?'}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return path, True


def journal_path(day=None) -> Path:
    day = day or utcnow().astimezone(local_tz()).date()
    return paths.brain / JOURNAL_DIR / f"{day.isoformat()}.md"


def append_journal(title: str, lines: list[str]) -> None:
    path = journal_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(f"---\ntags: [diario]\n---\n# Diário {path.stem}\n\nVoltar: [[00 - Home]]\n", encoding="utf-8", newline="\n")
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(f"\n### {fmt_local(utcnow(), with_date=False)} — {title}\n")
        for line in lines:
            fh.write(f"- {line}\n")


def write_panel(name: str, content: str) -> None:
    path = paths.brain / PANEL_DIR / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    header = f"---\ntags: [painel]\natualizado: {iso()}\n---\n> Gerado automaticamente pelo motor em {fmt_local(utcnow())}. Não edite à mão.\n\n"
    path.write_text(header + content + "\n", encoding="utf-8", newline="\n")
