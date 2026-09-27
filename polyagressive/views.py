"""Textos que eu mostro no terminal (e que o agente lê): diagnóstico, estado, mercado, evento e busca."""
from __future__ import annotations

import shutil
import subprocess
import time

from polyagressive import config, envfile
from polyagressive.config import paths
from polyagressive.util import cents, fmt_local, hours_until, parse_ts, pct, usd, utcnow

ENV_KEYS = ["NEWSDATA_API_KEY", "ODDS_API_KEY"]


def _check(name: str, fn) -> str:
    t0 = time.perf_counter()
    try:
        detail = fn()
        return f"- {name}: ok ({(time.perf_counter() - t0) * 1000:.0f} ms){' — ' + detail if detail else ''}"
    except Exception as exc:
        return f"- {name}: FALHOU — {exc}"


def doctor_view() -> str:
    from polyagressive import http

    cfg = config.load()
    lines = [
        "# pa doctor",
        f"- clone: {'ROBÔ (produção)' if paths.is_runtime else 'dev'} — {paths.root}",
        f"- modo: {cfg.general.mode} | ledger: {paths.ledger}",
        f"- chaves no .env: {', '.join(f'{k} {v}' for k, v in envfile.status(ENV_KEYS).items())}",
    ]

    def kalshi_state():
        st = http.get("https://api.elections.kalshi.com/trade-api/v2/exchange/status") or {}
        return "negociação aberta" if st.get("trading_active") else "negociação fechada"

    lines.append(_check("Kalshi API (pública)", kalshi_state))

    def catalog_state():
        from polyagressive.catalog import Catalog

        cat = Catalog()
        try:
            return f"{cat.count_open():,} mercados abertos no catálogo; última varredura {fmt_local(parse_ts(cat.meta_get('last_full_sweep')))}"
        finally:
            cat.close()

    lines.append(_check("catálogo", catalog_state))

    def git_state():
        from polyagressive import gitops

        d = gitops.dirty()
        return f"branch {gitops.current_branch()}, {'limpo' if not d else str(len(d)) + ' arquivos pendentes'}"

    lines.append(_check("git", git_state))

    def gh_state():
        out = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=30)
        return f"logado como {out.stdout.strip()}" if out.returncode == 0 else f"sem login: {out.stderr.strip()}"

    lines.append(_check("GitHub CLI", gh_state))

    def claude_state():
        exe = shutil.which("claude")
        if not exe:
            return "claude não está no PATH"
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
        return f"{out.stdout.strip()} ({exe})"

    lines.append(_check("Claude CLI", claude_state))
    lines.append(f"- agora: {fmt_local(utcnow())} ({cfg.general.timezone})")
    return "\n".join(lines)


def status_view() -> str:
    from polyagressive import runner
    from polyagressive.state import load_state
    from polyagressive.util import local_tz, usd

    cfg = config.load()
    st = load_state()
    now = utcnow()
    lines = [
        "# Estado do Poly-Agressive",
        f"- clone: {'ROBÔ (produção)' if paths.is_runtime else 'dev'} | modo {cfg.general.mode} | heartbeat a cada {cfg.schedule.heartbeat_minutes} min",
        f"- pausado: {'SIM — ' + paths.pause_flag.read_text(encoding='utf-8') if paths.pause_flag.exists() else 'não'}",
        f"- heartbeat rodando agora: {'sim' if runner.lock_active() else 'não'}",
        f"- patrimônio no último motor: {usd(st.get('equity'))} | pico {usd(st.get('peak_equity'))}",
    ]
    last = parse_ts(st.get("last_heartbeat_start"))
    if last:
        t = st.get("last_heartbeat") or {}
        lines.append(f"- último heartbeat: #{t.get('heartbeat', st.get('heartbeat', '?'))} em {fmt_local(last)} "
                     f"({st.get('last_heartbeat_seconds', '?')}s) — ações do agente: {len(t.get('actions') or [])}"
                     + (f" | ERRO: {t['error']}" if t.get("error") else ""))
        nxt = runner.next_at(st)
        lines.append(f"- próximo: {fmt_local(nxt)}" + (" (vencido; roda no próximo minuto)" if nxt and nxt <= now else ""))
    else:
        lines.append("- nenhum heartbeat rodou ainda")
    a = cfg.agent
    today = now.astimezone(local_tz()).date().isoformat()
    lines.append(f"- agente: {'ligado' if a.enabled else 'desligado'} ({a.model}/{a.get('effort', '-')}, a cada {a.every_n_heartbeats} "
                 f"heartbeat(s), janela {a.get('active_hours', '00-24')}) | execuções hoje: {(st.get('agent_runs') or {}).get(today, 0)}/{a.get('max_runs_per_day', '-')}")
    backoff = parse_ts(st.get("agent_backoff_until"))
    if backoff and backoff > now:
        lines.append(f"- agente em espera: cota da assinatura volta às {fmt_local(backoff)}")
    la = st.get("last_agent")
    if la:
        lines.append(f"- última execução do agente: {fmt_local(parse_ts(la.get('at')))} — {'ok' if la.get('ok') else 'FALHOU'} "
                     f"em {la.get('seconds', '?')}s, {la.get('turns', '?')} turnos, ações: {', '.join(la.get('actions') or []) or 'nenhuma'}"
                     + (f" | {la.get('error')}" if not la.get("ok") else ""))
    for key, label in (("last_git_error", "último erro de git"), ("last_ship_error", "último erro de ship")):
        if st.get(key):
            lines.append(f"- {label}: {st[key]}")
    try:
        from polyagressive import scheduler

        lines.append(f"- agendador (heartbeat): {scheduler.status_line()}")
        lines.append(f"- agendador (dashboard): {scheduler.status_line(scheduler.DASH_TASK)}")
    except Exception as exc:
        lines.append(f"- agendador: indisponível ({exc})")
    return "\n".join(lines)


