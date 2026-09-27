"""Catálogo local (SQLite) do Kalshi inteiro.

A varredura completa passa por todos os mercados abertos (~120 mil, sem os combos) em ~3,5 min, então ela roda de
tempos em tempos (catalog.full_sweep_hours) num processo em segundo plano e guarda só os mercados ativos (com
negócio em 24 h ou posições em aberto) mais as séries prioritárias. A cada heartbeat eu atualizo o que importa:
as séries prioritárias (clima e macro Brasil), os mercados onde tenho posição ou ordem e os candidatos do radar.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import sqlite3
import time
from collections.abc import Iterable
from dataclasses import fields

from polyagressive import config
from polyagressive.apis import kalshi
from polyagressive.config import paths
from polyagressive.models import Market, category_for
from polyagressive.util import iso, parse_ts, utcnow

log = logging.getLogger(__name__)

FIELDS = [f.name for f in fields(Market)]
DATE_FIELDS = {f.name for f in fields(Market) if "datetime" in str(f.type)}
BOOL_FIELDS = {"maker_fees", "can_close_early"}
PRIORITY_CATEGORIES = ("weather", "macro_br")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS markets (
  {", ".join(f + (" TEXT PRIMARY KEY" if f == "ticker" else "") for f in FIELDS)},
  seen_at TEXT,
  price_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_markets_event ON markets(event_ticker);
CREATE INDEX IF NOT EXISTS ix_markets_series ON markets(series_ticker);
CREATE INDEX IF NOT EXISTS ix_markets_cat ON markets(category);
CREATE INDEX IF NOT EXISTS ix_markets_exp ON markets(expected_expiration);
CREATE TABLE IF NOT EXISTS series (
  ticker TEXT PRIMARY KEY,
  kalshi_category TEXT,
  category TEXT,
  title TEXT,
  frequency TEXT,
  fee_type TEXT,
  fee_multiplier REAL,
  sources TEXT,
  tags TEXT
);
CREATE TABLE IF NOT EXISTS events (
  event_ticker TEXT PRIMARY KEY,
  series_ticker TEXT,
  title TEXT,
  sub_title TEXT,
  competition TEXT,
  mutually_exclusive INTEGER,
  seen_at TEXT
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS marks (
  token_id TEXT NOT NULL,
  ts TEXT NOT NULL,
  bid REAL,
  ask REAL,
  PRIMARY KEY (token_id, ts)
);
"""

MAX_RULES = 4000  # as regras completas eu busco sob demanda em `pa market`


def _to_db(m: Market) -> tuple:
    row = m.to_row()
    out = []
    for f in FIELDS:
        v = row[f]
        if f == "rules" and v:
            v = v[:MAX_RULES]
        elif f in BOOL_FIELDS:
            v = int(bool(v))
        out.append(v)
    return tuple(out)


def _from_db(r: sqlite3.Row) -> Market:
    kw = {}
    for f in FIELDS:
        v = r[f]
        if f in DATE_FIELDS:
            v = parse_ts(v)
        elif f in BOOL_FIELDS:
            v = bool(v)
        elif v is None and f in ("volume", "volume_24h", "open_interest"):
            v = 0.0
        elif v is None and f == "fee_multiplier":
            v = 1.0
        elif v is None and f in ("title", "yes_sub_title", "no_sub_title", "event_title", "category", "kalshi_category",
                                   "competition", "status", "strike_type", "rules", "settlement_sources", "result",
                                   "event_ticker", "series_ticker", "market_type"):
            v = ""
        kw[f] = v
    return Market(**kw)


