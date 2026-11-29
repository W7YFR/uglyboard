"""The `uglyboard` command."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from uglyboard import __version__
from uglyboard.footprints import Library
from uglyboard.project import Project, build, check

COMMANDS = {
    "build": "Write netlist.md, and the schematics page, markdown and SVGs.",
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
        if name == "check":
            cmd.add_argument(
                "--offline",
                action="store_true",
                help="Use only footprints already in the cache. Download nothing.",
            )
    return p


def main(argv: list[str] | None = None) -> int:
    p = parser()
    args = p.parse_args(argv)
    if args.command is None:
        p.print_help()
        return 0
    if args.command == "serve":
        print("uglyboard serve is not built yet.", file=sys.stderr)
        return 1

    if not Path(args.project).is_dir():
        print(f"{args.project} is not a folder.", file=sys.stderr)
        return 1
    project = Project.at(args.project)

    if args.command == "build":
        written, problems = build(project)
        for problem in problems:
            print(problem, flush=True)
        if problems:
            print(f"Nothing was written. Fix the {_count(problems)} above, then build again.", file=sys.stderr)
            return 1
        files = "1 file" if len(written) == 1 else f"{len(written)} files"
        print(f"Wrote {files} to {_shown(project.out)}.")
        return 0

    problems = check(project, Library(offline=args.offline))
    for problem in problems:
        print(problem, flush=True)
    if problems:
        print(f"Found {_count(problems)}.", file=sys.stderr)
        return 1
    print("No problems found.")
    return 0


def _count(problems: list) -> str:
    return "1 problem" if len(problems) == 1 else f"{len(problems)} problems"


def _shown(path: Path) -> str:
    try:
        return str(path.relative_to(Path.cwd()))
    except ValueError:
        return str(path)


if __name__ == "__main__":
    sys.exit(main())