# ---------------------------------------------------------------- mercado
def _trades_summary(ticker: str) -> str:
    from polyagressive.apis import kalshi

    since = int(utcnow().timestamp()) - 24 * 3600
    rows = kalshi.trades(ticker, min_ts=since, max_pages=3)
    if not rows:
        return "Negócios 24 h: nenhum."
    qty = sum(kalshi.num(r.get("count_fp")) or 0 for r in rows)
    vwap = sum((kalshi.num(r.get("yes_price_dollars")) or 0) * (kalshi.num(r.get("count_fp")) or 0) for r in rows) / qty if qty else None
    yes_takers = sum(kalshi.num(r.get("count_fp")) or 0 for r in rows if r.get("taker_side") == "yes")
    last = rows[0]
    return (f"Negócios 24 h: {len(rows)} ({qty:,.0f} contratos), VWAP do SIM {cents(vwap)}, "
            f"{yes_takers / qty:.0%} do volume comprando SIM; último {cents(kalshi.num(last.get('yes_price_dollars')))} "
            f"às {fmt_local(parse_ts(last.get('created_time')))} (taker {last.get('taker_side')})")


def market_view(ticker: str, max_rules: int = 3000) -> str:
    from polyagressive import exchange, fees
    from polyagressive.catalog import Catalog

    cat = Catalog()
    try:
        m = exchange.fresh_market(ticker, catalog=cat)
    finally:
        cat.close()
    if m is None:
        return f"Não achei o mercado '{ticker}' no Kalshi. Use `pa search`."
    h = m.hours_to_resolution()
    cfg = config.load()
    max_p = fees.max_price_for_roi(float(cfg.bigshot.min_roi), m.fee_multiplier)
    lines = [
        f"# {m.label}  (Kalshi)",
        f"Status: {m.status or '?'} | resultado esperado: {fmt_local(m.resolves_at)}" + (f" ({h:.1f} h)" if h is not None else "")
        + f" | fecha para negociação: {fmt_local(m.close_time)} | categoria: {m.category} ({m.kalshi_category})",
        f"ticker: {m.ticker} | evento: {m.event_ticker} | série: {m.series_ticker} | link: {m.url}",
        f"Volume 24 h: {m.volume_24h:,.0f} contratos | total {m.volume:,.0f} | posições em aberto {m.open_interest:,.0f}",
        f"Taxa: taker {fees.TAKER_RATE * m.fee_multiplier:.4f}·C·P·(1−P) (arredonda o centavo para cima); maker "
        + ("0,0175·… (esta série cobra maker)" if m.maker_fees else "grátis nesta série")
        + f" | big shot (ROI ≥ {float(cfg.bigshot.min_roi):.0%}) só até {cents(max_p)}",
    ]
    if m.strike_type:
        lines.append(f"Strike: {m.strike_type} {m.floor_strike if m.floor_strike is not None else ''}"
                     f"{' – ' + str(m.cap_strike) if m.cap_strike is not None else ''}")
    if m.is_open:
        lines.append("\n## Book")
        for side in ("yes", "no"):
            try:
                b = exchange.book(m.token(side))
            except Exception as exc:
                lines.append(f"- {side.upper()}: sem book ({exc})")
                continue
            ask = b.best_ask
            roi = fees.roi_if_win(ask, fees.fee_per_contract(ask, m.fee_multiplier)) if ask else None
            lines.append(
                f"- {side.upper()} ({m.outcome_label(side)}): bid {cents(b.best_bid)} / ask {cents(ask)}"
                + (f" → ROI se acertar {pct(roi, 0)}" if roi is not None else "")
                + f" | profundidade ±2¢: compra {usd(b.depth_usd('BUY'))}, venda {usd(b.depth_usd('SELL'))}"
            )
        try:
            lines.append(_trades_summary(m.ticker))
        except Exception as exc:
            lines.append(f"(sem negócios: {exc})")
    else:
        lines.append(f"Resultado: {m.result or '?'} | valor de liquidação do SIM: {m.settlement_value}")
    rules = m.rules[:max_rules] + ("…" if len(m.rules) > max_rules else "")
    lines.append(f"\n## Regras de resolução\n{rules or '(sem regras)'}")
    if m.settlement_sources:
        lines.append(f"Fonte: {m.settlement_sources}")
    return "\n".join(lines)


