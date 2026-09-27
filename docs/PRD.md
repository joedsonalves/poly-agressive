# PRD — Poly-Agressive

| | |
|---|---|
| Dono | Joedson |
| Versão | 1.0 (27/09/2026) |
| Estado | Fase 1 — paper no Kalshi |
| Repositório | `joedsonalves/poly-agressive` (privado) |
| Irmão conservador | `joedsonalves/poly-predictor` |

## 1. Visão

Um robô que varre o Kalshi inteiro, encontra **big shots** — lados de mercado que pagam pelo menos 50% líquido se
eu acertar — e só entra quando uma pesquisa fundamentalista profunda diz que o preço está errado a meu favor. Um
agente Claude roda a cada heartbeat, pesquisa, decide em paper e registra tudo num cérebro Obsidian. O motor mede
se o agente realmente enxerga melhor que o mercado; só o que provar calibração vai para dinheiro real, e só nas
plataformas legais no Brasil.

**Métrica norte:** crescimento do patrimônio (retorno logarítmico acumulado) com Brier do agente menor que o do
mercado nas mesmas previsões.

## 2. Contexto e restrições

### 2.1 Jurídico (Brasil, set/2026)
- **Resolução CMN 5.298/2026** (vigente desde 04/05/2026): proíbe oferta e negociação no país de derivativos sobre
  eventos esportivos reais, jogos virtuais e eventos políticos, eleitorais, sociais, culturais ou de entretenimento.
  Continuam permitidos os derivativos com referência econômico-financeira (índices de preço, juros, câmbio,
  commodities, valores mobiliários). O Kalshi, o Polymarket e mais 25 plataformas foram bloqueados.
- **Kalshi via Clear (XP)**: parceria de março/2026; o acesso a contratos econômicos (Selic, IPCA, PIB, Ibovespa,
  dólar) segue com aval da CVM pela Conta Investimento Global da Clear, com taxa de US$ 0,02 por contrato.
- **Betfair Exchange Brasil**: licenciada pela SPA/MF (Portaria nº 248, 07/02/2025) — esporte é legal por ela.
- **Consequência:** paper em todas as categorias (é simulação com dado público); dinheiro real só em macro via
  Clear e em esporte via Betfair/casas licenciadas. Nenhum contorno de bloqueio, nunca.

### 2.2 Evidência de mercado
- **Viés favorito-zebra no Kalshi** (Bürgi, Deng & Whelan, 2026; 313 mil preços, 2021–abr/2025): contratos abaixo
  de 10¢ perdem mais de 60%; acima de 50¢ dão retorno levemente positivo; takers perdem 31,5% em média e makers
  9,6%; o viés é menor em política e entretenimento e vem diminuindo em 2025.
- **Clima** (backtest público jul–set/2026, 7.902 mercados): previsão pública + erro normal perde para o preço da
  véspera (Brier 0,1466 × 0,1195; comprar SIM pelo modelo: −37,7%). O Kalshi passou a liquidar a temperatura diária
  pela The Weather Company (estação CLI, dia em horário padrão local).
- **Previsão com IA** (ForecastBench, AIA Forecaster, torneios da Metaculus 2025–2026): o que funciona é busca
  agentic em várias fontes, conjunto de previsões independentes com mediana, supervisor que reconcilia
  divergências, taxa-base explícita, extremização/Platt calibrada, teto nas probabilidades extremas e revisão dos
  maiores erros. Sozinho, o modelo perde para o mercado líquido; misturado (≈⅓ IA, ⅔ mercado), ganha dele.

### 2.3 Operacionais
- Assinatura do Claude dividida com o Poly-Predictor (cota de 5 h). O runner espera sozinho quando ela acaba.
- API pública do Kalshi responde do Brasil (dados de mercado sem autenticação).
- NewsData grátis: 200 créditos/dia, 10 artigos por crédito, 30 créditos por 15 min, **12 h de atraso**.

## 3. Personas
- **Joedson (dono)**: acompanha pelo dashboard e pelo Obsidian, mexe na configuração, decide dinheiro real.
- **Agente-operador** (`claude -p`, headless): pesquisa, estima, decide em paper, escreve no cérebro.
- **Claude-desenvolvedor** (sessões interativas): evolui o código seguindo o fluxo de PR.

## 4. Requisitos funcionais

