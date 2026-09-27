"""Clima no Kalshi: máxima e mínima diárias por cidade (KXHIGH*/KXLOW*).

Regras que o mercado costuma escorregar e eu não: a liquidação é pela The Weather Company na estação CLI da regra
(CLINYC = Central Park, CLIMDW = Midway…), em °F inteiros, e o "dia" do relatório climático é em HORÁRIO PADRÃO
local — no horário de verão ele vai da 1h às 0h59 do dia seguinte.

O modelo é de propósito simples (um backtest público mostrou que previsão pública + erro normal NÃO bate o preço da
véspera); o que ele faz bem é o nowcast do próprio dia:
- extremo observado até agora (METAR, com os grupos de 6 h) — ele corta buckets: a máxima final nunca fica abaixo do
  que já foi medido;
- extremo previsto para as horas que faltam (NWS horária + Open-Meteo), com erro que encolhe perto do pico;
- o METAR é de hora em hora: a máxima de verdade (dado de 1 min da estação) fica ACIMA do que ele mostra, e a
  mínima ABAIXO. Eu trato o extremo já ocorrido como observado + meia-normal (σ ≈ 1,2 °F) na direção certa;
- P(final < t) = P(já ocorrido < t) · Φ((t − previsto)/σ) para a máxima (espelhado para a mínima).
Bucket já decidido pela observação vira candidato com prova dura; o resto só vira candidato com discordância grande.
"""
from __future__ import annotations

import datetime as dt
import math
import re
from collections import defaultdict
from zoneinfo import ZoneInfo

from polyagressive import config
from polyagressive.apis import weather as wx
from polyagressive.catalog import Catalog
from polyagressive.models import Market
from polyagressive.scanners.base import Candidate, ScanResult, in_zone
from polyagressive.util import parse_ts

STATION_RE = re.compile(r"\((CLI[A-Z]{3}|[A-Z]{4})\)")
DATE_RE = re.compile(r"-(\d{2})([A-Z]{3})(\d{2})(?:-|$)")
MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}
INF = float("inf")
HARD_MARGIN_F = 1.5  # folga para arredondamento °C→°F e diferença METAR × relatório oficial
UNDERSAMPLE_F = 1.2  # σ da meia-normal: quanto o extremo real passa do que o METAR horário pegou


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def station_from_rules(rules: str) -> str | None:
    m = STATION_RE.search(rules or "")
    if not m:
        return None
    code = m.group(1)
    return "K" + code[3:] if code.startswith("CLI") else code


def event_date(event_ticker: str) -> dt.date | None:
    m = DATE_RE.search(event_ticker or "")
    if not m or m.group(2) not in MONTHS:
        return None
    return dt.date(2000 + int(m.group(1)), MONTHS[m.group(2)], int(m.group(3)))


def kind_of(m: Market) -> str | None:
    s = m.series_ticker.upper()
    if s.startswith("KXHIGH"):
        return "high"
    if s.startswith("KXLOW"):
        return "low"
    return None


def bucket(m: Market) -> tuple[float, float] | None:
    """Limites contínuos do bucket na unidade do mercado (graus inteiros → ±0,5)."""
    st, lo, hi = m.strike_type, m.floor_strike, m.cap_strike
    if st == "between" and lo is not None and hi is not None:
        return lo - 0.5, hi + 0.5
    if st == "greater" and lo is not None:
        return lo + 0.5, INF
    if st == "greater_or_equal" and lo is not None:
        return lo - 0.5, INF
    if st == "less" and hi is not None:
        return -INF, hi - 0.5
    if st == "less_or_equal" and hi is not None:
        return -INF, hi + 0.5
    return None


def climate_window(day: dt.date, tz: ZoneInfo, us: bool) -> tuple[dt.datetime, dt.datetime]:
    """Janela do dia do relatório em UTC: horário padrão local nos EUA (CLI), dia civil fora deles."""
    if us:
        std = tz.utcoffset(dt.datetime(day.year, 1, 15))
        start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone(std))
    else:
        start = dt.datetime(day.year, day.month, day.day, tzinfo=tz)
    start = start.astimezone(dt.timezone.utc)
    return start, start + dt.timedelta(hours=24)


def c_to_f(c: float) -> float:
    return c * 9 / 5 + 32


