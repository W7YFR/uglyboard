"""`uglyboard serve`: the project's pages on this machine, rebuilt and reloaded as its files change.

The server listens on 127.0.0.1 only, so no other machine can reach it. It also refuses a request whose Host header
names another server, so a web page cannot reach it through a DNS name that points at 127.0.0.1.

It serves files inside the project folder, and no hidden files (a name that starts with a dot). It writes only the
project's own data files, `layout.json` and `build.json`, at the top of the project folder.

Each file it sends carries an ETag, a hash of its bytes. A missing data file has the tag MISSING. A write that sends
If-Match is made only while the file still has that tag, so a page never writes over a change it has not seen. The
server answers 412 when the file changed. A write without If-Match is made as it comes.

A watcher polls the project's files. When one changes, it rebuilds in a separate process, so changes to any module
`schematic.py` imports are picked up, then tells each open page over Server-Sent Events. Every HTML page it serves
gets a small script that listens for that and reloads the page. The files on disk do not have the script.
"""

from __future__ import annotations

import errno
import hashlib
import html
import json
import mimetypes
import os
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from uglyboard import editor
from uglyboard.project import ProjectError

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
PORT_TRIES = 100  # with no --port, the first free port from 8765 to 8864
WRITABLE = ("layout.json", "build.json")
MAX_WRITE = 5_000_000  # bytes
POLL = 0.25  # seconds between looks at the files
SETTLE = 0.1  # seconds a change must hold still before a rebuild
MAX_WATCHED = 5000  # files. A folder with more is not a project.
SKIP_DIRS = {"__pycache__", "node_modules", ".venv", "venv"}
BUILD_TIMEOUT = 60  # seconds
PING = 15  # seconds between keep-alive comments on an event stream

MISSING = '"missing"'  # the ETag of a data file that does not exist yet
WRITE_LOCK = threading.Lock()  # one write at a time, so the If-Match check and the write cannot interleave

PREFIX = "/__uglyboard/"
SCRIPT_TAG = f'<script src="{PREFIX}reload.js"></script>'

RELOAD_JS = r"""// Added by uglyboard serve. Reloads this page when the project is rebuilt.
(function () {
  var key = "uglyboard-scroll:" + location.pathname;
  try {
    var y = sessionStorage.getItem(key);
    if (y !== null) { sessionStorage.removeItem(key); window.scrollTo(0, Number(y)); }
  } catch (e) {}
  // The banner sits at the top of the page, in the flow, so it pushes the page down rather than covering it.
  // "Hide" tucks it into a small button in the corner. The same problems stay hidden across reloads.
  var hiddenKey = "uglyboard-hidden:" + location.pathname;
  var dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  var ink = dark ? "#f6c3d6" : "#7a0f39", paper = dark ? "#3a1c28" : "#fbe6ee", edge = dark ? "#f06a9b" : "#c2185b";
  var banner = null, corner = null, current = null;
  function button(label, onClick) {
    var b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    b.style.cssText = "font:600 12px/1 system-ui,sans-serif;padding:6px 10px;border-radius:4px;cursor:pointer;" +
      "border:1px solid " + edge + ";background:" + paper + ";color:" + ink;
    b.addEventListener("click", onClick);
    return b;
  }
  function remove() {
    if (banner) { banner.remove(); banner = null; }
    if (corner) { corner.remove(); corner = null; }
  }
  function hide() {
    try { sessionStorage.setItem(hiddenKey, current.text); } catch (e) {}
    draw(true);
  }
  function unhide() {
    try { sessionStorage.removeItem(hiddenKey); } catch (e) {}
    draw(false);
  }
  function draw(hidden) {
    remove();
    if (hidden) {
      corner = button("Show the problems (" + current.count + ")", unhide);
      corner.style.position = "fixed";
      corner.style.right = "12px";
      corner.style.bottom = "12px";
      corner.style.zIndex = "99999";
      document.body.appendChild(corner);
      return;
    }
    banner = document.createElement("div");
    banner.setAttribute("role", "alert");
    banner.style.cssText = "display:flex;gap:12px;align-items:flex-start;margin:0;padding:10px 16px;" +
      "background:" + paper + ";color:" + ink + ";border-bottom:2px solid " + edge;
    var text = document.createElement("pre");
    text.style.cssText = "flex:1;margin:0;max-height:40vh;overflow:auto;font:13px/1.45 ui-monospace,Menlo,monospace;" +
      "white-space:pre-wrap";
    text.textContent = current.text;
    banner.appendChild(text);
    banner.appendChild(button("Hide", hide));
    document.body.insertBefore(banner, document.body.firstChild);
  }
  function show(lines, count) {
    current = { text: lines.join("\n"), count: count };
    var hidden = false;
    try { hidden = sessionStorage.getItem(hiddenKey) === current.text; } catch (e) {}
    draw(hidden);
  }
  // A page that links to the editor shows the link only when this server serves it.
  var edit = document.getElementById("edit-link");
  if (edit) edit.hidden = false;
  var events = new EventSource("/__uglyboard/events");
  events.addEventListener("built", function () {
    try { sessionStorage.setItem(key, String(window.scrollY)); } catch (e) {}
    location.reload();
  });
  events.addEventListener("problems", function (e) {
    var p = JSON.parse(e.data);
    var first = p.kind === "check"
      ? "uglyboard check found problems. The page shows the build anyway."
      : "uglyboard could not rebuild. This page shows the last good build.";
    show([first, ""].concat(p.lines), p.lines.length);
  });
})();
"""


