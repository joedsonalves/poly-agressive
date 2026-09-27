import pytest

from polyagressive import decision, fees


def test_taxa_taker_arredonda_para_cima_por_ordem():
    # 10 contratos a 50¢: 0,07 × 10 × 0,25 = 0,175 → 0,18
    assert fees.order_fee(10, 0.50) == 0.18
    # 1 contrato a 5¢: 0,07 × 0,0475 = 0,003325 → 0,01 (o centavo mínimo pesa em ordem pequena)
    assert fees.order_fee(1, 0.05) == 0.01
    assert fees.order_fee(10, 0.50, mult=0.0) == 0.0


def test_taxa_maker_so_nas_series_que_cobram():
    assert fees.fee_per_contract(0.4, role="maker", maker_fees=False) == 0.0
    assert fees.fee_per_contract(0.4, role="maker", maker_fees=True) == pytest.approx(0.0175 * 0.24)


def test_preco_maximo_para_roi_de_50_por_cento():
    p = fees.max_price_for_roi(0.50)
    assert 0.63 <= p <= 0.66
    assert fees.roi_if_win(p, fees.fee_per_contract(p)) >= 0.5
    nxt = p + 0.01
    assert fees.roi_if_win(nxt, fees.fee_per_contract(nxt)) < 0.5


def test_mistura_com_o_mercado():
    assert decision.blend(0.40, 0.20, weight=0.5) == pytest.approx(0.30)
    assert decision.blend(0.40, None, weight=0.5) == 0.40


def test_regua_do_big_shot_aceita_zebra_com_edge():
    # Agente 40% contra mercado a 20¢ → usada 30%; ask 21¢: edge ~7,8 pp, ROI esperado ~35%, ROI se acertar ~350%.
    v = decision.evaluate(0.30, 0.21)
    assert v.ok, v.reason
    assert v.roi_win > 3


def test_regua_recusa_o_que_nao_e_big_shot():
    v = decision.evaluate(0.95, 0.80)
    assert not v.ok and "não é big shot" in v.reason


def test_regua_recusa_longshot_abaixo_do_piso():
    v = decision.evaluate(0.20, 0.03)
    assert not v.ok and "abaixo do mínimo" in v.reason
    assert decision.evaluate(0.20, 0.03, hard=True).ok


def test_regua_recusa_edge_pequeno_e_indica_limite():
    v = decision.evaluate(0.25, 0.22)
    assert not v.ok
    assert v.max_price is not None and v.max_price < 0.22
    assert decision.evaluate(0.25, v.max_price).ok
