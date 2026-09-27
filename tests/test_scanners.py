import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from polyagressive.apis import sports as sp
from polyagressive.models import Market
from polyagressive.scanners import macro_br, weather
from polyagressive.scanners.sports import match_event, name_matches


def test_estacao_e_data_do_mercado_de_clima():
    assert weather.station_from_rules("recorded at New York City (CLINYC) for Sep 28") == "KNYC"
    assert weather.station_from_rules("recorded at Chicago Midway (CLIMDW)") == "KMDW"
    assert weather.event_date("KXHIGHNY-26SEP28") == dt.date(2026, 9, 28)


def test_limites_do_bucket():
    between = Market(ticker="X-B64.5", strike_type="between", floor_strike=64, cap_strike=65)
    less = Market(ticker="X-T64", strike_type="less", cap_strike=64)
    greater = Market(ticker="X-T71", strike_type="greater", floor_strike=71)
    assert weather.bucket(between) == (63.5, 65.5)
    assert weather.bucket(less) == (-weather.INF, 63.5)
    assert weather.bucket(greater) == (71.5, weather.INF)


def test_janela_do_relatorio_em_horario_padrao():
    start, end = weather.climate_window(dt.date(2026, 9, 28), ZoneInfo("America/New_York"), us=True)
    # No horário de verão o dia climatológico começa à 1h local (05:00 UTC), não à meia-noite.
    assert start == dt.datetime(2026, 9, 28, 5, tzinfo=dt.timezone.utc)
    assert end - start == dt.timedelta(hours=24)


def test_maxima_ja_observada_mata_buckets_abaixo():
    obs = weather.Observed(covered=88.0, recent=None, strict=88.0, n=5)
    assert weather.bucket_prob(82.5, 84.5, 80.0, 2.0, obs, "high") == 0.0
    assert weather.hard_side(82.5, 84.5, 88.0, "high") == "no"
    assert weather.hard_side(-weather.INF, 86.5, 88.0, "high") == "no"
    assert weather.hard_side(84.5, weather.INF, 88.0, "high") == "yes"


def test_subamostragem_do_metar_deixa_chance_acima_do_observado():
    only_hourly = weather.Observed(covered=None, recent=88.0, strict=88.0, n=10)
    p = weather.bucket_prob(88.5, 90.5, 84.0, 1.5, only_hourly, "high")
    assert 0.2 < p < 0.8  # o dado de 1 min pode ter passado de 88,5 entre as leituras
    exact = weather.Observed(covered=88.0, recent=None, strict=88.0, n=2)
    assert weather.bucket_prob(88.5, 90.5, 84.0, 1.5, exact, "high") < 0.05


def test_minima_espelhada():
    obs = weather.Observed(covered=54.0, recent=None, strict=None, n=3)
    assert weather.bucket_prob(53.5, 55.5, 64.7, 2.4, obs, "low") > 0.95


def test_margem_tirada_pelo_metodo_da_potencia():
    fav, dog = sp.american_to_prob("-205"), sp.american_to_prob("+170")
    p = sp.devig_power([fav, dog])
    assert sum(p) == pytest.approx(1.0)
    # A zebra fica abaixo da normalização simples (a casa cobra mais margem nela).
    assert p[1] < dog / (fav + dog)


def test_casamento_de_nomes_entre_kalshi_e_espn():
    cubs = {"name": "Chicago Cubs", "location": "Chicago", "short": "Cubs", "abbr": "CHC"}
    sox = {"name": "Chicago White Sox", "location": "Chicago", "short": "White Sox", "abbr": "CHW"}
    assert name_matches("Chicago C", cubs)
    assert name_matches("Chicago WS", sox)
    assert not name_matches("Chicago WS", cubs)
    assert name_matches("Germany", {"name": "Germany", "location": "Germany", "short": "Germany", "abbr": "GER"})


def test_match_event_exige_os_dois_times():
    ms = [Market(ticker="A", yes_sub_title="Carolina"), Market(ticker="B", yes_sub_title="Cleveland")]
    ev_ok = {"teams": [{"name": "Carolina Panthers", "location": "Carolina", "short": "Panthers", "abbr": "CAR"},
                       {"name": "Cleveland Browns", "location": "Cleveland", "short": "Browns", "abbr": "CLE"}]}
    ev_bad = {"teams": [{"name": "Carolina Panthers", "location": "Carolina", "short": "Panthers", "abbr": "CAR"},
                        {"name": "Detroit Lions", "location": "Detroit", "short": "Lions", "abbr": "DET"}]}
    assert match_event(ms, [ev_bad, ev_ok]) is ev_ok


def test_probabilidades_do_copom_somam_um_e_seguem_o_focus():
    p = macro_br.copom_probs(13.75, 13.636, 0.15)
    assert sum(p.values()) == pytest.approx(1.0)
    assert p["HOLD"] > 0.2 and p["C25"] > 0.2 and p["H25P"] < 0.01


def test_ipca_12_meses():
    prior = [0.09, 0.18, 0.33, 0.33, 0.70, 0.88, 0.67, 0.58, 0.16, 0.07, -0.32]
    low = macro_br.ipca_yoy_prob(prior, 0.52, 0.10, 3.9)
    high = macro_br.ipca_yoy_prob(prior, 0.52, 0.10, 4.6)
    assert low > 0.95 and high < 0.05
