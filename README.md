# Poly-Agressive

Meu robô agressivo de predição no Kalshi. Enquanto o Poly-Predictor é o conservador, este aqui caça **big shots**:
lados que pagam pelo menos 50% líquido se eu acertar, escolhidos com pesquisa fundamentalista profunda feita por um
agente Claude a cada heartbeat. Começa em **paper**, com patrimônio fictício de US$ 100 e stake fixa de 3%.

- Visão e requisitos: [docs/PRD.md](docs/PRD.md) · prompt que originou o projeto: [docs/PROMPT.md](docs/PROMPT.md)
- Pesquisa que virou regra: [docs/PESQUISA.md](docs/PESQUISA.md)
- Protocolo do agente: [agent/heartbeat.md](agent/heartbeat.md) · segunda opinião cega: [agent/segunda_opiniao.md](agent/segunda_opiniao.md)

## Como funciona

```
Agendador do Windows (a cada minuto)
  └─ pa heartbeat --beat ── venceu o intervalo? (schedule.heartbeat_minutes, padrão 30)
       ├─ git pull da main (o heartbeat sempre roda com o código mergeado)
       ├─ motor: catálogo do Kalshi inteiro → liquidação → ordens limitadas → saídas → laboratório → radar → briefing
       ├─ agente Claude (claude -p, modelo/effort do dashboard): pesquisa a fundo a fila do radar com segunda opinião
       │  cega, decide em paper (pelo menos UMA ação: compra, ordem limitada, venda ou ajuste) e escreve no cérebro
       └─ ship: o que mudou (ledger, previsões, notas, diário) vira commit → PR → merge
```

- **Radar de big shots**: esportes (zebra contra casas sem margem), clima (nowcast com METAR/NWS), macro Brasil (Focus,
  Copom, IPCA) e descoberta no resto do site (movers, mercados novos, faixa disputada). Cripto fica de fora.
- **Régua**: ROI ≥ 50% se acertar, preço ≥ 5¢, edge e retorno esperado mínimos sobre a probabilidade misturada
  (agente × mercado) — o viés favorito-zebra do Kalshi é real.
- **Execução paper** contra o book real (taker) e ordens limitadas simuladas contra os negócios públicos (maker),
  com as taxas reais.
- **Laboratório de calibração**: toda estimativa vira linha; Brier do agente, do cego, do misturado e do mercado.
- **Cérebro Obsidian** em `brain/` e **dashboard** em http://127.0.0.1:8788 (todos os modelos + effort na aba Agente).

## Instalação (clone do robô)

```
git clone https://github.com/joedsonalves/poly-agressive.git bot
cd bot
uv venv .venv --python 3.11 && uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
copy ..\POLY-AGRESSIVE\.env .env        (NEWSDATA_API_KEY e, se tiver, ODDS_API_KEY)
echo robô > runtime.local
.venv\Scripts\pa doctor
.venv\Scripts\pa catalog --full
.venv\Scripts\pa schedule install
.venv\Scripts\pa schedule install --dashboard
```

## Comandos (`pa`)

```
pa doctor | status                          # ambiente e estado do robô
pa heartbeat [--agent|--no-agent] [--no-ship] [--force]   # heartbeat completo agora
pa engine [--dry]                           # só o motor, imprime o briefing
pa radar [--top N]                          # fila de big shots
pa catalog [--full]                         # catálogo do Kalshi
pa market <ticker> | event <evento> | search "<texto>"
pa weather <evento> | odds <evento> | macro | news "<q>" [--lang pt] | poly "<q>"
pa buy <ticker> <yes|no> --prob P --strategy S --thesis "…" [--blind B] [--evidence hard]
pa order <ticker> <yes|no> --limit X --prob P --strategy S --thesis "…" [--ttl H]
pa cancel <id> --reason "…" | orders [--check] | sell <ticker> <lado> --all --reason "…"
pa forecast <ticker> <lado> --prob P [--blind B] --note "…"   # estimativa sem operar (vai para o laboratório)
pa portfolio | report | lab [--resolve] | settle | note <ticker>
pa breaker status|reset | pause | resume
pa schedule install|remove|status|run [--dashboard] | dashboard [--open]
pa ship -t "…" -b "…" [caminhos…]          # commit → PR → merge, sem trailers
```

Critério para uma categoria sair do paper: ≥ 50 encerradas, ROI > 0, Brier meu < Brier do mercado, CLV > 0 e caminho
legal no Brasil (macro pela Clear; esporte pela Betfair Exchange Brasil).
