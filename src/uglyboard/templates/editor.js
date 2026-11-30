// The layout editor. It edits layout.json and saves it through uglyboard serve. It runs no checks: the build does,
// and writes them to out/layout-report.json, which the editor reads after each build. The editor does draw a part
// where it would land, and the dashed lines from its pins to the pins they connect to, so both follow the pointer.
//
// Every hole is [col, row] in the top view, on a board, as in layout.json. Only the drawing mirrors the bottom view.
(() => {
  const E = JSON.parse(document.getElementById("editor-data").textContent);
  const $ = (id) => document.getElementById(id);
  const svg = $("board");

  const SCALE = 8; // px per mm, as in the built views
  const EDGE = 10; // mm around each board, for the hole names and parts that hang over the edge
  const TITLE = 6; // mm above each board for its title
  const GAP = 12; // mm between boards
  const TRAY = 8; // mm below a board, to the middle of its row of off-board parts, as render.py has it
  const SAVE_AFTER = 300; // ms after the last change
  const RETRY_AFTER = 5000; // ms after a save that failed
  const TIMEOUT = 10000; // ms a request may take
  const TOOLS = { select: "Select", wire: "Wire", solder: "Solder" };
  const KEYS = { v: "select", w: "wire", s: "solder" };
  const TURN_WORDS = ["", ", turned right", ", turned around", ", turned left"];
  const TURN_SAY = ["is the right way up", "is turned a quarter turn right", "is turned around", "is turned a quarter turn left"];
  const WIRE_WORDS = { bare: "bare wire", insulated: "insulated wire", jumper: "jumper", leg: "leg", bridge: "solder bridge" };

  // ---- state --------------------------------------------------------------- //

  let doc = null; // layout.json, as the editor holds it
  let broken = ""; // why layout.json cannot be edited, when it cannot
  let report = null; // out/layout-report.json from the last build
  let buildProblems = null; // lines from a build that failed, if the last one did
  let view = remembered("view", "top") === "bottom" ? "bottom" : "top";
  let tool = "select";
  let wireKind = "bare";
  // The dashed connections: all, those of the selected part (or the part in hand), or none. "part" is the old name.
  let lineMode = { part: "selected", selected: "selected", all: "all", none: "none" }[remembered("lines", "selected")] || "selected";
  // The order of the parts list: the next to place first, or by schematic sheet. Kept across visits, like the theme.
  let order = kept("order") === "sheet" ? "sheet" : "next";
  let sel = null; // {kind: "part", ref} | {kind: "trace", i} | {kind: "blob", i}
  let draft = null; // a wire being drawn: {type, board, points, part, pin, side} | solder: {kind: "solder", board, holes}
  let placing = null; // a part in hand, not placed yet: {ref, side, rotate, offboard, held}
  let drag = null; // something dragged on the board: {kind: "part" | "end" | "land" | "corner" | "pan", ...}
  let cursor = null; // the hole at the cursor: [board, col, row]
  let keyboard = false; // the cursor moved by the keys, so it shows
  let lastPlaced = null; // the part placed last, whose connections show
  const hidden = new Set(); // parts not drawn
  let box = null; // the part of the drawing on screen: {x, y, w, h} in drawing px
  let fitted = false;
  let space = false;
  let undo = [];
  let redo = [];
  let saveTimer = null;
  let retryTimer = null;
  let unsaved = false; // a save failed, and the change is only in the editor
  let saving_ = false;
  // layout.json as the editor last read or wrote it: the server's ETag for it, and its text. The server writes only
  // while the file still has this tag, so the editor never writes over a change it has not seen.
  let tag = null;
  let lastText = null;
  // Each load from disk starts a new generation. A save made for an older one is dropped.
  let generation = 0;
  // Reads and writes of layout.json run one at a time, in order.
  let queue = Promise.resolve();
  const inTurn = (job) => (queue = queue.then(job).catch((e) => say(`The editor stopped on an error: ${e.message}`, true)));

  function remembered(name, fallback) {
    try {
      return sessionStorage.getItem("uglyboard.editor " + name) || fallback;
    } catch {
      return fallback;
    }
  }
  function kept(name) {
    try {
      return localStorage.getItem("uglyboard.editor " + name);
    } catch {
      return null;
    }
  }
  function keep(name, value) {
    try {
      localStorage.setItem("uglyboard.editor " + name, value);
    } catch {
      // The editor works the same without it.
    }
  }
  function remember(name, value) {
    try {
      sessionStorage.setItem("uglyboard.editor " + name, value);
    } catch {
      // The editor works the same without it.
    }
  }

  // Whether layout.json holds the last change: "Saving…", "Saved" or "Not saved".
  function saving(text) {
    $("save-state").textContent = text;
  }

  // The result of the last action, or a warning.
  function say(text, warn = false) {
    $("status").textContent = text;
    $("status").className = warn ? "warn" : "";
  }

  // ---- reading layout.json and the report ------------------------------------ //

  // A request that gives up after TIMEOUT, so one that hangs never holds up the saves behind it.
  async function timed(url, options = {}) {
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), TIMEOUT);
    try {
      return await fetch(url, { cache: "no-store", ...options, signal: stop.signal });
    } catch (e) {
      throw new Error(e && e.name === "AbortError" ? "The server took too long to answer" : (e && e.message) || "The server did not answer");
    } finally {
      clearTimeout(timer);
    }
  }

  async function fetchText(url) {
    const r = await timed(url);
    if (r.status === 404) return null;
    if (!r.ok) throw new Error(`${url} answered ${r.status}`);
    return r.text();
  }

  // layout.json on disk: {text, tag}. The text is null when there is no file.
  async function getLayout() {
    const r = await timed(E.layout);
    const got = { tag: r.headers.get("ETag"), text: null };
    if (r.status === 404) return got;
    if (!r.ok) throw new Error(`layout.json answered ${r.status}`);
    got.text = await r.text();
    return got;
  }

  // Read layout.json from disk. `first` is the first read, when the page opens. After that, a file with the tag the
  // editor knows is the file it last read or wrote, so the editor keeps its own copy and any change not saved yet.
  async function readLayout(first) {
    let got;
    try {
      got = await getLayout();
    } catch (e) {
      say(`The editor could not read layout.json. ${e.message}.`, true);
      return;
    }
    if (!first && got.tag && got.tag === tag) return;
    load(got, first);
  }

  // Take layout.json from disk. Anything the editor has not saved is dropped: the file on disk wins.
  function load(got, first, dropped = false) {
    generation++;
    clearTimeout(saveTimer);
    saveTimer = null;
    clearTimeout(retryTimer);
    retryTimer = null;
    unsaved = false;
    drag = null;
    tag = got.tag;
    lastText = got.text;
    const had = doc !== null || broken;
    if (!first) {
      undo = [];
      redo = [];
      sel = null;
      draft = null;
      placing = null;
    }
    saving("");
    buttons();
    if (got.text === null) {
      doc = null;
      broken = "";
      showStart(true);
      return;
    }
    showStart(false);
    let data;
    try {
      data = JSON.parse(got.text);
    } catch (e) {
      return refuse(`layout.json is not valid JSON. ${e.message}.`);
    }
    const wrong = shapeProblem(data);
    if (wrong) return refuse(wrong);
    broken = "";
    doc = normal(data);
    if (dropped) say("Your last change was not saved. layout.json changed on disk, so the editor loaded the file from disk. Undo starts again from here.", true);
    else if (!first && had) say("layout.json changed outside the editor, so the editor loaded it. Undo starts again from here.", true);
  }

  // A layout.json the editor cannot change safely: it says why, and edits nothing until the file is fixed.
  function refuse(why) {
    doc = null;
    broken = `${why} The editor changes nothing until the file is fixed. Fix it in a text editor, and the editor loads it again.`;
    say(broken, true);
  }

  // What is wrong with the shape of layout.json, in words, or "" when the editor can change it.
  function shapeProblem(data) {
    if (typeof data !== "object" || data === null || Array.isArray(data)) {
      return 'layout.json must hold one object in braces, as {"version": 1, "boards": [...]}.';
    }
    for (const key of ["boards", "traces", "blobs"]) {
      if (key in data && !Array.isArray(data[key])) return `In layout.json, ${key} must be a list in square brackets.`;
      for (const [i, x] of (data[key] || []).entries()) {
        if (typeof x !== "object" || x === null || Array.isArray(x)) return `In layout.json, ${key} entry ${i + 1} must be an object in braces.`;
      }
    }
    if ("parts" in data && (typeof data.parts !== "object" || data.parts === null || Array.isArray(data.parts))) {
      return 'In layout.json, parts must be an object in braces, as {"U1": {"board": "A", "at": [3, 2]}}.';
    }
    for (const [ref, x] of Object.entries(data.parts || {})) {
      if (typeof x !== "object" || x === null || Array.isArray(x)) return `In layout.json, part ${ref} must be an object in braces.`;
    }
    return "";
  }

  async function readReport() {
    if (!E.report) {
      $("waiting").hidden = false;
      $("waiting").textContent = "The project's out folder is outside the project, so the editor cannot read the build.";
      return;
    }
    try {
      const text = await fetchText(E.report);
      report = text === null ? null : JSON.parse(text);
    } catch {
      report = null;
    }
  }

  async function refresh(first) {
    await readLayout(first);
    await readReport();
    if (unsaved && doc) scheduleSave(); // a save that failed: try again now the server answers
    draw();
  }

  // A layout.json of the right shape, with its lists in place, so the editor can add to them.
  function normal(data) {
    data.version ??= 1;
    data.boards ??= [];
    data.parts ??= {};
    data.traces ??= [];
    data.blobs ??= [];
    return data;
  }

  // ---- saving ------------------------------------------------------------------ //

  // layout.json as people read it: one line for a short entry and for a list of holes.
  function format(value, indent = "") {
    const inline = (v) => {
      if (Array.isArray(v)) return "[" + v.map(inline).join(", ") + "]";
      if (v && typeof v === "object") return "{" + Object.entries(v).map(([k, x]) => JSON.stringify(k) + ": " + inline(x)).join(", ") + "}";
      return JSON.stringify(v);
    };
    const flat = (v) => !v || typeof v !== "object" || (Array.isArray(v) && v.every(flat));
    if (flat(value)) return inline(value);
    const inner = indent + "  ";
    if (indent && !Array.isArray(value) && Object.values(value).every(flat) && inline(value).length <= 100) return inline(value);
    if (Array.isArray(value)) return "[\n" + value.map((v) => inner + format(v, inner)).join(",\n") + "\n" + indent + "]";
    const rows = Object.entries(value).map(([k, v]) => inner + JSON.stringify(k) + ": " + format(v, inner));
    return "{\n" + rows.join(",\n") + "\n" + indent + "}";
  }

  function scheduleSave() {
    clearTimeout(saveTimer);
    const gen = generation;
    saveTimer = setTimeout(() => {
      saveTimer = null;
      // A load from disk may run first. Then this change belongs to a file that is gone, and is dropped.
      inTurn(() => (gen === generation ? save() : false));
    }, SAVE_AFTER);
  }

  function notSaved(why) {
    unsaved = true;
    saving("Not saved");
    say(`The editor could not save layout.json. ${why} It tries again in a few seconds.`, true);
    clearTimeout(retryTimer);
    retryTimer = setTimeout(() => {
      retryTimer = null;
      if (unsaved) scheduleSave();
    }, RETRY_AFTER);
  }

  // Save layout.json. Returns whether it wrote the file.
  async function save() {
    if (!doc) return false;
    const text = format(doc) + "\n";
    if (text === lastText) {
      unsaved = false;
      return false;
    }
    saving("Saving…");
    saving_ = true;
    const headers = { "Content-Type": "application/json" };
    if (tag) headers["If-Match"] = tag;
    let r;
    try {
      r = await timed(E.layout, { method: "PUT", headers, body: text });
    } catch (e) {
      saving_ = false;
      notSaved(`${e.message}.`);
      return false;
    }
    saving_ = false;
    if (r.status === 412) {
      // layout.json changed on disk after the editor read it. The file on disk wins. Until the editor has it, the
      // change is still not saved.
      unsaved = true;
      saving("Not saved");
      let got;
      try {
        got = await getLayout();
      } catch (e) {
        say(`Your last change was not saved. layout.json changed on disk, and the editor could not read it again. ${e.message}.`, true);
        return false;
      }
      load(got, false, true);
      await readReport();
      draw();
      return false;
    }
    if (!r.ok) {
      const why = ((await r.text()) || "").trim() || `The server answered ${r.status}.`;
      notSaved(why);
      return false;
    }
    tag = r.headers.get("ETag");
    lastText = text;
    unsaved = false;
    clearTimeout(retryTimer);
    saving("Saved");
    return true;
  }

  // Every change goes through here, so Undo can take it back.
  function change(what, mutate) {
    if (!doc) return false;
    const before = JSON.stringify(doc);
    mutate();
    if (JSON.stringify(doc) === before) return false;
    undo.push(before);
    if (undo.length > 200) undo.shift();
    redo = [];
    scheduleSave();
    if (what) say(what);
    buttons();
    draw();
    return true;
  }

  function step(from, to, word) {
    if (!doc || !from.length) return;
    to.push(JSON.stringify(doc));
    doc = JSON.parse(from.pop());
    // The selection is held by place in a list, which Undo can change. Clear it, so Delete never removes another wire.
    sel = null;
    scheduleSave();
    say(word);
    buttons();
    draw();
  }

  // ---- the boards on screen ------------------------------------------------------- //

  // How far each board's view is turned: quarter turns clockwise on screen, 0 to 3. Only the view turns. layout.json
  // and the hole names stay as they are. The browser keeps each board's turn, like the theme.
  const turns = {};
  function turnOf(id) {
    if (!(id in turns)) {
      const k = Number(kept("turn " + id));
      turns[id] = [1, 2, 3].includes(k) ? k : 0;
    }
    return turns[id];
  }

  // The boards the editor can draw: in layout.json, and built, so the report has their holes. Each has its turn, and
  // its width and height as it shows on screen (sw, sh), in mm.
  function boards() {
    if (!doc || !report || !report.boards) return [];
    const out = [];
    let x = EDGE;
    for (const spec of doc.boards) {
      const b = spec && report.boards[spec.id];
      if (!b) continue;
      const turn = turnOf(spec.id);
      const [sw, sh] = turn % 2 ? [b.height, b.width] : [b.width, b.height];
      out.push({ id: spec.id, ...b, x, turn, sw, sh });
      x += sw + GAP;
    }
    return out;
  }
  const boardById = (id) => boards().find((b) => b.id === id);

  // mm on a board, top view, to px in the drawing, in this view. The bottom view mirrors the board first, then the
  // board's turn turns it on screen. So turning and flipping in any order give the same picture.
  function px(b, x, y) {
    if (view === "bottom") x = b.width - x;
    const [u, v] = [[x, y], [b.height - y, x], [b.width - x, b.height - y], [y, b.width - x]][b.turn || 0];
    return [(b.x + u) * SCALE, (EDGE + TITLE + v) * SCALE];
  }
  // px in the drawing to mm on board b, top view: px the other way.
  function mm(b, X, Y) {
    const u = X / SCALE - b.x;
    const v = Y / SCALE - EDGE - TITLE;
    let [x, y] = [[u, v], [v, b.height - u], [b.width - u, b.height - v], [b.width - v, u]][b.turn || 0];
    if (view === "bottom") x = b.width - x;
    return [x, y];
  }
  // A step on screen, as [dx, dy] in holes, to the step in columns and rows on board b.
  function boardStep(b, dx, dy) {
    let [dc, dr] = [[dx, dy], [dy, -dx], [-dx, -dy], [-dy, dx]][(b && b.turn) || 0];
    if (view === "bottom") dc = -dc;
    return [dc, dr];
  }
  const holeMm = (b, c, r) => [b.first_hole[0] + c * b.pitch, b.first_hole[1] + r * b.pitch];
  const holePx = (b, c, r) => px(b, ...holeMm(b, c, r));

  // The hole nearest a point in the drawing, on the board under it: [board id, col, row], or null.
  function holeAt(X, Y) {
    for (const b of boards()) {
      const [x, y] = mm(b, X, Y);
      if (x < -2 || y < -2 || x > b.width + 2 || y > b.height + 2) continue;
      const c = Math.min(b.cols - 1, Math.max(0, Math.round((x - b.first_hole[0]) / b.pitch)));
      const r = Math.min(b.rows - 1, Math.max(0, Math.round((y - b.first_hole[1]) / b.pitch)));
      return [b.id, c, r];
    }
    return null;
  }

  // A point on screen in the drawing's px.
  function point(e) {
    const p = svg.createSVGPoint();
    p.x = e.clientX;
    p.y = e.clientY;
    const ctm = svg.getScreenCTM();
    if (!ctm) return [0, 0];
    const q = p.matrixTransform(ctm.inverse());
    return [q.x, q.y];
  }

  // Drawing px per screen px, so marks and reaches keep their size on screen at any zoom.
  function unit() {
    const w = svg.clientWidth || 0;
    return box && w ? box.w / w : 1;
  }

  // ---- parts -------------------------------------------------------------------- //

  const entry = (boardId, ref) => report && report.catalog && report.catalog[boardId] && report.catalog[boardId][ref];
  const refs = () => {
    const first = report && report.catalog && Object.values(report.catalog)[0];
    return first ? Object.keys(first) : [];
  };
  const firstEntry = (ref) => entry(doc && doc.boards[0] && doc.boards[0].id, ref) || {};
  const isHole = (h) => Array.isArray(h) && h.length === 2 && Number.isInteger(h[0]) && Number.isInteger(h[1]);
  const same = (a, b) => a && b && a[0] === b[0] && a[1] === b[1];
  const fmt = (n) => (Math.abs(n - Math.round(n)) < 0.05 ? n.toFixed(0) : n.toFixed(1));

  // A placed part, from the catalog: {board, side, offboard, pins: [{pin, hole, net}], outline, marks, words, problem}.
  // The outline is {circle: [x, y, r]} or {points: [[x, y], ...]}, mm, top view, on the board.
  function shape(ref, spec = doc.parts[ref]) {
    if (!spec || !isHole(spec.at)) return null;
    const b = boardById(spec.board);
    const e = b && entry(b.id, ref);
    if (!e) return null;
    const side = spec.side || "top";
    const offboard = spec.offboard ?? e.offboard;
    const [ac, ar] = spec.at;
    const [ax, ay] = holeMm(b, ac, ar);
    const moved = (o) => o && (o.circle ? { circle: [ax + o.circle[0], ay + o.circle[1], o.circle[2]] } : { points: o.points.map(([x, y]) => [ax + x, ay + y]) });
    const out = { board: b, side, offboard, entry: e, pins: [], outline: null, marks: [], words: "", problem: "" };
    if (!offboard && e.axial && isHole(spec.to)) return Object.assign(out, axialShape(e, b, spec, ax, ay));
    const poses = offboard ? e.offboard_poses : e.poses;
    const p = poses && poses[`${side} ${spec.rotate || 0}`];
    if (!p) return null;
    const lands = (offboard && spec.lands) || {};
    out.pins = p.pins.map(([pin, dc, dr]) => ({ pin, hole: isHole(lands[pin]) ? lands[pin] : [ac + dc, ar + dr], net: e.nets[pin] }));
    if (!offboard) {
      out.outline = moved(p.shape);
      out.marks = (p.marks || []).map((m) => m.map(([x, y]) => [ax + x, ay + y]));
    }
    return out;
  }

  // An axial part with both ends given: standing when its pins are next to each other, else flat between them.
  function axialShape(e, b, spec, ax, ay) {
    const a = e.axial;
    const [one, two] = a.pins;
    const d = [spec.to[0] - spec.at[0], spec.to[1] - spec.at[1]];
    const pins = [
      { pin: one, hole: spec.at, net: e.nets[one] },
      { pin: two, hole: spec.to, net: e.nets[two] },
    ];
    const apart = Math.hypot(...d);
    if (!apart) return { pins, outline: null, marks: [], words: "", problem: `Pin ${one} and pin ${two} are in the same hole.` };
    if (Math.max(Math.abs(d[0]), Math.abs(d[1])) === 1) {
      const up = spec.stand || one;
      const [cx, cy] = up === two ? holeMm(b, ...spec.to) : [ax, ay];
      return { pins, outline: { circle: [cx, cy, a.diameter / 2] }, marks: [], words: `standing on pin ${up}`, problem: "" };
    }
    const [ux, uy] = [d[0] / apart, d[1] / apart];
    const [mx, my] = [ax + (d[0] * b.pitch) / 2, ay + (d[1] * b.pitch) / 2];
    const along = (t, n) => [mx + t * ux - n * uy, my + t * uy + n * ux];
    const [l, w] = [a.length / 2, a.diameter / 2];
    const outline = { points: [along(-l, -w), along(l, -w), along(l, w), along(-l, w)] };
    // The footprint's own marks, as a diode's band, from the pose that lies flat to the right.
    const flat = e.poses && e.poses["top 0"];
    const k = flat ? flat.pins[1][1] * b.pitch : 0;
    const marks = ((flat && flat.marks) || []).map((m) => m.map(([x, y]) => along(x - k / 2, y)));
    const short = apart * b.pitch < a.span - 1e-6;
    const problem = short ? `The leads are ${fmt(apart)} holes apart. Lay it flat ${a.flat} holes or more apart, or stand it up 1 hole apart.` : "";
    return { pins, outline, marks, words: `flat, ${fmt(apart)} holes`, problem };
  }

  // Whether a point, mm on a board, is on a part's body.
  function onOutline(o, x, y) {
    if (!o) return false;
    if (o.circle) return Math.hypot(x - o.circle[0], y - o.circle[1]) <= o.circle[2];
    const pts = o.points;
    let sign = 0;
    for (let i = 0; i < pts.length; i++) {
      const [ax, ay] = pts[i];
      const [bx, by] = pts[(i + 1) % pts.length];
      const c = (bx - ax) * (y - ay) - (by - ay) * (x - ax);
      if (Math.abs(c) < 1e-9) continue;
      if (sign && Math.sign(c) !== sign) return false;
      sign = Math.sign(c);
    }
    return true;
  }

  // Every placed pin: [{ref, pin, net, hole, board, offboard, side}].
  function placedPins() {
    const out = [];
    for (const ref of Object.keys(doc ? doc.parts : {})) {
      const s = shape(ref);
      if (!s) continue;
      for (const q of s.pins) out.push({ ref, pin: q.pin, net: q.net, hole: q.hole, board: s.board.id, offboard: s.offboard, side: s.side });
    }
    return out;
  }
  function pinsAt() {
    const out = {};
    for (const p of placedPins()) (out[[p.board, ...p.hole].join()] ||= []).push(p);
    return out;
  }

  // How many connections each part has to the placed parts: pins of the part on a net that a placed pin is on.
  function linksToPlaced() {
    const nets = new Set(placedPins().filter((p) => p.net).map((p) => p.net));
    const out = {};
    for (const ref of refs()) {
      const e = firstEntry(ref);
      out[ref] = Object.values(e.nets || {}).filter((n) => n && nets.has(n)).length;
    }
    return out;
  }

  // The parts not placed that share a net with `ref`, most connections first: [[ref, connections], ...].
  function linksTo(ref) {
    const mine = new Set(Object.values(firstEntry(ref).nets || {}).filter(Boolean));
    return notPlaced()
      .map((r) => [r, Object.values(firstEntry(r).nets || {}).filter((n) => n && mine.has(n)).length])
      .filter(([, n]) => n)
      .sort((a, b) => b[1] - a[1]);
  }

  // ---- the dashed connections --------------------------------------------------------- //

  // The connections still to wire, each {a: {ref, pin, hole, board}, b: {...}, live}. From the last build, with each
  // end where its pin is now. A part the build has not seen where it is now, and a part in hand, get lines worked
  // out here: from each pin to the nearest placed pin on its net. Those are drawn as the part moves.
  function connections() {
    if (!doc || !report) return [];
    const pins = placedPins();
    const where = {};
    for (const p of pins) where[`${p.ref}.${p.pin}`] = p;
    const moved = new Set();
    for (const ref of Object.keys(doc.parts)) {
      const built = report.parts && report.parts[ref];
      const s = shape(ref);
      if (!s) continue;
      const now = s.pins.map((q) => q.hole.join()).join(" ");
      if (!built || built.board !== s.board.id || built.pins.map((q) => q.hole.join()).join(" ") !== now) moved.add(ref);
    }
    const out = [];
    for (const r of report.ratsnest || []) {
      const a = where[r.from_pin];
      const b = where[r.to_pin];
      if (!a || !b || moved.has(a.ref) || moved.has(b.ref)) continue;
      out.push({ a, b, net: r.net });
    }
    const held = placing && cursor ? heldPins() : [];
    for (const ref of moved) out.push(...nearest(pins.filter((p) => p.ref === ref), pins));
    if (held.length) out.push(...nearest(held, pins));
    // Two parts that both moved each draw a line to the other. One is enough.
    const seen = new Set();
    return out.filter((c) => {
      const key = [c.net, ...[c.a.ref, c.b.ref].sort()].join(" ");
      const sameParts = c.a.ref !== c.b.ref && seen.has(key);
      seen.add(key);
      return !sameParts || !c.live;
    });
  }

  // For each net of these pins, one line from the nearest of them to the nearest pin of another part on the net,
  // on its board. Its other pins on that net join the nearest of its own pins already joined.
  function nearest(from, pins) {
    const out = [];
    const dist = (a, b) => Math.hypot(b.hole[0] - a.hole[0], b.hole[1] - a.hole[1]);
    const nets = [...new Set(from.filter((a) => a.net).map((a) => a.net))];
    for (const net of nets) {
      const mine = from.filter((a) => a.net === net);
      let best = null;
      for (const a of mine) {
        for (const b of pins) {
          if (b.ref === a.ref || b.net !== net || b.board !== a.board) continue;
          if (!best || dist(a, b) < best.d) best = { d: dist(a, b), a, b };
        }
      }
      if (!best) continue;
      out.push({ a: best.a, b: best.b, net, live: true });
      const joined = [best.a];
      for (const a of mine.filter((x) => x !== best.a)) {
        const to = joined.reduce((m, j) => (dist(a, j) < dist(a, m) ? j : m));
        out.push({ a, b: to, net, live: true });
        joined.push(a);
      }
    }
    return out;
  }

  // The pins of the part in hand, at the cursor.
  function heldPins() {
    const s = placing && cursor && shape(placing.ref, heldSpec());
    return s ? s.pins.map((q) => ({ ref: placing.ref, pin: q.pin, net: q.net, hole: q.hole, board: s.board.id })) : [];
  }
  const heldSpec = () => ({ board: cursor[0], at: [cursor[1], cursor[2]], side: placing.side, rotate: placing.rotate, offboard: placing.offboard });

  // The parts whose connections show: the part in hand, the part selected and the part placed last.
  function focus() {
    const out = new Set();
    if (placing) out.add(placing.ref);
    if (drag && drag.ref) out.add(drag.ref);
    if (sel && sel.kind === "part") out.add(sel.ref);
    if (lastPlaced && doc && doc.parts[lastPlaced]) out.add(lastPlaced);
    return out;
  }

  function shownConnections() {
    if (lineMode === "none") return [];
    const all = connections();
    if (lineMode === "all") return all;
    const f = focus();
    return all.filter((c) => f.has(c.a.ref) || f.has(c.b.ref));
  }

  // An axial part's pose as a verb: "stands on pin 1", or "lies flat, 6 holes apart".
  const poseWords = (words) => (words.startsWith("standing") ? `stands on pin ${words.split(" ").pop()}` : `lies ${words} apart`);

  // "to U1 pin D2, to R1b pin 1" for a part's connections. One between two of its own pins is "from pin 2 to pin 4".
  function toWords(ref, list) {
    return list
      .map((c) => (c.a.ref === ref && c.b.ref === ref ? `from pin ${c.a.pin} to pin ${c.b.pin}` : `to ${(c.a.ref === ref ? c.b : c.a).ref} pin ${(c.a.ref === ref ? c.b : c.a).pin}`))
      .join(", ");
  }

  // ---- traces and blobs ------------------------------------------------------------ //

  // A trace's side when layout.json does not say, as the build reads it.
  function traceSide(t) {
    if (t.side) return t.side;
    if (t.type === "jumper") return "top";
    if (t.type === "leg") {
      const p = doc.parts[t.part];
      return p && (p.side || "top") === "bottom" ? "top" : "bottom";
    }
    return "bottom";
  }

  // A wire's color, as its CSS class. It comes from here only, so a color per net or per wire can be added in one
  // place. render.py has the same function, wire_class, for the built views.
  function wireClass(t) {
    return t.type;
  }

  // How far a point is from a segment, in the same units.
  function toSegment(a, b, p) {
    const dx = b[0] - a[0];
    const dy = b[1] - a[1];
    const t = dx || dy ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy))) : 0;
    return Math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1]);
  }

  // The wires and solder at a hole, in words: "A bare wire on the bottom".
  function wiresAt(node) {
    const [id, c, r] = node;
    const out = [];
    for (const t of doc.traces) {
      if (t.board !== id || !Array.isArray(t.path) || !t.path.every(isHole)) continue;
      if (t.path.slice(1).some((h, k) => toSegment(t.path[k], h, [c, r]) < 0.35)) {
        const w = WIRE_WORDS[t.type] || t.type;
        out.push(`${/^[aeiou]/.test(w) ? "An" : "A"} ${w} on the ${traceSide(t)}`);
      }
    }
    for (const b of doc.blobs) {
      if (b.board === id && Array.isArray(b.holes) && b.holes.some((h) => same(h, [c, r]))) out.push(`Solder on the ${b.side || "bottom"}`);
    }
    return out;
  }

  // ---- drawing --------------------------------------------------------------------- //

  const f = (v) => v.toFixed(1);
  // Every value from disk that goes into markup goes through here.
  const escape = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  function chip(x, y, text, kind = "chip", anchor = "middle") {
    const w = text.length * 6.8 + 10;
    const left = anchor === "middle" ? x - w / 2 : anchor === "end" ? x - w : x;
    return `<rect class="${kind}" x="${f(left)}" y="${f(y - 8)}" width="${f(w)}" height="16" rx="4"/>` +
      `<text class="${kind}-t" x="${f(left + w / 2)}" y="${f(y + 4)}" text-anchor="middle">${escape(text)}</text>`;
  }

  function label(x, y, anchor, text) {
    const at = `x="${f(x)}" y="${f(y)}" text-anchor="${anchor}"`;
    return `<text class="lab-o" ${at}>${escape(text)}</text><text class="lab" ${at}>${escape(text)}</text>`;
  }

  function line(a, b, cls) {
    return `<line class="${cls}" x1="${f(a[0])}" y1="${f(a[1])}" x2="${f(b[0])}" y2="${f(b[1])}"/>`;
  }

  function outlineSvg(b, o, cls) {
    if (o.circle) {
      const [x, y] = px(b, o.circle[0], o.circle[1]);
      return `<circle class="${cls}" cx="${f(x)}" cy="${f(y)}" r="${f(o.circle[2] * SCALE)}"/>`;
    }
    return `<polygon class="${cls}" points="${o.points.map(([x, y]) => px(b, x, y).map(f).join(",")).join(" ")}"/>`;
  }

  function drawBoard(b, out) {
    const [bx, by] = [b.x * SCALE, (EDGE + TITLE) * SCALE];
    const side = (view === "top" ? "top" : "bottom, mirrored") + TURN_WORDS[b.turn];
    out.push(`<text class="title" x="${f(bx)}" y="${f(by - 2 * SCALE)}">Board ${escape(b.id)} · ${escape(b.name)} · ${side}</text>`);
    out.push(`<rect class="pcb" x="${f(bx)}" y="${f(by)}" width="${f(b.sw * SCALE)}" height="${f(b.sh * SCALE)}" rx="${1.5 * SCALE}"/>`);
    const copper = b.copper === "both" || b.copper === view;
    for (const g of b.groups) {
      out.push(`<polyline class="strip" points="${g.map((h) => holePx(b, ...h).map(f).join(",")).join(" ")}"/>`);
    }
    const pr = (b.pad / 2) * SCALE;
    const hr = (b.hole / 2) * SCALE;
    for (let r = 0; r < b.rows; r++) {
      for (let c = 0; c < b.cols; c++) {
        const [x, y] = holePx(b, c, r);
        if (copper) out.push(`<circle class="pad" cx="${f(x)}" cy="${f(y)}" r="${f(pr)}"/>`);
        out.push(`<circle class="hole" cx="${f(x)}" cy="${f(y)}" r="${f(hr)}"/>`);
      }
    }
    for (const [mx, my, d] of b.mounting_holes) {
      const [x, y] = px(b, mx, my);
      out.push(`<circle class="mount" cx="${f(x)}" cy="${f(y)}" r="${f((d / 2) * SCALE)}"/>`);
    }
    // A label outside the hole at mm (x, y), on the side the board edge (nx, ny) faces on screen. The text stays
    // upright at every turn.
    const edge = (x, y, nx, ny, text) => {
      const [X, Y] = px(b, x, y);
      const [X2, Y2] = px(b, x + nx, y + ny);
      if (Math.abs(X2 - X) > Math.abs(Y2 - Y)) {
        const out = X2 < X ? -1 : 1;
        return label(X + out * 0.6 * b.pitch * SCALE, Y + 3.5, out < 0 ? "end" : "start", text);
      }
      return label(X, Y2 < Y ? Y - 0.75 * b.pitch * SCALE : Y + 0.75 * b.pitch * SCALE + 6, "middle", text);
    };
    for (let c = 0; c < b.cols; c++) {
      const [x, y] = holeMm(b, c, 0);
      out.push(edge(x, y, 0, -1, b.col_labels[c]), edge(x, holeMm(b, c, b.rows - 1)[1], 0, 1, b.col_labels[c]));
    }
    for (let r = 0; r < b.rows; r++) {
      const [x, y] = holeMm(b, 0, r);
      out.push(edge(x, y, -1, 0, b.row_labels[r]), edge(holeMm(b, b.cols - 1, r)[0], y, 1, 0, b.row_labels[r]));
    }
  }

  // Where each off-board part's box sits, in a row below its board and below any body that hangs off it: its
  // middle, mm, top view. As render.py's tray.
  function tray(b) {
    const out = {};
    const shapes = Object.keys(doc.parts).sort().map((ref) => [ref, shape(ref)]).filter(([, s]) => s && s.board.id === b.id);
    let low = b.height;
    for (const [, s] of shapes) {
      const o = s.outline;
      if (o) low = Math.max(low, o.circle ? o.circle[1] + o.circle[2] : Math.max(...o.points.map((p) => p[1])));
    }
    let x = b.first_hole[0];
    for (const [ref, s] of shapes) {
      if (!s.offboard) continue;
      const w = (ref.length * 6.8 + 14) / SCALE;
      out[ref] = [x + w / 2, low + TRAY];
      x += w + 2;
    }
    return out;
  }

  function drawPart(ref, spec, out, names, cls = "", trays = {}) {
    const s = shape(ref, spec);
    if (!s) return;
    const b = s.board;
    const hr = (b.hole / 2) * SCALE;
    const g = [];
    if (s.offboard) {
      // Off the board: a box in the row below it, a flying lead to each hole a pin lands at, and a tag on the hole.
      const spot = trays[ref] || [b.first_hole[0], b.height + TRAY];
      const [bx, by] = px(b, ...spot);
      const middle = px(b, b.width / 2, b.height / 2)[0];
      const stepPx = 0.5 * b.pitch * SCALE;
      for (const q of s.pins) {
        const [x, y] = holePx(b, ...q.hole);
        g.push(line([bx, by], [x, y], "fly"));
        const left = x < middle;
        names.push(chip(left ? x + stepPx : x - stepPx, y - stepPx, s.pins.length === 1 ? ref : `${ref} ${q.pin}`, "offb", left ? "start" : "end"));
      }
      names.push(chip(bx, by, ref, "offb"));
    } else {
      const here = s.side === view;
      if (s.outline) {
        const kind = here ? "body" : "ghost";
        g.push(outlineSvg(b, s.outline, `${kind}-o`) + outlineSvg(b, s.outline, kind));
        if (here) for (const m of s.marks) g.push(`<polyline class="mark" points="${m.map(([x, y]) => px(b, x, y).map(f).join(",")).join(" ")}"/>`);
      }
      s.pins.forEach((q, i) => {
        const [x, y] = holePx(b, ...q.hole);
        if (q.pin === "1" || (i === 0 && !s.pins.some((p) => p.pin === "1"))) {
          const w = hr * 1.8;
          g.push(`<rect class="pin1" x="${f(x - w / 2)}" y="${f(y - w / 2)}" width="${f(w)}" height="${f(w)}"/>`);
        } else {
          g.push(`<circle class="lead" cx="${f(x)}" cy="${f(y)}" r="${f(hr * 0.9)}"/>`);
        }
      });
      if (here && s.outline) {
        // The name in the middle of the body, or above a body too small to hold it, so its marks still show.
        const o = s.outline;
        const pts = (o.circle ? [[o.circle[0] - o.circle[2], o.circle[1] - o.circle[2]], [o.circle[0] + o.circle[2], o.circle[1] + o.circle[2]]] : o.points).map(([x, y]) => px(b, x, y));
        const xs = pts.map((p) => p[0]);
        const ys = pts.map((p) => p[1]);
        const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
        const small = y1 - y0 < 28 || x1 - x0 < ref.length * 6.8 + 16;
        names.push(chip((x0 + x1) / 2, small ? y0 - 11 : (y0 + y1) / 2, ref));
      }
    }
    out.push(cls ? `<g class="${cls}">${g.join("")}</g>` : g.join(""));
  }

  function drawTrace(t, out, cls = "") {
    const b = boardById(t.board);
    // Only the wire types the build knows. Anything else in layout.json is a problem the build reports.
    if (!b || !Object.hasOwn(WIRE_WORDS, t.type)) return;
    if (!Array.isArray(t.path) || !t.path.every(isHole)) return;
    const pts = t.path.map((h) => holePx(b, ...h).map(f).join(",")).join(" ");
    const kind = wireClass(t);
    let drawn = `<polyline class="tr ${kind}-o" points="${pts}"/><polyline class="tr ${kind}" points="${pts}"/>`;
    if (t.type === "insulated") drawn += `<polyline class="tr core" points="${pts}"/>`;
    const other = traceSide(t) !== view ? "other" : "";
    const c = [cls, other].filter(Boolean).join(" ");
    out.push(c ? `<g class="${c}">${drawn}</g>` : `<g>${drawn}</g>`);
  }

  function drawBlob(blob, out, cls = "") {
    const b = boardById(blob.board);
    if (!b || !Array.isArray(blob.holes) || !blob.holes.every(isHole)) return;
    const pr = (b.pad / 2) * SCALE;
    const other = (blob.side || "bottom") !== view ? "other" : "";
    const c = [cls, other].filter(Boolean).join(" ");
    const g = [];
    for (const a of blob.holes) {
      for (const h of blob.holes) {
        if (Math.abs(a[0] - h[0]) + Math.abs(a[1] - h[1]) === 1 && (a[0] < h[0] || a[1] < h[1])) {
          const p = holePx(b, ...a);
          const q = holePx(b, ...h);
          g.push(line(p, q, "tr bridge-o") + line(p, q, "tr bridge"));
        }
      }
    }
    for (const h of blob.holes) {
      const [x, y] = holePx(b, ...h);
      g.push(`<circle class="blob" cx="${f(x)}" cy="${f(y)}" r="${f(pr * 1.25)}"/>`);
    }
    out.push(c ? `<g class="${c}">${g.join("")}</g>` : `<g>${g.join("")}</g>`);
  }

  function marks(out) {
    const u = unit();
    // The selection.
    if (sel) {
      out.push(...selectionMarks());
      if (sel.kind === "trace") {
        const t = selected();
        const b = t && boardById(t.board);
        if (b && t.path.every(isHole)) {
          for (const h of t.path) {
            const [x, y] = holePx(b, ...h);
            const w = 7 * u;
            out.push(`<rect class="corner" x="${f(x - w / 2)}" y="${f(y - w / 2)}" width="${f(w)}" height="${f(w)}"/>`);
          }
        }
      }
    }
    // Solder being put on: its holes so far.
    if (draft && draft.kind === "solder") {
      const b = boardById(draft.board);
      for (const h of b ? draft.holes : []) {
        const [x, y] = holePx(b, ...h);
        out.push(`<circle class="paint" cx="${f(x)}" cy="${f(y)}" r="${f((b.pad / 2) * SCALE * 1.25)}"/>`);
      }
    }
    // A part in hand: a bright dot on each hole its pins land on.
    if (placing && cursor) {
      const b = boardById(cursor[0]);
      for (const p of b ? heldPins() : []) {
        const [x, y] = holePx(b, ...p.hole);
        out.push(`<circle class="land" cx="${f(x)}" cy="${f(y)}" r="${f(5 * u)}"/>`);
      }
    }
    // The hole at the cursor, small, while drawing or using the keys.
    if (cursor && !drag && !placing && (keyboard || tool !== "select")) {
      const b = boardById(cursor[0]);
      if (b) {
        const [x, y] = holePx(b, cursor[1], cursor[2]);
        const r = (b.pad / 2) * SCALE + 2 * u;
        out.push(`<circle class="hover-o" cx="${f(x)}" cy="${f(y)}" r="${f(r)}"/><circle class="hover" cx="${f(x)}" cy="${f(y)}" r="${f(r)}"/>`);
      }
    }
  }

  // The marks around the selection.
  function selectionMarks() {
    const out = [];
    const pad = 4;
    if (sel.kind === "part") {
      const s = shape(sel.ref);
      if (!s) return out;
      if (s.outline) out.push(outlineSvg(s.board, grow(s.outline, pad / SCALE), "sel-o") + outlineSvg(s.board, grow(s.outline, pad / SCALE), "sel"));
      else {
        for (const q of s.pins) {
          const [x, y] = holePx(s.board, ...q.hole);
          out.push(`<circle class="sel-o" cx="${f(x)}" cy="${f(y)}" r="10"/><circle class="sel" cx="${f(x)}" cy="${f(y)}" r="10"/>`);
        }
      }
      return out;
    }
    const item = selected();
    const b = item && boardById(item.board);
    if (!b) return out;
    const holes = sel.kind === "trace" ? item.path : item.holes;
    if (!Array.isArray(holes) || !holes.every(isHole)) return out;
    for (const h of holes) {
      const [x, y] = holePx(b, ...h);
      out.push(`<circle class="sel-o" cx="${f(x)}" cy="${f(y)}" r="11"/><circle class="sel" cx="${f(x)}" cy="${f(y)}" r="11"/>`);
    }
    return out;
  }

  // An outline grown by d mm all round.
  function grow(o, d) {
    if (o.circle) return { circle: [o.circle[0], o.circle[1], o.circle[2] + d] };
    const cx = o.points.reduce((a, p) => a + p[0], 0) / o.points.length;
    const cy = o.points.reduce((a, p) => a + p[1], 0) / o.points.length;
    return { points: o.points.map(([x, y]) => {
      const l = Math.hypot(x - cx, y - cy) || 1;
      return [x + ((x - cx) / l) * d, y + ((y - cy) / l) * d];
    }) };
  }

  // The whole drawing, px: every board, and what hangs off it.
  function extent() {
    const bs = boards();
    if (!bs.length) return { x: 0, y: 0, w: 800, h: 400 };
    let x0 = Infinity;
    let y0 = Infinity;
    let x1 = -Infinity;
    let y1 = -Infinity;
    const add = ([x, y]) => {
      x0 = Math.min(x0, x);
      y0 = Math.min(y0, y);
      x1 = Math.max(x1, x);
      y1 = Math.max(y1, y);
    };
    for (const b of bs) {
      add([(b.x - EDGE / 2) * SCALE, (EDGE - 2) * SCALE]);
      add([(b.x + b.sw + EDGE / 2) * SCALE, (EDGE + TITLE + b.sh + EDGE / 2) * SCALE]);
      for (const [x, y] of Object.values(tray(b))) add(px(b, x, y + 4));
    }
    for (const ref of Object.keys(doc.parts)) {
      const s = shape(ref);
      if (!s || !s.outline) continue;
      const pts = s.outline.circle ? [[s.outline.circle[0] - s.outline.circle[2], s.outline.circle[1] - s.outline.circle[2]], [s.outline.circle[0] + s.outline.circle[2], s.outline.circle[1] + s.outline.circle[2]]] : s.outline.points;
      for (const [x, y] of pts) add(px(s.board, x, y));
    }
    const m = 2 * SCALE;
    return { x: x0 - m, y: y0 - m, w: x1 - x0 + 2 * m, h: y1 - y0 + 2 * m };
  }

  function fit() {
    const e = extent();
    // Keep the shape of the space on screen, so nothing is cut off. The view controls float at the top, so the
    // drawing fits in the space below them.
    const sw = svg.clientWidth || e.w;
    const sh = svg.clientHeight || e.h;
    const room = Math.min(($("viewbar").offsetHeight || 0) + 12, sh / 2);
    const scale = Math.max(e.w / sw, e.h / (sh - room));
    const w = sw * scale;
    const h = sh * scale;
    box = { x: e.x - (w - e.w) / 2, y: e.y - room * scale - ((sh - room) * scale - e.h) / 2, w, h };
    fitted = true;
  }

  function zoom(by, at) {
    if (!box) fit();
    const [cx, cy] = at || [box.x + box.w / 2, box.y + box.h / 2];
    const e = extent();
    const w = Math.min(Math.max(box.w * by, 60), Math.max(e.w, e.h) * 4);
    const k = w / box.w;
    box = { x: cx - (cx - box.x) * k, y: cy - (cy - box.y) * k, w, h: box.h * k };
    draw();
  }

  let boardKey = "";
  function draw() {
    const bs = boards();
    $("waiting").hidden = true;
    $("viewbar").hidden = !bs.length; // nothing to view yet
    if (!doc || !bs.length) {
      $("layer-board").innerHTML = "";
      $("layer-items").innerHTML = "";
      boardKey = "";
      svg.style.display = "none";
      if ($("start").hidden) {
        $("waiting").hidden = false;
        $("waiting").textContent = broken || (doc ? "Waiting for the build to draw the board." : "Reading layout.json.");
      }
      return panels();
    }
    svg.style.display = "";
    if (!fitted || !box) fit();
    svg.setAttribute("viewBox", `${f(box.x)} ${f(box.y)} ${f(box.w)} ${f(box.h)}`);
    // The board itself changes only with the boards and the view.
    const key = JSON.stringify([bs, view]);
    if (key !== boardKey) {
      const out = [];
      for (const b of bs) drawBoard(b, out);
      $("layer-board").innerHTML = out.join("");
      boardKey = key;
    }
    const out = [];
    const names = [];
    doc.blobs.forEach((blob) => drawBlob(blob, out));
    const trays = {};
    for (const b of bs) Object.assign(trays, tray(b));
    const lines = shownConnections();
    const f0 = focus();
    const near = new Set([...f0]);
    for (const c of lines) near.add(c.a.ref).add(c.b.ref);
    const fade = lineMode === "selected" && f0.size > 0;
    for (const ref of Object.keys(doc.parts).sort()) {
      if (hidden.has(ref)) continue;
      drawPart(ref, doc.parts[ref], out, names, fade && !near.has(ref) ? "fade" : "", trays);
    }
    doc.traces.forEach((t) => drawTrace(t, out));
    // A wire being drawn, with its last leg to the cursor.
    if (draft && draft.kind !== "solder") {
      const path = [...draft.points];
      if (cursor && cursor[0] === draft.board && !same(cursor.slice(1), path[path.length - 1])) path.push([cursor[1], cursor[2]]);
      drawTrace({ type: draft.type, board: draft.board, side: view, part: draft.part, path }, out, "draft");
    }
    if (placing && cursor) drawPart(placing.ref, heldSpec(), out, names, "ghost-part", trays);
    // The connections still to wire.
    for (const c of lines) {
      const b = boardById(c.a.board);
      if (!b || c.b.board !== c.a.board) continue;
      const a = holePx(b, ...c.a.hole);
      const z = holePx(b, ...c.b.hole);
      out.push(line(a, z, "rat-o") + line(a, z, "rat"));
    }
    marks(out);
    $("layer-items").innerHTML = out.concat(names).join("");
    panels(lines);
  }

  // ---- the side panels ---------------------------------------------------------------- //

  function holeName(node) {
    const b = boardById(node[0]);
    if (!b) return "";
    const name = `hole ${b.names[node[2]][node[1]]}`;
    return boards().length > 1 ? `${name} on board ${b.id}` : name;
  }
  const cap = (s) => s[0].toUpperCase() + s.slice(1);

  function panels(lines = null) {
    const links = [];
    if (E.layoutPage && doc) links.push(`<a href="${escape(E.layoutPage)}">Layout page</a>`);
    if (E.schematics) links.push(`<a href="${escape(E.schematics)}">Schematics</a>`);
    $("links").innerHTML = links.join("");

    if (cursor && doc && boardById(cursor[0])) {
      const here = (pinsAt()[cursor.join()] || []).map((p) => `${p.ref} pin ${p.pin}${p.net ? `, on net ${p.net}` : ", on no net"}`);
      here.push(...wiresAt(cursor));
      $("hover").textContent = `${cap(holeName(cursor))}. ${here.length ? here.join(". ") + "." : "Nothing is in this hole."}`;
    } else {
      $("hover").textContent = "Point at a hole, or use the arrow keys on the board.";
    }

    selectedPanel();
    partsPanel();
    problemsPanel();
    boardsPanel();
    nextStep(lines || (doc && report ? shownConnections() : []));
  }

  // The one line that says what to do next.
  function nextStep(lines) {
    const next = $("next");
    if (!doc) {
      next.textContent = broken ? "Fix layout.json in a text editor. The editor loads it again." : $("start").hidden ? "Reading layout.json." : "Pick a board and start the layout.";
      return;
    }
    if (!boards().length) {
      next.textContent = "Waiting for the build to draw the board.";
      return;
    }
    if (placing) {
      next.textContent = placing.held
        ? `Drop ${placing.ref} on the board. Its pin 1 lands on the hole under the pointer. R turns it. F puts it on the other side.`
        : `Click a hole for ${placing.ref}'s pin 1, or move the cursor with the arrow keys and press Enter. Esc puts it back.`;
      return;
    }
    if (draft && draft.kind === "solder") {
      next.textContent = "Click a hole next to this one to join them with solder. Esc stops.";
      return;
    }
    if (draft) {
      next.textContent = "Click the next hole for the wire. The wire can bend at any hole. Press Enter, or click the last hole again, to finish.";
      return;
    }
    if (tool === "solder") {
      next.textContent = "Drag across holes to join them with solder. Solder next to other solder joins it.";
      return;
    }
    if (tool === "wire") {
      next.textContent = `Click the hole where the ${wireKind} wire starts. It goes on the ${view}, the side you see.`;
      return;
    }
    const part = (sel && sel.kind === "part" && sel.ref) || (lastPlaced && doc.parts[lastPlaced] ? lastPlaced : null);
    if (part) {
      const mine = lines.filter((c) => c.a.ref === part || c.b.ref === part);
      const s = shape(part);
      const pose = s && s.words ? ` It ${poseWords(s.words)}.` : "";
      const keys = sel && sel.kind === "part" ? ` Arrow keys move ${part} one hole.` : "";
      if (mine.length) {
        next.textContent = `${part} is placed.${pose} It has ${mine.length} connection${mine.length === 1 ? "" : "s"} to wire: ${toWords(part, mine)}.${keys}`;
        return;
      }
      if (sel && sel.kind === "part") {
        // With nothing left to wire, the part that connects to it most comes next.
        const [w, n] = linksTo(part)[0] || [];
        const then = w ? ` Next, place ${w}. ${w} has ${plural(n, "connection")} to ${part}.` : " It has no connections left to wire to the placed parts.";
        next.textContent = `${part} is placed.${pose}${then}${keys}`;
        return;
      }
    }
    if (sel) {
      next.textContent = sel.kind === "trace" ? "Drag a corner of the wire to move it, or the middle to add a corner. Arrow keys move the wire one hole. Delete removes it." : "Arrow keys move the solder one hole. Delete removes it.";
      return;
    }
    const waiting = notPlaced();
    const all = report ? (report.ratsnest || []).length : 0;
    if (!Object.keys(doc.parts).length) {
      next.textContent = waiting.length ? `Drag a part from the list onto the board. Start with ${waiting[0]}.` : "Drag a part from the list onto the board.";
    } else if (all) {
      next.textContent = `${all} connection${all === 1 ? "" : "s"} still to wire. Select a part to see its connections, or show them all.`;
    } else if (waiting.length) {
      const placed = Object.keys(doc.parts);
      const w = waiting[0];
      const n = linksToPlaced()[w];
      const to = placed.length === 1 ? placed[0] : "the placed parts";
      const start = placed.length === 1 ? `${placed[0]} is placed.` : "Everything placed is wired.";
      next.textContent = `${start} Next, place ${w}.${n ? ` ${w} has ${plural(n, "connection")} to ${to}.` : ""}`;
    } else {
      next.textContent = "Every part is placed and wired.";
    }
  }

  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

  function selected() {
    if (!sel || !doc) return null;
    if (sel.kind === "part") return doc.parts[sel.ref] || null;
    if (sel.kind === "trace") return doc.traces[sel.i] || null;
    return doc.blobs[sel.i] || null;
  }

  function selectedPanel() {
    const box_ = $("selected");
    const item = selected();
    if (!item) {
      box_.innerHTML = `<p class="none">Nothing is selected.</p>`;
      return;
    }
    const rows = [];
    let actions = "";
    if (sel.kind === "part") {
      const e = entry(item.board, sel.ref) || {};
      const s = shape(sel.ref);
      const offboard = item.offboard ?? e.offboard;
      rows.push(["Part", `${sel.ref}${e.value ? ": " + e.value : ""}`]);
      if (e.footprint) rows.push(["Footprint", e.footprint]);
      if (offboard) {
        rows.push(["Where", "Off the board: wired in from outside"]);
        for (const q of (s && s.pins) || []) rows.push([`Pin ${q.pin}`, `Lands at ${holeName([item.board, ...q.hole])}`]);
      } else {
        rows.push(["Pin 1", isHole(item.at) ? holeName([item.board, ...item.at]) : "not on a hole"]);
        rows.push(["Side", item.side || "top"]);
        if (s && s.words) rows.push(["Pose", s.words]);
        else rows.push(["Turned", `${item.rotate || 0}° clockwise, seen from the top`]);
        if (s && s.problem) rows.push(["Problem", s.problem]);
      }
      actions = (offboard ? "" : `<button type="button" data-act="rotate">Turn <kbd>R</kbd></button> <button type="button" data-act="flip">Put on the other side of the board <kbd>F</kbd></button> `) +
        (!offboard && e.axial ? `<button type="button" data-act="pose">Flat or standing <kbd>P</kbd></button> ` : "") +
        `<button type="button" data-act="remove">Take off the board <kbd>Delete</kbd></button>` +
        (e.poses && e.offboard_poses ? `<p><label><input type="checkbox" data-act="offboard"${offboard ? " checked" : ""}> Off the board: wired in from outside</label></p>` : "") +
        (offboard ? `<p class="none">Drag a tag on the board to move the hole that pin lands at.</p>` : "");
      const waiting = linksTo(sel.ref);
      if (waiting.length) {
        const picks = waiting.map(([r, n], i) => `<button type="button" class="grab" data-ref="${escape(r)}">${escape(r)} (${i ? n : plural(n, "connection")})</button>`);
        actions += `<p>${escape(sel.ref)} connects to parts not placed yet:</p><p class="picks">${picks.join(" ")}</p>`;
      }
    } else if (sel.kind === "trace") {
      const ends = [item.path[0], item.path[item.path.length - 1]].map((h) => (isHole(h) ? holeName([item.board, ...h]) : "?"));
      rows.push(["Wire", cap(WIRE_WORDS[item.type] || String(item.type))], ["From", ends[0]], ["To", ends[1]], ["Side", traceSide(item)]);
      if (item.type === "leg") rows.push(["Pin", `${item.part} pin ${item.pin}`]);
      actions = `<button type="button" data-act="remove">Remove <kbd>Delete</kbd></button>`;
    } else {
      rows.push(["Solder", `${item.holes.length} holes`], ["Side", item.side || "bottom"]);
      actions = `<button type="button" data-act="remove">Remove <kbd>Delete</kbd></button>`;
    }
    box_.innerHTML = `<dl>${rows.map(([k, v]) => `<dt>${escape(k)}</dt><dd>${escape(v)}</dd>`).join("")}</dl><p>${actions}</p>`;
  }

  // The parts not placed, the next useful one first: most connections to the placed parts, then most connections.
  function notPlaced() {
    const links = linksToPlaced();
    const total = (ref) => Object.values(firstEntry(ref).nets || {}).filter(Boolean).length;
    return refs()
      .filter((r) => !doc.parts[r])
      .sort((a, b) => links[b] - links[a] || total(b) - total(a) || a.localeCompare(b, undefined, { numeric: true }));
  }

  const EYE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
  const EYE_OFF = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><path d="M3 3l18 18"/></svg>';

  function partsPanel() {
    const box_ = $("parts");
    // A project with no schematic sheets has one order only.
    $("order-row").hidden = !sheets().length;
    $("order").value = order;
    if (!doc || !report || !report.catalog) {
      box_.innerHTML = `<p class="none">The parts show after the first build.</p>`;
      return;
    }
    const links = linksToPlaced();
    const waiting = notPlaced();
    const placed = refs().filter((r) => doc.parts[r]);
    const row = (ref, isPlaced) => {
      const e = firstEntry(ref);
      const why = !e.offboard && e.problem ? `<span class="why">${escape(e.problem)}</span>` : "";
      const dis = !e.offboard && e.problem ? " disabled" : "";
      const pressed = (placing && placing.ref === ref) || (sel && sel.kind === "part" && sel.ref === ref);
      const value = e.value ? `<span class="value" title="${escape(e.value)}">${escape(e.value)}</span>` : "<span></span>";
      const n = links[ref] || 0;
      const end = isPlaced
        ? `<button type="button" class="eye" data-eye="${escape(ref)}" aria-pressed="${hidden.has(ref)}" aria-label="${hidden.has(ref) ? "Show" : "Hide"} ${escape(ref)} on the board">${hidden.has(ref) ? EYE_OFF : EYE}</button>`
        : ref === waiting[0] ? `<span class="tag" title="The part to place next">Next</span>` : "<span></span>";
      const count = !isPlaced && n ? `<span class="why">${plural(n, "connection")} to placed parts</span>` : "";
      const grab = isPlaced ? "" : ' class="grab"';
      return `<li><button type="button"${grab} data-ref="${escape(ref)}" aria-pressed="${pressed}"${dis}>${escape(ref)}</button>${value}${end}${count}${why}</li>`;
    };
    const list = (some, isPlaced) => {
      const ul = (rs) => `<ul class="parts">${rs.map((r) => row(r, isPlaced)).join("")}</ul>`;
      if (order !== "sheet" || !sheets().length) return ul(some);
      return `<div class="sheets">${sheetGroups(some).map(([title, rs]) => `<h4>${escape(title)}</h4>${ul(rs)}`).join("")}</div>`;
    };
    const showAll = hidden.size ? `<button type="button" data-act="show-all">Show all</button>` : "";
    box_.innerHTML =
      `<h3>Not placed (${waiting.length})</h3>` +
      (waiting.length
        ? `<p class="none">Drag a part onto the board, or click it and then a hole. The part marked Next has the most connections to the placed parts.</p>${list(waiting, false)}`
        : `<p class="none">Every part is placed.</p>`) +
      `<h3><span>Placed (${placed.length})</span>${showAll}</h3>` +
      (placed.length ? list(placed, true) : `<p class="none">No part is placed yet.</p>`);
  }

  // The schematic's sheets, as the last build gave them: [{title, refs}]. Empty with no schematic.py.
  const sheets = () => (report && Array.isArray(report.sheets) ? report.sheets : []);

  // These refs, in their order, grouped under the first sheet that draws each: [[title, refs], ...]. Parts on no
  // sheet go last.
  function sheetGroups(some) {
    const home = {};
    sheets().forEach((sh, i) => (sh.refs || []).forEach((r) => (home[r] ??= i)));
    const groups = sheets().map((sh) => [sh.title, []]);
    const loose = ["Not on a sheet", []];
    for (const r of some) (home[r] === undefined ? loose : groups[home[r]])[1].push(r);
    return [...groups, loose].filter(([, rs]) => rs.length);
  }

  function problemsPanel() {
    const box_ = $("problems");
    if (buildProblems) {
      box_.innerHTML = `<p>The build stopped, so the board shows the last good build.</p><ul>${buildProblems.map((l) => `<li>${escape(l)}</li>`).join("")}</ul>`;
      return;
    }
    if (!report) {
      box_.innerHTML = `<p class="none">Waiting for the first build.</p>`;
      return;
    }
    const items = report.problems.map((p) => `<li>${escape(p.replace(/^layout\.json: /, ""))}</li>`).join("");
    box_.innerHTML =
      (items ? `<p><span class="count">${report.problems.length}</span> in the layout.</p><ul>${items}</ul>` : `<p class="none">The layout has no problems.</p>`) +
      (report.todo ? `<p>${escape(report.todo)}</p>` : "");
  }

  // The id for a new board: A, or B beside A.
  function nextBoard() {
    const ids = doc.boards.map((b) => b.id);
    return ["A", "B", "C"].find((id) => !ids.includes(id));
  }

  function boardsPanel() {
    const box_ = $("boards");
    if (!doc) {
      box_.innerHTML = "";
      return;
    }
    const options = (current) =>
      Object.entries(E.presets)
        .map(([k, p]) => `<option value="${escape(k)}"${k === current ? " selected" : ""}>${escape(k)}, ${p.cols} × ${p.rows} holes</option>`)
        .join("") + (current && !E.presets[current] ? `<option selected disabled>${escape(current)}</option>` : !current ? `<option selected disabled value="">Its own size, set in layout.json</option>` : "");
    const rows = doc.boards.map((spec, i) => {
      const id = escape(spec.id);
      return `<p><label for="board-${i}">Board ${id}</label> <select id="board-${i}" data-board="${i}">${options(spec.preset)}</select></p>`;
    });
    const add = doc.boards.length < 2 ? `<button type="button" data-act="add-board">Add board ${escape(nextBoard())}</button>` : `<button type="button" data-act="remove-board">Remove board ${escape(doc.boards[1].id)}</button>`;
    const clear = `<button type="button" data-act="clear"${Object.keys(doc.parts).length + doc.traces.length + doc.blobs.length ? "" : " disabled"}>Clear the board</button>`;
    box_.innerHTML = rows.join("") + `<p>${add} ${clear}</p>`;
  }

  function buttons() {
    for (const b of document.querySelectorAll("[data-tool]")) b.setAttribute("aria-pressed", String(b.dataset.tool === tool));
    for (const b of document.querySelectorAll("[data-kind]")) b.setAttribute("aria-pressed", String(b.dataset.kind === wireKind));
    $("wire-kind").hidden = tool !== "wire";
    // The side in view, as a word. The button shows the other side.
    const other = view === "top" ? "bottom" : "top";
    $("view").textContent = cap(view);
    $("view").setAttribute("aria-label", `Viewing the ${view}. Show the ${other} (T)`);
    $("view").setAttribute("title", `Viewing the ${view}. Show the ${other} (T)`);
    $("lines").value = lineMode;
    $("undo").disabled = !undo.length;
    $("redo").disabled = !redo.length;
  }

  function showStart(on) {
    $("start").hidden = !on;
    if (on && !$("start-preset").options.length) {
      $("start-preset").innerHTML = Object.entries(E.presets)
        .map(([k, p]) => `<option value="${escape(k)}"${k === "proto-70x30" ? " selected" : ""}>${escape(k)}, ${p.width} × ${p.height} mm, ${p.cols} × ${p.rows} holes</option>`)
        .join("");
    }
  }

  // ---- acting on holes ------------------------------------------------------------------ //

  function act(node) {
    if (!doc || !node) return;
    const [board, c, r] = node;
    const hole = [c, r];
    if (placing) return place(node);
    if (tool === "select") return pick(node);
    if (tool === "solder") return solderAt(node);
    if (!draft) {
      draft = { type: wireKind, board, points: [hole] };
      // A wire that starts at a placed part's pin can be the pin's own leg instead.
      const pin = (pinsAt()[node.join()] || []).find((p) => !p.offboard);
      if (pin) ask(pin);
      say("Click the next hole.");
      return draw();
    }
    if (draft.board !== board) return say("A wire stays on one board. Click a hole on board " + draft.board + ".", true);
    const last = draft.points[draft.points.length - 1];
    if (same(hole, last)) return finish();
    draft.points.push(hole);
    draw();
  }

  // Offer to make the wire a part's own leg.
  function ask(pin) {
    const a = $("ask");
    a.hidden = false;
    a.innerHTML = `<span>This wire starts at ${escape(pin.ref)} pin ${escape(pin.pin)}. Use the pin's own leg?</span> <button type="button" data-act="leg" data-ref-pin="${escape(pin.ref)}" data-pin="${escape(pin.pin)}">Use the leg</button>`;
  }
  function unask() {
    $("ask").hidden = true;
    $("ask").innerHTML = "";
  }

  function finish() {
    const d = draft;
    draft = null;
    unask();
    if (!d) return;
    if (d.points.length < 2) {
      say("A wire needs two holes or more. Nothing was added.");
      return draw();
    }
    const word = WIRE_WORDS[d.type];
    change(`Added a${/^[aeiou]/.test(word) ? "n" : ""} ${word} on the ${view}.`, () => {
      const t = { type: d.type, board: d.board, path: d.points };
      if (d.type === "leg") Object.assign(t, { part: d.part, pin: d.pin });
      if (traceSide(t) !== view) t.side = view;
      doc.traces.push(t);
      sel = { kind: "trace", i: doc.traces.length - 1 };
    });
  }

  // Solder at a hole, on the side in view. Solder on a hole next to other solder joins it. A first hole on its own
  // waits for a second one next to it.
  function solderAt(node, extend = false) {
    const [board, c, r] = node;
    const hole = [c, r];
    if (draft && draft.kind === "solder" && draft.board === board) {
      if (draft.holes.some((h) => same(h, hole))) return;
      if (!draft.holes.some((h) => Math.abs(h[0] - c) + Math.abs(h[1] - r) === 1)) {
        if (extend) return;
        draft = null;
      } else {
        draft.holes.push(hole);
        return draw();
      }
    }
    draft = { kind: "solder", board, holes: [hole] };
    draw();
  }

  // Put the solder being drawn on the board: one blob with any solder it touches on this side.
  function finishSolder() {
    const d = draft;
    draft = null;
    if (!d || d.kind !== "solder") return draw();
    const touches = (holes) => holes.some((a) => d.holes.some((h) => Math.abs(a[0] - h[0]) + Math.abs(a[1] - h[1]) <= 1));
    const side = (x) => x.side || "bottom";
    const blobs = doc.blobs.filter((b) => b.board === d.board && side(b) === view && Array.isArray(b.holes) && b.holes.every(isHole) && touches(b.holes));
    const bridges = doc.traces.filter((t) => t.type === "bridge" && t.board === d.board && traceSide(t) === view && Array.isArray(t.path) && t.path.every(isHole) && touches(t.path));
    const locked = [...blobs, ...bridges].find((x) => x.locked);
    if (locked) {
      const at = (locked.holes || locked.path)[0];
      say(`The solder at ${holeName([d.board, ...at])} is locked, so new solder does not join it. Unlock it in layout.json first.`, true);
      return draw();
    }
    const notes = [...new Set([...blobs, ...bridges].map((x) => x.note).filter(Boolean))];
    const holes = [...d.holes];
    for (const x of [...blobs.flatMap((b) => b.holes), ...bridges.flatMap((t) => t.path)]) if (!holes.some((h) => same(h, x))) holes.push(x);
    if (holes.length < 2) {
      say("Solder on one hole joins nothing. Drag across two holes next to each other, or add a hole next to other solder.");
      return draw();
    }
    change(blobs.length + bridges.length ? "Added solder. It joins the solder next to it." : "Added solder.", () => {
      doc.blobs = doc.blobs.filter((b) => !blobs.includes(b));
      doc.traces = doc.traces.filter((t) => !bridges.includes(t));
      const blob = { board: d.board, holes };
      if (view !== "bottom") blob.side = view;
      if (notes.length) blob.note = notes.join(" / ");
      doc.blobs.push(blob);
      sel = { kind: "blob", i: doc.blobs.length - 1 };
    });
  }

  function place(node) {
    const p = placing;
    placing = null;
    lastPlaced = p.ref;
    change(`Placed ${p.ref}.`, () => {
      const spec = { board: node[0], at: [node[1], node[2]] };
      if (p.side !== "top" && !p.offboard) spec.side = p.side;
      if (p.rotate) spec.rotate = p.rotate;
      doc.parts[p.ref] = spec;
      sel = { kind: "part", ref: p.ref };
    });
    draw();
  }

  // What is at a point in the drawing: a wire, solder, a landing hole or a part, the one on this side first.
  function hit(X, Y) {
    const u = unit();
    const found = [];
    doc.traces.forEach((t, i) => {
      const b = boardById(t.board);
      if (!b || !Array.isArray(t.path) || !t.path.every(isHole)) return;
      const pts = t.path.map((h) => holePx(b, ...h));
      for (let k = 0; k + 1 < pts.length; k++) {
        if (toSegment(pts[k], pts[k + 1], [X, Y]) < 6 * u) return found.push({ kind: "trace", i, here: traceSide(t) === view, rank: 0 });
      }
    });
    doc.blobs.forEach((blob, i) => {
      const b = boardById(blob.board);
      if (b && Array.isArray(blob.holes) && blob.holes.every(isHole) && blob.holes.some((h) => Math.hypot(...holePx(b, ...h).map((v, k) => v - [X, Y][k])) < 10)) {
        found.push({ kind: "blob", i, here: (blob.side || "bottom") === view, rank: 1 });
      }
    });
    for (const ref of Object.keys(doc.parts)) {
      if (hidden.has(ref)) continue;
      const s = shape(ref);
      if (!s) continue;
      const b = s.board;
      const [x, y] = mm(b, X, Y);
      const pin = s.pins.find((q) => Math.hypot(...holePx(b, ...q.hole).map((v, k) => v - [X, Y][k])) < Math.max(9, 7 * u));
      if (s.offboard) {
        if (pin) found.push({ kind: "land", ref, pin: pin.pin, here: true, rank: -1 });
        continue;
      }
      if (pin || onOutline(s.outline, x, y)) found.push({ kind: "part", ref, pin: pin && pin.pin, here: s.side === view, rank: 2 });
    }
    found.sort((a, b) => Number(b.here) - Number(a.here) || a.rank - b.rank);
    return found[0] || null;
  }

  // With the Select tool, a hole picks what is in it, for the keyboard.
  function pick(node) {
    const b = boardById(node[0]);
    const h = hit(...holePx(b, node[1], node[2]));
    sel = h ? (h.kind === "part" || h.kind === "land" ? { kind: "part", ref: h.ref } : { kind: h.kind, i: h.i }) : null;
    say(h ? "Selected." : "Nothing is in that hole.");
    draw();
  }

  // ---- changing the selection ------------------------------------------------------------ //

  // Move the selection by holes as it looks on screen. In the bottom view, left on screen is right in the top view,
  // and on a turned board, up on screen can be along a row.
  function move(dx, dy) {
    // With the Wire or the Solder tool, and with a part in hand, the arrow keys move the cursor.
    if (placing || draft || !sel || tool !== "select") {
      keyboard = true;
      const [dc, dr] = boardStep(boardById(cursor && cursor[0]) || boards()[0], dx, dy);
      moveCursor(dc, dr);
      return;
    }
    const item = selected();
    if (!item) return;
    const [dc, dr] = boardStep(boardById(item.board), dx, dy);
    let stayed = 0;
    change("", () => {
      if (sel.kind === "part") stayed = shiftPart(sel.ref, item.board, [item.at[0] + dc, item.at[1] + dr]);
      else if (sel.kind === "trace") item.path = item.path.map(([c, r]) => [c + dc, r + dr]);
      else item.holes = item.holes.map(([c, r]) => [c + dc, r + dr]);
    });
    if (sel.kind === "part") say(`Moved ${sel.ref}.${stayedNote(stayed)}`);
  }

  // A part's legs, bent from its own pins, go where the part goes. A locked leg stays where it is, as the autorouter
  // will keep it: the build then reports it if it no longer starts at its pin. Returns how many locked legs stayed.
  function moveLegs(ref, board, moveHole, pin = null) {
    let stayed = 0;
    for (const t of doc.traces) {
      if (t.type !== "leg" || t.part !== ref || !Array.isArray(t.path) || (pin !== null && t.pin !== pin)) continue;
      if (t.locked) {
        stayed++;
        continue;
      }
      t.board = board;
      t.path = t.path.map(moveHole);
    }
    return stayed;
  }

  // What to add to a message when locked legs stayed behind.
  const stayedNote = (n) => (n ? ` ${n === 1 ? "Its locked leg stays" : `Its ${n} locked legs stay`} where ${n === 1 ? "it is" : "they are"}.` : "");

  function shiftPart(ref, board, at) {
    const spec = doc.parts[ref];
    const [dc, dr] = [at[0] - spec.at[0], at[1] - spec.at[1]];
    const stayed = moveLegs(ref, board, ([c, r]) => [c + dc, r + dr]);
    spec.board = board;
    spec.at = at;
    if (isHole(spec.to)) spec.to = [spec.to[0] + dc, spec.to[1] + dr];
    if (spec.lands && typeof spec.lands === "object") {
      for (const k of Object.keys(spec.lands)) if (isHole(spec.lands[k])) spec.lands[k] = [spec.lands[k][0] + dc, spec.lands[k][1] + dr];
    }
    return stayed;
  }

  // Turn or flip a part's legs about its pin 1, the way the part turns or flips. `step` takes an offset from pin 1
  // to the new offset, in the top view, as layout.py's turn does.
  function turnLegs(ref, step) {
    const spec = doc.parts[ref];
    const [ac, ar] = spec.at;
    return moveLegs(ref, spec.board, ([c, r]) => {
      const [dc, dr] = step(c - ac, r - ar);
      return [ac + dc, ar + dr];
    });
  }

  function moveCursor(dc, dr) {
    const bs = boards();
    if (!bs.length) return;
    if (!cursor || !boardById(cursor[0])) {
      cursor = [bs[0].id, 0, 0];
    } else {
      let [id, c, r] = cursor;
      const i = bs.findIndex((b) => b.id === id);
      c += dc;
      r = Math.max(0, Math.min(bs[i].rows - 1, r + dr));
      // Off one side of a board and onto the next one, in the order they show on screen. Only for boards not turned,
      // where a row runs across the screen.
      const order = view === "bottom" ? -1 : 1;
      const across = (j) => bs[j] && !bs[i].turn && !bs[j].turn;
      if (c < 0 && across(i - order)) [id, c] = [bs[i - order].id, view === "bottom" ? 0 : bs[i - order].cols - 1];
      else if (c >= bs[i].cols && across(i + order)) [id, c] = [bs[i + order].id, view === "bottom" ? bs[i + order].cols - 1 : 0];
      const b = boardById(id);
      cursor = [id, Math.max(0, Math.min(b.cols - 1, c)), Math.max(0, Math.min(b.rows - 1, r))];
    }
    if (tool === "solder" && draft && draft.kind === "solder") solderAt(cursor, true);
    draw();
  }

  // A quarter turn, clockwise as it looks on screen: in the bottom view, that is anticlockwise in the top view.
  const quarter = (rotate) => (((rotate || 0) + (view === "top" ? 90 : 270)) % 360);
  const clockwise = (dc, dr, turns) => {
    for (let k = 0; k < turns; k++) [dc, dr] = [-dr, dc];
    return [dc, dr];
  };

  function rotate() {
    if (placing) {
      placing.rotate = quarter(placing.rotate);
      return draw();
    }
    const item = sel && sel.kind === "part" && selected();
    if (!item) return say("Select a part to turn it.");
    const ref = sel.ref;
    let stayed = 0;
    change("", () => {
      const turns = view === "top" ? 1 : 3;
      stayed = turnLegs(ref, (dc, dr) => clockwise(dc, dr, turns));
      if (isHole(item.to)) {
        // Both ends given: pin 2 goes round pin 1.
        const [dc, dr] = clockwise(item.to[0] - item.at[0], item.to[1] - item.at[1], turns);
        item.to = [item.at[0] + dc, item.at[1] + dr];
        return;
      }
      const r = quarter(item.rotate);
      if (r) item.rotate = r;
      else delete item.rotate;
    });
    say(`Turned ${ref}.${stayedNote(stayed)}`);
  }

  function flip() {
    if (placing && placing.offboard) return say(`${placing.ref} is off the board, so it has no side.`);
    if (placing) {
      placing.side = placing.side === "top" ? "bottom" : "top";
      return draw();
    }
    const item = sel && sel.kind === "part" && selected();
    if (!item) return say("Select a part to put it on the other side of the board.");
    const ref = sel.ref;
    const to = (item.side || "top") === "top" ? "bottom" : "top";
    let stayed = 0;
    change("", () => {
      // Flipped over, the part mirrors left to right before it turns. Seen in the top view, that mirrors the columns
      // when it is turned 0 or 180, and the rows when it is turned 90 or 270. A part with both ends given keeps them.
      if (!isHole(item.to)) {
        const across = (item.rotate || 0) % 180 === 0;
        stayed = turnLegs(ref, (dc, dr) => (across ? [-dc, dr] : [dc, -dr]));
      }
      if (to === "bottom") item.side = "bottom";
      else delete item.side;
    });
    say(`Put ${ref} on the ${to} of the board.${stayedNote(stayed)}`);
  }

  // A resistor's or a diode's pose: flat, standing on pin 1, standing on pin 2, and flat again.
  function cyclePose() {
    const item = sel && sel.kind === "part" && selected();
    const s = item && shape(sel.ref);
    if (!s || !s.entry.axial) return say("Select a resistor or a diode to lay it flat or stand it up.");
    const a = s.entry.axial;
    const ref = sel.ref;
    const [p1, p2] = [s.pins[0].hole, s.pins[1].hole];
    let d = [p2[0] - p1[0], p2[1] - p1[1]];
    const unit_ = d.map(Math.sign);
    const standing = Math.max(Math.abs(d[0]), Math.abs(d[1])) === 1;
    const was = p2;
    change("", () => {
      delete item.rotate;
      if (!standing) {
        d = Math.abs(d[0]) >= Math.abs(d[1]) ? [unit_[0] || 1, 0] : [0, unit_[1] || 1];
        delete item.stand;
      } else if ((item.stand || a.pins[0]) === a.pins[0]) {
        item.stand = a.pins[1];
      } else {
        const n = unit_[0] && unit_[1] ? Math.ceil(a.flat / Math.SQRT2) : a.flat;
        d = [unit_[0] * n, unit_[1] * n];
        delete item.stand;
      }
      item.to = [item.at[0] + d[0], item.at[1] + d[1]];
      // Pin 2's legs go where pin 2 goes.
      const [dc, dr] = [item.to[0] - was[0], item.to[1] - was[1]];
      moveLegs(ref, item.board, ([c, r]) => [c + dc, r + dr], a.pins[1]);
    });
    const now = shape(ref);
    say(now && now.words ? `${ref} ${poseWords(now.words)}.` : `Moved ${ref}.`);
  }

  function remove() {
    if (!sel) return;
    const s = sel;
    sel = null;
    change(s.kind === "part" ? `Took ${s.ref} off the board.` : s.kind === "trace" ? "Removed the wire." : "Removed the solder.", () => {
      if (s.kind === "part") {
        delete doc.parts[s.ref];
        // Its legs go with it.
        doc.traces = doc.traces.filter((t) => !(t.type === "leg" && t.part === s.ref));
      } else if (s.kind === "trace") doc.traces.splice(s.i, 1);
      else doc.blobs.splice(s.i, 1);
    });
  }

  function setTool(name) {
    if (name === "wire" && tool === "wire") wireKind = wireKind === "bare" ? "insulated" : "bare";
    if (draft && draft.kind === "solder") finishSolder();
    else if (draft) finish();
    placing = null;
    tool = name;
    say(name === "wire" ? `Wire: ${wireKind}.` : `${TOOLS[name]}.`);
    buttons();
    draw();
  }

  // Turn the view of one board a quarter turn: by 1 to the right, by -1 to the left. The board of the selection or
  // the cursor turns, else the first board.
  function turnView(by) {
    const item = selected();
    const b = boardById((item && item.board) || (cursor && cursor[0])) || boards()[0];
    if (!b) return;
    turns[b.id] = (b.turn + by + 4) % 4;
    keep("turn " + b.id, String(turns[b.id]));
    fitted = false;
    say(`${boards().length > 1 ? `Board ${b.id}` : "The board"} ${TURN_SAY[turns[b.id]]}.`);
    buttons();
    draw();
  }

  function setView(name) {
    view = name;
    remember("view", view);
    fitted = false;
    buttons();
    draw();
  }

  function cancel() {
    if (draft || placing) {
      const what = placing ? `${placing.ref} was not placed.` : "Stopped.";
      draft = null;
      placing = null;
      unask();
      say(what);
    } else if (sel) {
      sel = null;
    }
    draw();
  }

  // ---- events --------------------------------------------------------------------------------- //

  // The tooltip over the board: a part's ref, value and footprint, or a pin's name and net.
  function tip(e, X, Y) {
    const t = $("tip");
    const h = !drag && !placing && doc ? hit(X, Y) : null;
    if (!h || (h.kind !== "part" && h.kind !== "land")) {
      t.hidden = true;
      return;
    }
    const s = shape(h.ref);
    const e1 = (s && s.entry) || {};
    let text = `${h.ref}: ${e1.value || ""}`;
    if (h.pin) {
      const q = s.pins.find((p) => p.pin === h.pin);
      text = `${h.ref} pin ${h.pin}, ${q && q.net ? `on net ${q.net}` : "on no net"}`;
    } else if (e1.footprint) text += ` (${e1.footprint})`;
    t.textContent = text;
    t.hidden = false;
    const r = $("canvas").getBoundingClientRect ? $("canvas").getBoundingClientRect() : { left: 0, top: 0 };
    t.style.left = `${e.clientX - r.left + 14}px`;
    t.style.top = `${e.clientY - r.top + 14}px`;
  }

  svg.addEventListener("pointermove", (e) => {
    if (drag && drag.kind === "pan") {
      const u = unit();
      box.x = drag.box.x - (e.clientX - drag.from[0]) * u;
      box.y = drag.box.y - (e.clientY - drag.from[1]) * u;
      svg.setAttribute("viewBox", `${f(box.x)} ${f(box.y)} ${f(box.w)} ${f(box.h)}`);
      return;
    }
    const [X, Y] = point(e);
    const node = holeAt(X, Y);
    keyboard = false;
    tip(e, X, Y);
    if (drag && node && doc) dragTo(node);
    if (tool === "solder" && drag && drag.kind === "paint" && node) solderAt(node, true);
    if (String(node) !== String(cursor) || drag) {
      cursor = node;
      draw();
    }
  });

  // Move what is dragged to a hole.
  function dragTo(node) {
    const spec = drag.ref && doc.parts[drag.ref];
    const hole = [node[1], node[2]];
    if (drag.kind === "part" && spec) {
      const at = [hole[0] - drag.grab[0], hole[1] - drag.grab[1]];
      if (spec.board !== node[0] || !same(spec.at, at)) {
        shiftPart(drag.ref, node[0], at);
        drag.moved = true;
      }
    } else if (drag.kind === "end" && spec && node[0] === spec.board) {
      // An axial part's pin 2, on its own: the part now gives both ends.
      if (!isHole(spec.to) || !same(spec.to, hole)) {
        const was = shape(drag.ref).pins[1].hole;
        spec.to = hole;
        delete spec.rotate;
        if (Math.max(Math.abs(hole[0] - spec.at[0]), Math.abs(hole[1] - spec.at[1])) !== 1) delete spec.stand;
        moveLegs(drag.ref, spec.board, ([c, r]) => [c + hole[0] - was[0], r + hole[1] - was[1]], drag.pin);
        drag.moved = true;
      }
    } else if (drag.kind === "land" && spec && node[0] === spec.board) {
      const first = shape(drag.ref).pins[0].pin === drag.pin;
      if (first) {
        if (!same(spec.at, hole)) {
          spec.at = hole;
          drag.moved = true;
        }
      } else if (!spec.lands || !same(spec.lands[drag.pin], hole)) {
        spec.lands = { ...(spec.lands || {}), [drag.pin]: hole };
        drag.moved = true;
      }
    } else if (drag.kind === "insert") {
      // A new corner, once the pointer reaches a hole other than the one it started on, and never on an end.
      const t = doc.traces[drag.i];
      const ends = t && [t.path[0], t.path[t.path.length - 1]];
      if (t && node[0] === t.board && !same(drag.from, hole) && !ends.some((e) => same(e, hole))) {
        t.path.splice(drag.k, 0, hole);
        drag.kind = "corner";
        drag.moved = true;
      }
    } else if (drag.kind === "corner") {
      const t = doc.traces[drag.i];
      if (t && node[0] === t.board && !same(t.path[drag.k], hole)) {
        t.path[drag.k] = hole;
        drag.moved = true;
      }
    }
  }

  svg.addEventListener("pointerleave", () => {
    $("tip").hidden = true;
    if (drag) return;
    cursor = null;
    draw();
  });

  svg.addEventListener("pointerdown", (e) => {
    if (!doc || (e.button !== 0 && e.button !== 1)) return;
    svg.focus();
    const [X, Y] = point(e);
    const node = holeAt(X, Y);
    const pan = () => {
      drag = { kind: "pan", from: [e.clientX, e.clientY], box: { ...box } };
      svg.setPointerCapture(e.pointerId);
    };
    if (e.button === 1 || space) return pan();
    if (placing) return;
    if (!node && !hit(X, Y)) {
      // Empty canvas, off every board, part and wire: a drag moves the view, with every tool. A click clears the
      // selection.
      sel = null;
      draw();
      return pan();
    }
    if (tool === "solder") {
      if (node) {
        solderAt(node);
        drag = { kind: "paint" };
        svg.setPointerCapture(e.pointerId);
      }
      return;
    }
    if (tool !== "select") return;
    const h = hit(X, Y);
    if (!h) {
      sel = null;
      draw();
      return pan();
    }
    sel = h.kind === "part" || h.kind === "land" ? { kind: "part", ref: h.ref } : { kind: h.kind, i: h.i };
    const before = JSON.stringify(doc);
    if (h.kind === "land") drag = { kind: "land", ref: h.ref, pin: h.pin, before };
    else if (h.kind === "part" && node) {
      const spec = doc.parts[h.ref];
      const e1 = shape(h.ref).entry;
      const two = e1.axial && h.pin === e1.axial.pins[1];
      if (two) drag = { kind: "end", ref: h.ref, pin: h.pin, before };
      else if (spec.board === node[0]) drag = { kind: "part", ref: h.ref, grab: [node[1] - spec.at[0], node[2] - spec.at[1]], before };
    } else if (h.kind === "trace" && node && Array.isArray(doc.traces[h.i].path) && doc.traces[h.i].path.every(isHole)) {
      // A click selects the wire. A drag from a corner moves the corner. A drag from the middle of a segment adds a
      // corner once it reaches another hole.
      const t = doc.traces[h.i];
      const b = boardById(t.board);
      const u = unit();
      const k = t.path.findIndex((p) => Math.hypot(...holePx(b, ...p).map((v, j) => v - [X, Y][j])) < 8 * u);
      if (k >= 0) drag = { kind: "corner", i: h.i, k, before };
      else {
        const pts = t.path.map((p) => holePx(b, ...p));
        const seg = pts.findIndex((p, j) => j + 1 < pts.length && toSegment(p, pts[j + 1], [X, Y]) < 6 * u);
        if (seg >= 0) drag = { kind: "insert", i: h.i, k: seg + 1, from: [node[1], node[2]], before };
      }
    }
    if (drag) svg.setPointerCapture(e.pointerId);
    draw();
  });

  svg.addEventListener("pointerup", (e) => {
    if (drag) {
      const d = drag;
      drag = null;
      if (d.kind === "paint") return finishSolder();
      if (d.kind === "pan") return;
      if (d.kind === "corner" && doc.traces[d.i]) {
        // A corner dragged onto the next one: one hole, not two.
        const t = doc.traces[d.i];
        t.path = t.path.filter((p, j) => j === 0 || !same(p, t.path[j - 1]));
        if (t.path.length < 2) {
          doc = JSON.parse(d.before);
          say("A wire needs two holes or more, so the wire stays as it was.", true);
        }
      }
      if (JSON.stringify(doc) === d.before) d.moved = false; // a click, or a drag back to where it started
      if (d.moved) {
        // The drag changed the layout as it went. Undo takes it back to where it started.
        undo.push(d.before);
        redo = [];
        scheduleSave();
        const s = d.ref && shape(d.ref);
        say(d.kind === "end" && s && s.words ? `${d.ref} ${poseWords(s.words)}.` : d.kind === "corner" ? "Moved the wire." : `Moved ${d.ref}.`);
        buttons();
      }
      draw();
      return;
    }
    if (e.button !== 0 || !doc || (tool === "select" && !placing) || tool === "solder") return;
    const node = holeAt(...point(e));
    if (node) act(node);
  });

  svg.addEventListener("dblclick", () => {
    if (draft && draft.kind !== "solder") finish();
  });

  svg.addEventListener("wheel", (e) => {
    if (!box) return;
    e.preventDefault();
    // A pinch on a trackpad comes as a wheel with Ctrl held. Both zoom around the pointer.
    zoom(Math.exp(e.deltaY * (e.ctrlKey ? 0.01 : 0.002)), point(e));
  }, { passive: false });

  // A part dragged from the list: it follows the pointer over the board and lands where it is let go.
  window.addEventListener("pointermove", (e) => {
    if (!placing || !placing.held) return;
    placing.moved = true;
    const r = svg.getBoundingClientRect ? svg.getBoundingClientRect() : null;
    const over = r && e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    const node = over ? holeAt(...point(e)) : null;
    if (String(node) !== String(cursor)) {
      cursor = node;
      draw();
    }
  });
  window.addEventListener("pointerup", () => {
    if (!placing || !placing.held) return;
    placing.held = false;
    if (cursor) return place(cursor);
    if (placing.moved) {
      say(`${placing.ref} was not placed.`);
      placing = null;
    }
    draw();
  });

  window.addEventListener("keydown", (e) => {
    const t = e.target;
    if (t instanceof HTMLInputElement || t instanceof HTMLSelectElement || t instanceof HTMLTextAreaElement) return;
    const mod = e.metaKey || e.ctrlKey;
    const key = e.key.toLowerCase();
    if (mod && key === "z") {
      e.preventDefault();
      return e.shiftKey ? step(redo, undo, "Redone.") : step(undo, redo, "Undone.");
    }
    if (mod && key === "y") {
      e.preventDefault();
      return step(redo, undo, "Redone.");
    }
    if (mod || e.altKey || !doc) return;
    const onButton = t instanceof HTMLButtonElement;
    if (key === " " && !onButton && !cursor) {
      space = true;
      $("canvas").className = "pan";
    }
    const arrows = { arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, -1], arrowdown: [0, 1] };
    if (arrows[key] && !onButton) {
      e.preventDefault();
      return move(...arrows[key]);
    }
    if ((key === "enter" || key === " ") && !onButton) {
      e.preventDefault();
      if (draft && draft.kind === "solder" && key === "enter") return finishSolder();
      if (draft && (key === "enter" || !cursor)) return finish();
      if (!cursor) return moveCursor(0, 0);
      keyboard = true;
      return act(cursor);
    }
    if (key === "escape") return cancel();
    if (key === "delete" || key === "backspace") {
      e.preventDefault();
      return remove();
    }
    if (key === "r") return rotate();
    if (key === "f") return flip();
    if (key === "p") return cyclePose();
    if (key === "l" && !$("ask").hidden) return $("ask").querySelector && $("ask").querySelector("button").click();
    if (key === "t") return setView(view === "top" ? "bottom" : "top");
    if (key === "q") return turnView(-1);
    if (key === "e") return turnView(1);
    if (KEYS[key]) return setTool(KEYS[key]);
  });
  window.addEventListener("keyup", (e) => {
    if (e.key === " ") {
      space = false;
      $("canvas").className = "";
    }
  });

  // Ask before the page closes on a change not saved yet.
  window.addEventListener("beforeunload", (e) => {
    if (saveTimer || saving_ || unsaved) {
      e.preventDefault();
      e.returnValue = "";
    }
  });

  // A part from the list, picked up with the pointer.
  document.addEventListener("pointerdown", (e) => {
    const b = e.target && e.target.closest && e.target.closest("button[data-ref]");
    if (!b || !doc || doc.parts[b.dataset.ref] || b.disabled) return;
    pickUp(b.dataset.ref, true);
    e.preventDefault();
  });

  function pickUp(ref, held) {
    const e1 = firstEntry(ref);
    // An off-board part has no side. It shows in hand as it will be saved, with its leads to the right of pin 1.
    placing = { ref, side: e1.offboard ? "top" : view, rotate: 0, offboard: e1.offboard, held, moved: false };
    sel = null;
    draft = null;
    unask();
    if (!held) {
      svg.focus();
      if (!cursor) moveCursor(0, 0);
    }
    draw();
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("button, input[type=checkbox]");
    if (!b) return;
    if (b.dataset.tool) return setTool(b.dataset.tool);
    if (b.dataset.kind) {
      // Only the Wire tool shows the choice, so the tool stays as it is.
      wireKind = b.dataset.kind;
      if (draft && draft.type !== "leg" && draft.kind !== "solder") draft.type = wireKind;
      say(`Wire: ${wireKind}.`);
      buttons();
      return draw();
    }
    if (b.id === "view") return setView(view === "top" ? "bottom" : "top");
    if (b.id === "turn-left") return turnView(-1);
    if (b.id === "turn-right") return turnView(1);
    if (b.id === "zoom-in") return zoom(1 / 1.25);
    if (b.id === "zoom-out") return zoom(1.25);
    if (b.id === "fit") {
      fit();
      return draw();
    }
    if (!doc) return; // nothing to change: no layout.json yet, or one the editor refuses
    if (b.dataset.eye) {
      const ref = b.dataset.eye;
      if (hidden.has(ref)) hidden.delete(ref);
      else hidden.add(ref);
      return draw();
    }
    if (b.dataset.ref) {
      const ref = b.dataset.ref;
      if (doc.parts[ref]) {
        sel = { kind: "part", ref };
        placing = null;
        say(`Selected ${ref}.`);
      } else if (!placing || placing.ref !== ref) {
        pickUp(ref, false);
      }
      return draw();
    }
    const what = b.dataset.act;
    if (what === "leg") {
      if (draft && draft.kind !== "solder") Object.assign(draft, { type: "leg", part: b.dataset.refPin, pin: b.dataset.pin });
      unask();
      say(`The wire is ${b.dataset.refPin} pin ${b.dataset.pin}'s own leg.`);
      return draw();
    }
    if (what === "show-all") {
      hidden.clear();
      return draw();
    }
    if (what === "rotate") return rotate();
    if (what === "flip") return flip();
    if (what === "pose") return cyclePose();
    if (what === "remove") return remove();
    if (what === "offboard") {
      const item = selected();
      const e1 = entry(item.board, sel.ref) || {};
      return change(b.checked ? `${sel.ref} is off the board. It is wired in from outside.` : `${sel.ref} is on the board.`, () => {
        if (b.checked === Boolean(e1.offboard)) delete item.offboard;
        else item.offboard = b.checked;
        if (!b.checked) delete item.lands;
        // Off the board, a part has no body, so it has no ends to stand on either.
        if (b.checked) for (const k of ["to", "stand"]) delete item[k];
      });
    }
    if (what === "add-board") {
      const id = nextBoard();
      const preset = (doc.boards[0] && doc.boards[0].preset) || "proto-70x30";
      fitted = false;
      return change(`Added board ${id}. It shows after the build.`, () => doc.boards.push({ id, preset }));
    }
    const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
    if (what === "remove-board") {
      const id = doc.boards[1].id;
      const parts = Object.values(doc.parts).filter((p) => p.board === id).length;
      const wires = doc.traces.filter((t) => t.board === id).length;
      const blobs = doc.blobs.filter((x) => x.board === id).length;
      const lost = [count(parts, "part", "parts"), count(wires, "wire", "wires"), count(blobs, "blob", "blobs")];
      if (parts + wires + blobs && !confirm(`Remove board ${id}? This also removes ${lost[0]}, ${lost[1]} and ${lost[2]} from layout.json.`)) {
        return say(`Board ${id} stays.`);
      }
      sel = null;
      fitted = false;
      return change(`Removed board ${id}, with its parts, wires and blobs.`, () => {
        doc.boards.splice(1, 1);
        for (const [ref, p] of Object.entries(doc.parts)) if (p.board === id) delete doc.parts[ref];
        doc.traces = doc.traces.filter((t) => t.board !== id);
        doc.blobs = doc.blobs.filter((x) => x.board !== id);
      });
    }
    if (what === "clear") {
      const parts = Object.keys(doc.parts).length;
      const wires = doc.traces.length;
      const blobs = doc.blobs.length;
      const q = `Clear the board? This takes ${count(parts, "part", "parts")} off the board and removes ${count(wires, "wire", "wires")} and ${count(blobs, "piece of solder", "pieces of solder")}. The boards stay. Undo brings it all back.`;
      if (!confirm(q)) return say("The board stays as it is.");
      sel = null;
      lastPlaced = null;
      return change("Cleared the board. Drag a part from the list onto the board to start.", () => {
        doc.parts = {};
        doc.traces = [];
        doc.blobs = [];
      });
    }
  });

  document.addEventListener("change", (e) => {
    const s = e.target;
    if (s.id === "lines") {
      lineMode = s.value;
      remember("lines", lineMode);
      return draw();
    }
    if (s.id === "order") {
      order = s.value === "sheet" ? "sheet" : "next";
      keep("order", order);
      return draw();
    }
    if (s.dataset && s.dataset.board !== undefined && s.value) {
      const spec = doc.boards[Number(s.dataset.board)];
      fitted = false;
      change(`Board ${spec.id} is now ${s.value}. It shows after the build.`, () => {
        spec.preset = s.value;
      });
    }
  });

  $("undo").addEventListener("click", () => step(undo, redo, "Undone."));
  $("redo").addEventListener("click", () => step(redo, undo, "Redone."));
  $("start-go").addEventListener("click", () =>
    inTurn(async () => {
      doc = normal({ version: 1, boards: [{ id: "A", preset: $("start-preset").value }], parts: {}, traces: [], blobs: [] });
      showStart(false);
      // The tag of a missing file, from the first read, lets the server write it only if it is still missing.
      if (await save()) say("Started layout.json. The board shows after the build.");
      draw();
    }),
  );

  // The server rebuilds when a project file changes, and says so here.
  const events = new EventSource("/__uglyboard/events");
  events.addEventListener("built", () => {
    buildProblems = null;
    inTurn(() => refresh(false));
  });
  events.addEventListener("problems", (e) => {
    const p = JSON.parse(e.data);
    buildProblems = p.kind === "build" ? p.lines : null;
    panels();
  });

  buttons();
  inTurn(() => refresh(true));
})();
