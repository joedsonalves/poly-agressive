import argparse

import pytest

from polyagressive.cli import fraction


def test_preco_e_probabilidade_em_qualquer_formato():
    # O agente mandou `--limit 15` no heartbeat 2 e a ordem foi recusada; agora centavos e % viram fração.
    for text, want in [("0.15", 0.15), ("0,15", 0.15), ("15", 0.15), ("15c", 0.15), ("15¢", 0.15), ("1c", 0.01),
                       ("31%", 0.31), ("0.5", 0.5), ("99", 0.99)]:
        assert fraction(text) == pytest.approx(want), text


def test_recuso_valor_sem_sentido():
    for text in ("abc", "150", "-3"):
        with pytest.raises(argparse.ArgumentTypeError):
            fraction(text)
