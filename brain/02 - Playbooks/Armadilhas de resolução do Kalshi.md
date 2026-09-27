---
tags: [playbook]
---
# Armadilhas de resolução do Kalshi

Voltar: [[00 - Home]]

- **A fonte da regra manda**, não a notícia: clima pela The Weather Company (estação CLI), indicadores pela agência
  oficial, esporte pelo resultado oficial da liga, mentions pela transcrição definida na regra.
- **Fuso**: quase tudo é ET (Nova York). "Até 23:59 ET" é 00:59 de Brasília no horário de verão americano.
- **Clima**: dia climatológico em horário padrão local (no horário de verão, 1h às 0h59); °F inteiros; o dado
  preliminar pode mudar por arredondamento/conversão.
- **"by" × "on"**: "até a data" × "naquela data".
- **Anúncio × efeito**: "X anuncia" é diferente de "X acontece"; "oficialmente" costuma exigir fonte específica.
- **Esporte**: futebol no tempo normal (sem prorrogação/pênaltis); jogo adiado tem regra própria; o mercado fecha dias
  depois do jogo (`close_time`), mas o resultado sai logo (`expected_expiration_time`).
- **Evento adiado/cancelado**: a regra diz o que acontece (Copom cancelado → "manter" resolve SIM).
- **Faixas e limiares**: "above 4.40%" é maior que, não maior ou igual; buckets "64° to 65°" incluem os dois inteiros.
- **Mercado mutuamente exclusivo**: a soma dos SIM passa de 100% (margem do conjunto); comprar vários buckets vizinhos
  é quase a mesma aposta.
- **Mercado que passou do prazo** esperando o dado oficial: preço baixo pode ser dúvida legítima de arredondamento.
- **Liquidação antecipada** (`can_close_early`): alguns mercados fecham assim que o resultado sai.
