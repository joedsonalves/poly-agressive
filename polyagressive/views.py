"""Textos que eu mostro no terminal (e que o agente lê): diagnóstico, estado, mercado e busca."""
from __future__ import annotations

import shutil
import subprocess
import time

from polyagressive import config, envfile
from polyagressive.config import paths
from polyagressive.util import fmt_local, utcnow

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
