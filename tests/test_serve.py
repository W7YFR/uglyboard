import http.client
import json
import shutil
import socket
import threading
import time

import pytest
from conftest import EXAMPLE, EXAMPLE_PADS, fill_cache

from uglyboard import cli
from uglyboard.serve import SCRIPT_TAG, PortsInUse, Server, inject, open_server, resolve_inside, writable_target


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "vail-xiao"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    (root / ".secret").write_text("hidden")
    return root.resolve()


@pytest.fixture
def server(project, tmp_path, monkeypatch):
    # The check after each build runs in its own process. It reads stand-in footprints, never the network.
    fill_cache(tmp_path / "cache", EXAMPLE_PADS)
    monkeypatch.setenv("UGLYBOARD_CACHE", str(tmp_path / "cache"))
    logs: list[str] = []
    s = Server(project, project / "out", port=0, log=logs.append, poll=0.05)
    s.start()
    s.logs = logs
    yield s
    s.close()


def request(server, method, path, body=None, headers=None):
    """A raw request, so the path reaches the server exactly as written."""
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    h = {"Host": f"127.0.0.1:{server.port}"}
    if method == "PUT":
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in h.items():
        conn.putheader(k, v)
    data = body.encode() if isinstance(body, str) else body
    if data is not None:
        conn.putheader("Content-Length", str(len(data)))
    conn.endheaders(data)
    r = conn.getresponse()
    out = (r.status, r.getheader("Content-Type") or "", r.read().decode("utf-8", errors="replace"))
    conn.close()
    return out


# ---- paths ----------------------------------------------------------------- #


@pytest.mark.parametrize(
    "path",
    ["/../x", "/out/../../x", "/%2e%2e/x", "/.secret", "/.git/config", "/out/.x", "/a\\..\\b", "/a%00b"],
)
def test_paths_outside_or_hidden_are_refused(tmp_path, path):
    assert resolve_inside(tmp_path.resolve(), path) is None


def test_a_symbolic_link_out_of_the_project_is_refused(tmp_path):
    root = (tmp_path / "p").resolve()
    root.mkdir()
    (tmp_path / "outside.txt").write_text("x")
    (root / "link.txt").symlink_to(tmp_path / "outside.txt")
    assert resolve_inside(root, "/link.txt") is None


def test_paths_inside_resolve(tmp_path):
    root = tmp_path.resolve()
    assert resolve_inside(root, "/out/schematics.html") == root / "out" / "schematics.html"
    assert resolve_inside(root, "/") == root


@pytest.mark.parametrize(
    ("path", "ok"),
    [
        ("/layout.json", True),
        ("/build.json", True),
        ("/../layout.json", False),
        ("/../anything", False),
        ("/out/layout.json", False),
        ("/netlist.toml", False),
        ("/schematic.py", False),
        ("/%2e%2e/layout.json", False),
    ],
)
def test_only_the_data_files_are_writable(tmp_path, path, ok):
    assert (writable_target(tmp_path.resolve(), path) is not None) is ok


def test_inject_adds_the_script_once_before_the_body_ends():
    assert inject("<html><body>x</body></html>") == f"<html><body>x{SCRIPT_TAG}\n</body></html>"
    assert inject("<p>x</p>") == f"<p>x</p>\n{SCRIPT_TAG}\n"


# ---- the server ------------------------------------------------------------ #


def test_listens_on_loopback_only(server):
    assert server.http.server_address[0] == "127.0.0.1"


