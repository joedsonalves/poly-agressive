---
tags: [playbook]
---
# Matemática do big shot

Voltar: [[00 - Home]]

## Definições
- **Custo** por contrato = preço + taxa (taker `0,07·P·(1−P)`, arredondada para cima no centavo por ordem).
- **ROI se acertar** = (1 − custo) / custo. Big shot = ROI ≥ 50% → preço até ~65¢.

| Preço | ROI se acertar | Acerto mínimo para empatar |
|---|---|---|
| 10¢ | ~840% | ~10,6% |
| 20¢ | ~375% | ~21,1% |
| 30¢ | ~220% | ~31,5% |
| 40¢ | ~140% | ~41,7% |
| 50¢ | ~93% | ~51,7% |
| 60¢ | ~62% | ~61,7% |

## A régua do robô
- **Prob usada** = peso × minha prob + (1 − peso) × meio do spread (`agent.model_weight`, começa em 0,5).
- Entra se: preço ≥ 5¢, ROI se acertar ≥ 50%, edge (prob usada − custo) ≥ 5 pp e retorno esperado
  (prob usada / custo − 1) ≥ 15%.
- Exemplo: mercado a 20¢, eu digo 40% → usada 30% → edge ~8 pp, retorno esperado ~40% → entra.
- Exemplo: mercado a 20¢, eu digo 28% → usada 24% → edge ~3 pp → não entra a mercado; ordem limitada só se fechar.

## Por que a stake é fixa (3%)
Com 3% por entrada, uma sequência de 10 perdas custa ~26% do patrimônio (não 30%, porque a stake encolhe junto). O
disjuntor para as entradas se o patrimônio cair 50% do pico.

## O que o viés favorito-zebra muda
No Kalshi, < 10¢ perde 60% em média. Por isso o piso de 5¢, a penalidade no radar abaixo de 10–15¢ e a mistura com o
mercado: para comprar um longshot eu preciso enxergar muito mais que o preço, não um pouco.
