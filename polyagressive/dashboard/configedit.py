"""Edição do config.toml pelo dashboard sem perder os comentários.

Eu leio o arquivo linha a linha só para saber onde cada chave está e qual o comentário dela (que vira a ajuda do
campo na tela); o valor verdadeiro vem do tomllib. Ao salvar, troco apenas o trecho do valor na linha, confiro que
o arquivo continua válido e com os mesmos tipos, e escrevo de forma atômica.
"""
from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

from polyagressive.config import ROOT

CONFIG = ROOT / "config.toml"
SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")
KEY_RE = re.compile(r"^(\s*)([A-Za-z0-9_]+)(\s*=\s*)(.*)$")

LABELS = {
    "general": "Geral",
    "schedule": "Agenda do heartbeat",
    "paper": "Paper trading",
    "stake": "Stake fixa",
    "bigshot": "Régua do big shot",
    "risk": "Risco",
    "orders": "Ordens limitadas (maker)",
    "catalog": "Catálogo do Kalshi",
    "radar": "Radar",
    "radar.weights": "Radar · pesos por categoria",
    "scanners.sports": "Scanner · Esportes (zebras)",
    "scanners.weather": "Scanner · Clima",
    "scanners.macro_br": "Scanner · Macro Brasil",
    "scanners.discovery": "Scanner · Descoberta",
    "agent": "Agente Claude",
}

# Todos os modelos que o `claude --model` aceita hoje: aliases (sempre o mais novo da família) e IDs completos.
MODELS = [
    "sonnet", "opus", "fable", "haiku",
    "claude-fable-5-1", "claude-fable-5", "claude-opus-5-5", "claude-opus-5", "claude-opus-4-8", "claude-opus-4-7",
    "claude-opus-4-6", "claude-sonnet-5", "claude-sonnet-4-6", "claude-haiku-4-5",
]
EFFORTS = ["low", "medium", "high", "xhigh", "max"]

# Regras por chave (seção.chave). Chaves sem regra ganham limites genéricos pelo nome/tipo.
RULES: dict[str, dict] = {
    "general.mode": {"readonly": True, "note": "dinheiro real ainda não existe; o robô opera só em paper"},
    "paper.starting_bankroll": {"readonly": True, "note": "o patrimônio inicial fica gravado no ledger no primeiro heartbeat"},
    "schedule.heartbeat_minutes": {"min": 5, "max": 1440, "step": 1},
    "stake.pct": {"min": 0.005, "max": 0.25, "step": 0.005},
    "stake.min_usd": {"min": 0, "max": 1000},
    "bigshot.min_roi": {"min": 0.1, "max": 10, "step": 0.05},
    "bigshot.max_days": {"min": 1, "max": 365, "step": 1},
    "bigshot.max_days_macro": {"min": 1, "max": 365, "step": 1},
    "bigshot.min_volume_24h": {"min": 0, "max": 100000, "step": 1},
    "bigshot.min_hours": {"min": 0, "max": 72, "step": 0.25},
    "risk.max_positions_per_event": {"min": 1, "max": 10, "step": 1},
    "risk.max_new_positions_per_heartbeat": {"min": 0, "max": 50, "step": 1},
    "risk.reentry_cooldown_hours": {"min": 0, "max": 168},
    "orders.default_ttl_hours": {"min": 0.5, "max": 720, "step": 0.5},
    "orders.max_open_orders": {"min": 0, "max": 100, "step": 1},
    "catalog.full_sweep_hours": {"min": 1, "max": 168},
    "catalog.max_markets_refresh": {"min": 50, "max": 2000, "step": 50},
    "radar.queue_size": {"min": 5, "max": 100, "step": 1},
    "radar.research_cooldown_hours": {"min": 0, "max": 168},
    "radar.per_category_cap": {"min": 1, "max": 50, "step": 1},
    "scanners.sports.max_hours_ahead": {"min": 1, "max": 336, "step": 1},
    "scanners.weather.max_days_ahead": {"min": 0, "max": 7, "step": 1},
    "scanners.discovery.new_market_hours": {"min": 1, "max": 168, "step": 1},
    "scanners.discovery.top_n": {"min": 1, "max": 500, "step": 1},
    "agent.model": {"choices": MODELS, "free": True, "hint": "alias = sempre o mais novo da família; o ID fixa a versão"},
    "agent.effort": {"choices": EFFORTS},
    "agent.fallback_model": {"choices": [""] + MODELS, "free": True},
    "agent.timeout_minutes": {"min": 1, "max": 120, "step": 1},
    "agent.every_n_heartbeats": {"min": 1, "max": 1000, "step": 1},
    "agent.max_runs_per_day": {"min": 0, "max": 2000, "step": 1},
    "agent.max_research_per_heartbeat": {"min": 0, "max": 20, "step": 1},
    "agent.max_buys_per_heartbeat": {"min": 0, "max": 20, "step": 1},
    "agent.active_hours": {"pattern": r"^\d{1,2}(:\d{2})?\s*-\s*\d{1,2}(:\d{2})?$", "hint": "ex.: 00-24, 08-23, 22:30-06:00"},
}
FRACTION_HINTS = ("_pct", "_weight", "fraction", "min_price", "max_price", "min_edge", "margin", "max_spread", "disagreement", "max_underdog")


