"""The `uglyboard` command."""

from __future__ import annotations

import argparse
import sys
import time
import webbrowser
from pathlib import Path

from uglyboard import __version__
from uglyboard.footprints import Library
from uglyboard.project import Project, build, check
from uglyboard.serve import DEFAULT_PORT, PORT_TRIES, PortsInUse, open_server

COMMANDS = {
    "build": "Write netlist.md, and the schematics page, markdown and SVGs.",
    "check": "Check the netlist and the drawing for problems.",
    "serve": "Serve the project's pages at 127.0.0.1, and rebuild and reload them as files change.",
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
        if name == "serve":
            cmd.add_argument(
                "--port",
                type=int,
                default=None,
                help=f"The port to listen on, at 127.0.0.1. Without it, the first free port from {DEFAULT_PORT} to "
                f"{DEFAULT_PORT + PORT_TRIES - 1}.",
            )
            cmd.add_argument("--open", action="store_true", help="Open the pages in the browser.")
    return p


def main(argv: list[str] | None = None) -> int:
    p = parser()
    args = p.parse_args(argv)
    if args.command is None:
        p.print_help()
        return 0
    if not Path(args.project).is_dir():
        print(f"{args.project} is not a folder.", file=sys.stderr)
        return 1
    project = Project.at(args.project)

    if args.command == "serve":
        return _serve(project, args.port, args.open)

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


def _serve(project: Project, port: int | None, open_browser: bool) -> int:
    if port is not None and not 0 <= port <= 65535:
        print(f"{port} is not a port. Pick a number from 1 to 65535, or 0 for any free port.", file=sys.stderr)
        return 1
    try:
        server = open_server(project.root, project.out, port)
    except PortsInUse as e:
        print(e, file=sys.stderr)
        return 1
    except OSError as e:
        if port is None:
            print(f"The server could not start ({e.strerror}).", file=sys.stderr)
        else:
            print(f"Port {port} cannot be used ({e.strerror}). Pick another with --port.", file=sys.stderr)
        return 1
    server.start()
    print(f"Serving {_shown(project.root)} at {server.url}", flush=True)
    print("It rebuilds and reloads the pages when a project file changes. Press Ctrl-C to stop.", flush=True)
    if open_browser:
        webbrowser.open(server.url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.close()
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
