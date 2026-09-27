"""Funções pequenas que eu uso no projeto todo: datas, números, JSON e console."""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import unicodedata
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
ET = ZoneInfo("America/New_York")


def setup_console() -> None:
    # No Windows o console vem em cp1252; eu forço UTF-8 para não quebrar acentos e símbolos.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def utcnow() -> dt.datetime:
    return dt.datetime.now(UTC)


def parse_ts(value) -> dt.datetime | None:
    """Converto os vários formatos de data das APIs em datetime UTC."""
    if value in (None, ""):
        return None
    if isinstance(value, dt.datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        return dt.datetime.fromtimestamp(ts, UTC)
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    s = re.sub(r"([+-]\d{2})$", r"\1:00", s)
    if "T" not in s and " " in s:
        s = s.replace(" ", "T", 1)
    # O Kalshi às vezes manda microssegundos com 6+ dígitos; o fromisoformat do 3.11 aceita até 6.
    s = re.sub(r"(\.\d{6})\d+", r"\1", s)
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        try:
            d = dt.datetime.fromisoformat(s[:10])
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return d.astimezone(UTC)


def iso(d: dt.datetime | None = None) -> str:
    return (d or utcnow()).astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def local_tz() -> ZoneInfo:
    from polyagressive import config

    return ZoneInfo(config.load().general.timezone)


def fmt_local(d: dt.datetime | None, with_date: bool = True) -> str:
    if d is None:
        return "-"
    d = d.astimezone(local_tz())
    return d.strftime("%d/%m %H:%M") if with_date else d.strftime("%H:%M")


def hours_until(d: dt.datetime | None, now: dt.datetime | None = None) -> float | None:
    if d is None:
        return None
    return ((d - (now or utcnow())).total_seconds()) / 3600.0


def to_float(value, default: float | None = None) -> float | None:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def usd(x: float | None, sign: bool = False) -> str:
    if x is None:
        return "-"
    s = f"{abs(x):,.2f}"
    prefix = "-" if x < 0 else ("+" if sign and x > 0 else "")
    return f"{prefix}${s}"


def pct(x: float | None, digits: int = 1, sign: bool = False) -> str:
    if x is None:
        return "-"
    return f"{x * 100:+.{digits}f}%" if sign else f"{x * 100:.{digits}f}%"


def cents(p: float | None) -> str:
    if p is None:
        return "-"
    return f"{p * 100:.1f}¢"


def slugify(text: str, max_len: int = 60) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:max_len].strip("-") or "x"


def norm_name(text: str) -> str:
    """Nome normalizado para casar times/pessoas entre fontes (sem acento, minúsculo, só letras e números)."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def table(rows: list[list], headers: list[str]) -> str:
    """Tabela markdown simples (serve para o console e para o Obsidian)."""
    def cell(v):
        return str(v).replace("|", "/").replace("\n", " ")

    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(out)


def jdump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
