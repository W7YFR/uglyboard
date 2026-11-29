"""The `uglyboard` command."""

from __future__ import annotations

import argparse
import sys

from uglyboard import __version__

COMMANDS = {
    "build": "Write the netlist page, the schematics and the layout views.",
    "check": "Check the netlist and the drawing for problems.",
    "serve": "Serve the project's pages at 127.0.0.1 and update them as files change.",
}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="uglyboard",
        description="Plan hand-wired perfboard builds from a netlist.",
    )
    p.add_argument("--version", action="version", version=f"uglyboard {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<command>")
    for name, help_text in COMMANDS.items():
        cmd = sub.add_parser(name, help=help_text, description=help_text)
        cmd.add_argument("project", nargs="?", default=".", help="The project folder. The default is this folder.")
    return p


def main(argv: list[str] | None = None) -> int:
    p = parser()
    args = p.parse_args(argv)
    if args.command is None:
        p.print_help()
        return 0
    print(f"uglyboard {args.command} is not built yet.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
