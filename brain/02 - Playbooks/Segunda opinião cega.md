---
tags: [playbook]
---
# Segunda opinião cega

Voltar: [[00 - Home]]

## Por quê
Quem vê o preço antes de estimar ancora nele. A pesquisa de previsão com IA mostra que várias estimativas
independentes combinadas pela mediana, e um supervisor que investiga as divergências, batem uma estimativa só.

## Como
1. Monte o dossiê: pergunta, regra exata, prazo, fatos com fonte e data. **Sem o preço, sem a sua estimativa, sem
   links para Kalshi/Polymarket/casas.**
2. Chame um subagente (ferramenta Agent) com o conteúdo de `agent/segunda_opiniao.md` + o dossiê.
3. Ele devolve uma probabilidade com taxa-base, fatos que pesaram e maior incerteza.
4. Divergência > 15 pp: descubra quem errou antes de decidir. Sem erro concreto, use a média.
5. Registre a dele em `--blind` (`pa buy`, `pa order` ou `pa forecast`).

## O que o laboratório mede
Brier do agente × do cego × da mistura × do mercado. Se o cego ganhar do agente com amostra boa, o agente está
ancorando — a solução é estimar antes de olhar o preço.
