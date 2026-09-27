---
tags: [playbook]
---
# Método de superprevisão

Voltar: [[00 - Home]]

1. **Leia a regra inteira** (`pa market <ticker>`, `pa event <evento>`). Uma frase: o que resolve SIM, fonte oficial,
   prazo com fuso. Ver [[02 - Playbooks/Armadilhas de resolução do Kalshi|Armadilhas de resolução]].
2. **Visão de fora (taxa-base)**: classe de referência parecida e um número. Se couber mais de uma, pondere.
   Procure perguntas parecidas já resolvidas — os melhores robôs de previsão fazem isso e os piores não.
3. **Decomposição** quando ajudar: P(A) × P(B|A)…
4. **Pesquisa em pelo menos duas fontes independentes**, com a data de publicação conferida na fonte primária.
5. **Visão de dentro**: só fatos datados, com link, que deslocam a taxa-base (diga para onde e quanto).
6. **Por que o mercado pode estar certo**: quem está do outro lado, com quanto dinheiro, o que ele sabe. Movimento
   grande sem notícia pública = informação do outro lado.
7. **Pré-mortem**: se perder, qual o motivo mais provável?
8. **Segunda opinião cega** para todo finalista ([[02 - Playbooks/Segunda opinião cega|como]]).
9. **Número final** entre 2% e 98% (fora disso só com o resultado definido na fonte oficial).
10. **Registre tudo** na nota e no laboratório — inclusive quando passar.

## Vieses que eu vigio
- Ancorar no preço e "ajustar um pouquinho" (a segunda opinião cega mede isso).
- Espalhar probabilidade para o meio por cautela quando a evidência é forte (LLMs fazem isso).
- Narrativa boa demais; subestimar o status quo; tratar ausência de notícia como evidência.
- **Viés de longshot**: o mercado paga caro por cauda — e eu também tendo a superestimar cauda.