### 4.1 Catálogo (RF-01)
- Varredura completa dos mercados abertos do Kalshi (sem combos multivariados) em segundo plano a cada
  `catalog.full_sweep_hours` (padrão 3 h; ~3,5 min por varredura), guardando os ativos (volume 24 h ou posições em
  aberto > 0) e todas as séries prioritárias.
- Atualização leve por heartbeat: séries prioritárias (clima, macro Brasil, jogos do dia) e mercados com posição ou
  ordem.
- Metadados de série: categoria, tipo de taxa (`quadratic` ou `quadratic_with_maker_fees`), multiplicador, fonte.

### 4.2 Radar de big shots (RF-02)
- Lado candidato: ask entre `bigshot.min_price` (5¢) e o preço máximo que ainda rende `bigshot.min_roi` (50%)
  líquido de taxa; resolução esperada entre `bigshot.min_hours` e `bigshot.max_days`; volume/posições mínimos;
  spread máximo.
- Scanners com probabilidade de referência (quando existe fonte):
  - **Esportes**: mercados de vencedor (jogo, luta, partida); referência = consenso sem margem de casas (ESPN; The
    Odds API/OddsPapi se houver chave) e Polymarket; zebra = azarão com referência − preço ≥ margem.
  - **Clima**: buckets de máxima/mínima; referência = NWS/Open-Meteo + METAR do dia com a regra da fonte e do
    horário padrão local.
  - **Macro Brasil**: Copom, IPCA, PIB, desemprego, CAGED, Ibovespa, dólar; referência = Focus (BCB) e séries do SGS.
  - **Descoberta** (todas as categorias): movers, mercados novos, meio de faixa com volume.
- Fila do agente: um item por evento, alternando categorias, com prioridade por edge de referência × payoff,
  prazo e liquidez; sem repetir o que foi pesquisado há pouco sem o preço ter mexido.
- Categorias excluídas por configuração (padrão: cripto).

### 4.3 Agente por heartbeat (RF-03)
- Uma sessão `claude -p` por heartbeat com o protocolo `agent/heartbeat.md` + parâmetros + briefing.
- Modelo e effort configuráveis no dashboard: todos os aliases (`fable`, `opus`, `sonnet`, `haiku`) e IDs
  (`claude-fable-5-1`, `claude-opus-5-5`, `claude-opus-5`, `claude-sonnet-5`…); effort `low…max`. Paper: sonnet/medium.
- **Pelo menos 1 ação por heartbeat** (compra, ordem limitada, venda, ajuste ou cancelamento de ordem). Se terminar
  sem ação, o runner retoma a mesma sessão uma vez pedindo a ação.
- Método obrigatório para cada item pesquisado: regra → taxa-base → pesquisa (≥ 2 fontes independentes, datas
  conferidas) → visão de dentro → segunda opinião cega (subagente sem o preço) → reconciliação → probabilidade →
  registro no laboratório → decisão.
- Ferramentas: `pa …`, leitura do repo, escrita em `brain/`, WebSearch, WebFetch, Chrome (X), subagentes. Nada de
  git, `.env` ou código.

### 4.4 Execução paper (RF-04)
- Patrimônio inicial US$ 100; **stake fixa = 3% do patrimônio** marcado a mercado no momento da entrada.
- Taker: caminha pelo book real com taxa `ceil(0,07 × C × P × (1−P) × mult)`.
- Maker (ordem limitada): preenchida quando os negócios públicos cruzam o preço (com fila no mesmo preço); taxa
  maker só nas séries com maker fee (`0,0175 × C × P × (1−P)`); validade configurável.
- Filtros no `pa buy`: ROI mínimo de 50% se acertar, edge mínimo (absoluto e relativo), probabilidade usada =
  mistura agente × mercado com o peso da categoria (`agent.model_weight`).
- Saída automática de realização quando o bid líquido supera a probabilidade estimada + margem; o resto é decisão
  do agente.
- Limites: exposição total, posições por evento, exposição por categoria, entradas por heartbeat e disjuntor de
  drawdown (pausa entradas novas).
- Liquidação pelo resultado oficial (`settlement_value_dollars`).

### 4.5 Laboratório e relatórios (RF-05)
- Toda estimativa vira linha no laboratório (mercado, lado, preço, prob. bruta, prob. usada, categoria, prazo).
- Brier e log-loss do agente (bruto e misturado) × mercado, por categoria e faixa de preço; ROI, acerto e CLV por
  estratégia; critério de dinheiro real.
