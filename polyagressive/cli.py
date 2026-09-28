"""CLI `pa`: a porta de entrada que eu, o agendador e o agente Claude usamos."""
from __future__ import annotations

import argparse
import logging
import sys

from polyagressive.util import setup_console


def fraction(text: str) -> float:
    """Preço ou probabilidade como fração: aceito 0.15, 0,15, 15, 15c, 15¢ e 15% (o agente já mandou em centavos)."""
    raw = str(text).strip().lower().replace(",", ".")
    cents = raw.endswith(("c", "¢", "%"))
    try:
        value = float(raw.rstrip("c¢%").strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"valor inválido: {text!r} (use 0.15, 15c ou 15%)") from None
    if cents or 1 < value < 100:
        value /= 100
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError(f"{text!r} fora de 0–1 (ou 0–100 em centavos/%)")
    return value


def cmd_doctor(args) -> int:
    from polyagressive.views import doctor_view

    print(doctor_view())
    return 0


def cmd_catalog(args) -> int:
    from polyagressive.catalog import Catalog
    from polyagressive.config import paths

    paths.ensure()
    lock = paths.data / "sweep.lock"
    cat = Catalog()
    try:
        if args.full or cat.is_empty():
            lock.write_text("varredura em andamento", encoding="utf-8")
            try:
                stats = cat.full_sweep()
            finally:
                lock.unlink(missing_ok=True)
        else:
            stats = {"séries prioritárias": cat.refresh_series_markets(cat.priority_series())}
        stats["abertos"] = cat.count_open()
    finally:
        cat.close()
    print(f"Catálogo atualizado: {stats}")
    return 0


def cmd_market(args) -> int:
    from polyagressive.views import market_view

    print(market_view(args.ticker))
    return 0


def cmd_event(args) -> int:
    from polyagressive.views import event_view

    print(event_view(args.event))
    return 0


def cmd_search(args) -> int:
    from polyagressive.views import search_view

    print(search_view(" ".join(args.query), limit=args.limit))
    return 0


def _fresh(ticker: str):
    from polyagressive import exchange
    from polyagressive.catalog import Catalog

    cat = Catalog()
    try:
        m = exchange.fresh_market(ticker, catalog=cat)
    finally:
        cat.close()
    if m is None:
        raise ValueError(f"mercado '{ticker}' não encontrado no Kalshi (use pa search)")
    return m


def _dev_note() -> None:
    from polyagressive.config import paths

    if not paths.is_runtime:
        print("(clone dev: isto vai para o ledger de rascunho em data/, não para o oficial)")


def _record(m, side: str, args, source: str, res=None) -> None:
    """Toda estimativa vai para o laboratório, operada ou não."""
    from polyagressive import lab
    from polyagressive.risk import current_heartbeat

    ev = (res.event if res is not None and res.event else {}) or {}
    ask = m.ask(side)
    lab.record(
        ticker=m.ticker, event_ticker=m.event_ticker, side=side, category=m.category, prob_raw=args.prob,
        prob_used=ev.get("prob_used"), market_price=ev.get("market_price") if ev.get("market_price") is not None else m.mid(side),
        ask=ask, hours=m.hours_to_resolution(), source=source, strategy=getattr(args, "strategy", "") or "",
        prob_blind=getattr(args, "blind", None), heartbeat=current_heartbeat(),
        note=(getattr(args, "thesis", "") or getattr(args, "note", "") or ""),
    )


def cmd_buy(args) -> int:
    from polyagressive.paper.broker import PaperBroker
    from polyagressive.risk import current_heartbeat

    _dev_note()
    m = _fresh(args.ticker)
    res = PaperBroker().buy(m, args.side, prob=args.prob, strategy=args.strategy, thesis=args.thesis,
                            evidence=args.evidence, max_price=args.max_price, heartbeat=current_heartbeat())
    _record(m, args.side.lower(), args, "buy" if res.ok else "buy_recusada", res)
    print(res.message if res.ok else f"COMPRA RECUSADA: {res.message}")
    return 0 if res.ok else 3


def cmd_order(args) -> int:
    from polyagressive.paper.broker import PaperBroker
    from polyagressive.risk import current_heartbeat

    _dev_note()
    m = _fresh(args.ticker)
    res = PaperBroker().place_order(m, args.side, limit=args.limit, prob=args.prob, strategy=args.strategy,
                                    thesis=args.thesis, ttl_hours=args.ttl, evidence=args.evidence, heartbeat=current_heartbeat())
    _record(m, args.side.lower(), args, "order" if res.ok else "order_recusada", res)
    print(res.message if res.ok else f"ORDEM RECUSADA: {res.message}")
    return 0 if res.ok else 3


