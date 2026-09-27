"""Meu fluxo de git: toda micro atualização vira branch -> commit -> push -> PR -> merge (squash)."""
from __future__ import annotations

import datetime as dt
import subprocess

from polyagressive.config import ROOT
from polyagressive.util import slugify

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class GitError(RuntimeError):
    pass


def run(*args: str, check: bool = True, timeout: int = 120) -> str:
    proc = subprocess.run(
        list(args),
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=NO_WINDOW,
    )
    if check and proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip()
        raise GitError(f"`{' '.join(args[:4])}` falhou ({proc.returncode}): {msg}")
    return proc.stdout.strip()


def current_branch() -> str:
    return run("git", "rev-parse", "--abbrev-ref", "HEAD")


def dirty() -> list[str]:
    out = run("git", "status", "--porcelain")
    return [line[3:] for line in out.splitlines() if line.strip()]


def ahead_of_origin() -> int:
    out = run("git", "rev-list", "--count", "origin/main..main", check=False)
    return int(out) if out.isdigit() else 0


def sync_main() -> None:
    """No robô eu trago a main mais nova antes de cada heartbeat, preservando edições locais."""
    run("git", "fetch", "-q", "--prune", "origin", timeout=180)
    if current_branch() != "main":
        run("git", "checkout", "-q", "main")
    run("git", "pull", "-q", "--rebase", "--autostash", "origin", "main", timeout=180)


def _succeeds(*args: str) -> bool:
    return subprocess.run(list(args), cwd=ROOT, capture_output=True, creationflags=NO_WINDOW).returncode == 0


def _land_on_main() -> None:
    run("git", "fetch", "-q", "--prune", "origin", timeout=180)
    if current_branch() != "main":
        run("git", "checkout", "-q", "main")
    if _succeeds("git", "merge-base", "--is-ancestor", "main", "origin/main"):
        run("git", "merge", "-q", "--ff-only", "origin/main")
        return
    # A main local tinha commits que acabaram de ir squashados pelo PR; se as árvores batem, alinho sem perder nada.
    if _succeeds("git", "diff", "--quiet", "main", "origin/main"):
        run("git", "reset", "-q", "--keep", "origin/main")
    else:
        raise GitError("a main local divergiu do origin/main com conteúdo diferente; resolva manualmente")


def ship(title: str, body: str = "", prefix: str = "dev", paths: list[str] | None = None) -> str | None:
    """Faço o ciclo completo e devolvo a URL do PR (None se não havia nada para enviar).

    Com `paths`, eu commito só esses caminhos e o resto continua no working tree para o próximo ship.
    Sem trailers: a mensagem é exatamente o título e o corpo que eu passo.
    """
    title = title.strip().splitlines()[0][:100]
    body = body.strip() or title
    changes = dirty()
    start = current_branch()
    if not changes and start == "main" and ahead_of_origin() == 0:
        return None

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    branch = f"{prefix}/{stamp}-{slugify(title, 40)}"
    run("git", "checkout", "-q", "-b", branch)
    if changes:
        run("git", "add", "-A", "--", *(paths or ["."]))
        if not run("git", "diff", "--cached", "--name-only"):
            run("git", "checkout", "-q", start)
            run("git", "branch", "-D", branch, check=False)
            return None
        run("git", "commit", "-q", "-m", title, "-m", body)
    run("git", "push", "-q", "-u", "origin", branch, timeout=180)
    url = run("gh", "pr", "create", "--base", "main", "--head", branch, "--title", title, "--body", body, timeout=120)
    url = url.splitlines()[-1].strip()
    run("gh", "pr", "merge", url, "--squash", "--delete-branch", "--subject", title, "--body", body, timeout=180)
    _land_on_main()
    run("git", "branch", "-D", branch, check=False)
    return url
