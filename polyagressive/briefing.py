"""Briefing do heartbeat (o que o agente lê) e painéis/diário do cérebro (o que eu leio no Obsidian)."""
from __future__ import annotations

from polyagressive import brain, config, lab
from polyagressive.config import paths
from polyagressive.engine import HeartbeatReport
from polyagressive.paper.ledger import Ledger
from polyagressive.portfolio import portfolio_view
from polyagressive.report import closed_table, performance_view
from polyagressive.state import load_state
from polyagressive.util import cents, fmt_local, hours_until, local_tz, parse_ts, pct, table, usd, utcnow


def daily_review_due() -> bool:
    now = utcnow().astimezone(local_tz())
    return load_state().get("last_daily_review") != now.date().isoformat() and now.hour >= 22


def _queue_lines(rep: HeartbeatReport, notes: dict, limit: int) -> list[str]:
    out = []
    for i, c in enumerate(rep.radar.queue[:limit] if rep.radar else [], 1):
        m = c.market
        note = notes.get(m.event_ticker)
        tag = f" | nota: [[{note['_arquivo'][:-3]}]] (decisão {note.get('decisao', '?')})" if note else ""
        ref = f" | referência {pct(c.ref_prob)} — {c.ref_source[:90]}" if c.ref_prob is not None else ""
        h = m.hours_to_resolution()
        flags = (" | **PROVA DURA**" if c.evidence == "hard" else "") + (" | **mercado fino → ordem maker**" if c.details.get("maker") else "")
        out.append(
            f"{i}. **[{c.strategy} · {m.category}]** {m.label[:120]} — **{c.side.upper()} a {cents(c.price)}** "
            f"(se acertar {pct(c.roi_win, 0)}; resolve em {h:.0f} h){ref}{flags}\n"
            f"   - motivo: {c.reason[:260]}\n"
            f"   - ticker `{m.ticker}` · evento `{m.event_ticker}`{tag}"
        )
    return out


def briefing_markdown(rep: HeartbeatReport) -> str:
    cfg = config.load()
    s = rep.summary
    notes = brain.market_notes()
    n_research = int(cfg.agent.get("max_research_per_heartbeat", 4))
    extra = min(len(rep.radar.queue) if rep.radar else 0, n_research * 3)
    out = [
        f"# Briefing — heartbeat {rep.heartbeat} — {fmt_local(rep.started)} (horário de Brasília)",
        f"Modo **PAPER** | patrimônio {usd(s.equity)} ({pct(s.roi, sign=True)} sobre {usd(s.deposits)}) | caixa livre {usd(s.free_cash)} "
        f"(reservado em ordens {usd(s.reserved)}) | posições {usd(s.positions_value)} | realizado {usd(s.realized, sign=True)} "
        f"| não realizado {usd(s.unrealized, sign=True)}",
        f"**Stake deste heartbeat: {usd(rep.stake)}** ({float(cfg.stake.pct):.0%} do patrimônio) | big shot = ROI líquido ≥ "
        f"{float(cfg.bigshot.min_roi):.0%} se acertar | mistura agente × mercado com peso {float(cfg.agent.model_weight):.2f}",
        f"Motor levou {rep.seconds}s | catálogo {rep.catalog} | laboratório {rep.lab}",
    ]
    if rep.breaker:
        out.append(f"\n> [!warning] {rep.breaker}\n> Nada de entrada nova: use o heartbeat para revisar posições, lições e pesquisa (ação = cancelar/ajustar ordem ou vender tese quebrada).")
    if daily_review_due():
        out.append("\n> [!important] REVISÃO DIÁRIA PENDENTE — faça a seção 'Revisão diária' do protocolo neste heartbeat.")
    if rep.alerts:
        out.append("\n## Alertas do motor")
        out += [f"- {a}" for a in rep.alerts[:12]]
    out.append("\n## O que o motor fez")
    done = [f"Liquidação: {x}" for x in rep.settlements] + [f"Ordem: {x}" for x in rep.order_events] + [f"Saída automática: {x}" for x in rep.exits]
    out += [f"- {x}" for x in done] or ["- Nada executado."]

    state = Ledger().state()
    out.append("\n## Posições abertas")
    if state.positions:
        rows = []
        for p in sorted(state.positions.values(), key=lambda x: x.resolves_at or ""):
            bid, ask = rep.marks.get(p.token_id) or (None, None)
            pnl = p.shares * bid - p.cost if bid is not None else None
            h = hours_until(parse_ts(p.resolves_at))
            rows.append([p.question[:70], p.side.upper(), f"{p.shares:g}", cents(p.avg_cost), f"{cents(bid)}/{cents(ask)}",
                         usd(pnl, sign=True) if pnl is not None else "-",
                         f"{p.prob_used:.2f}" if p.prob_used is not None else "-", p.strategy,
                         f"{h:.0f}h" if h is not None else "-", p.ticker])
        out.append(table(rows, ["Mercado", "Lado", "Contratos", "Custo", "Bid/Ask", "PnL", "Prob usada", "Estratégia", "Resolve", "ticker"]))
    else:
        out.append("Sem posições.")
    out.append("\n## Ordens limitadas pendentes")
    if state.orders:
        out += [f"- `{o.order_id}` {o.side.upper()} {o.question[:80]} a {cents(o.limit)} — {o.filled:g}/{o.shares:g} "
                f"(expira {fmt_local(parse_ts(o.expires))}) `{o.ticker}`" for o in state.orders.values()]
    else:
        out.append("- Nenhuma.")
    if rep.attention:
        out.append("\n## Pedem atenção")
        out += [f"- {a}" for a in rep.attention]

    out.append(f"\n## Fila do radar (pesquise a fundo os {n_research} primeiros; os demais são reserva)")
    lines = _queue_lines(rep, notes, n_research + extra)
    out += lines or ["- Fila vazia: faça descoberta própria (`pa search`, `pa radar`) e registre o que achar."]
    if rep.radar:
        out.append("\n## Scanners")
        for r in rep.radar.results:
            out.append(f"- {r.name}: {len(r.candidates)} candidatos {r.stats}" + (f" | erros: {r.errors[:2]}" if r.errors else ""))
        out.append(f"- radar: {rep.radar.stats}")

    sc = [x for x in lab.scores() if x["grupo"] == "todas" or x["grupo"].startswith("cat:")]
    if sc:
        out.append("\n## Calibração até agora (laboratório)")
        out += [f"- {x['grupo']}: n={x['n']}, Brier usado {x['brier_usado']:.3f} × mercado {x['brier_mercado']:.3f}, "
                f"habilidade {pct(x['habilidade'], 1, True) if x['habilidade'] is not None else '-'}" for x in sc[:8]]
    return "\n".join(out) + "\n"


