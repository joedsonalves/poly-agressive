"""Hook Stop: eu não deixo o turno terminar com trabalho fora do fluxo commit -> PR -> merge."""
import json
import os
import subprocess
import sys


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=20)


def main():
    # No Windows o stdout vem em cp1252; eu forço UTF-8 para os acentos chegarem inteiros.
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        payload = json.load(sys.stdin)
    except Exception:
        payload = {}

    # No heartbeat automático quem faz o ship é o runner, então eu libero aqui.
    if os.environ.get("POLYAGRESSIVE_HEARTBEAT") == "1":
        return 0
    # Se eu já bloqueei uma vez neste ciclo, libero para não entrar em loop.
    if payload.get("stop_hook_active"):
        return 0

    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        status = git(root, "status", "--porcelain")
        branch = git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        ahead = git(root, "rev-list", "--count", "origin/main..main").stdout.strip()
    except Exception:
        return 0
    if status.returncode != 0:
        return 0

    problems = []
    dirty = [line[3:] for line in status.stdout.splitlines() if line.strip()]
    if dirty:
        problems.append("mudanças não commitadas: " + ", ".join(dirty[:12]))
    if branch and branch not in ("main", "HEAD"):
        problems.append(f"estou na branch '{branch}' (PR ainda não mergeado)")
    if ahead.isdigit() and int(ahead) > 0:
        problems.append(f"main local tem {ahead} commit(s) fora do origin (sem PR)")
    if not problems:
        return 0

    reason = (
        "Regra do projeto: toda micro atualização vira commit + PR + merge. Pendências: "
        + "; ".join(problems)
        + ". Rode `pa ship -t \"<título em primeira pessoa>\" -b \"<corpo>\"` (sem trailers) antes de encerrar."
    )
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
