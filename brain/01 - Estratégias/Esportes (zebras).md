---
tags: [estrategia, sports]
estrategia: sports
status: scanner com referência (ESPN, The Odds API) + pesquisa do agente
---
# Esportes (zebras)

Voltar: [[00 - Home]]

## Hipótese
Kalshi e casas discordam 3–7 pp com frequência. Quando o azarão está mais barato no Kalshi do que no consenso de casas
afiadas **sem margem**, e a notícia (escalação, lesão, descanso) confirma, é uma zebra com fundamento.

## Como o scanner acha
- Só mercados de vencedor (jogo, luta, partida) que começam nas próximas 48 h — nada ao vivo.
- Casa o evento do Kalshi com o jogo na ESPN (nomes/abreviações) e, se houver chave, com a The Odds API.
- Tira a margem pelo método da potência (corrige o viés de longshot das próprias casas).
- Candidato: SIM no azarão ou NÃO no favorito até 45¢, com referência − preço − taxa ≥ 4 pp.

## Como pesquisar (agente)
1. `pa odds <evento>`: referência das casas lado a lado com o Kalshi.
2. Escalação provável, relatório de lesões, desfalques de última hora (setoristas no X), descanso/viagem, rodízio por
   outra competição, motivação, clima em jogo ao ar livre.
3. Polymarket (`pa poly "<times>"`) como segunda bolsa.
4. Futebol: empate conta como NÃO para os dois times (o "NÃO no favorito" ganha com empate).
5. Nunca zebra "por ser zebra": casas também superestimam longshots.

## Dinheiro real
Proibido pelo Kalshi a partir do Brasil (CMN 5.298). Caminho legal: Betfair Exchange Brasil (fase 3).

## Resultados
_(atualizado na revisão diária)_
