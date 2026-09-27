---
tags: [pesquisa]
---
# Como nos anteciparmos aos resultados

Pesquisa feita em 27/09/2026 para o Poly-Agressive. Tudo aqui virou regra no código (`polyagressive/`), no protocolo
do agente (`agent/heartbeat.md`) ou nos playbooks do cérebro (`brain/02 - Playbooks/`).

## Resumo em 8 pontos

1. **O Kalshi é bem calibrado no meio e caro nas pontas.** Contratos abaixo de 10¢ perdem mais de 60% em média; acima
   de 50¢ dão retorno levemente positivo. Quem aceita oferta (taker) perde ~31%, quem oferta (maker) ~10% (Bürgi,
   Deng & Whelan, 2026). Big shot só dá lucro com informação que o preço ainda não tem.
2. **"Parece barato" não é edge.** Um backtest público de jul–set/2026 (7.902 mercados de temperatura) mostrou que
   previsão pública + erro normal perde para o preço da véspera (Brier 0,1466 × 0,1195) e que comprar SIM pelo modelo
   rende −37,7%.
3. **O edge real vem de cinco lugares**: velocidade na fonte da resolução, referência independente melhor que o preço,
   leitura exata da regra, estrutura do mercado (soma dos buckets, mercado fino, mercado novo, exagero) e vantagem
   local (Brasil).
4. **IA prevê bem quando é bem montada**: busca agentic em mais de uma fonte, várias estimativas independentes com
   mediana, um "supervisor" que investiga divergências, taxa-base explícita, calibração (Platt/extremização), teto nas
   probabilidades extremas e revisão dos maiores erros. Sozinha, perde para mercado líquido; misturada com ele
   (≈ ⅓ IA, ⅔ mercado), ganha.
5. **Ancoragem é o inimigo**: a segunda opinião cega (subagente que não vê o preço) mede e corrige isso.
6. **Macro Brasil é a categoria certa para dinheiro real**: legal (CMN 5.298 permite referência econômica; Kalshi via
   Clear), com fontes públicas afiadas (Focus, opções de Copom da B3, IPCA-15) e vantagem de idioma.
7. **Esporte: a referência é a casa afiada sem margem**, não a manchete. Kalshi e casas discordam 3–7 pp com
   frequência; a zebra só vale quando o Kalshi está abaixo do consenso sem margem e a notícia (escalação, lesão) confirma.
8. **Notícia quente vem de fonte em tempo real** (Google News RSS, X, sites oficiais). O NewsData grátis tem 12 h de
   atraso e serve de contexto.

## 1. O que a evidência diz sobre o Kalshi

- 313.972 preços de 46.282 contratos, 2021–abr/2025: preços informativos e cada vez mais precisos perto do fim, mas com
  viés favorito-zebra em todas as categorias; o viés é menor em política e entretenimento e vem caindo em 2025.
- Retorno médio: −20% (depois da taxa); makers −9,6%, takers −31,5%; makers que compram acima de 50¢: +2,6%.
- "Yogi Berra": no fim de jogos, o preço de quem está perdendo fica caro demais → nada de zebra ao vivo.
- Taxa: taker `ceil(0,07 × C × P × (1−P))` por ordem; maker `0,0175 × …` só em ~160 séries
  (`quadratic_with_maker_fees`); 19 séries com multiplicador 0,5 e 14 com zero.
- Universo em 27/09/2026: 14.398 séries, 123 mil mercados abertos, 60 mil ativos; ~11,5 mil lados na zona de big shot
  (ROI ≥ 50%, até 14 dias), 88% deles em esporte (a maioria props).

**No robô:** régua com piso de 5¢, ROI ≥ 50%, edge absoluto e relativo, mistura com o mercado
(`agent.model_weight`), preferência por ordem limitada (maker, simulada contra o fluxo público) e penalidade no radar
para contrato abaixo de 10–15¢.

## 2. Onde está o edge (taxonomia)

| Tipo | Exemplo | Como o robô ataca |
|---|---|---|
| Velocidade na fonte | máxima do dia já passou do bucket; dado do IBGE saiu | nowcast de clima com METAR (grupos de 6 h), "prova dura", agente conferindo a fonte oficial |
| Referência melhor | casas sem margem; Focus; opções de Copom; nowcast do Fed de Cleveland | scanners de esporte e macro Brasil; `pa odds`, `pa macro` |
| Leitura de regra | clima pela Weather Company em horário padrão local; empate; "anunciar" × "acontecer" | protocolo obriga `pa market` antes de qualquer ordem |
| Estrutura | buckets somando 105%; mercado fino com spread de 60¢; mercado recém-criado; mover que exagerou | `pa event`, candidatos "maker", descoberta (movers/novos) |
| Vantagem local | Copom, IPCA-15, política e futebol do Brasil em português | peso 1,5 para macro Brasil; `pa news --lang pt` |

## 3. O que a pesquisa em previsão com IA ensina (2025–2026)

