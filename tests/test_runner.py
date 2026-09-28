import datetime as dt

from polyagressive import runner
from polyagressive.paper.ledger import Ledger


def test_hora_de_volta_da_cota():
    now = dt.datetime(2026, 9, 27, 18, 0, tzinfo=dt.timezone.utc)
    assert runner.parse_reset("limit reached|1790550000", now) == dt.datetime.fromtimestamp(1790550000, dt.timezone.utc)
    got = runner.parse_reset("You've hit your usage limit · resets 5pm", now)
    assert got is not None and got > now


def test_reconheco_todas_as_mensagens_de_cota():
    for msg in ("You've hit your usage limit · resets 5pm", "You've hit your session limit · resets 7:20pm (America/Sao_Paulo)",
                "You've hit your weekly limit", "Claude usage limit reached|1790550000"):
        assert runner.LIMIT_RE.search(msg), msg
    now = dt.datetime(2026, 9, 27, 19, 0, tzinfo=dt.timezone.utc)  # 16h em Brasília
    got = runner.parse_reset("You've hit your session limit · resets 7:20pm (America/Sao_Paulo)", now)
    assert got == dt.datetime(2026, 9, 27, 22, 20, tzinfo=dt.timezone.utc)


def test_janela_ativa():
    noon_brt = dt.datetime(2026, 9, 27, 15, 0, tzinfo=dt.timezone.utc)  # 12h em Brasília
    assert runner.in_active_hours("00-24", noon_brt)
    assert runner.in_active_hours("08-23", noon_brt)
    assert not runner.in_active_hours("22:30-06:00", noon_brt)


def test_acoes_do_agente_contam_so_as_dele_no_heartbeat():
    led = Ledger()
    led.ensure_init()
    led.append({"type": "order", "action": "place", "order_id": "a1", "ticker": "X", "token_id": "X:yes", "limit": 0.2,
                "shares": 10, "heartbeat": 5, "source": "agent"})
    led.append({"type": "fill", "side": "BUY", "token_id": "Y:no", "ticker": "Y", "shares": 5, "price": 0.3, "fee": 0.01,
                "heartbeat": 5, "source": "ordem"})
    led.append({"type": "fill", "side": "SELL", "token_id": "Z:yes", "ticker": "Z", "shares": 5, "price": 0.3, "fee": 0.01,
                "heartbeat": 4, "source": "agent"})
    acts = runner.agent_actions(5)
    assert len(acts) == 1 and "ordem place" in acts[0]


def test_titulo_do_pr_usa_a_primeira_linha_do_agente():
    class Rep:
        heartbeat, settlements, order_events, exits = 12, [], ["Ordem x executada"], []

    title, body = runner.pr_text(Rep(), {"ok": True, "summary": "## Coloquei ordem no NÃO de NYC\n- detalhe"}, ["ordem place X"])
    assert title == "Heartbeat 12: Coloquei ordem no NÃO de NYC"
    assert "Ordem x executada" in body and "ordem place X" in body