@dataclass
class Field:
    section: str
    key: str
    value: object
    type: str
    comment: str
    line: int
    rules: dict = field(default_factory=dict)

    @property
    def path(self) -> str:
        return f"{self.section}.{self.key}"


def _split_comment(rest: str) -> tuple[str, str]:
    """Separo valor e comentário: o primeiro # fora de string."""
    in_str = False
    quote = ""
    for i, ch in enumerate(rest):
        if in_str:
            if ch == "\\":
                continue
            if ch == quote:
                in_str = False
        elif ch in "\"'":
            in_str, quote = True, ch
        elif ch == "#":
            return rest[:i].rstrip(), rest[i + 1 :].strip()
    return rest.rstrip(), ""


def _type_of(v) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return "list"
    return "other"


def _rules_for(path: str, typ: str) -> dict:
    rules = dict(RULES.get(path, {}))
    key = path.rsplit(".", 1)[-1]
    if typ in ("int", "float") and "min" not in rules:
        rules["min"] = 0
        if any(h in key for h in FRACTION_HINTS):
            rules["max"] = 1
            rules.setdefault("step", 0.01)
        rules.setdefault("step", 1 if typ == "int" else 0.01)
    return rules


def _dig(data: dict, section: str):
    cur = data
    for part in section.split("."):
        cur = cur.get(part, {}) if isinstance(cur, dict) else {}
    return cur


def load_fields(path: Path = CONFIG) -> tuple[list[Field], str]:
    text = path.read_bytes().decode("utf-8")  # em bytes para preservar o CRLF, se o arquivo tiver
    data = tomllib.loads(text)
    fields: list[Field] = []
    section = ""
    for i, line in enumerate(text.splitlines()):
        if m := SECTION_RE.match(line):
            section = m[1].strip()
            continue
        m = KEY_RE.match(line)
        if not m or not section or line.lstrip().startswith("#"):
            continue
        key = m[2]
        sec = _dig(data, section)
        if not isinstance(sec, dict) or key not in sec:
            continue
        _raw, comment = _split_comment(m[4])
        value = sec[key]
        typ = _type_of(value)
        fields.append(Field(section, key, value, typ, comment, i, _rules_for(f"{section}.{key}", typ)))
    return fields, text


def schema() -> dict:
    fields, _ = load_fields()
    sections: dict[str, dict] = {}
    for f in fields:
        s = sections.setdefault(f.section, {"id": f.section, "label": LABELS.get(f.section, f.section), "fields": []})
        s["fields"].append({**asdict(f), "path": f.path})
    return {"sections": list(sections.values())}


def toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        s = repr(v)
        return s if any(c in s for c in ".eE") or s in ("inf", "nan") else s + ".0"
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    raise ValueError(f"tipo não suportado: {type(v).__name__}")