def save_radar(rep: HeartbeatReport) -> None:
    """A fila do radar em JSON para o dashboard (data/, fora do git)."""
    import json

    from polyagressive.util import iso

    rows = []
    for c in rep.radar.queue:
        m = c.market
        rows.append({
            "ticker": m.ticker, "event": m.event_ticker, "label": m.label, "category": m.category, "strategy": c.strategy,
            "side": c.side, "price": c.price, "roi_win": round(c.roi_win, 4), "ref_prob": c.ref_prob, "ref_source": c.ref_source,
            "edge_ref": round(c.edge_ref, 4) if c.edge_ref is not None else None, "score": round(c.score, 4),
            "evidence": c.evidence, "maker": bool(c.details.get("maker")), "reason": c.reason,
            "resolves_at": iso(m.resolves_at) if m.resolves_at else None, "url": m.url,
        })
    data = {"at": iso(rep.started), "heartbeat": rep.heartbeat, "stats": rep.radar.stats,
            "scanners": [{"name": r.name, "candidates": len(r.candidates), "stats": r.stats, "errors": r.errors[:3]} for r in rep.radar.results],
            "queue": rows}
    (paths.data / "radar.json").write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")


def write_outputs(rep: HeartbeatReport) -> str:
    """Grava briefing (data/), painéis e diário (brain/). Devolvo o texto do briefing."""
    text = briefing_markdown(rep)
    paths.briefings.mkdir(parents=True, exist_ok=True)
    (paths.briefings / "latest.md").write_text(text, encoding="utf-8")
    stamp = rep.started.astimezone(local_tz()).strftime("%Y%m%d-%H%M")
    (paths.briefings / f"{stamp}.md").write_text(text, encoding="utf-8")
    for old in sorted(paths.briefings.glob("2*.md"))[:-300]:
        old.unlink(missing_ok=True)

    state = Ledger().state()
    brain.write_panel("Portfólio", portfolio_view(state, rep.marks))
    brain.write_panel("Performance", performance_view(state, rep.marks) + "\n\n## Operações encerradas\n" + closed_table(state))
    brain.write_panel("Laboratório", lab.lab_view())
    if rep.radar:
        from polyagressive.research import radar_view

        brain.write_panel("Radar", radar_view(rep.radar))
        save_radar(rep)
    last = [f"# Último heartbeat: {rep.heartbeat} em {fmt_local(rep.started)}",
            f"Patrimônio {usd(rep.summary.equity)} ({pct(rep.summary.roi, sign=True)}) — detalhes em [[Portfólio]], [[Performance]] e [[Radar]].",
            "", "## Motor"]
    last += [f"- {x}" for x in rep.settlements + rep.order_events + rep.exits] or ["- Nada executado."]
    brain.write_panel("Último heartbeat", "\n".join(last))
    # Só o clone do robô escreve no diário: no dev as ordens vão para o rascunho e não aconteceram.
    if rep.eventful and paths.is_runtime:
        brain.append_journal(f"heartbeat {rep.heartbeat} (motor)",
                             [f"Liquidei: {x}" for x in rep.settlements] + [f"Ordem: {x}" for x in rep.order_events]
                             + [f"Saí: {x}" for x in rep.exits] + [f"Alerta: {x}" for x in rep.alerts[:5]])
    return text