class Observed:
    """O que já aconteceu na janela, separado pela confiabilidade.

    - covered: extremo dos grupos de 6 h (máx/mín contínuos da estação, 0,1 °C) e das leituras que eles cobrem —
      trato como exato;
    - recent: extremo das leituras horárias depois do último grupo — o real pode passar dele (subamostragem);
    - strict: extremo só com dado 100% dentro da janela (é o único que eu uso para prova dura).
    """

    def __init__(self, covered: float | None, recent: float | None, strict: float | None, n: int):
        self.covered, self.recent, self.strict, self.n = covered, recent, strict, n

    def best(self, kind: str) -> float | None:
        vals = [v for v in (self.covered, self.recent) if v is not None]
        if not vals:
            return None
        return max(vals) if kind == "high" else min(vals)


def observed_extreme(metars: list[dict], start: dt.datetime, end: dt.datetime, kind: str) -> Observed:
    pick = max if kind == "high" else min
    hourly: list[tuple[dt.datetime, float]] = []
    groups: list[tuple[dt.datetime, float, bool]] = []  # (fim, valor, 100% dentro da janela?)
    for o in metars:
        t = dt.datetime.fromtimestamp(o.get("obsTime", 0), dt.timezone.utc)
        if not start <= t <= end + dt.timedelta(minutes=10):
            continue
        if o.get("temp") is not None and t <= end:
            hourly.append((t, c_to_f(float(o["temp"]))))
        six = o.get("maxT") if kind == "high" else o.get("minT")
        if six is not None:
            inside = t - dt.timedelta(hours=6) >= start
            # Grupo com pelo menos 4 h dentro da janela: o extremo quase sempre cai dentro dela.
            if inside or t - dt.timedelta(hours=6) >= start - dt.timedelta(hours=2):
                groups.append((t, c_to_f(float(six)), inside))
    last_group = max((t for t, _v, _i in groups), default=None)
    covered_vals = [v for _t, v, _i in groups] + [v for t, v in hourly if last_group and t <= last_group]
    recent_vals = [v for t, v in hourly if not last_group or t > last_group]
    strict_vals = [v for _t, v, i in groups if i] + [v for _t, v in hourly]
    return Observed(
        pick(covered_vals) if covered_vals else None,
        pick(recent_vals) if recent_vals else None,
        pick(strict_vals) if strict_vals else None,
        len(hourly) + len(groups),
    )


def remaining_extreme(series: list[tuple[dt.datetime, float]], start: dt.datetime, end: dt.datetime, kind: str) -> float | None:
    vals = [v for t, v in series if start <= t < end]
    if not vals:
        return None
    return max(vals) if kind == "high" else min(vals)


def _half_normal_cdf(x: float, s: float) -> float:
    """P(H < x) com H ~ |N(0, s)|."""
    return 0.0 if x <= 0 else 2 * norm_cdf(x / s) - 1


def bucket_prob(lo: float, hi: float, center: float | None, sd: float, obs: "Observed | float | None", kind: str,
                under: float = UNDERSAMPLE_F) -> float:
    """P(extremo final ∈ [lo, hi)) dado o previsto para o resto da janela (center, sd) e o já observado.

    Máxima: final = max(coberto, recente + H, futuro); mínima: final = min(coberto, recente − H, futuro). H é a
    meia-normal da subamostragem do METAR horário; o que os grupos de 6 h cobrem eu trato como exato.
    """
    if not isinstance(obs, Observed):
        obs = Observed(None, obs, obs, 1 if obs is not None else 0)

    def cdf(t: float) -> float:  # P(final < t)
        if t == INF:
            return 1.0
        if t == -INF:
            return 0.0
        fut = 1.0 if center is None else norm_cdf((t - center) / sd)
        if kind == "high":
            cov = 1.0 if obs.covered is None or obs.covered < t else 0.0
            rec = 1.0 if obs.recent is None else _half_normal_cdf(t - obs.recent, under)
            return cov * rec * fut
        # mínima: P(final ≥ t) = P(coberto ≥ t) · P(recente − H ≥ t) · P(futuro ≥ t)
        cov_ge = 1.0 if obs.covered is None or obs.covered >= t else 0.0
        rec_ge = 1.0 if obs.recent is None else _half_normal_cdf(obs.recent - t, under)
        fut_ge = 1.0 if center is None else 1 - fut
        return 1 - cov_ge * rec_ge * fut_ge

    return min(max(cdf(hi) - cdf(lo), 0.0), 1.0)