def _coerce(f: Field, value):
    """Converto o valor que veio do navegador para o tipo original da chave (e valido)."""
    r = f.rules
    if r.get("readonly"):
        raise ValueError(f"{f.path} é somente leitura ({r.get('note', '')})")
    if f.type == "bool":
        if isinstance(value, str):
            value = value.strip().lower() in ("true", "1", "sim", "on")
        if not isinstance(value, bool):
            raise ValueError(f"{f.path}: esperado verdadeiro/falso")
    elif f.type in ("int", "float"):
        try:
            num = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{f.path}: esperado número") from None
        if f.type == "int":
            if abs(num - round(num)) > 1e-9:
                raise ValueError(f"{f.path}: esperado número inteiro")
            value = int(round(num))
        else:
            value = num
        if "min" in r and value < r["min"]:
            raise ValueError(f"{f.path}: mínimo {r['min']}")
        if "max" in r and value > r["max"]:
            raise ValueError(f"{f.path}: máximo {r['max']}")
    elif f.type == "str":
        value = str(value).strip()
        if "choices" in r and not r.get("free") and value not in r["choices"]:
            raise ValueError(f"{f.path}: escolha entre {', '.join(r['choices'])}")
        if "pattern" in r and not re.fullmatch(r["pattern"], value):
            raise ValueError(f"{f.path}: formato inválido ({r.get('hint', r['pattern'])})")
        if f.path == "general.timezone":
            ZoneInfo(value)  # levanta erro se o fuso não existir
        if not value and f.value and f.path != "agent.fallback_model":
            raise ValueError(f"{f.path}: não pode ficar vazio")
    elif f.type == "list":
        if isinstance(value, str):
            value = json.loads(value)
        if not isinstance(value, list):
            raise ValueError(f"{f.path}: esperado uma lista")
        if f.value and value and type(f.value[0]) is not type(value[0]) and not (
            isinstance(f.value[0], (int, float)) and isinstance(value[0], (int, float))
        ):
            raise ValueError(f"{f.path}: os itens da lista mudaram de tipo")
    return value


def apply_changes(changes: dict[str, object], path: Path = CONFIG) -> list[tuple[str, object, object]]:
    """Aplico {"seção.chave": valor}. Devolvo [(chave, antes, depois)] do que mudou de verdade."""
    fields, text = load_fields(path)
    by_path = {f.path: f for f in fields}
    lines = text.splitlines(keepends=True)
    changed: list[tuple[str, object, object]] = []
    for key, raw in changes.items():
        f = by_path.get(key)
        if f is None:
            raise ValueError(f"chave desconhecida: {key}")
        new = _coerce(f, raw)
        if new == f.value and type(new) is type(f.value):
            continue
        line = lines[f.line]
        body = line.rstrip("\r\n")
        eol = line[len(body):]  # preservo \n ou \r\n
        m = KEY_RE.match(body)
        value_part, comment = _split_comment(m[4])
        prefix = f"{m[1]}{m[2]}{m[3]}"
        rendered = toml_value(new)
        if comment:
            # Mantenho o comentário na mesma coluna quando cabe.
            comment_col = body.index("#", len(prefix) + len(value_part))
            pad = max(1, comment_col - len(prefix) - len(rendered))
            lines[f.line] = f"{prefix}{rendered}{' ' * pad}# {comment}{eol}"
        else:
            lines[f.line] = f"{prefix}{rendered}{eol}"
        changed.append((key, f.value, new))
    if not changed:
        return []
    new_text = "".join(lines)
    parsed = tomllib.loads(new_text)  # se eu quebrei o TOML, levanta erro e nada é gravado
    for key, _old, new in changed:
        section, k = key.rsplit(".", 1)
        if _dig(parsed, section).get(k) != new:
            raise ValueError(f"falha ao gravar {key}")
    tmp = path.with_suffix(".toml.tmp")
    tmp.write_text(new_text, encoding="utf-8", newline="")
    os.replace(tmp, path)
    return changed
