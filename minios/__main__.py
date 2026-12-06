"""Command-line entry point for ``python3 -m minios``."""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path
from typing import Sequence

from .errors import MiniOSError
from .shell import MiniOSShell


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level command-line parser."""
    parser = argparse.ArgumentParser(description="MiniOS command shell")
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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Start MiniOS in interactive or script mode."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments == ["probe"]:
        from .probe import run_probe

        try:
            print(run_probe())
        except MiniOSError as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0
    args = build_parser().parse_args(arguments)
    random.seed(args.seed)
    shell = MiniOSShell(seed=args.seed)
    if args.script is not None:
        return shell.run_script(args.script)
    return shell.run_interactive()


if __name__ == "__main__":
    raise SystemExit(main())