def hard_side(lo: float, hi: float, obs: float | None, kind: str) -> str | None:
    """Lado já garantido pela observação (com folga): 'no' se o bucket morreu, 'yes' se o limiar já foi batido."""
    if obs is None:
        return None
    if kind == "high":
        if hi != INF and obs >= hi + HARD_MARGIN_F:
            return "no"
        if hi == INF and obs >= lo + HARD_MARGIN_F:
            return "yes"
    else:
        if lo != -INF and obs <= lo - HARD_MARGIN_F:
            return "no"
        if lo == -INF and obs <= hi - HARD_MARGIN_F:
            return "yes"
    return None


class WeatherScanner:
    name = "weather"

    def __init__(self):
        self._nws_failed: set[str] = set()

    def run(self, cat: Catalog, now: dt.datetime) -> ScanResult:
        s = config.load().scanners.weather
        res = ScanResult(self.name)
        ms = cat.open_markets("category='weather' AND (series_ticker LIKE 'KXHIGH%' OR series_ticker LIKE 'KXLOW%')")
        events: dict[str, list[Market]] = defaultdict(list)
        for m in ms:
            if kind_of(m) and bucket(m):
                events[m.event_ticker].append(m)
        res.stats["eventos"] = len(events)
        stations = sorted({st for g in events.values() if (st := station_from_rules(g[0].rules))})
        try:
            raw = wx.metars(stations, hours=36) if stations else []
        except Exception as exc:
            raw = []
            res.errors.append(f"METAR: {exc}")
        by_station: dict[str, list[dict]] = defaultdict(list)
        for o in raw:
            if o.get("metarType", "METAR") in ("METAR", "SPECI"):
                by_station[str(o.get("icaoId", "")).upper()].append(o)
        done = 0
        for ev_t, group in events.items():
            try:
                if self._event(group, by_station, now, s, res):
                    done += 1
            except Exception as exc:
                res.errors.append(f"{ev_t}: {type(exc).__name__}: {exc}")
        res.stats["modelados"] = done
        res.candidates.sort(key=lambda c: (c.evidence != "hard", -(c.edge_ref or 0)))
        return res

    def _event(self, group: list[Market], by_station: dict, now: dt.datetime, s, res: ScanResult,
               report: list | None = None) -> bool:
        head = group[0]
        icao = station_from_rules(head.rules)
        day = event_date(head.event_ticker)
        kind = kind_of(head)
        if not icao or not day or not kind or "celsius" in head.rules.lower():
            return False  # por enquanto só °F (todas as séries abertas hoje são dos EUA)
        info = wx.station_info(icao)
        if not info:
            return False
        lat, lon = float(info["lat"]), float(info["lon"])
        om = wx.open_meteo(lat, lon, days=int(s.max_days_ahead) + 2)
        tz = ZoneInfo(om.get("timezone") or "UTC")
        lead = (day - now.astimezone(tz).date()).days
        if lead > int(s.max_days_ahead) or lead < -1:
            return False
        us = icao.startswith("K")
        start, end = climate_window(day, tz, us)
        seen = observed_extreme(by_station.get(icao, []), start, end, kind) if bool(s.get("nowcast", True)) else Observed(None, None, None, 0)
        obs, obs_hard, n_obs = seen.best(kind), seen.strict, seen.n
        rem_start = max(start, now)
        centers, srcs = [], []
        if us and icao not in self._nws_failed:
            try:
                nws = [(parse_ts(t), v) for t, v in wx.nws_hourly(lat, lon)]
                c = remaining_extreme([(t, v) for t, v in nws if t], rem_start, end, kind)
                if c is not None:
                    centers.append((c, 0.6))
                    srcs.append(f"NWS {c:.0f}°F")
            except Exception as exc:
                self._nws_failed.add(icao)
                res.errors.append(f"NWS {icao}: {str(exc).splitlines()[0][:120]}")
        hourly = om.get("hourly") or {}
        times = [dt.datetime.fromisoformat(t).replace(tzinfo=tz).astimezone(dt.timezone.utc) for t in hourly.get("time", [])]
        best = hourly.get("temperature_2m_best_match") or hourly.get("temperature_2m") or []
        c = remaining_extreme([(t, v) for t, v in zip(times, best) if v is not None], rem_start, end, kind)
        if c is not None:
            centers.append((c, 0.4))
            srcs.append(f"Open-Meteo {c:.0f}°F")
        center = sum(c * w for c, w in centers) / sum(w for _, w in centers) if centers else None
        if center is None and obs is None:
            return False
        sd_list = list(s.sd_f)
        if lead >= 1:
            sd = float(sd_list[min(lead, len(sd_list) - 1)])
        else:
            hours_left = max((end - now).total_seconds() / 3600, 0.0)
            sd = max(0.8, float(sd_list[0]) * min(1.0, math.sqrt(max(hours_left, 0.5) / 12)))
        if center is not None and len(centers) > 1:
            sd = math.sqrt(sd ** 2 + (0.5 * (max(c for c, _ in centers) - min(c for c, _ in centers))) ** 2)
        summary = (f"{icao} {'máx' if kind == 'high' else 'mín'} de {day:%d/%m}: "
                   + (f"observado {obs:.1f}°F ({n_obs} leituras), " if obs is not None else "sem observação no dia, ")
                   + (f"resto previsto {center:.1f}°F ({', '.join(srcs)}), σ {sd:.1f}" if center is not None else "janela encerrada"))
        min_edge = float(s.same_day_min_edge if lead <= 0 else s.min_edge_vs_ref)
        max_dis = float(s.get("max_disagreement", 1.0))
        if report is not None:
            report.append(summary)
        for m in group:
            lo, hi = bucket(m)
            p_yes = bucket_prob(lo, hi, center, sd, seen, kind)
            hard = hard_side(lo, hi, obs_hard, kind)
            if report is not None:
                report.append((m, p_yes, hard))
            for side, p in (("yes", p_yes), ("no", 1 - p_yes)):
                is_hard = hard == side
                ask = in_zone(m, side, now, hard=is_hard)
                if ask is None:
                    continue
                c = Candidate(m, side, self.name, ask, ref_prob=0.995 if is_hard else p, ref_source="nowcast clima",
                              evidence="hard" if is_hard else "normal")
                if not is_hard and (c.edge_ref or 0) < min_edge:
                    continue
                mid = m.mid(side)
                if not is_hard and mid is not None and abs(p - mid) > max_dis:
                    continue  # discordância gigante com um mercado afiado quase sempre é erro meu (dado atrasado, janela)
                label = m.yes_sub_title if side == "yes" else f"NÃO {m.yes_sub_title}"
                c.reason = (("PROVA DURA: a observação já decidiu este bucket; " if is_hard else "")
                            + f"{label} a {ask * 100:.0f}¢ vs modelo {c.ref_prob:.0%} — {summary}")
                c.details = {"obs": obs, "center": center, "sd": sd, "station": icao, "lead": lead}
                res.candidates.append(c)
        return True