def test_unreachable_on_other_addresses(server):
    """Connecting to this machine on any address but loopback fails."""
    try:
        addresses = {a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except socket.gaierror:
        addresses = set()
    addresses -= {"127.0.0.1"}
    addresses = {a for a in addresses if not a.startswith("127.")}
    if not addresses:
        pytest.skip("this machine has no address but loopback")
    for address in addresses:
        with pytest.raises(OSError):
            socket.create_connection((address, server.port), timeout=1).close()


def test_the_index_sends_the_browser_to_the_schematics(server):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    conn.request("GET", "/")
    r = conn.getresponse()
    assert (r.status, r.getheader("Location")) == (302, "/out/schematics.html")


def test_pages_get_the_reload_script_and_the_files_do_not(server, project):
    status, kind, body = request(server, "GET", "/out/schematics.html")
    assert status == 200 and kind.startswith("text/html")
    assert SCRIPT_TAG in body
    assert SCRIPT_TAG not in (project / "out" / "schematics.html").read_text()
    status, kind, body = request(server, "GET", "/__uglyboard/reload.js")
    assert status == 200 and "EventSource" in body


def test_svg_and_markdown_are_served_as_they_are(server):
    status, kind, body = request(server, "GET", "/out/schematics/radio.svg")
    assert (status, kind) == (200, "image/svg+xml; charset=utf-8") and SCRIPT_TAG not in body
    status, kind, _ = request(server, "GET", "/out/netlist.md")
    assert (status, kind) == (200, "text/plain; charset=utf-8")


@pytest.mark.parametrize("path", ["/../vail-xiao/netlist.toml", "/%2e%2e/x", "/.secret", "/nope.html"])
def test_reading_outside_or_hidden_is_refused(server, path):
    assert request(server, "GET", path)[0] == 404


def test_another_host_name_is_refused(server):
    status, _, body = request(server, "GET", "/out/schematics.html", headers={"Host": "evil.example:80"})
    assert status == 403 and "127.0.0.1" in body


def test_writes_the_layout(server, project):
    status, _, _ = request(server, "PUT", "/layout.json", '{"boards": []}')
    assert status == 204
    assert json.loads((project / "layout.json").read_text()) == {"boards": []}


@pytest.mark.parametrize(
    "path", ["/../anything", "/../layout.json", "/%2e%2e/anything", "/netlist.toml", "/out/x.json"]
)
def test_writing_anything_else_is_refused(server, project, path):
    before = sorted(p.name for p in project.parent.rglob("*"))
    status, _, body = request(server, "PUT", path, "{}")
    assert status == 403 and "layout.json and build.json" in body
    assert sorted(p.name for p in project.parent.rglob("*")) == before


def test_a_write_from_another_site_is_refused(server, project):
    status, _, _ = request(server, "PUT", "/layout.json", "{}", headers={"Origin": "https://evil.example"})
    assert status == 403
    assert not (project / "layout.json").exists()


def test_a_write_must_be_json(server, project):
    assert request(server, "PUT", "/build.json", "not json")[0] == 400
    assert not (project / "build.json").exists()


@pytest.mark.parametrize("method", ["DELETE", "POST", "PATCH"])
def test_other_methods_are_refused(server, project, method):
    assert request(server, method, "/layout.json", "{}")[0] == 405
    assert not (project / "layout.json").exists()


@pytest.mark.parametrize(
    "headers",
    [
        {"Content-Type": "text/plain"},
        {"Content-Type": "application/x-www-form-urlencoded"},
        {"Content-Type": ""},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ],
)
def test_a_write_a_cross_site_page_could_send_is_refused(server, project, headers):
    assert request(server, "PUT", "/layout.json", "{}", headers=headers)[0] in (403, 415)
    assert not (project / "layout.json").exists()


def test_a_write_from_its_own_page(server, project):
    headers = {
        "Origin": f"http://127.0.0.1:{server.port}",
        "Sec-Fetch-Site": "same-origin",
        "Content-Type": "application/json; charset=utf-8",
    }
    assert request(server, "PUT", "/build.json", '{"done": []}', headers=headers)[0] == 204
    assert json.loads((project / "build.json").read_text()) == {"done": []}


def test_head_on_the_event_stream_does_not_hang(server):
    assert request(server, "HEAD", "/__uglyboard/events")[0] == 405
    assert request(server, "HEAD", "/out/schematics.html")[0] == 200


def test_the_page_list_escapes_names(server, project):
    (project / "out" / "schematics.html").unlink()
    (project / "out" / "a<b>.html").write_text("x")
    status, _, body = request(server, "GET", "/")
    assert status == 200
    assert "a&lt;b&gt;.html" in body and "<b>" not in body


# ---- live reload ------------------------------------------------------------- #


def events(server):
    """An open event stream, and a function that reads its next event: (name, data)."""
    sock = socket.create_connection(("127.0.0.1", server.port), timeout=5)
    sock.sendall(f"GET /__uglyboard/events HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\n\r\n".encode())
    stream = sock.makefile("rb")
    while stream.readline().strip():  # the headers
        pass

    def next_event():
        name = data = None
        while True:  # a socket timeout means no event came
            line = stream.readline().decode().rstrip("\n")
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
            elif line == "" and name:
                return name, data

    return sock, next_event


def test_an_edit_rebuilds_and_reloads_within_a_second(server, project):
    sock, next_event = events(server)
    try:
        time.sleep(0.2)
        netlist = project / "netlist.toml"
        start = time.monotonic()
        netlist.write_text(netlist.read_text().replace('notes = "short lead"', 'notes = "a short lead"', 1))
        assert next_event() == ("built", {"changed": ["netlist.toml"]})
        assert time.monotonic() - start < 1.0
        assert "a short lead" in (project / "out" / "netlist.md").read_text()
    finally:
        sock.close()


def test_a_broken_edit_shows_the_problems(server, project):
    sock, next_event = events(server)
    try:
        time.sleep(0.2)
        (project / "netlist.toml").write_text("[[parts]\n")
        name, problems = next_event()
        assert name == "problems" and problems["kind"] == "build"
        assert problems["lines"][0].startswith("netlist.toml:1: The file is not valid TOML")
        assert any("Could not rebuild" in line for line in server.logs)
    finally:
        sock.close()


def test_the_output_folder_and_hidden_files_do_not_trigger_a_rebuild(server, project):
    (project / "out" / "extra.txt").write_text("x")
    (project / ".hidden").write_text("x")
    time.sleep(0.4)
    assert not any("Rebuilt" in line for line in server.logs)


# ---- ports ------------------------------------------------------------------- #


def held_ports(count: int) -> tuple[int, list[socket.socket]]:
    """`count` ports in a row on 127.0.0.1, each held by a listening socket."""
    for _ in range(50):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        first = probe.getsockname()[1]
        probe.close()
        held = []
        try:
            for p in range(first, first + count):
                s = socket.socket()
                s.bind(("127.0.0.1", p))
                s.listen()
                held.append(s)
            return first, held
        except OSError:
            for s in held:
                s.close()
    pytest.skip("no free ports in a row")


def test_without_a_port_the_next_free_one_is_used(project):
    first, held = held_ports(1)
    try:
        server = open_server(project, project / "out", first=first, tries=5)
        try:
            assert server.port == first + 1
            assert server.url == f"http://127.0.0.1:{first + 1}/"
        finally:
            server.close()
    finally:
        held[0].close()


def test_every_port_in_the_range_taken(project):
    first, held = held_ports(3)
    try:
        with pytest.raises(PortsInUse, match=f"Ports {first} to {first + 2} are all in use. Pick a port with --port."):
            open_server(project, project / "out", first=first, tries=3)
    finally:
        for s in held:
            s.close()


def test_a_port_given_on_purpose_is_never_swapped(project, capsys):
    first, held = held_ports(1)
    try:
        with pytest.raises(OSError):
            open_server(project, project / "out", port=first, first=first, tries=5)
        assert cli.main(["serve", "--port", str(first), str(project)]) == 1
        assert f"Port {first} cannot be used" in capsys.readouterr().err
    finally:
        held[0].close()


def test_a_server_that_never_started_closes(project):
    server = Server(project, project / "out", port=0)
    done = threading.Event()
    threading.Thread(target=lambda: (server.close(), done.set()), daemon=True).start()
    assert done.wait(2)


def test_check_problems_show_after_a_good_build_and_clear(server, project):
    netlist = project / "netlist.toml"
    good = netlist.read_text()
    sock, next_event = events(server)
    try:
        time.sleep(0.2)
        netlist.write_text(good.replace('pins = ["J1.tip", "U1.D1"]', 'pins = ["J1.tip", "U1.D11"]'))
        assert next_event()[0] == "built"  # it builds, so each page reloads
    finally:
        sock.close()
    # The reloaded page asks again, and gets the check's problems.
    sock, next_event = events(server)
    try:
        name, problems = next_event()
        assert name == "problems" and problems["kind"] == "check"
        assert any("U1.D11 names pin D11, which part U1 does not have." in line for line in problems["lines"])
        assert any("uglyboard check found problems" in line for line in server.logs)
        netlist.write_text(good)
        assert next_event()[0] == "built"
    finally:
        sock.close()
    assert server.state.problems == []
    sock, next_event = events(server)
    sock.settimeout(0.5)
    try:
        with pytest.raises(TimeoutError):
            next_event()  # a clean save leaves nothing to show
    finally:
        sock.close()


def test_the_banner_names_what_found_the_problems(server):
    _, _, body = request(server, "GET", "/__uglyboard/reload.js")
    assert "uglyboard check found problems. The page shows the build anyway." in body
    assert "uglyboard could not rebuild. This page shows the last good build." in body


def test_the_banner_pushes_the_page_down_and_can_be_hidden(server):
    _, _, body = request(server, "GET", "/__uglyboard/reload.js")
    assert "insertBefore(banner, document.body.firstChild)" in body  # in the flow, at the top
    assert "top:0" not in body  # not pinned over the page
    assert 'button("Hide", hide)' in body
    assert "Show the problems (" in body


def test_a_footprint_missing_from_the_cache_says_how_to_get_it(server, project):
    netlist = project / "netlist.toml"
    netlist.write_text(netlist.read_text().replace('footprint = "buzzer-12mm"', 'footprint = "header-1x2"'))
    # Wait for the cache message itself: a rebuild can first see the file half written, and report that.
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not any("is not in the cache" in line for line in server.state.problems):
        time.sleep(0.05)
    assert server.state.kind == "check"
    assert any("is not in the cache" in line for line in server.state.problems), server.state.problems
    assert "Run uglyboard check once, or restart uglyboard serve" in server.state.problems[-1]


def test_the_index_lists_the_layout_page_too(server, project):
    (project / "out" / "layout.html").write_text("<p>layout</p>")
    status, _, body = request(server, "GET", "/")
    assert status == 200
    assert 'href="/out/layout.html"' in body and 'href="/out/schematics.html"' in body


def test_the_banner_gets_layout_problems_but_not_work_still_to_do(server, project):
    layout_json = {"version": 1, "boards": [{"id": "A", "preset": "proto-70x30"}],
                   "parts": {"R1a": {"board": "A", "at": [5, 5]}, "R1b": {"board": "A", "at": [5, 5]}}}  # fmt: skip
    (project / "layout.json").write_text(json.dumps(layout_json))
    expected = "R1a pin 1 and R1b pin 1 are both in this hole."
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not any(expected in line for line in server.state.problems):
        time.sleep(0.05)
    lines = server.state.problems
    assert any(expected in line for line in lines), lines
    assert not any("not placed" in line or "still to wire" in line for line in lines)
    # Only work still to do: nothing for the banner.
    layout_json["parts"] = {"R1a": {"board": "A", "at": [5, 5]}}
    (project / "layout.json").write_text(json.dumps(layout_json))
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and server.state.problems:
        time.sleep(0.05)
    assert server.state.problems == []


def test_an_edit_made_while_the_server_starts_is_rebuilt(project, monkeypatch):
    """The watch thread starts late on purpose, after the edit, so every run meets the race. The edit is still
    seen and rebuilt."""
    from uglyboard import serve

    late = serve.watch

    def slow_watch(*args):
        time.sleep(0.1)
        late(*args)

    monkeypatch.setattr(serve, "watch", slow_watch)
    netlist = project / "netlist.toml"
    for n in range(10):
        s = Server(project, project / "out", port=0, log=lambda line: None, poll=0.01)
        seen = threading.Event()
        s.state.rebuild = lambda changed, seen=seen: seen.set() if "netlist.toml" in changed else None
        s.start(build_first=False)
        try:
            netlist.write_text(netlist.read_text() + f"# edit {n}\n")
            assert seen.wait(3), f"run {n}: the edit made as the server started was never rebuilt"
        finally:
            s.close()
