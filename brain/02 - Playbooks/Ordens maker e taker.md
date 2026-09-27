---
tags: [playbook]
---
# Ordens maker e taker

Voltar: [[00 - Home]]

## A diferença que vale dinheiro
No Kalshi, quem **aceita** uma oferta (taker) paga taxa e perdeu ~31% em média; quem **oferta** (maker) não paga taxa
na maioria das séries e perdeu ~10% (Bürgi, Deng & Whelan). Big shot sem pressa = ordem limitada.

## Quando usar cada uma
- **`pa buy` (taker)**: o edge fecha no ask agora e há pressa (informação nova que o mercado vai absorver logo,
  prova dura, jogo começando).
- **`pa order` (maker)**: o edge fecha num preço abaixo do ask; mercado fino com spread largo; tese de médio prazo.
  A recusa do `pa buy` já diz até que preço a ordem fecharia.

## Como o paper simula a ordem limitada
- Fica no book de bids do lado escolhido, com o caixa reservado.
- Executa quando: um negócio público atravessa o meu preço (vendedor aceitou abaixo dele); negócios no meu preço
  exato depois de consumir a fila que já estava na minha frente quando coloquei; ou o ask do meu lado chega ao meu
  preço.
- Executa a preço limite, como maker; expira no fim da validade (`--ttl`, padrão 24 h) ou quando o mercado fecha.
- Ordem que cruza o book na hora (limite ≥ ask) vira compra a mercado até o limite.

## Gestão
- Revise as ordens pendentes a cada heartbeat (aparecem em "Pedem atenção" perto de expirar).
- Notícia mudou a tese → `pa cancel <id> --reason "…"` e, se for o caso, nova ordem.
- No máximo `orders.max_open_orders` ordens pendentes; elas contam no teto de posições por evento.