class Catalog:
    def __init__(self, path=None):
        paths.ensure()
        self.db = sqlite3.connect(path or paths.catalog_db, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        # Migração simples: coluna nova entra sem precisar apagar o catálogo.
        have = {r[1] for r in self.db.execute("PRAGMA table_info(markets)")}
        for col in FIELDS + ["seen_at", "price_at"]:
            if col not in have:
                self.db.execute(f"ALTER TABLE markets ADD COLUMN {col}")
        self.db.commit()
        self._series: dict[str, dict] | None = None
        self._events: dict[str, dict] | None = None

    def close(self) -> None:
        self.db.close()

    # ---------- meta ----------
    def meta_get(self, key: str, default=None):
        r = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default

    def meta_set(self, key: str, value) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (key, json.dumps(value)))
        self.db.commit()

    # ---------- séries e eventos ----------
    def refresh_series(self) -> int:
        rows = []
        for s in kalshi.series_list():
            t = s.get("ticker")
            if not t:
                continue
            rows.append((
                t, s.get("category"), category_for(t, s.get("category") or "", s.get("title") or ""), s.get("title"),
                s.get("frequency"), s.get("fee_type"), kalshi.num(s.get("fee_multiplier")),
                json.dumps([x.get("url") for x in s.get("settlement_sources") or [] if x.get("url")]),
                json.dumps(s.get("tags") or []),
            ))
        self.db.executemany("INSERT OR REPLACE INTO series VALUES(?,?,?,?,?,?,?,?,?)", rows)
        self.db.commit()
        self.meta_set("series_at", iso())
        self._series = None
        return len(rows)

    def series_info(self) -> dict[str, dict]:
        if self._series is None:
            if self.db.execute("SELECT 1 FROM series LIMIT 1").fetchone() is None:
                self.refresh_series()
            self._series = {
                r["ticker"]: {"category": r["kalshi_category"], "title": r["title"], "frequency": r["frequency"],
                              "fee_type": r["fee_type"], "fee_multiplier": r["fee_multiplier"],
                              "settlement_sources": [{"url": u} for u in json.loads(r["sources"] or "[]")],
                              "internal": r["category"]}
                for r in self.db.execute("SELECT * FROM series")
            }
        return self._series

    def upsert_events(self, events: Iterable[dict], seen_at: str | None = None) -> int:
        seen_at = seen_at or iso()
        rows = [
            (e["event_ticker"], e.get("series_ticker") or kalshi.series_of(e["event_ticker"]), e.get("title"),
             e.get("sub_title"), str((e.get("product_metadata") or {}).get("competition") or ""),
             int(bool(e.get("mutually_exclusive"))), seen_at)
            for e in events if e.get("event_ticker")
        ]
        self.db.executemany("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?)", rows)
        self.db.commit()
        self._events = None
        return len(rows)

    def events_info(self) -> dict[str, dict]:
        if self._events is None:
            self._events = {
                r["event_ticker"]: {"title": r["title"], "sub_title": r["sub_title"], "category": None,
                                    "product_metadata": {"competition": r["competition"]},
                                    "mutually_exclusive": bool(r["mutually_exclusive"])}
                for r in self.db.execute("SELECT * FROM events")
            }
        return self._events

    def to_markets(self, raws: Iterable[dict]) -> list[Market]:
        series, events = self.series_info(), self.events_info()
        out = []
        for raw in raws:
            ev = raw.get("event_ticker") or ""
            out.append(Market.from_kalshi(raw, series.get(kalshi.series_of(ev or raw.get("ticker", ""))), events.get(ev)))
        return out

    # ---------- escrita ----------
    def upsert(self, markets: Iterable[Market], seen_at: str | None = None) -> int:
        seen_at = seen_at or iso()
        cols = FIELDS + ["seen_at", "price_at"]
        sql = f"INSERT OR REPLACE INTO markets({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})"
        rows = [(*_to_db(m), seen_at, seen_at) for m in markets if m.ticker]
        self.db.executemany(sql, rows)
        self.db.commit()
        return len(rows)

    def add_marks(self, marks: dict[str, tuple[float | None, float | None]], ts: str | None = None) -> None:
        ts = ts or iso()
        self.db.executemany("INSERT OR REPLACE INTO marks(token_id, ts, bid, ask) VALUES(?, ?, ?, ?)",
                            [(t, ts, b, a) for t, (b, a) in marks.items()])
        self.db.commit()

    # ---------- leitura ----------
    def get(self, ticker: str) -> Market | None:
        r = self.db.execute("SELECT * FROM markets WHERE ticker=?", (ticker.strip(),)).fetchone()
        return _from_db(r) if r else None

    def open_markets(self, where: str = "", params: tuple = ()) -> list[Market]:
        sql = "SELECT * FROM markets WHERE status IN ('active','open')"
        if where:
            sql += f" AND ({where})"
        return [_from_db(r) for r in self.db.execute(sql, tuple(params)).fetchall()]

    def event_markets(self, event_ticker: str) -> list[Market]:
        rows = self.db.execute("SELECT * FROM markets WHERE event_ticker=? ORDER BY floor_strike, ticker", (event_ticker,)).fetchall()
        return [_from_db(r) for r in rows]

    def count_open(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM markets WHERE status IN ('active','open')").fetchone()[0]

    def search(self, query: str, limit: int = 30) -> list[Market]:
        like = f"%{query.strip()}%"
        return self.open_markets("title LIKE ? OR event_title LIKE ? OR yes_sub_title LIKE ? OR ticker LIKE ?",
                                 (like, like, like, like))[:limit]

    def is_empty(self) -> bool:
        return self.db.execute("SELECT 1 FROM markets LIMIT 1").fetchone() is None

    def priority_series(self) -> list[str]:
        """Séries que eu atualizo em todo heartbeat: clima e macro Brasil que têm mercado aberto no catálogo."""
        marks = ",".join("?" * len(PRIORITY_CATEGORIES))
        rows = self.db.execute(
            f"SELECT DISTINCT series_ticker FROM markets WHERE status IN ('active','open') AND category IN ({marks})",
            PRIORITY_CATEGORIES,
        ).fetchall()
        return sorted(r[0] for r in rows if r[0])

    # ---------- sincronização ----------
    def full_sweep_due(self) -> bool:
        last = parse_ts(self.meta_get("last_full_sweep"))
        hours = float(config.load().catalog.full_sweep_hours)
        return last is None or (utcnow() - last).total_seconds() > hours * 3600

    def full_sweep(self) -> dict:
        """Todos os mercados abertos: guardo os ativos e as séries prioritárias; o que sumiu sai do catálogo."""
        t0 = time.perf_counter()
        start = iso()
        self.refresh_series()
        n_events = 0
        batch_ev: list[dict] = []
        for e in kalshi.iter_events(status="open"):
            batch_ev.append(e)
            if len(batch_ev) >= 2000:
                n_events += self.upsert_events(batch_ev, seen_at=start)
                batch_ev.clear()
        n_events += self.upsert_events(batch_ev, seen_at=start)
        series = self.series_info()
        keep_series = {t for t, s in series.items() if s.get("internal") in PRIORITY_CATEGORIES}
        batch: list[dict] = []
        n = seen = 0
        for raw in kalshi.iter_markets(status="open"):
            seen += 1
            active = (kalshi.num(raw.get("volume_24h_fp")) or 0) > 0 or (kalshi.num(raw.get("open_interest_fp")) or 0) > 0
            if active or kalshi.series_of(raw.get("event_ticker") or "") in keep_series:
                batch.append(raw)
            if len(batch) >= 2000:
                n += self.upsert(self.to_markets(batch), seen_at=start)
                batch.clear()
        n += self.upsert(self.to_markets(batch), seen_at=start)
        # Mercado que não apareceu na varredura fechou (ou morreu): sai do catálogo, menos os que eu tenho posição
        # (esses a liquidação atualiza direto pelo ticker).
        gone = self.db.execute("DELETE FROM markets WHERE seen_at < ? AND status IN ('active','open')", (start,)).rowcount
        self.db.execute("DELETE FROM events WHERE seen_at < ?", (start,))
        self.db.execute("DELETE FROM marks WHERE ts < ?", (iso(utcnow() - dt.timedelta(days=30)),))
        self.db.commit()
        self.meta_set("last_full_sweep", start)
        return {"mercados": n, "vistos": seen, "eventos": n_events, "removidos": gone, "segundos": round(time.perf_counter() - t0, 1)}

    def refresh_series_markets(self, tickers: list[str]) -> int:
        """Preço fresco das séries prioritárias (uma consulta paginada por série)."""
        n = 0
        for s in tickers:
            try:
                n += self.upsert(self.to_markets(kalshi.iter_markets(series_ticker=s, status="open")))
            except Exception as exc:  # uma série com erro não derruba o heartbeat
                log.warning("série %s: %s", s, exc)
        return n

    def refresh_tickers(self, tickers: list[str]) -> int:
        """Atualizo mercados específicos (posições, ordens, candidatos), inclusive os já fechados/liquidados."""
        ids = [t for t in dict.fromkeys(tickers) if t]
        if not ids:
            return 0
        return self.upsert(self.to_markets(kalshi.markets_by_tickers(ids)))

    def ensure_event(self, event_ticker: str) -> dict | None:
        """Busco o evento no Kalshi (título, competição, buckets) e guardo; devolvo o evento cru."""
        ev = kalshi.event(event_ticker, nested=True)
        if ev:
            self.upsert_events([ev])
            if ev.get("markets"):
                self.upsert(self.to_markets(ev["markets"]))
        return ev
