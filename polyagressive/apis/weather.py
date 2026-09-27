"""Clima: estações e METAR (aviationweather.gov), previsão horária oficial da NWS (api.weather.gov) e modelos da
Open-Meteo. Tudo público e sem chave; eu guardo em cache em data/cache/weather para não martelar as APIs.
"""
from __future__ import annotations

import json
import time

from polyagressive import http
from polyagressive.config import paths

UA_NWS = {"User-Agent": "poly-agressive (joedsonalves853@gmail.com)", "Accept": "application/geo+json"}


def _cache(name: str, ttl: float, fn):
    folder = paths.cache / "weather"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        if time.time() - data.get("_ts", 0) < ttl:
            return data["v"]
    except (OSError, ValueError, KeyError):
        pass
    value = fn()
    f.write_text(json.dumps({"_ts": time.time(), "v": value}), encoding="utf-8")
    return value


def station_info(icao: str) -> dict | None:
    def fetch():
        rows = http.get("https://aviationweather.gov/api/data/stationinfo", params={"ids": icao.upper(), "format": "json"}) or []
        return rows[0] if rows else None

    return _cache(f"station_{icao.upper()}.json", 30 * 86400, fetch)


def metars(icaos: list[str], hours: int = 30) -> list[dict]:
    """METARs de várias estações num pedido só (a API aceita ids separados por vírgula)."""
    out: list[dict] = []
    for i in range(0, len(icaos), 25):
        chunk = ",".join(sorted({c.upper() for c in icaos[i : i + 25]}))
        out += http.get("https://aviationweather.gov/api/data/metar", params={"ids": chunk, "format": "json", "hours": hours}) or []
    return out


def nws_hourly(lat: float, lon: float) -> list[tuple[str, float]]:
    """Previsão horária oficial da NWS em °F: [(início ISO, temp)]. Só existe nos EUA."""
    def fetch():
        pts = http.get(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}", headers=UA_NWS) or {}
        url = (pts.get("properties") or {}).get("forecastHourly")
        if not url:
            return []
        periods = ((http.get(url, headers=UA_NWS) or {}).get("properties") or {}).get("periods") or []
        out = []
        for p in periods:
            t = p.get("temperature")
            if t is None:
                continue
            if isinstance(t, dict):  # formato novo com unidade
                val = t.get("value")
                if val is None:
                    continue
                t = val * 9 / 5 + 32 if "degC" in str(t.get("unitCode", "")) else val
            elif p.get("temperatureUnit") == "C":
                t = t * 9 / 5 + 32
            out.append((p["startTime"], float(t)))
        return out

    return _cache(f"nws_{lat:.3f}_{lon:.3f}.json", 3600, fetch)


def open_meteo(lat: float, lon: float, days: int = 3) -> dict:
    """Série horária em °F da Open-Meteo (best_match + ECMWF + GFS) com o fuso da estação."""
    def fetch():
        return http.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": lat, "longitude": lon, "hourly": "temperature_2m",
            "models": "best_match,ecmwf_ifs025,gfs_seamless", "temperature_unit": "fahrenheit",
            "timezone": "auto", "forecast_days": days, "past_days": 1,
        })

    return _cache(f"om_{lat:.3f}_{lon:.3f}_{days}.json", 3600, fetch)
