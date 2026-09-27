---
tags: [roadmap]
---
# Roadmap

Voltar: [[00 - Home]]

## Fase 1 — Paper no Kalshi (agora)
Kalshi inteiro (menos cripto), agente a cada heartbeat, US$ 100 fictícios, stake de 3%.

**Critério para uma categoria sair do paper** (medido em `pa report` e [[07 - Painel/Performance|Performance]]):
- ≥ 50 operações encerradas;
- ROI > 0 depois das taxas e acerto acima do acerto implícito no preço;
- Brier da minha probabilidade usada < Brier do mercado ([[07 - Painel/Laboratório|Laboratório]]);
- CLV médio > 0 e drawdown máximo < 50%;
- caminho legal no Brasil ([[00 - Início/Plataformas e dinheiro real|Plataformas]]).

## Fase 2 — Macro Brasil real e pequeno
Quando macro Brasil cumprir o critério: o robô gera o sinal (ticker, lado, preço limite, tese) e eu executo na Clear.

## Fase 3 — Zebras de esporte na Betfair Exchange Brasil
Integração pela API da Betfair (se a conta brasileira tiver acesso) depois do critério em esportes.

## Fase 4 — Escalar
Stake maior conforme a assertividade medida; modelo/effort mais fortes no agente (fable/opus em high/max).

## Próximas melhorias
- [ ] Referência de Pinnacle para esportes (OddsPapi) e chave da The Odds API.
- [ ] Opções de Copom da B3 lidas pelo motor (hoje o agente abre o painel).
- [ ] Polymarket como referência automática nos jogos (casar evento por evento).
- [ ] Nowcast de clima com dado de 5 min (hoje METAR horário + grupos de 6 h).
- [ ] Módulo de sinais para a Clear (fase 2).