- **ForecastBench / FRI**: modelos de fronteira chegaram perto da paridade com superprevisores; projeção de paridade
  por volta de nov/2026.
- **AIA Forecaster** (Bridgewater AIA Labs, nov/2025): busca agentic em fontes de qualidade, supervisor que reconcilia
  previsões divergentes com buscas extras, Platt scaling (coeficiente √3) contra o hedging dos LLMs. Sozinho perde para
  o consenso de mercado líquido; a mistura com o mercado supera o mercado.
- **Torneios da Metaculus (análises de 2025–2026)**: vencedores usam 2+ fontes de pesquisa, 3–7 execuções
  independentes com mediana, taxa-base rigorosa (40% dos top-15 × 7% dos piores), consulta a perguntas parecidas já
  resolvidas, teto nas probabilidades extremas, ~28 chamadas de LLM por pergunta e revisão manual dos maiores erros.
  Enfeite "bayesiano" no prompt e múltiplas personalidades não ajudaram.

**No robô:** protocolo em camadas (regra → taxa-base → pesquisa em ≥ 2 fontes → visão de dentro → segunda opinião cega
→ reconciliação → número entre 2% e 98%), mistura com o mercado, laboratório que mede Brier do agente, do cego, do
misturado e do mercado por categoria e calcula o peso ótimo, e revisão diária com lições. Token não é economizado:
o agente roda em todo heartbeat e o effort/modelo sobem pelo dashboard.

## 4. Playbooks por categoria

### Clima (KXHIGH*/KXLOW*)
- **Regra**: liquidação pela The Weather Company na estação CLI da regra (CLINYC = Central Park; CLIMDW = Midway…),
  °F inteiros; o dia do relatório climático é em horário padrão local (no horário de verão, da 1h às 0h59).
- **Dados**: METAR (aviationweather.gov) — a leitura horária SUBESTIMA a máxima real; os grupos de 6 h (máx/mín
  contínuos, 0,1 °C) são o extremo verdadeiro do período; NWS horária (api.weather.gov); Open-Meteo (best_match, ECMWF,
  GFS); discussão de previsão (AFD) do escritório local; HRRR/NBM; weather.com/kalshi para o dado preliminar.
- **O que não funciona**: previsão pública + curva normal contra o preço da véspera.
- **O que pode funcionar**: nowcast no próprio dia quando o mercado atrasa, bucket morto pela observação ainda
  cobrado, frentes/brisa marítima que o ponto de previsão não pega, erro de janela (horário padrão) do mercado.

### Esportes (zebras)
- **Referência**: casa afiada sem margem. Pinnacle via OddsPapi (grátis, 250 pedidos/mês, 350+ casas); The Odds API
  (500 créditos/mês, sem Pinnacle); ESPN (DraftKings, grátis). Tirar a margem pelo método da potência.
- **Notícia que move**: escalação e lesões (relatórios oficiais, setoristas no X), descanso/viagem, rodízio por outra
  competição, clima em jogo ao ar livre, motivação (classificação, rebaixamento).
- **Regras**: futebol no tempo normal (empate conta como "não" para os dois times); Kalshi fecha o mercado depois.
- **Nada ao vivo** (viés Yogi Berra) e nada de zebra "por ser zebra": casas também têm viés de longshot.

### Macro Brasil (legal pela Clear)
- **Focus** (API Olinda do BC): Selic por reunião (média, mediana, desvio), IPCA mensal, PIB trimestral.
- **Opções de Copom da B3**: painel público com probabilidades implícitas de cada decisão — a referência mais afiada.
- **IPCA-15** como prévia do IPCA (set/2026: +0,70% contra Focus de 0,52% para o IPCA do mês).
- **Calendário Copom 2026**: 27–28/01, 17–18/03, 28–29/04, 16–17/06, 4–5/08, 15–16/09, 3–4/11, 8–9/12.
- Mercados finos no Kalshi: ordem maker no preço justo.

### Macro EUA
- CPI: nowcast do Fed de Cleveland; PIB: GDPNow (Atlanta) e nowcast do Fed de NY; juros: CME FedWatch e falas do Fed;
  emprego: ADP, pedidos semanais, consenso; gasolina: média diária da AAA, GasBuddy, RBOB; TSA: contagem diária.

### Política e eleições
- Agregadores de pesquisa e institutos com bom histórico; calendário oficial; em "vai acontecer até X", a taxa-base
  de coisas acontecerem dentro do prazo é baixa (o mercado costuma pagar caro pelo SIM).

### Entretenimento
- Rotten Tomatoes (nº de críticas, fim do embargo, tendência do score), bilheteria (prévias de quinta, tracking),
  prêmios (precursores), Spotify (kworb.net), Billboard, Netflix Top 10.

### Mentions ("vai dizer X?")
- Taxa-base pelas transcrições do mesmo tipo de evento (Roll Call/Factba.se, rev.com, C-SPAN), duração do discurso,
  tema do dia, regra exata de contagem.

