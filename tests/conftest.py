"""Nos testes eu isolo tudo que escreve em disco (estado, ledger, previsões, dados) numa pasta temporária."""
from __future__ import annotations

import pytest

from polyagressive.config import Paths, paths


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(paths, "data", data)
    monkeypatch.setattr(paths, "logs", data / "logs")
    monkeypatch.setattr(paths, "briefings", data / "briefings")
    monkeypatch.setattr(paths, "cache", data / "cache")
    monkeypatch.setattr(paths, "catalog_db", data / "catalog.sqlite")
    monkeypatch.setattr(paths, "state", data / "state.json")
    monkeypatch.setattr(paths, "brain", tmp_path / "brain")
    monkeypatch.setattr(Paths, "ledger", property(lambda self: data / "ledger.jsonl"))
    monkeypatch.setattr(Paths, "forecasts", property(lambda self: data / "forecasts.jsonl"))
    monkeypatch.setattr(Paths, "is_runtime", property(lambda self: False))
    monkeypatch.delenv("POLYAGRESSIVE_HB", raising=False)
    return tmp_path
