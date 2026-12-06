"""Command-line entry point for ``python3 -m minios``."""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path
from typing import Sequence

from .shell import MiniOSShell
from .errors import MiniOSError


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level command-line parser."""
    parser = argparse.ArgumentParser(
        description="MiniOS command shell",
        epilog="Run 'python3 -m minios probe' for the Linux validation experiment.",
    )
    parser.add_argument(
        "--script",
        type=Path,
        metavar="FILE",
        help="run commands from FILE instead of opening an interactive shell",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        metavar="N",
        help="set the random seed for reproducible simulations",
    )
    parser.add_argument("command", nargs="?", choices=("probe", "bench"))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Start MiniOS in interactive or script mode."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(arguments)
    if args.command:
        try:
            if args.script is not None:
                raise MiniOSError("ARG", "--script cannot be combined with a command")
            if args.command == "probe":
                from .probe import run_probe

                print(run_probe())
            else:
                from .bench import run_bench

                print(run_bench(args.seed if args.seed is not None else 0))
        except OSError as exc:
            print(MiniOSError("FILE", str(exc)), file=sys.stderr)
            return 1
        except MiniOSError as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0
    random.seed(args.seed)
    shell = MiniOSShell(seed=args.seed)
    if args.script is not None:
        return shell.run_script(args.script)
    return shell.run_interactive()


if __name__ == "__main__":
    raise SystemExit(main())
