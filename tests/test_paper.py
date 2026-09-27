import datetime as dt

import pytest

from polyagressive import exchange, risk
from polyagressive.apis import kalshi
from polyagressive.exchange import Book
from polyagressive.models import Market
from polyagressive.paper import orders as orders_mod
from polyagressive.paper.broker import PaperBroker, simulate_buy
from polyagressive.paper.ledger import Ledger
from polyagressive.paper.settle import settle_resolved
from polyagressive.util import iso, utcnow


def mk(ticker="KXTEST-26OCT01-A", event="KXTEST-26OCT01", category="weather", hours=20.0, **kw) -> Market:
    now = utcnow()
    base = dict(ticker=ticker, event_ticker=event, series_ticker="KXTEST", title="Teste", yes_sub_title="A",
                event_title="Evento teste", category=category, status="active",
                expected_expiration=now + dt.timedelta(hours=hours), close_time=now + dt.timedelta(hours=hours + 1),
                yes_bid=0.20, yes_ask=0.22, no_bid=0.78, no_ask=0.80, volume_24h=500)
    base.update(kw)
    return Market(**base)


def yes_book(bid=0.20, ask=0.22, depth=500.0) -> Book:
    return Book(token_id="x:yes", bids=[(bid, depth), (bid - 0.01, depth)], asks=[(ask, depth), (ask + 0.01, depth)])


def test_simulate_buy_respeita_orcamento_com_taxa_arredondada():
    f = simulate_buy([(0.30, 1000)], usd_amount=3.0)
    assert f is not None
    assert f.cash <= 3.0 + 1e-9
    assert f.shares > 9


def test_compra_usa_stake_fixa_de_3_por_cento():
    b = PaperBroker(Ledger())
    res = b.buy(mk(), "yes", prob=0.45, strategy="weather", thesis="teste", book=yes_book(), bids={})
    assert res.ok, res.message
    assert res.fill.cash == pytest.approx(3.0, abs=0.02)
    pos = b.ledger.state().positions["KXTEST-26OCT01-A:yes"]
    assert pos.prob_raw == 0.45 and pos.prob_used == pytest.approx(0.5 * 0.45 + 0.5 * 0.21)


def test_compra_recusada_sem_edge_sugere_limite():
    res = PaperBroker(Ledger()).buy(mk(), "yes", prob=0.26, strategy="weather", thesis="x", book=yes_book(), bids={})
    assert not res.ok
    assert "edge" in res.message or "retorno esperado" in res.message


def test_ordem_limitada_reserva_caixa_e_cancela():
    b = PaperBroker(Ledger())
    res = b.place_order(mk(), "yes", limit=0.18, prob=0.45, strategy="weather", thesis="x", book=yes_book(), bids={})
    assert res.ok, res.message
    st = b.ledger.state()
    assert len(st.orders) == 1 and st.reserved == pytest.approx(3.0, abs=0.2)
    oid = next(iter(st.orders))
    assert b.cancel_order(oid, "teste").ok
    assert b.ledger.state().reserved == 0


def test_ordem_que_cruza_o_book_vira_taker():
    res = PaperBroker(Ledger()).place_order(mk(), "yes", limit=0.25, prob=0.45, strategy="w", thesis="x", book=yes_book(), bids={})
    assert res.ok and "cruzava" in res.message and res.fill is not None


def test_limite_de_posicoes_por_evento():
    b = PaperBroker(Ledger())
    for i, t in enumerate(["KXTEST-26OCT01-A", "KXTEST-26OCT01-B"]):
        assert b.buy(mk(ticker=t), "yes", prob=0.45, strategy="w", thesis="x", book=yes_book(), bids={}).ok
    res = b.buy(mk(ticker="KXTEST-26OCT01-C"), "yes", prob=0.45, strategy="w", thesis="x", book=yes_book(), bids={})
    assert not res.ok and "evento" in res.message


def test_disjuntor_de_drawdown(monkeypatch):
    risk.update_peak(200.0)
    assert risk.breaker(90.0) is not None
    assert risk.breaker(150.0) is None
    risk.reset_breaker(90.0)
    assert risk.breaker(90.0) is None


def test_fillable_respeita_fila_e_travessia():
    o = type("O", (), {"side": "yes", "limit": 0.20})()
    trades = [
        {"taker_side": "no", "yes_price_dollars": "0.2000", "count_fp": "30"},   # no meu preço: consome a fila
        {"taker_side": "no", "yes_price_dollars": "0.1900", "count_fp": "5"},    # atravessou: me executa
        {"taker_side": "yes", "yes_price_dollars": "0.2100", "count_fp": "50"},  # compra de SIM: não me toca
    ]
    avail, queue_left = orders_mod.fillable(o, trades, queue_ahead=25)
    assert avail == pytest.approx(5 + 5)
    assert queue_left == 0


def test_process_orders_executa_quando_ask_cruza(monkeypatch):
    b = PaperBroker(Ledger())
    assert b.place_order(mk(), "yes", limit=0.18, prob=0.45, strategy="w", thesis="x", book=yes_book(), bids={}).ok
    raw = {"ticker": "KXTEST-26OCT01-A", "status": "active", "yes_ask_dollars": "0.1700", "no_ask_dollars": "0.8200"}
    monkeypatch.setattr(kalshi, "markets_by_tickers", lambda tickers: [raw])
    monkeypatch.setattr(kalshi, "trades", lambda *a, **k: [])
    out = orders_mod.process_orders(b.ledger, heartbeat=7)
    assert out and "executada" in out[0]
    st = b.ledger.state()
    assert not st.orders
    pos = st.positions["KXTEST-26OCT01-A:yes"]
    assert pos.entry_price == pytest.approx(0.18)


def test_liquidacao_paga_o_lado_certo(monkeypatch):
    b = PaperBroker(Ledger())
    res = b.buy(mk(), "yes", prob=0.45, strategy="w", thesis="x", book=yes_book(), bids={})
    assert res.ok
    monkeypatch.setattr(exchange, "payouts", lambda tickers: {"KXTEST-26OCT01-A": 1.0})
    out = settle_resolved(b.ledger)
    assert out and "BATEU" in out[0]
    st = b.ledger.state()
    assert not st.positions and st.closed[0].pnl > 0