### Outra bolsa como referência
- Polymarket só leitura (`pa poly`): operar de lá é proibido a partir do Brasil, ler dado público não é. Conferir se a
  regra é a mesma antes de comparar.

## 5. Notícias

| Fonte | Custo | Atraso | Uso |
|---|---|---|---|
| Google News RSS | grátis | minutos | notícia quente em pt e en |
| GDELT | grátis (1 pedido/5 s) | ~15 min | cobertura global |
| NewsData.io | 200 créditos/dia (10 artigos/crédito) | 12 h no plano grátis | contexto, resumo |
| X (Chrome) | grátis | tempo real | escalação, setoristas, bastidores — sempre confirmar |
| WebSearch/WebFetch | assinatura do Claude | tempo real | fontes primárias |

## 6. Jurídico e plataformas

- **CMN 5.298/2026** (vigente desde 04/05/2026): proíbe no Brasil derivativos sobre esporte, jogos virtuais e eventos
  políticos, eleitorais, sociais, culturais ou de entretenimento; permite os de referência econômico-financeira.
  Kalshi, Polymarket e mais 25 plataformas foram bloqueados.
- **Kalshi via Clear (XP)**: contratos econômicos brasileiros (Selic, IPCA, PIB, Ibovespa, dólar) pela Conta
  Investimento Global, com aval da CVM; taxa de US$ 0,02 por contrato.
- **Betfair Exchange Brasil**: licenciada (Portaria SPA/MF nº 248/2025) — o caminho legal para zebra de esporte.
- Nunca VPN nem contorno de bloqueio.

## Fontes

- Bürgi, Deng & Whelan (2026), *Makers and Takers: The Economics of the Kalshi Prediction Market* — https://www.karlwhelan.com/Papers/Kalshi.pdf · https://cepr.org/voxeu/columns/economics-kalshi-prediction-market
- Backtest de modelo de clima × Kalshi — https://dev.to/myfirstcodeo/i-backtested-a-forecast-based-model-against-kalshis-temperature-markets-the-market-won-heres-442c
- Kalshi: mercados de clima — https://help.kalshi.com/en/articles/13823837-weather-markets · taxas — https://help.kalshi.com/en/articles/13823805-fees · API — https://docs.kalshi.com
- Guia de trading de clima — https://wethr.net/edu/trading-guide
- AI Forecasting in 2026: What 11 Analyses Say — https://www.lesswrong.com/posts/a82q6yd8zKpYk56cF/ai-forecasting-in-2026-what-11-analyses-say
- AIA Forecaster: Technical Report — https://arxiv.org/abs/2511.07678
- ForecastBench — https://arxiv.org/pdf/2409.19839 · paridade com superprevisores — https://forecastingresearch.substack.com/p/ai-models-have-likely-reached-parity
- Resolução CMN 5.298 — https://www.conjur.com.br/2026-mai-01/o-problema-dos-mercados-de-predicao-e-breves-comentarios-a-resolucao-cmn-5-298-de-2026/ · https://exame.com/future-of-money/cmn-proibe-mercados-preditivos-no-brasil/ · https://istoedinheiro.com.br/governo-proibe-novo-mercado-de-apostas-que-inclui-kalshi-e-a-polymarket-em-eleicoes-e-esportes
- Kalshi via XP/Clear — https://www.letsmoney.com.br/noticias/brasil-barra-kalshi-acesso-xp-cvm/ · https://www.bloomberglinea.com.br/negocios/kalshi-se-une-a-xp-e-inicia-pelo-brasil-sua-expansao-global-com-mercado-de-previsoes/ · https://lp.clear.com.br/prediction-markets
- Betfair Brasil (licença SPA) — https://www.gazetaesportiva.com/apostas/betfair/exchange · https://www.poder360.com.br/poder-sportsmkt/betfair-paga-r-30-milhoes-para-licenca-de-operacao-no-brasil/
- Opções de Copom da B3 — https://www.b3.com.br/pt_br/produtos-e-servicos/negociacao/juros/dashboard-publico-opcoes-de-copom/
- Calendário do Copom 2026 — https://borainvestir.b3.com.br/noticias/copom-tera-8-reunioes-em-2026-veja-calendario-e-projecao-para-a-selic/
- Odds: The Odds API — https://the-odds-api.com · OddsPapi (Pinnacle no grátis) — https://oddspapi.io/blog/the-odds-api-free-tier-limits/
- Kalshi × casas — https://pillarlabai.com/blog/kalshi-vs-vegas-odds-accuracy-200-games/ · https://www.oddsshopper.com/articles/prediction-markets/kalshi-kalshi-vs-sportsbook-odds
- NewsData.io (limites do grátis) — https://newsdata.io/blog/pricing-plan-in-newsdata-io/ · https://newsdata.io/blog/newsdata-rate-limit/

Voltar: [[00 - Home]]
