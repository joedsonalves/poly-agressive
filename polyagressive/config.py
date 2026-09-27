"""Configuração (config.toml) e caminhos do projeto."""
from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Section(dict):
    """Dicionário com acesso por atributo, para eu escrever cfg.stake.pct."""

    @staticmethod
    def _wrap(value):
        return Section(value) if isinstance(value, dict) and not isinstance(value, Section) else value

    def __getitem__(self, key):
        return self._wrap(super().__getitem__(key))

    def get(self, key, default=None):
        return self._wrap(super().get(key, default))

    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc


@lru_cache(maxsize=1)
def load() -> Section:
    with open(ROOT / "config.toml", "rb") as fh:
        return Section(tomllib.load(fh))


def reload() -> Section:
    """Depois de um git pull (ou de salvar pelo dashboard) eu descarto o cache e leio de novo."""
    load.cache_clear()
    return load()


class Paths:
    root = ROOT
    data = ROOT / "data"
    logs = ROOT / "data" / "logs"
    briefings = ROOT / "data" / "briefings"
    cache = ROOT / "data" / "cache"
    catalog_db = ROOT / "data" / "catalog.sqlite"
    state = ROOT / "data" / "state.json"
    brain = ROOT / "brain"
    agent_prompt = ROOT / "agent" / "heartbeat.md"
    second_opinion_prompt = ROOT / "agent" / "segunda_opiniao.md"
    pause_flag = ROOT / "data" / "PAUSE"  # em data/ (fora do git): pausar não pode virar commit
    tick_lock = ROOT / "data" / "heartbeat.lock"
    venv_scripts = ROOT / ".venv" / "Scripts"
    env_file = ROOT / ".env"

    @property
    def is_runtime(self) -> bool:
        return (ROOT / "runtime.local").exists()

    @property
    def ledger(self) -> Path:
        # Eu só escrevo o ledger oficial no clone do robô; no dev as ordens vão para um rascunho local.
        if self.is_runtime:
            return ROOT / "ledger" / "paper.jsonl"
        return self.data / "sandbox_ledger.jsonl"

    @property
    def forecasts(self) -> Path:
        # Toda estimativa do agente (operada ou não) vira uma linha aqui: é a matéria-prima da calibração.
        if self.is_runtime:
            return ROOT / "ledger" / "forecasts.jsonl"
        return self.data / "sandbox_forecasts.jsonl"

    def ensure(self) -> None:
        for d in (self.data, self.logs, self.briefings, self.cache):
            d.mkdir(parents=True, exist_ok=True)


paths = Paths()