def cmd_cancel(args) -> int:
    from polyagressive.paper.broker import PaperBroker
    from polyagressive.risk import current_heartbeat

    res = PaperBroker().cancel_order(args.order_id, reason=args.reason, heartbeat=current_heartbeat())
    print(res.message if res.ok else f"CANCELAMENTO RECUSADO: {res.message}")
    return 0 if res.ok else 3


def cmd_sell(args) -> int:
    from polyagressive.paper.broker import PaperBroker
    from polyagressive.risk import current_heartbeat

    _dev_note()
    m = _fresh(args.ticker)
    res = PaperBroker().sell(m, args.side, shares=None if args.all else args.shares, reason=args.reason,
                             min_price=args.min_price, heartbeat=current_heartbeat())
    print(res.message if res.ok else f"VENDA RECUSADA: {res.message}")
    return 0 if res.ok else 3


def cmd_forecast(args) -> int:
    """Registro a estimativa de um mercado que eu pesquisei e decidi não operar agora (vai para a calibração)."""
    m = _fresh(args.ticker)
    _record(m, args.side.lower(), args, "forecast")
    print(f"Registrei {args.side.upper()} = {args.prob:.0%} em '{m.label}' (mercado {m.mid(args.side.lower())}).")
    return 0


def cmd_portfolio(args) -> int:
    from polyagressive.paper.ledger import Ledger
    from polyagressive.portfolio import portfolio_view, position_marks

    ledger = Ledger()
    ledger.ensure_init()
    state = ledger.state()
    print(portfolio_view(state, position_marks(state)))
    return 0


def cmd_orders(args) -> int:
    from polyagressive.paper.ledger import Ledger
    from polyagressive.paper.orders import process_orders
    from polyagressive.util import cents

    ledger = Ledger()
    if args.check:
        for line in process_orders(ledger):
            print(line)
    state = ledger.state()
    if not state.orders:
        print("Nenhuma ordem limitada pendente.")
        return 0
    for o in state.orders.values():
        print(f"- {o.order_id}: {o.side.upper()} '{o.question[:80]}' a {cents(o.limit)} — {o.filled:g}/{o.shares:g} preenchidos, "
              f"expira {o.expires[:16].replace('T', ' ')} UTC | `{o.ticker}`")
    return 0


def cmd_settle(args) -> int:
    from polyagressive.paper.ledger import Ledger
    from polyagressive.paper.settle import settle_resolved

    out = settle_resolved(Ledger())
    print("\n".join(out) or "Nenhuma posição resolvida.")
    return 0


def cmd_lab(args) -> int:
    from polyagressive import lab

    if args.resolve:
        print(f"Resolução: {lab.resolve()}")
    print(lab.lab_view())
    return 0


def cmd_breaker(args) -> int:
    from polyagressive import risk
    from polyagressive.paper.ledger import Ledger
    from polyagressive.portfolio import bid_marks, position_marks

    state = Ledger().state()
    eq = risk.equity_of(state, bid_marks(position_marks(state)))
    if args.action == "reset":
        risk.reset_breaker(eq)
        print(f"Disjuntor rearmado: o pico agora é o patrimônio atual (${eq:,.2f}).")
    else:
        print(risk.breaker(eq) or f"Disjuntor livre (patrimônio ${eq:,.2f}).")
    return 0


def cmd_radar(args) -> int:
    from polyagressive.catalog import Catalog
    from polyagressive.paper.ledger import Ledger
    from polyagressive.research import radar_view
    from polyagressive.scanners import radar
    from polyagressive.util import utcnow

    cat = Catalog()
    try:
        if not args.no_refresh:
            cat.refresh_series_markets(cat.priority_series())
        rep = radar.run(cat, utcnow(), Ledger().state())
    finally:
        cat.close()
    print(radar_view(rep, top=args.top))
    return 0


def cmd_news(args) -> int:
    from polyagressive.research import news_view

    print(news_view(" ".join(args.query), lang=args.lang, hours=args.hours, sources=args.sources, limit=args.limit))
    return 0


def cmd_weather(args) -> int:
    from polyagressive.catalog import Catalog
    from polyagressive.scanners.weather import event_report
    from polyagressive.util import utcnow

    cat = Catalog()
    try:
        print(event_report(cat, args.event, utcnow()))
    finally:
        cat.close()
    return 0


