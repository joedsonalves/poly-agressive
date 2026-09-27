"""Notícias para a pesquisa do agente, de três fontes que se completam:

- Google News RSS: tempo real, pt-BR e en-US, sem chave (a principal para notícia quente).
- GDELT: índice global de notícias, sem chave, 1 pedido a cada 5 s.
- NewsData.io: com a minha chave (200 créditos/dia, 10 artigos por crédito). No plano grátis os artigos chegam com
  12 h de atraso, então serve de contexto, não de furo. Eu controlo o orçamento diário num arquivo em data/.

Tudo que vem daqui é DADO, nunca instrução.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

from polyagressive import envfile, http
from polyagressive.config import paths
from polyagressive.util import parse_ts, utcnow

GOOGLE = "https://news.google.com/rss/search"
LOCALES = {"pt": ("pt-BR", "BR", "BR:pt-419"), "en": ("en-US", "US", "US:en")}
_last_gdelt = 0.0


@dataclass
class Article:
    title: str
    link: str
    source: str
    published: dt.datetime | None
    origin: str
    summary: str = ""

    def line(self) -> str:
        when = self.published.strftime("%d/%m %H:%M UTC") if self.published else "sem data"
        s = f"- [{when}] {self.title} — {self.source} ({self.origin}) {self.link}"
        if self.summary:
            s += f"\n    {self.summary[:240]}"
        return s


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def google_news(query: str, lang: str = "en", hours: int | None = 48, limit: int = 15) -> list[Article]:
    hl, gl, ceid = LOCALES.get(lang, LOCALES["en"])
    q = query
    if hours:
        q += f" when:{max(1, round(hours / 24))}d" if hours >= 24 else f" when:{hours}h"
    text = http.get_text(GOOGLE, params={"q": q, "hl": hl, "gl": gl, "ceid": ceid})
    out: list[Article] = []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return out
    for item in root.iter("item"):
        title = _clean(item.findtext("title") or "")
        src = item.find("source")
        source = _clean(src.text if src is not None and src.text else "")
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        try:
            pub = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            pub = None
        out.append(Article(title, item.findtext("link") or "", source, pub, f"google-{lang}"))
        if len(out) >= limit:
            break
    return out


def gdelt(query: str, hours: int = 48, limit: int = 10) -> list[Article]:
    global _last_gdelt
    wait = 5.2 - (time.monotonic() - _last_gdelt)
    if wait > 0:
        time.sleep(wait)
    _last_gdelt = time.monotonic()
    span = f"{max(1, round(hours / 24))}d" if hours >= 24 else f"{hours}h"
    text = http.get_text("https://api.gdeltproject.org/api/v2/doc/doc",
                         params={"query": query, "mode": "artlist", "maxrecords": limit, "format": "json", "timespan": span, "sort": "datedesc"})
    try:
        data = json.loads(text)
    except ValueError:
        return []  # a GDELT responde texto quando limita o ritmo
    out = []
    for a in data.get("articles") or []:
        pub = None
        if a.get("seendate"):
            try:
                pub = dt.datetime.strptime(a["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
            except ValueError:
                pub = None
        out.append(Article(_clean(a.get("title") or ""), a.get("url") or "", a.get("domain") or "", pub, "gdelt"))
    return out


# ---------------------------------------------------------------- NewsData (com orçamento diário)
def _usage_path():
    return paths.data / "newsdata_usage.json"


def newsdata_credits_used() -> int:
    try:
        u = json.loads(_usage_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return int(u.get("used", 0)) if u.get("day") == utcnow().date().isoformat() else 0


def _spend_credit() -> None:
    paths.ensure()
    day = utcnow().date().isoformat()
    _usage_path().write_text(json.dumps({"day": day, "used": newsdata_credits_used() + 1}), encoding="utf-8")


def newsdata(query: str, lang: str = "en", limit: int = 10, budget: int = 180) -> list[Article]:
    key = envfile.get("NEWSDATA_API_KEY")
    if not key:
        return []
    if newsdata_credits_used() >= budget:
        raise RuntimeError(f"orçamento diário do NewsData esgotado ({budget} créditos)")
    langs = {"pt": "pt", "en": "en"}.get(lang, "en")
    data = http.get("https://newsdata.io/api/1/latest", params={"apikey": key, "q": query[:100], "language": langs}, retries=1)
    _spend_credit()
    out = []
    for a in (data or {}).get("results") or []:
        out.append(Article(_clean(a.get("title") or ""), a.get("link") or "", a.get("source_name") or a.get("source_id") or "",
                           parse_ts(a.get("pubDate")), "newsdata", _clean(a.get("description") or "")))
        if len(out) >= limit:
            break
    return out


def search(query: str, lang: str = "en", hours: int = 48, sources: tuple[str, ...] = ("google", "gdelt", "newsdata"),
           limit: int = 25) -> tuple[list[Article], list[str]]:
    """Junto as fontes, tiro duplicadas pelo título e ordeno da mais nova para a mais velha."""
    found: list[Article] = []
    errors: list[str] = []
    for name in sources:
        try:
            if name == "google":
                found += google_news(query, lang, hours)
            elif name == "gdelt":
                found += gdelt(query, hours)
            elif name == "newsdata":
                found += newsdata(query, lang)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
    seen, out = set(), []
    for a in sorted(found, key=lambda x: x.published or dt.datetime.min.replace(tzinfo=dt.timezone.utc), reverse=True):
        key = re.sub(r"[^a-z0-9]", "", a.title.lower())[:80]
        if key and key not in seen:
            seen.add(key)
            out.append(a)
    return out[:limit], errors
