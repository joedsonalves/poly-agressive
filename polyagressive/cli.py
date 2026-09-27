"""CLI `pa`: a porta de entrada que eu, o agendador e o agente Claude usamos."""
from __future__ import annotations

import argparse
import logging
import sys

from polyagressive.util import setup_console


def cmd_doctor(args) -> int:
    from polyagressive.views import doctor_view

    print(doctor_view())
    return 0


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
