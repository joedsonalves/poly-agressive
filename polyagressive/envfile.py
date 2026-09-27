"""Leitura das chaves do .env pelo código (o agente nunca lê esse arquivo).

O meu .env é do jeito mais simples (`CHAVE=valor`, sem aspas), mas eu aceito aspas e comentários também. A chave
nunca é impressa: quem precisa dela recebe o valor, e o que vai para log/tela é só "configurada" ou "ausente".
"""
from __future__ import annotations

import os
from functools import lru_cache

from polyagressive.config import paths


@lru_cache(maxsize=1)
def _values() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = paths.env_file.read_text(encoding="utf-8-sig")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        out[key] = value
    return out


def get(key: str) -> str:
    """Valor da chave: primeiro a variável de ambiente, depois o .env; vazio quando não existe."""
    return (os.environ.get(key) or _values().get(key) or "").strip()


def has(key: str) -> bool:
    return bool(get(key))


def status(keys: list[str]) -> dict[str, str]:
    return {k: ("configurada" if has(k) else "ausente") for k in keys}