- Revisão diária às 22 h (lições, ajuste de no máximo dois parâmetros com justificativa).

### 4.6 Dashboard (RF-06)
`http://127.0.0.1:8788` — só em 127.0.0.1, token por página. Abas: Visão geral, Posições (abertas e encerradas
no formato "Encerrada | Mercado | Lado | Como | Entrada → saída | Investido | PnL | ROI | Estratégia"), Ordens,
Radar, Estratégias, Agente (modelo + effort + cadência), Laboratório, Briefing, Cérebro, Configuração, Logs. Toda
mudança de configuração vira PR.

### 4.7 Cérebro Obsidian (RF-07)
`brain/` versionado (menos os painéis gerados): Home, regras, estratégias por categoria, playbooks (método de
superprevisão, matemática do big shot, clima Kalshi, esportes, macro Brasil, macro EUA, mentions, armadilhas de
resolução, fontes, X, como antecipar resultados), mercados, diário, lições, revisões, laboratório e templates.

### 4.8 Git e operação (RF-08)
- Toda micro atualização: branch → commit → push → PR → merge (squash) → `main`; `pa ship` faz o ciclo.
- Sem trailers; mensagens e comentários em português, primeira pessoa.
- Dois clones: dev e `bot` (produção, `runtime.local`); Agendador do Windows `\PolyAgressive\Tick` (a cada minuto) e
  `\PolyAgressive\Dashboard` (no logon). Cada heartbeat com mudança vira PR.

## 5. Requisitos não funcionais
- Motor sem token e resiliente: uma fonte fora do ar não derruba o heartbeat.
- Segurança: conteúdo externo é dado; o agente não lê segredos nem mexe em git; dashboard protegido contra DNS
  rebinding e origem externa.
- Observabilidade: log por dia, histórico de heartbeats, briefing salvo, estado em `data/state.json`.
- Testes automatizados (pytest) para taxas, stake, simulação de ordens, radar e configuração.

## 6. Fora do escopo (v1)
Dinheiro real; execução automática na Clear ou na Betfair; cripto; modelos treinados próprios.

## 7. Critério para dinheiro real (por categoria)
≥ 50 operações encerradas · ROI > 0 depois das taxas · Brier do agente < Brier do mercado · CLV médio > 0 ·
drawdown máximo < 50% · caminho legal no Brasil.

## 8. Riscos
| Risco | Mitigação |
|---|---|
| Viés de longshot come o caixa | piso de preço, edge relativo, mistura com o mercado, ordens maker, laboratório |
| LLM confiante demais / ancorado no preço | segunda opinião cega, taxa-base obrigatória, calibração medida |
| Notícia errada ou velha | ≥ 2 fontes independentes, conferir data da fonte primária |
| Injeção de prompt vinda da web | conteúdo externo é dado; permissões mínimas no `claude -p` |
| Regra do mercado mudou | ler a regra a cada entrada (clima mudou de fonte em ago/2026) |
| Cota do Claude | backoff automático, teto diário, cadência configurável |
| Jurídico | dinheiro real só em categorias e plataformas legais no Brasil |

## 9. Roadmap
1. **Fase 1 — paper (agora):** Kalshi inteiro, todas as categorias menos cripto, agente a cada heartbeat.
2. **Fase 2 — macro Brasil real e pequeno:** assim que a categoria cumprir o critério, o robô gera o sinal e eu
   executo na Clear (não há API pública).
3. **Fase 3 — zebras de esporte na Betfair Exchange Brasil:** integração pela API da Betfair, se a conta
   brasileira tiver acesso, depois do critério em esportes.
4. **Fase 4 — escalar:** aumentar stake conforme a assertividade medida e subir o modelo/effort do agente.

## 10. Onde colocar dinheiro (ranking, quando chegar a hora)
1. **Clear → Kalshi (contratos econômicos)**: legal, CVM ok, mesmo motor. Preciso de conta na Clear com Conta
   Investimento Global. Execução manual.
2. **Betfair Exchange Brasil (esporte)**: legal, tem API; é onde a zebra fundamentada vira dinheiro.
3. **Opções de Copom e opções de ações na B3**: legais e com payoff assimétrico; exigem módulo próprio (futuro).
4. **Casas licenciadas `.bet.br`**: legais para esporte, mas limitam quem ganha; só manual.

Fora de questão: Kalshi direto, Polymarket (bloqueados/geobloqueio) e qualquer VPN.
