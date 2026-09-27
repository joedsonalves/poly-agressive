"""Estado persistido do robô (data/state.json) e histórico de heartbeats (data/heartbeats.jsonl).

Fica num módulo leve porque o lançador do agendador e o dashboard leem isso sem carregar o motor inteiro.
"""
from __future__ import annotations

import json
import os

from polyagressive.config import paths


def load_state() -> dict:
    try:
        return json.loads(paths.state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(**updates) -> dict:
    st = load_state()
    st.update(updates)
    paths.ensure()
    # Escrevo num temporário e troco de lugar: o dashboard pode estar lendo no mesmo instante.
    tmp = paths.state.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, paths.state)
    return st


def append_history(entry: dict) -> None:
    paths.ensure()
    with open(paths.data / "heartbeats.jsonl", "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def history(limit: int | None = None) -> list[dict]:
    path = paths.data / "heartbeats.jsonl"
    if not path.exists():
        return []
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    return rows[-limit:] if limit else rows