def event_report(cat: Catalog, event_ticker: str, now: dt.datetime) -> str:
    """O que o meu nowcast diz de cada bucket de um evento de clima (para o agente conferir antes de decidir)."""
    from polyagressive.util import cents

    cat.ensure_event(event_ticker)
    group = [m for m in cat.event_markets(event_ticker) if m.is_open and bucket(m)]
    if not group:
        return f"Evento de clima '{event_ticker}' sem buckets abertos."
    icao = station_from_rules(group[0].rules)
    raw = wx.metars([icao], hours=36) if icao else []
    by_station = {icao: [o for o in raw if o.get("metarType", "METAR") in ("METAR", "SPECI")]} if icao else {}
    res = ScanResult("weather")
    rows: list = []
    ok = WeatherScanner()._event(group, by_station, now, config.load().scanners.weather, res, report=rows)
    if not ok:
        return f"Não consegui modelar {event_ticker} ({'; '.join(res.errors) or 'fora da janela ou sem estação'})."
    lines = [f"# Nowcast de {event_ticker}", str(rows[0]), "", "| bucket | modelo SIM | SIM bid/ask | NÃO bid/ask | observação |", "|---|---|---|---|---|"]
    for m, p, hard in rows[1:]:
        lines.append(f"| {m.yes_sub_title} | {p:.0%} | {cents(m.yes_bid)}/{cents(m.yes_ask)} | {cents(m.no_bid)}/{cents(m.no_ask)} | "
                     + ({"no": "MORTO pela observação", "yes": "JÁ BATIDO pela observação"}.get(hard or "", "") ) + " |")
    lines += ["", "Modelo simples (NWS + Open-Meteo + METAR do dia): use como ponto de partida, não como verdade. Confira a",
              "discussão da previsão (AFD) do escritório da NWS, o HRRR e o histórico da estação antes de apostar."]
    return "\n".join(lines)
