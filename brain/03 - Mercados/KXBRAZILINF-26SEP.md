---
evento: KXBRAZILINF-26SEP
ticker: KXBRAZILINF-26SEP-T4.20
titulo: "Brazil inflation rate in September"
categoria: macro_br
serie: KXBRAZILINF
link: https://kalshi.com/markets/kxbrazilinf
resolve: 2026-10-09T11:55:00Z
criado: 2026-09-28T23:26:56Z
atualizado: 2026-09-28T23:40:00Z
preco_na_analise: 0.95
lado: yes
prob_agente: 0.80
prob_cega: 0.80
prob_usada: 0.832
decisao: ordem
revisar_apos: 2026-10-09
tags: [mercado, macro_br]
---

# Brazil inflation rate in September

> [!info] Regras de resolução (Kalshi)
> If the annual inflation rate in Brazil is above 4.20% in Sep 2026, then the market resolves to Yes.
> Fonte: https://www.ibge.gov.br/en/indicators#desemprego

## A pergunta numa frase
- Resolve SIM se o IPCA acumulado em 12 meses de setembro/2026, divulgado pelo IBGE por volta de 09/10/2026, for maior que 4,20%.

## Taxa-base (visão de fora)
- Surpresa do IPCA mensal contra o Focus costuma ficar em ±0,10 a 0,15 p.p.

## Fatos datados (com fonte e data de publicação)
- IPCA 12m de agosto/2026: 4,22% (IBGE, 11/09/2026). IPCA de agosto: -0,32%.
- IPCA-15 de setembro/2026: +0,70% (IBGE).
- Focus de 25/09/2026 para o IPCA de setembro: mediana 0,56%, desvio 0,12.
- IPCA de setembro/2025 (sai da janela): 0,48%, de memória, não conferi.

## Visão de dentro (o que é específico deste caso)
- 12m de setembro = 1,0422 × (1 + m) / 1,0048 − 1. Para passar de 4,20% preciso de m ≥ ~0,47% no mês.
- Focus 0,56% dá colchão de cerca de 0,09 p.p.; probabilidade de ficar acima ≈ 79–80%.

## Segunda opinião cega (subagente sem o preço)
- 80%, mesma conta, mesma ressalva sobre o 0,48% de set/2025.

## Por que o mercado pode estar certo
- Book fino (bid 78¢ / ask 95¢, 235 contratos no total) e sem negócios em 24 h: o preço é pouco informativo. O mercado no bid concorda comigo (~80%).

## Estimativa final e decisão
- Lado: SIM
- Minha probabilidade: 80% (cega 80%), usada 83,2%
- Preço / prob usada / edge: ordem maker a 65¢, edge ~18 pp, ROI 54% se acertar
- Decisão: ordem 4d9ab4bd, validade 72 h. Só executa se o book cair até 65¢.
- Pré-mortem: energia/bandeira tarifária puxam setembro para 0,45% ou menos.

## Histórico
- 28/09 20:26: nota criada com Above 4.20% a 95.0¢
- 28/09 20:40: ordem limitada YES a 65¢ colocada
