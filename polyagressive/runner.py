"""Heartbeat completo: git → motor → agente Claude (pelo menos uma ação) → ship.

O Agendador do Windows chama `pa heartbeat --beat` a cada minuto. Esse processo leve (o lançador) confere pausa,
trava e intervalo; se o heartbeat venceu, puxa a main e dispara o heartbeat de verdade num processo novo — assim ele
sempre roda com o código recém-mergeado e o intervalo muda só editando `schedule.heartbeat_minutes`.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time

from polyagressive import config
from polyagressive.config import paths
from polyagressive.state import append_history, load_state, save_state
from polyagressive.util import fmt_local, iso, local_tz, parse_ts, utcnow

log = logging.getLogger("polyagressive.heartbeat")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCK_STALE_MINUTES = 60

# O que o agente pode usar. Fica no código (e não na config) porque o próprio agente edita o config.toml, e no
# modo -p o settings.json do projeto não vale para uma pasta que nunca foi aberta de forma interativa.
AGENT_ALLOWED = [
    "Bash(pa *)", "Bash(pa)", "Bash(cd *)",
    "Read", "Glob", "Grep",
    "Edit(brain/**)", "Write(brain/**)", "Edit(config.toml)",
    "WebSearch", "WebFetch",
    "mcp__claude-in-chrome",
    "Agent", "Task", "TodoWrite",
]
AGENT_DENIED = [
    "Bash(pa ship *)", "Bash(pa schedule *)", "Bash(pa pause *)", "Bash(pa resume *)", "Bash(pa breaker reset*)",
    "Bash(git *)", "Read(./.env)", "Read(./.env.*)", "Edit(./.env)", "Edit(./.env.*)",
]
# O Claude Code já mudou o texto algumas vezes ("usage limit", "session limit", "weekly limit"); aqui eu pego todos.
LIMIT_RE = re.compile(r"(?:usage|session|weekly|opus) limit|limit reached|hit your (?:\w+ )?limit|out of (?:extra )?usage"
                      r"|limite de uso", re.I)
NUDGE = (
    "Você terminou este heartbeat sem nenhuma AÇÃO registrada (compra, ordem limitada, venda, ou ajuste/cancelamento "
    "de ordem). A regra do projeto exige pelo menos uma por heartbeat. Escolha agora a melhor oportunidade que você "
    "pesquisou e registre a ação mais sensata: se o edge não fecha comprando no ask, coloque uma ordem limitada no preço "
    "em que fecha (`pa order <ticker> <lado> --limit X --prob P --strategy S --thesis \"…\"`). Não compre só para "
    "cumprir tabela — a ordem limitada no preço justo é exatamente a ação certa quando o preço atual não serve. Se a "
    "carteira pede, vender uma tese quebrada ou ajustar uma ordem também conta. Depois acrescente uma linha no diário e "
    "responda com a primeira linha resumindo a ação."
)


# ---------------------------------------------------------------- log
def setup_logging() -> None:
    root = logging.getLogger()
    if any(getattr(h, "_pa_hb", False) for h in root.handlers):
        return
    paths.ensure()
    day = utcnow().astimezone(local_tz()).date().isoformat()
    fh = logging.FileHandler(paths.logs / f"heartbeat-{day}.log", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    fh._pa_hb = True  # type: ignore[attr-defined]
    for h in root.handlers:
        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
            h.setLevel(logging.WARNING)
    root.addHandler(fh)
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    for old in sorted(paths.logs.glob("heartbeat-*.log"))[:-30]:
        old.unlink(missing_ok=True)


def say(msg: str) -> None:
    """Mensagem para o console (quando existe; no pythonw não existe) e para o log."""
    log.info(msg)
    if sys.stdout is not None:
        print(msg, flush=True)


# ---------------------------------------------------------------- trava
def pid_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        # os.kill(pid, 0) no Windows MATA o processo; eu consulto o código de saída pela API.
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def lock_info() -> dict | None:
    try:
        return json.loads(paths.tick_lock.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {} if paths.tick_lock.exists() else None


def lock_active() -> bool:
    info = lock_info()
    if info is None:
        return False
    since = parse_ts(info.get("since"))
    pid = int(info.get("pid") or 0)
    fresh = since is not None and (utcnow() - since).total_seconds() < LOCK_STALE_MINUTES * 60
    return fresh and (pid_alive(pid) if pid else True)


class HeartbeatLock:
    def __init__(self):
        self.acquired = False

    def acquire(self) -> bool:
        paths.ensure()
        for _ in range(2):
            try:
                fd = os.open(paths.tick_lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if lock_active():
                    return False
                paths.tick_lock.unlink(missing_ok=True)  # trava velha de um heartbeat que morreu
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"pid": os.getpid(), "since": iso()}, fh)
            self.acquired = True
            return True
        return False

    def release(self) -> None:
        if self.acquired:
            paths.tick_lock.unlink(missing_ok=True)
            self.acquired = False


# ---------------------------------------------------------------- agenda
def due(st: dict | None = None, now: dt.datetime | None = None) -> bool:
    st = load_state() if st is None else st
    minutes = float(config.load().schedule.get("heartbeat_minutes", 30))
    last = parse_ts(st.get("last_heartbeat_start"))
    # 20 s de folga para o disparo do agendador, que nunca cai exatamente no mesmo segundo.
    return last is None or ((now or utcnow()) - last).total_seconds() >= minutes * 60 - 20


def next_at(st: dict | None = None) -> dt.datetime | None:
    st = load_state() if st is None else st
    last = parse_ts(st.get("last_heartbeat_start"))
    if last is None:
        return None
    return last + dt.timedelta(minutes=float(config.load().schedule.get("heartbeat_minutes", 30)))


def in_active_hours(spec: str, now: dt.datetime | None = None) -> bool:
    """Janela local tipo "08-23" ou "22:30-06:00" (atravessando a meia-noite)."""
    spec = (spec or "00-24").strip()
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*-\s*(\d{1,2})(?::(\d{2}))?", spec)
    if not m:
        return True
    start = int(m[1]) * 60 + int(m[2] or 0)
    end = int(m[3]) * 60 + int(m[4] or 0)
    local = (now or utcnow()).astimezone(local_tz())
    cur = local.hour * 60 + local.minute
    if start == end or (start == 0 and end >= 24 * 60):
        return True
    return start <= cur < end if start < end else (cur >= start or cur < end)


# ---------------------------------------------------------------- lançador
def launch(beat: bool, force: bool, child_args: list[str]) -> int:
    """Processo leve chamado pelo agendador (ou por `pa heartbeat`): decide se roda e dispara."""
    setup_logging()
    if paths.pause_flag.exists() and not force:
        if not beat:
            say("Robô pausado (pa resume para retomar, ou pa heartbeat --force).")
        return 0
    if lock_active():
        if not beat:
            say("Já existe um heartbeat em andamento.")
        return 0
    if beat and not due():
        return 0
    if paths.is_runtime and config.load().schedule.get("git_sync", True):
        from polyagressive import gitops

        try:
            before = gitops.run("git", "rev-parse", "HEAD", check=False)
            gitops.sync_main()
            if gitops.run("git", "rev-parse", "HEAD", check=False) != before:
                restart_dashboard()
        except Exception as exc:  # sem rede ou conflito: rodo com o código local mesmo
            log.warning("git sync falhou: %s", exc)
            save_state(last_git_error=f"{fmt_local(utcnow())}: {exc}")
    cmd = [sys.executable, "-m", "polyagressive", "heartbeat", "--run", *child_args]
    flags = NO_WINDOW if sys.stdout is None else 0
    return subprocess.run(cmd, cwd=paths.root, creationflags=flags).returncode


def restart_dashboard() -> None:
    """Chegou código novo: o dashboard (processo longo) precisa subir de novo para usar a versão nova."""
    from polyagressive import scheduler

    try:
        info = scheduler.info(scheduler.DASH_TASK)
        here = info and os.path.normcase(os.path.abspath(info.get("Dir") or "")) == os.path.normcase(str(paths.root))
        if here and info.get("State") == "Running":
            scheduler.restart(scheduler.DASH_TASK)
            log.info("dashboard reiniciado com o código novo")
    except Exception as exc:
        log.warning("não consegui reiniciar o dashboard: %s", exc)


# ---------------------------------------------------------------- agente
def agent_gate(rep, cfg, review_due: bool, forced: bool = False) -> tuple[bool, str]:
    a = cfg.agent
    if forced:
        return True, "forçado"
    if not a.get("enabled", True):
        return False, "agente desligado na config"
    st = load_state()
    until = parse_ts(st.get("agent_backoff_until"))
    if until and utcnow() < until:
        return False, f"limite de uso da assinatura até {fmt_local(until)}"
    every = int(a.get("every_n_heartbeats", 1))
    if every > 1 and rep.heartbeat % every and not review_due and not rep.attention:
        return False, f"roda a cada {every} heartbeats"
    if not in_active_hours(str(a.get("active_hours", "00-24"))):
        return False, f"fora da janela {a.get('active_hours')}"
    today = utcnow().astimezone(local_tz()).date().isoformat()
    runs = int((st.get("agent_runs") or {}).get(today, 0))
    if runs >= int(a.get("max_runs_per_day", 48)):
        return False, f"teto diário de {runs} execuções atingido"
    return True, ""


def build_prompt(briefing: str, cfg, rep, review_due: bool) -> str:
    a = cfg.agent
    protocol = paths.agent_prompt.read_text(encoding="utf-8")
    params = [
        "# Parâmetros deste heartbeat",
        f"- heartbeat {rep.heartbeat} às {fmt_local(rep.started)} (Brasília); você tem até {a.timeout_minutes} min",
        f"- pesquise a fundo {a.get('max_research_per_heartbeat', 4)} item(ns) da fila (mais, se sobrar tempo)",
        f"- stake fixa desta rodada: ${rep.stake:,.2f}; compras a mercado suas neste heartbeat: no máximo {a.get('max_buys_per_heartbeat', 4)}",
        f"- segunda opinião cega: {'OBRIGATÓRIA para todo finalista' if a.get('blind_second_opinion', True) else 'opcional'} "
        f"(instruções do subagente em agent/segunda_opiniao.md)",
        f"- peso da sua probabilidade na mistura com o mercado: {float(a.get('model_weight', 0.5)):.2f}",
        f"- Chrome disponível: {'sim' if a.get('chrome', True) else 'não'}",
        f"- revisão diária: {'PENDENTE — faça neste heartbeat' if review_due else 'não'}",
        f"- disjuntor: {rep.breaker or 'livre'}",
        f"- clone: {'robô (ledger oficial)' if paths.is_runtime else 'dev (ledger de rascunho)'}",
    ]
    return f"{protocol}\n\n---\n\n" + "\n".join(params) + f"\n\n---\n\n{briefing}"


def find_claude(cfg) -> str | None:
    custom = str(cfg.agent.get("claude_path") or "").strip()
    if custom and os.path.exists(custom):
        return custom
    found = shutil.which("claude")
    if found:
        return found
    for guess in (os.path.expanduser("~/.local/bin/claude.exe"), os.path.expanduser("~/AppData/Roaming/npm/claude.cmd")):
        if os.path.exists(guess):
            return guess
    return None


def kill_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def parse_reset(text: str, now: dt.datetime | None = None) -> dt.datetime | None:
    """Quando a cota volta: "...|1790150400" (epoch) ou "resets 5am"/"resets 17:30" (horário local)."""
    now = now or utcnow()
    if m := re.search(r"\|(\d{10})\b", text):
        return dt.datetime.fromtimestamp(int(m[1]), dt.timezone.utc)
    if m := re.search(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text, re.I):
        hour, minute = int(m[1]), int(m[2] or 0)
        if m[3]:
            hour = hour % 12 + (12 if m[3].lower() == "pm" else 0)
        local = now.astimezone(local_tz())
        target = local.replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
        if target <= local:
            target += dt.timedelta(days=1)
        return target.astimezone(dt.timezone.utc)
    return None


def _last_json(stdout: str) -> dict:
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {}


def run_agent(prompt: str, cfg, heartbeat: int, resume: str | None = None, timeout_minutes: float | None = None) -> dict:
    a = cfg.agent
    exe = find_claude(cfg)
    if not exe:
        return {"ok": False, "error": "claude não encontrado no PATH (configure agent.claude_path)"}
    cmd = [
        exe, "-p", "--output-format", "json", "--model", str(a.get("model", "sonnet")),
        "--permission-mode", "dontAsk",
        "--allowed-tools", *AGENT_ALLOWED,
        # O ship é do runner; o agente não mexe em git, agendador, pausa, disjuntor nem segredos.
        "--disallowed-tools", *AGENT_DENIED,
    ]
    if resume:
        cmd += ["--resume", resume]
    if a.get("effort"):
        cmd += ["--effort", str(a.effort)]
    if str(a.get("fallback_model") or "").strip():
        cmd += ["--fallback-model", str(a.fallback_model).strip()]
    cmd.append("--chrome" if a.get("chrome", True) else "--no-chrome")
    env = {**os.environ, "POLYAGRESSIVE_HEARTBEAT": "1", "POLYAGRESSIVE_HB": str(heartbeat), "PYTHONIOENCODING": "utf-8"}
    if paths.venv_scripts.exists():
        env["PATH"] = str(paths.venv_scripts) + os.pathsep + env.get("PATH", "")
    timeout = float(timeout_minutes or a.get("timeout_minutes", 25)) * 60
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", cwd=paths.root, env=env, creationflags=NO_WINDOW)
    try:
        stdout, stderr = proc.communicate(prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        # O claude abre subprocessos (bash, MCP, subagentes); mato a árvore inteira para não sobrar nada preso.
        kill_tree(proc.pid)
        try:
            stdout, stderr = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            stdout, stderr = "", ""
        data = _last_json(stdout or "")
        return {"ok": False, "error": f"estourou {timeout / 60:.0f} min", "seconds": round(time.monotonic() - t0),
                "session_id": data.get("session_id")}

    data = _last_json(stdout)
    text = str(data.get("result") or "")
    out = {
        "ok": proc.returncode == 0 and bool(data) and not data.get("is_error"),
        "summary": text.strip(),
        "seconds": round(time.monotonic() - t0),
        "turns": data.get("num_turns"),
        "cost_usd": data.get("total_cost_usd"),
        "session_id": data.get("session_id"),
        "denials": len(data.get("permission_denials") or []),
        "denied": [
            f"{d.get('tool_name')}: {str((d.get('tool_input') or {}).get('command') or (d.get('tool_input') or {}).get('file_path') or d.get('tool_input'))[:160]}"
            for d in (data.get("permission_denials") or [])[:8]
        ],
    }
    if not out["ok"]:
        blob = f"{text} {stderr[-3000:]} {stdout[-1000:] if not data else ''}"
        out["error"] = (text or stderr or stdout or f"código {proc.returncode}").strip()[:500]
        if LIMIT_RE.search(blob):
            until = parse_reset(blob) or utcnow() + dt.timedelta(minutes=30)
            out["limited_until"] = iso(until + dt.timedelta(minutes=2))
    return out


def agent_actions(heartbeat: int) -> list[str]:
    """Ações do agente neste heartbeat (o que conta para a regra de 'pelo menos uma ação')."""
    from polyagressive.paper.ledger import Ledger

    out = []
    for e in Ledger().events():
        if e.get("heartbeat") != heartbeat or e.get("source") != "agent":
            continue
        if e.get("type") == "fill":
            out.append(f"{'compra' if e.get('side') == 'BUY' else 'venda'} {e.get('ticker')} {e.get('side_outcome', '')}")
        elif e.get("type") == "order":
            out.append(f"ordem {e.get('action')} {e.get('ticker', '')} {e.get('order_id')}")
    return out


# ---------------------------------------------------------------- heartbeat
def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        line = line.strip().lstrip("#*-> ").strip().strip("*").strip()
        if line:
            return line[:90]
    return ""


def pr_text(rep, agent: dict | None, actions: list[str]) -> tuple[str, str]:
    parts = []
    if rep.settlements:
        parts.append(f"{len(rep.settlements)} liquidação(ões)")
    if rep.order_events:
        parts.append(f"{len(rep.order_events)} evento(s) de ordem")
    if rep.exits:
        parts.append(f"{len(rep.exits)} saída(s)")
    headline = _first_line(agent.get("summary", "")) if agent and agent.get("ok") else ""
    title = f"Heartbeat {rep.heartbeat}: {headline or ', '.join(parts) or 'atualizo o cérebro'}"
    body = ["## Motor"]
    body += [f"- {x}" for x in rep.settlements + rep.order_events + rep.exits] or ["- Nada executado."]
    body += ["", "## Agente"]
    if agent is None:
        body.append("Não rodou neste heartbeat.")
    elif agent.get("ok"):
        body.append(agent.get("summary") or "(sem resumo)")
    else:
        body.append(f"Falhou: {agent.get('error')}")
    body += ["", "## Ações do agente", *([f"- {a}" for a in actions] or ["- nenhuma"])]
    return title, "\n".join(body)


def run_heartbeat(agent_flag: bool | None = None, ship_flag: bool | None = None) -> int:
    setup_logging()
    lock = HeartbeatLock()
    if not lock.acquire():
        say("Outro heartbeat está em andamento; saio sem fazer nada.")
        return 0
    try:
        return _run(agent_flag, ship_flag)
    finally:
        lock.release()


def _run(agent_flag: bool | None, ship_flag: bool | None) -> int:
    t0 = utcnow()
    cfg = config.reload()
    save_state(last_heartbeat_start=iso(t0))
    from polyagressive.briefing import daily_review_due, write_outputs
    from polyagressive.engine import run_engine

    entry: dict = {"start": iso(t0)}
    rep = None
    try:
        rep = run_engine(execute=True)
        text = write_outputs(rep)
        entry.update(heartbeat=rep.heartbeat, equity=round(rep.summary.equity, 2), cash=round(rep.summary.cash, 2),
                     settlements=len(rep.settlements), orders=len(rep.order_events), exits=len(rep.exits),
                     queue=len(rep.radar.queue) if rep.radar else 0, alerts=rep.alerts[:5], engine_seconds=rep.seconds,
                     scanners={r.name: {"candidatos": len(r.candidates), "erros": len(r.errors)} for r in (rep.radar.results if rep.radar else [])})
        say(f"Heartbeat {rep.heartbeat}: motor em {rep.seconds}s — patrimônio ${rep.summary.equity:,.2f}, "
            f"{len(rep.settlements)} liquidações, {len(rep.order_events)} eventos de ordem, fila {entry['queue']}")
    except Exception as exc:
        log.exception("motor falhou")
        entry["error"] = f"motor: {exc}"
        text = None

    agent_result = None
    actions: list[str] = []
    if rep is not None and text is not None and agent_flag is not False:
        review_due = daily_review_due()
        ok, why = agent_gate(rep, cfg, review_due, forced=agent_flag is True)
        if ok:
            say(f"Chamando o agente Claude ({cfg.agent.model}/{cfg.agent.get('effort', '-')})…")
            try:
                agent_result = run_agent(build_prompt(text, cfg, rep, review_due), cfg, rep.heartbeat)
            except Exception as exc:
                log.exception("agente falhou")
                agent_result = {"ok": False, "error": str(exc)}
            actions = agent_actions(rep.heartbeat)
            # Regra do projeto: pelo menos uma ação por heartbeat. Sem ação, eu retomo a mesma sessão uma vez.
            if (agent_result.get("ok") and not actions and cfg.agent.get("require_action", True)
                    and agent_result.get("session_id") and not rep.breaker):
                say("Agente terminou sem ação; peço uma (retomando a sessão)…")
                nudge = run_agent(NUDGE, cfg, rep.heartbeat, resume=agent_result["session_id"], timeout_minutes=8)
                actions = agent_actions(rep.heartbeat)
                agent_result["nudge"] = {"ok": nudge.get("ok"), "seconds": nudge.get("seconds"), "error": nudge.get("error")}
                if nudge.get("ok") and nudge.get("summary"):
                    agent_result["summary"] = nudge["summary"] + "\n\n" + (agent_result.get("summary") or "")
                if nudge.get("limited_until"):
                    agent_result["limited_until"] = nudge["limited_until"]
            say(f"Agente: {'ok' if agent_result.get('ok') else 'FALHOU'} em {agent_result.get('seconds', '?')}s, "
                f"{len(actions)} ação(ões)" + (f" — {agent_result.get('error')}" if not agent_result.get("ok") else f" — {_first_line(agent_result.get('summary', ''))}"))
            _record_agent(agent_result, review_due, actions)
        else:
            say(f"Agente não chamado: {why}")
            entry["agent_skipped"] = why
    if agent_result is not None:
        entry["agent"] = {k: agent_result.get(k) for k in ("ok", "seconds", "turns", "cost_usd", "error", "denials")}
        entry["actions"] = actions
        entry["no_action"] = not actions

    ship_on = paths.is_runtime and config.load().schedule.get("ship", True)
    if ship_flag is not None:
        ship_on = ship_flag
    if ship_on and rep is not None:
        from polyagressive import gitops

        try:
            if gitops.dirty():
                title, body = pr_text(rep, agent_result, actions)
                url = gitops.ship(title, body, prefix="hb")
                entry["pr"] = url
                say(f"Ship: {url}")
        except Exception as exc:
            log.exception("ship falhou")
            entry["ship_error"] = str(exc)[:300]
            save_state(last_ship_error=f"{fmt_local(utcnow())}: {exc}")

    entry["seconds"] = round((utcnow() - t0).total_seconds(), 1)
    append_history(entry)
    save_state(last_heartbeat_end=iso(), last_heartbeat_seconds=entry["seconds"], last_heartbeat=entry)
    return 1 if "error" in entry else 0


def _record_agent(result: dict, review_due: bool, actions: list[str]) -> None:
    st = load_state()
    today = utcnow().astimezone(local_tz()).date().isoformat()
    cutoff = (dt.date.fromisoformat(today) - dt.timedelta(days=7)).isoformat()
    runs = {d: n for d, n in (st.get("agent_runs") or {}).items() if d >= cutoff}
    runs[today] = int(runs.get(today, 0)) + 1
    updates: dict = {"agent_runs": runs, "last_agent": {
        **{k: result.get(k) for k in ("ok", "seconds", "turns", "cost_usd", "error", "denied", "nudge")},
        "at": iso(), "summary": (result.get("summary") or "")[:2500], "actions": actions}}
    if result.get("denied"):
        log.warning("agente teve %d ferramenta(s) negada(s): %s", len(result["denied"]), result["denied"])
    if result.get("limited_until"):
        updates["agent_backoff_until"] = result["limited_until"]
        log.warning("cota da assinatura esgotada; agente volta em %s", result["limited_until"])
    if result.get("ok") and review_due:
        updates["last_daily_review"] = today
    save_state(**updates)
