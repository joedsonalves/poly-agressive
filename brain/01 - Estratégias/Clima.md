---
tags: [estrategia, weather]
estrategia: weather
status: scanner com nowcast + pesquisa do agente
---
# Clima

Voltar: [[00 - Home]]

## Hipótese
Os mercados de máxima/mínima diária são afiados na véspera (um backtest público mostrou o preço ganhando da previsão
pública), mas no próprio dia o preço pode atrasar em relação à observação, e a regra tem detalhes que pegam gente:
estação exata, °F inteiros, dia em horário padrão local.

## Regra (Kalshi, set/2026)
- Liquidação pela **The Weather Company** na estação CLI da regra: CLINYC (Central Park), CLIMDW (Midway), CLIAUS,
  CLIDEN, CLILAX, CLIMIA, CLIPHL, CLIATL, CLIBOS, CLIDFW, CLIDCA, CLIEWR, CLIHOU, CLILAS, CLIMSP, CLIMSY, CLIOKC,
  CLIPHX, CLISAN, CLISAT, CLISDF, CLISEA, CLISFO, CLITTN.
- Dia climatológico em **horário padrão local**: no horário de verão vai da 1h às 0h59 do dia seguinte.

## Como o scanner calcula (`pa weather <evento>`)
- Extremo já ocorrido: grupos de 6 h do METAR (máx/mín contínuos, exatos) + leituras horárias (que subestimam a
  máxima; tratadas com uma meia-normal de σ ≈ 1,2 °F).
- Resto da janela: NWS horária (peso 0,6) + Open-Meteo (0,4); σ pela antecedência e encolhendo perto do fim do dia.
- Bucket morto pela observação (com folga de 1,5 °F e só com dado 100% dentro da janela) → **prova dura**.
- Sem prova dura: edge mínimo de 10 pp (15 pp no próprio dia) e discordância acima de 35 pp é tratada como erro meu.

## Como pesquisar (agente)
- AFD (discussão de previsão) do escritório da NWS, HRRR/NBM, frentes, brisa marítima, nebulosidade.
- weather.com/kalshi (Chrome) para o valor preliminar da estação.
- Histórico da estação (viés típico de cada modelo).

## Resultados
_(atualizado na revisão diária)_