def cmd_odds(args) -> int:
    from polyagressive.research import odds_view

    print(odds_view(args.event))
    return 0


def cmd_macro(args) -> int:
    from polyagressive.research import macro_view

    print(macro_view())
    return 0


def cmd_poly(args) -> int:
    from polyagressive.research import poly_view

    print(poly_view(" ".join(args.query)))
    return 0


def cmd_heartbeat(args) -> int:
    from polyagressive import runner

    agent = False if args.no_agent else (True if args.agent else None)
    ship = False if args.no_ship else None
    if args.run:
        return runner.run_heartbeat(agent_flag=agent, ship_flag=ship)
    child = (["--no-agent"] if args.no_agent else []) + (["--agent"] if args.agent else []) + (["--no-ship"] if args.no_ship else [])
    return runner.launch(beat=args.beat, force=args.force, child_args=child)


def cmd_engine(args) -> int:
    from polyagressive.briefing import write_outputs
    from polyagressive.engine import run_engine

    rep = run_engine(execute=not args.dry)
    print(write_outputs(rep))
    return 0


def cmd_status(args) -> int:
    from polyagressive.views import status_view

    print(status_view())
    return 0


def cmd_note(args) -> int:
    from polyagressive.brain import create_market_note

    m = _fresh(args.ticker)
    path, created = create_market_note(m, m.yes_ask)
    print(f"{'Criei' if created else 'Já existia'} a nota: {path}")
    return 0


def cmd_report(args) -> int:
    from polyagressive.paper.ledger import Ledger
    from polyagressive.portfolio import position_marks
    from polyagressive.report import closed_table, performance_view

    state = Ledger().state()
    print(performance_view(state, position_marks(state)))
    if state.closed:
        print("\n## Operações encerradas\n" + closed_table(state))
    return 0


def cmd_schedule(args) -> int:
    from polyagressive import scheduler
    from polyagressive.config import paths

    name = scheduler.DASH_TASK if args.dashboard else scheduler.HB_TASK
    if args.action == "install":
        if not args.dashboard and not paths.is_runtime and not args.here:
            print("Este é o clone dev. O heartbeat deve apontar para o clone do robô (bot/). Use --here para forçar.")
            return 2
        created = scheduler.install_dashboard() if args.dashboard else scheduler.install_heartbeat()
        print(f"Tarefa {created} instalada para {paths.root}.")
    elif args.action == "remove":
        print("Tarefa removida." if scheduler.remove(name) else "A tarefa não existia.")
    elif args.action == "run":
        print("Disparei a tarefa." if scheduler.run_now(name) else "Não consegui disparar (está instalada?).")
    else:
        print(f"{name}: {scheduler.status_line(name)}")
    return 0


def cmd_dashboard(args) -> int:
    from polyagressive.dashboard.server import serve

    return serve(port=args.port, open_browser=args.open)


def cmd_pause(args) -> int:
    from polyagressive.config import paths
    from polyagressive.util import iso

    paths.ensure()
    paths.pause_flag.write_text(f"{iso()} {args.reason}".strip(), encoding="utf-8")
    print("Robô pausado: o agendador continua acordando, mas nenhum heartbeat roda até `pa resume`.")
    return 0


def cmd_resume(args) -> int:
    from polyagressive.config import paths

    existed = paths.pause_flag.exists()
    paths.pause_flag.unlink(missing_ok=True)
    print("Robô retomado." if existed else "O robô não estava pausado.")
    return 0