def event_view(event_ticker: str) -> str:
    """Todos os mercados do evento lado a lado (buckets de clima, times de um jogo, faixas de um indicador)."""
    from polyagressive import fees
    from polyagressive.catalog import Catalog

    cat = Catalog()
    try:
        ev = cat.ensure_event(event_ticker.strip())
        if not ev:
            return f"Não achei o evento '{event_ticker}'."
        ms = cat.event_markets(event_ticker.strip())
    finally:
        cat.close()
    cfg = config.load()
    lines = [f"# {ev.get('title')} — {ev.get('sub_title') or ''}",
             f"evento: {event_ticker} | série: {ev.get('series_ticker')} | mutuamente exclusivo: {'sim' if ev.get('mutually_exclusive') else 'não'}"]
    open_ms = [m for m in ms if m.is_open]
    total_yes = sum(m.yes_ask for m in open_ms if m.yes_ask) if open_ms else 0
    if ev.get("mutually_exclusive") and open_ms:
        lines.append(f"Soma dos asks do SIM: {total_yes:.2f} (acima de 1 = sobrepreço do conjunto; abaixo de 1 = cesta barata)")
    lines.append("")
    lines.append("| opção | SIM bid/ask | NÃO bid/ask | vol 24 h | ROI SIM | ROI NÃO | ticker |")
    lines.append("|---|---|---|---|---|---|---|")
    for m in sorted(ms, key=lambda x: (x.floor_strike if x.floor_strike is not None else -1e9, x.ticker)):
        def roi(side):
            a = m.ask(side)
            return pct(fees.roi_if_win(a, fees.fee_per_contract(a, m.fee_multiplier)), 0) if a else "-"
        lines.append(f"| {m.yes_sub_title or m.title} | {cents(m.yes_bid)}/{cents(m.yes_ask)} | {cents(m.no_bid)}/{cents(m.no_ask)} "
                     f"| {m.volume_24h:,.0f} | {roi('yes')} | {roi('no')} | {m.ticker}{'' if m.is_open else ' (' + m.status + ')'} |")
    lines.append(f"\nBig shot = ROI ≥ {float(cfg.bigshot.min_roi):.0%} líquido. Regras e book de cada opção: `pa market <ticker>`.")
    return "\n".join(lines)


def search_view(query: str, limit: int = 15) -> str:
    from polyagressive.catalog import Catalog

    cat = Catalog()
    try:
        found = cat.search(query, limit=limit)
    finally:
        cat.close()
    if not found:
        return f"Nada encontrado para '{query}' no catálogo (rode `pa catalog --full` se ele estiver vazio)."
    out = []
    for m in found:
        h = m.hours_to_resolution()
        out.append(f"- {m.label[:110]} | SIM {cents(m.yes_bid)}/{cents(m.yes_ask)} | vol24h {m.volume_24h:,.0f} | "
                   f"resolve {fmt_local(m.resolves_at)}{f' ({h:.0f} h)' if h is not None else ''} | {m.category} | `{m.ticker}`")
    return "\n".join(out)
