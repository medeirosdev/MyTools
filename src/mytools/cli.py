"""Command line interface, generated from the tool registry."""

from __future__ import annotations

import argparse
import sys
import textwrap
from pathlib import Path

from . import __version__
from .registry import CATEGORIES, TOOLS, Cancelled, ToolError, load_all, run_tool

_TYPES = {"int": int, "float": float}


def build_parser() -> argparse.ArgumentParser:
    load_all()
    parser = argparse.ArgumentParser(
        prog="mytools",
        description="MyTools: ferramentas offline para PDF, imagens e mídia. Sem argumentos, abre a interface gráfica.",
        epilog="Exemplo: mytools pdf-merge a.pdf b.pdf -o saida/\nUse 'mytools <ferramenta> -h' para ver as opções.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"MyTools {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<ferramenta>")
    sub.add_parser("list", help="lista todas as ferramentas")
    sub.add_parser("gui", help="abre a interface gráfica")
    for t in TOOLS.values():
        sp = sub.add_parser(t.id, help=t.name, description=f"{t.name}: {t.description}")
        sp.add_argument("inputs", nargs="+", type=Path, metavar="arquivo",
                        help=f"arquivos de entrada ({', '.join(t.extensions)})")
        sp.add_argument("-o", "--out", type=Path, default=None,
                        help="pasta de saída (padrão: a mesma pasta de cada arquivo)")
        for o in t.options:
            flag = "--" + o.name.replace("_", "-")
            helptext = (o.label + (f". {o.help}" if o.help else "")).replace("%", "%%")
            if o.type == "bool":
                sp.add_argument(flag, dest=o.name, action=argparse.BooleanOptionalAction,
                                default=o.default, help=helptext)
            elif o.type == "choice":
                names = ", ".join(f"{k}={v}" for k, v in o.choices)
                sp.add_argument(flag, dest=o.name, choices=[c[0] for c in o.choices], default=o.default,
                                metavar="VALOR", help=f"{helptext} [{names}] (padrão: {o.default})")
            else:
                sp.add_argument(flag, dest=o.name, type=_TYPES.get(o.type, str), default=o.default,
                                help=f"{helptext} (padrão: {o.default!r})")
    return parser


def _print_list() -> None:
    for cat, label in CATEGORIES.items():
        tools = [t for t in TOOLS.values() if t.category == cat]
        if not tools:
            continue
        print(f"\n{label}")
        for t in tools:
            desc = textwrap.shorten(t.description, 70)
            print(f"  {t.id:<22} {desc}")
    print()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in (None, "gui"):
        from .gui.app import run

        return run()
    if args.command == "list":
        _print_list()
        return 0

    t = TOOLS[args.command]
    opts = {o.name: getattr(args, o.name) for o in t.options}
    tty = sys.stderr.isatty()

    def progress(frac: float, msg: str) -> None:
        if tty:
            bar = "█" * int(frac * 30)
            sys.stderr.write(f"\r[{bar:<30}] {frac * 100:3.0f}% {msg[:40]:<40}")
            sys.stderr.flush()

    def log(msg: str) -> None:
        if tty:
            sys.stderr.write("\r" + " " * 80 + "\r")
        print(msg, file=sys.stderr)

    try:
        results = run_tool(t, args.inputs, args.out, opts, on_progress=progress, on_log=log)
    except ToolError as e:
        if tty:
            sys.stderr.write("\n")
        print(f"Erro: {e}", file=sys.stderr)
        return 1
    except (Cancelled, KeyboardInterrupt):
        print("\nCancelado.", file=sys.stderr)
        return 130
    if tty:
        sys.stderr.write("\n")
    for p in results:
        print(p)
    return 0