def say(message: str) -> None:
    """Print a line now, so it shows at once even when the output goes to a file."""
    print(message, flush=True)


# ---- paths ----------------------------------------------------------------- #


def resolve_inside(root: Path, url_path: str) -> Path | None:
    """The file a URL path names inside `root`, or None when it is outside, hidden, or not a plain path.

    The path is resolved first, so `..` and symbolic links that lead out of the folder are refused."""
    path = unquote(url_path)
    if "\x00" in path or "\\" in path:
        return None
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if any(p.startswith(".") for p in parts):
        return None  # a hidden file, or `..`
    target = (root / Path(*parts)).resolve() if parts else root
    if target != root and not target.is_relative_to(root):
        return None
    return target


def writable_target(root: Path, url_path: str) -> Path | None:
    """The data file a write may change, or None. Only layout.json and build.json at the top of the project."""
    target = resolve_inside(root, url_path)
    if target is None or target.parent != root or target.name not in WRITABLE:
        return None
    return target


def etag(path: Path) -> str:
    """The file's ETag: a hash of its bytes, or MISSING when there is no file."""
    try:
        return '"' + hashlib.sha256(path.read_bytes()).hexdigest()[:32] + '"'
    except FileNotFoundError:
        return MISSING


def inject(html: str) -> str:
    """The page with the reload script added, before </body> when the page has one."""
    i = html.lower().rfind("</body>")
    return f"{html[:i]}{SCRIPT_TAG}\n{html[i:]}" if i >= 0 else f"{html}\n{SCRIPT_TAG}\n"


# ---- watching and building -------------------------------------------------- #


