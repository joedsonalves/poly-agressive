---
tags: [estrategia, macro_br]
estrategia: macro_br
status: scanner com referência (Copom, IPCA) + pesquisa do agente
---
# Macro Brasil

Voltar: [[00 - Home]]

## Por que é prioridade
É a categoria que eu posso operar com dinheiro real **legalmente** (Kalshi pela Clear) e onde tenho vantagem de idioma
e de contexto. Peso 1,5 no radar e prazo maior (até 45 dias).

## Séries no Kalshi
Copom (`KXCBDECISIONBRAZIL`), IPCA em 12 meses (`KXBRAZILINF`), teto do IPCA no ano (`KXBRINFHIGH`), número de
cortes (`KXBRRATECUT`), PIB (`KXBRAZILGDP`), desemprego (`KXBRAZILU`), CAGED (`KXBRAZILJOBS`), Ibovespa (`KXIBOV`,
`KXIBOVPOS`), dólar (`KXUSDBRLMAX`, `KXUSDBRLMAXM`), Conab (`KXBRAZILGRAIN`).

## Referências (em ordem de afiação)
1. **Opções de Copom da B3** — painel público com a probabilidade implícita de cada decisão.
2. **Curva de DI futuro** — o que o mercado de juros precifica reunião a reunião.
3. **Focus** (`pa macro`) — Selic por reunião, IPCA mensal, PIB trimestral (mediana, média, desvio, mín/máx).
4. **IPCA-15** — a prévia do IPCA do mês (sai ~2 semanas antes).
5. Falas da diretoria do BC, ata e comunicado do Copom, agenda do IBGE.

## Como o scanner calcula
- Copom: Selic depois da reunião ~ Normal(média do Focus, desvio do Focus) contra a Selic atual, em passos de 25 bp.
- IPCA 12 meses: 11 meses já publicados (SGS 433) compostos com o mês de referência ~ Normal(mediana, desvio do Focus).
- Mercado fino (spread largo, volume zero): o candidato sai como **ordem maker** no preço em que o edge fecha.

## Cuidados
- O desvio do Focus mede discordância entre analistas, não a incerteza real: a referência final é a das opções da B3.
- Reunião cancelada/adiada: "manter" resolve SIM.

## Resultados
_(atualizado na revisão diária)_