def cmd_ship(args) -> int:
    from polyagressive import gitops

    url = gitops.ship(args.title, args.body or "", prefix=args.prefix, paths=args.paths or None)
    print(url or "Nada para enviar: working tree limpo e main sincronizada.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pa", description="Poly-Agressive: meu robô agressivo de predição no Kalshi")
    p.add_argument("-v", "--verbose", action="store_true", help="log detalhado")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("doctor", help="checa APIs, chaves (sem mostrar), git, gh e Claude")
    s.set_defaults(func=cmd_doctor)

    s = sub.add_parser("catalog", help="atualiza o catálogo local do Kalshi (séries prioritárias, ou tudo com --full)")
    s.add_argument("--full", action="store_true", help="varredura completa (~3,5 min)")
    s.set_defaults(func=cmd_catalog)

    s = sub.add_parser("market", help="regras, book dos dois lados, negócios de 24 h e ROI de big shot")
    s.add_argument("ticker")
    s.set_defaults(func=cmd_market)

    s = sub.add_parser("event", help="todas as opções do evento lado a lado (buckets, times, faixas)")
    s.add_argument("event")
    s.set_defaults(func=cmd_event)

    s = sub.add_parser("search", help="busca mercados abertos no catálogo")
    s.add_argument("query", nargs="+")
    s.add_argument("--limit", type=int, default=15)
    s.set_defaults(func=cmd_search)

    def trade_args(s, limit: bool = False):
        s.add_argument("ticker", help="ticker do mercado no Kalshi")
        s.add_argument("side", choices=["yes", "no", "YES", "NO"], help="lado que eu compro")
        if limit:
            s.add_argument("--limit", type=fraction, required=True, help="preço limite do lado (0.15 ou 15c)")
        s.add_argument("--prob", type=fraction, required=True, help="MINHA probabilidade deste lado (0.31 ou 31%%)")
        s.add_argument("--blind", type=fraction, help="probabilidade da segunda opinião cega (subagente sem preço)")
        s.add_argument("--strategy", required=True, help="sports, weather, macro_br, research, …")
        s.add_argument("--thesis", required=True, help="tese curta e verificável (vai para o ledger)")
        s.add_argument("--evidence", choices=["normal", "hard"], default="normal",
                       help="hard = resultado já definido na fonte oficial (sem mistura com o mercado)")

    s = sub.add_parser("buy", help="compra a mercado (taker) com stake fixa, se passar na régua do big shot")
    trade_args(s)
    s.add_argument("--max-price", type=fraction, dest="max_price", help="não pago acima disto")
    s.set_defaults(func=cmd_buy)

    s = sub.add_parser("order", help="ordem limitada (maker): compra só se o preço vier até o limite")
    trade_args(s, limit=True)
    s.add_argument("--ttl", type=float, help="validade em horas (padrão orders.default_ttl_hours)")
    s.set_defaults(func=cmd_order)

    s = sub.add_parser("cancel", help="cancela uma ordem limitada pendente")
    s.add_argument("order_id")
    s.add_argument("--reason", required=True)
    s.set_defaults(func=cmd_cancel)

    s = sub.add_parser("orders", help="lista as ordens pendentes (--check confere execuções agora)")
    s.add_argument("--check", action="store_true")
    s.set_defaults(func=cmd_orders)

    s = sub.add_parser("sell", help="vende (taker) uma posição")
    s.add_argument("ticker")
    s.add_argument("side", choices=["yes", "no", "YES", "NO"])
    s.add_argument("--shares", type=float)
    s.add_argument("--all", action="store_true")
    s.add_argument("--reason", required=True, help="por que estou saindo")
    s.add_argument("--min-price", type=fraction, dest="min_price")
    s.set_defaults(func=cmd_sell)

    s = sub.add_parser("forecast", help="registra a estimativa de um mercado pesquisado e não operado")
    s.add_argument("ticker")
    s.add_argument("side", choices=["yes", "no", "YES", "NO"])
    s.add_argument("--prob", type=fraction, required=True)
    s.add_argument("--blind", type=fraction)
    s.add_argument("--note", default="", help="por que passei (edge pequeno, regra ambígua…)")
    s.set_defaults(func=cmd_forecast)

    s = sub.add_parser("portfolio", help="posições, ordens, caixa e PnL")
    s.set_defaults(func=cmd_portfolio)

    s = sub.add_parser("settle", help="liquida posições de mercados já resolvidos")
    s.set_defaults(func=cmd_settle)

    s = sub.add_parser("lab", help="laboratório de calibração (Brier do agente × mercado)")
    s.add_argument("--resolve", action="store_true", help="busca antes os resultados dos mercados vencidos")
    s.set_defaults(func=cmd_lab)

    s = sub.add_parser("breaker", help="disjuntor de drawdown: status | reset")
    s.add_argument("action", choices=["status", "reset"])
    s.set_defaults(func=cmd_breaker)

    s = sub.add_parser("radar", help="roda os scanners e mostra a fila de big shots")
    s.add_argument("--top", type=int, default=30)
    s.add_argument("--no-refresh", action="store_true", dest="no_refresh", help="não atualiza as séries prioritárias antes")
    s.set_defaults(func=cmd_radar)

    s = sub.add_parser("news", help="notícias (Google News, GDELT e NewsData) com data de cada item")
    s.add_argument("query", nargs="+")
    s.add_argument("--lang", choices=["en", "pt"], default="en")
    s.add_argument("--hours", type=int, default=48)
    s.add_argument("--sources", default="google,gdelt,newsdata", help="google,gdelt,newsdata")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(func=cmd_news)

    s = sub.add_parser("weather", help="nowcast de um evento de clima (observado + previsto por bucket)")
    s.add_argument("event")
    s.set_defaults(func=cmd_weather)

    s = sub.add_parser("odds", help="odds de referência (sem margem) de um jogo do Kalshi")
    s.add_argument("event")
    s.set_defaults(func=cmd_odds)

    s = sub.add_parser("macro", help="painel de macro Brasil: Selic, Focus do próximo Copom, IPCA e IPCA-15")
    s.set_defaults(func=cmd_macro)

    s = sub.add_parser("poly", help="busca o mesmo evento no Polymarket (só leitura)")
    s.add_argument("query", nargs="+")
    s.set_defaults(func=cmd_poly)

    s = sub.add_parser("heartbeat", help="heartbeat completo: git → motor → agente Claude → ship")
    s.add_argument("--beat", action="store_true", help="modo do agendador: só roda se o intervalo venceu")
    s.add_argument("--force", action="store_true", help="roda mesmo pausado")
    s.add_argument("--no-agent", action="store_true", dest="no_agent", help="não chama o Claude")
    s.add_argument("--agent", action="store_true", help="chama o Claude mesmo fora da regra")
    s.add_argument("--no-ship", action="store_true", dest="no_ship", help="não faz commit/PR no fim")
    s.add_argument("--run", action="store_true", help=argparse.SUPPRESS)  # processo filho do lançador
    s.set_defaults(func=cmd_heartbeat)

    s = sub.add_parser("engine", help="só a parte determinística do heartbeat e imprime o briefing")
    s.add_argument("--dry", action="store_true", help="não executa liquidação, ordens nem saídas")
    s.set_defaults(func=cmd_engine)

    s = sub.add_parser("status", help="estado do robô: último/próximo heartbeat, agente, cota e agendador")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("note", help="cria a nota do evento no cérebro a partir do template")
    s.add_argument("ticker", help="ticker de qualquer mercado do evento")
    s.set_defaults(func=cmd_note)

    s = sub.add_parser("report", help="performance por estratégia e categoria + operações encerradas")
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("schedule", help="Agendador do Windows: install | remove | status | run")
    s.add_argument("action", choices=["install", "remove", "status", "run"])
    s.add_argument("--dashboard", action="store_true", help="a tarefa do dashboard (no logon) em vez da do heartbeat")
    s.add_argument("--here", action="store_true", help="permite instalar o heartbeat no clone dev")
    s.set_defaults(func=cmd_schedule)

    s = sub.add_parser("dashboard", help="painel web local (http://127.0.0.1:8788)")
    s.add_argument("--port", type=int, default=8788)
    s.add_argument("--open", action="store_true", help="abre o navegador")
    s.set_defaults(func=cmd_dashboard)

    s = sub.add_parser("pause", help="pausa o robô (o agendador segue acordando, mas não roda heartbeat)")
    s.add_argument("--reason", default="", help="motivo (fica no arquivo de pausa)")
    s.set_defaults(func=cmd_pause)

    s = sub.add_parser("resume", help="retoma o robô")
    s.set_defaults(func=cmd_resume)

    s = sub.add_parser("ship", help="branch + commit + push + PR + merge da mudança atual")
    s.add_argument("-t", "--title", required=True, help="título em primeira pessoa")
    s.add_argument("-b", "--body", default="", help="corpo do PR em primeira pessoa")
    s.add_argument("--prefix", default="dev", help="prefixo da branch (dev, hb, dash, …)")
    s.add_argument("paths", nargs="*", help="só estes caminhos (padrão: tudo)")
    s.set_defaults(func=cmd_ship)
    return p


def main(argv: list[str] | None = None) -> int:
    setup_console()
    args = build_parser().parse_args(argv)
    if sys.stderr is not None:  # no pythonw (agendador) não existe console
        logging.basicConfig(
            level=logging.DEBUG if args.verbose else logging.WARNING,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
    try:
        return args.func(args) or 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        if args.verbose:
            raise
        logging.getLogger("polyagressive").exception("comando %s falhou", args.cmd)
        if sys.stderr is not None:
            print(f"ERRO: {exc}", file=sys.stderr)
        return 1