def snapshot(root: Path, out: Path) -> dict[str, tuple[int, int]]:
    """{relative path: (mtime_ns, size)} for each project file the server watches. Skips the output folder,
    hidden files and folders, and caches."""
    seen: dict[str, tuple[int, int]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        dirnames[:] = sorted(
            d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS and (here / d).resolve() != out
        )
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            try:
                st = (here / name).stat()
            except OSError:
                continue  # removed while we looked
            seen[(here / name).relative_to(root).as_posix()] = (st.st_mtime_ns, st.st_size)
            if len(seen) >= MAX_WATCHED:
                return seen
    return seen


def run_tool(root: Path, command: str, *options: str) -> tuple[bool, list[str]]:
    """Run `uglyboard <command>` on the project in its own process. Returns (ok, problem lines)."""
    try:
        done = subprocess.run(
            [sys.executable, "-m", "uglyboard.cli", command, *options, str(root)],
            capture_output=True,
            text=True,
            timeout=BUILD_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return False, [f"uglyboard {command} took longer than {BUILD_TIMEOUT} seconds and was stopped."]
    if done.returncode == 0:
        return True, []
    # The problems are on stdout. stderr has the summary, or a crash when stdout is empty.
    lines = [line for line in (done.stdout or done.stderr).splitlines() if line.strip()]
    return False, lines or [f"uglyboard {command} stopped with exit status {done.returncode}."]


def run_build(root: Path) -> tuple[bool, list[str]]:
    return run_tool(root, "build")


def run_check(root: Path, offline: bool = True) -> list[str]:
    """The problems `uglyboard check` finds. Offline after the first check, which downloads any footprints, so a
    save never waits on the network."""
    lines = run_tool(root, "check", *(["--offline"] if offline else []))[1]
    if offline and any("is not in the cache" in line for line in lines):
        lines.append(
            "uglyboard serve downloads footprints only when it starts. Run uglyboard check once, or restart "
            "uglyboard serve, to download the new ones."
        )
    return lines


@dataclass
class Hub:
    """The latest event, for every open page. A page waits for `seq` to move, then reads `event` and `data`."""

    seq: int = 0
    event: str = ""
    data: str = ""
    closed: bool = False
    cond: threading.Condition = field(default_factory=threading.Condition)

    def publish(self, event: str, data: object) -> None:
        with self.cond:
            self.seq += 1
            self.event, self.data = event, json.dumps(data)
            self.cond.notify_all()

    def close(self) -> None:
        with self.cond:
            self.closed = True
            self.cond.notify_all()


@dataclass
class State:
    root: Path
    out: Path
    hub: Hub
    log: object = None
    problems: list[str] = field(default_factory=list)
    kind: str = "build"  # what found the problems: "build" or "check"

    def problems_event(self) -> dict:
        return {"kind": self.kind, "lines": self.problems}

    def build_and_check(self, offline: bool) -> bool:
        """Build, then check when the build worked. Keeps the problems for the pages. Returns whether it built."""
        ok, problems = run_build(self.root)
        self.kind, self.problems = "build", problems
        if ok:
            self.kind, self.problems = "check", run_check(self.root, offline)
        return ok

    def log_problems(self, first: str) -> None:
        self.log(first)
        for line in self.problems:
            self.log(f"  {line}")

    def rebuild(self, changed: list[str]) -> None:
        files = ", ".join(changed)
        if self.build_and_check(offline=True):
            if self.problems:
                self.log_problems(f"Rebuilt after a change to {files}. uglyboard check found problems:")
            else:
                self.log(f"Rebuilt after a change to {files}.")
            # Each page reloads. On reload it asks for the problems again, and shows any the check found.
            self.hub.publish("built", {"changed": changed})
        else:
            self.log_problems(f"Could not rebuild after a change to {files}:")
            self.hub.publish("problems", self.problems_event())


def watch(state: State, stop: threading.Event, poll: float = POLL, before: dict | None = None) -> None:
    """Rebuild whenever a watched file changes, until `stop` is set. `before` is the snapshot to compare with first.
    The caller takes it before the first build, so a change made while the server starts is seen."""
    if before is None:
        before = snapshot(state.root, state.out)
    while not stop.wait(poll):
        now = snapshot(state.root, state.out)
        if now == before:
            continue
        # Editors often write a file in steps. Wait until the files hold still.
        while not stop.wait(SETTLE):
            settled = snapshot(state.root, state.out)
            if settled == now:
                break
            now = settled
        changed = sorted(k for k in set(before) | set(now) if before.get(k) != now.get(k))
        before = now
        state.rebuild(changed)


# ---- HTTP ------------------------------------------------------------------- #


class Handler(BaseHTTPRequestHandler):
    server_version = "uglyboard"
    state: State  # set on a subclass for each server

    def log_message(self, format, *args):  # noqa: A002 - the name http.server uses
        pass  # One line per request would bury the rebuild messages.

    # -- guards

    def _host_ok(self) -> bool:
        """Only requests addressed to this server by its loopback name. Stops DNS rebinding."""
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"{HOST}:{port}", f"localhost:{port}")

    def _origin_ok(self) -> bool:
        """A write must come from one of this server's own pages, or from a tool that sends no Origin."""
        origin = self.headers.get("Origin")
        port = self.server.server_address[1]
        return origin is None or origin in (f"http://{HOST}:{port}", f"http://localhost:{port}")

    def _send(
        self, status: int, body: bytes | str = b"", kind: str = "text/plain; charset=utf-8", tag: str | None = None
    ) -> None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        if tag:
            self.send_header("ETag", tag)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _refuse(self, status: int, message: str) -> None:
        self._send(status, message + "\n")

    # -- reading

    def do_HEAD(self):
        if urlsplit(self.path).path == f"{PREFIX}events":
            return self._not_allowed()  # An event stream never ends, so HEAD would hang.
        self.do_GET()

    def do_GET(self):
        if not self._host_ok():
            return self._refuse(HTTPStatus.FORBIDDEN, "This server answers only to 127.0.0.1 and localhost.")
        path = urlsplit(self.path).path
        if path == f"{PREFIX}reload.js":
            return self._send(HTTPStatus.OK, RELOAD_JS, "text/javascript; charset=utf-8")
        if path == f"{PREFIX}events":
            return self._events()
        if path == editor.PATH:
            # The editor follows the builds itself, so it gets no reload script.
            try:
                html = editor.page(self.state.root)
            except ProjectError as e:
                return self._send(HTTPStatus.INTERNAL_SERVER_ERROR, f"The editor cannot open. {e}\n")
            return self._send(HTTPStatus.OK, html, "text/html; charset=utf-8")
        if path == "/":
            return self._index()
        target = resolve_inside(self.state.root, path)
        if target is None:
            return self._refuse(HTTPStatus.NOT_FOUND, "Not found.")
        if not target.exists() and writable_target(self.state.root, path):
            # A data file not written yet. Its tag lets a page create it with If-Match.
            return self._send(HTTPStatus.NOT_FOUND, "Not found.\n", tag=MISSING)
        if target.is_dir():
            index = target / "index.html"
            if not index.is_file():
                return self._refuse(HTTPStatus.NOT_FOUND, "Not found.")
            target = index
        if not target.is_file():
            return self._refuse(HTTPStatus.NOT_FOUND, "Not found.")
        kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix in (".md", ".toml", ".py"):
            kind = "text/plain"
        data = target.read_bytes()
        tag = '"' + hashlib.sha256(data).hexdigest()[:32] + '"'
        if kind == "text/html":
            data = inject(data.decode("utf-8", errors="replace")).encode("utf-8")
        if kind.startswith("text/") or kind in ("application/json", "image/svg+xml", "text/javascript"):
            kind += "; charset=utf-8"
        self._send(HTTPStatus.OK, data, kind, tag)

    def _index(self):
        """Send the browser to the schematics page when it is the only page, or list the pages the build made."""
        out = self.state.out
        page = out / "schematics.html"
        if page.is_file() and not (out / "layout.html").is_file() and out.is_relative_to(self.state.root):
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", "/" + page.relative_to(self.state.root).as_posix())
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        items = ""
        if out.is_dir() and out.is_relative_to(self.state.root):
            for f in sorted(out.rglob("*")):
                if f.suffix in (".html", ".md", ".svg"):
                    rel = f.relative_to(self.state.root).as_posix()
                    items += f'<li><a href="/{html.escape(rel)}">{html.escape(rel)}</a></li>'
        body = (
            "<!doctype html><meta charset='utf-8'><title>uglyboard</title>"
            "<body style='font:15px/1.5 system-ui,sans-serif;margin:2rem'>"
            "<h1>uglyboard</h1>"
            f'<p><a href="{editor.PATH}">Edit the layout</a></p>'
            + (f"<ul>{items}</ul>" if items else "<p>The build has made no pages yet.</p>")
            + "</body>"
        )
        self._send(HTTPStatus.OK, inject(body), "text/html; charset=utf-8")

    def _events(self):
        hub = self.state.hub
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(b"retry: 1000\n\n")
            if self.state.problems:
                self.wfile.write(f"event: problems\ndata: {json.dumps(self.state.problems_event())}\n\n".encode())
            self.wfile.flush()
            with hub.cond:
                seen = hub.seq
            while True:
                with hub.cond:
                    hub.cond.wait_for(lambda last=seen: hub.seq != last or hub.closed, timeout=PING)
                    if hub.closed:
                        return
                    fresh = hub.seq != seen
                    seen, event, data = hub.seq, hub.event, hub.data
                self.wfile.write(f"event: {event}\ndata: {data}\n\n".encode() if fresh else b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return  # The page closed.

    # -- writing

    def do_PUT(self):
        if not self._host_ok():
            return self._refuse(HTTPStatus.FORBIDDEN, "This server answers only to 127.0.0.1 and localhost.")
        if not self._origin_ok() or self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
            return self._refuse(HTTPStatus.FORBIDDEN, "Writes come only from this server's own pages.")
        # A page on another site cannot send JSON without asking first (a CORS preflight), and this server never
        # answers that. So a write must say it is JSON.
        kind = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if kind != "application/json":
            return self._refuse(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "A write must be sent as application/json.")
        target = writable_target(self.state.root, urlsplit(self.path).path)
        if target is None:
            return self._refuse(
                HTTPStatus.FORBIDDEN, f"The server writes only {' and '.join(WRITABLE)} in the project folder."
            )
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._refuse(HTTPStatus.LENGTH_REQUIRED, "The request has no Content-Length.")
        if length < 0 or length > MAX_WRITE:
            return self._refuse(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"A file can be {MAX_WRITE // 1_000_000} MB at most."
            )
        body = self.rfile.read(length)
        try:
            json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            return self._refuse(HTTPStatus.BAD_REQUEST, f"{target.name} must be JSON: {e}.")
        want = self.headers.get("If-Match")
        with WRITE_LOCK:
            if want is not None and want != etag(target):
                return self._refuse(
                    HTTPStatus.PRECONDITION_FAILED,
                    f"{target.name} changed on disk after this page read it. Nothing was written.",
                )
            tmp = target.with_name(f".{target.name}.part")
            tmp.write_bytes(body)
            tmp.replace(target)
            tag = etag(target)
        self._send(HTTPStatus.NO_CONTENT, tag=tag)

    def _not_allowed(self):
        self._refuse(HTTPStatus.METHOD_NOT_ALLOWED, "The server reads with GET and writes with PUT.")

    do_DELETE = do_PATCH = do_POST = _not_allowed


class Server:
    """The HTTP server, the watcher and the event hub, started and stopped together."""

    def __init__(self, root: Path, out: Path, port: int = DEFAULT_PORT, log=None, poll: float = POLL):
        self.state = State(root.resolve(), out.resolve(), Hub(), log or say)
        handler = type("ProjectHandler", (Handler,), {"state": self.state})
        self.http = ThreadingHTTPServer((HOST, port), handler)
        self.http.daemon_threads = True
        self.stop = threading.Event()
        self.poll = poll
        self.threads: list[threading.Thread] = []

    @property
    def port(self) -> int:
        return self.http.server_address[1]

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.port}/"

    def start(self, build_first: bool = True) -> None:
        before = snapshot(self.state.root, self.state.out)
        if build_first:
            ok = self.state.build_and_check(offline=False)
            if not ok:
                self.state.log_problems("The first build found problems:")
            elif self.state.problems:
                self.state.log_problems("uglyboard check found problems:")
        for target in (lambda: self.http.serve_forever(0.1), lambda: watch(self.state, self.stop, self.poll, before)):
            t = threading.Thread(target=target, daemon=True)
            t.start()
            self.threads.append(t)

    def close(self) -> None:
        self.stop.set()
        self.state.hub.close()
        if self.threads:  # shutdown() waits for serve_forever, so only after start()
            self.http.shutdown()
        self.http.server_close()


class PortsInUse(Exception):
    pass


def open_server(
    root: Path,
    out: Path,
    port: int | None = None,
    log=None,
    poll: float = POLL,
    first: int = DEFAULT_PORT,
    tries: int = PORT_TRIES,
) -> Server:
    """A Server on `port`, or with no port, on the first free one from `first`.

    A port is taken when binding it fails, so no other program can take it between a check and the bind. A port
    given on purpose is used or refused, never swapped for another."""
    if port is not None:
        return Server(root, out, port, log, poll)
    for candidate in range(first, first + tries):
        try:
            return Server(root, out, candidate, log, poll)
        except OSError as e:
            if e.errno != errno.EADDRINUSE:
                raise
    raise PortsInUse(f"Ports {first} to {first + tries - 1} are all in use. Pick a port with --port.")
