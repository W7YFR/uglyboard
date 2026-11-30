// Runs the layout editor (src/uglyboard/templates/editor.js) under node, against a fake DOM and an in-memory
// layout.json behind a fake server. The fake server answers as uglyboard serve does: an ETag on each read, and a 412
// on a write whose If-Match no longer matches the file.
import { createHash } from "node:crypto";
import fs from "node:fs";

const SRC = fs.readFileSync(new URL("../../src/uglyboard/templates/editor.js", import.meta.url), "utf8");
const MISSING = '"missing"';
const tagOf = (text) => (text === null ? MISSING : '"' + createHash("sha256").update(text).digest("hex").slice(0, 32) + '"');

export const wait = (ms) => new Promise((r) => setTimeout(r, ms));
// Long enough for a change to be saved: the editor saves 300 ms after the last change.
export const saved = () => wait(450);

// A small board and one two-pin part, R1, with pins 2 holes apart, in every pose, as the build would report them.
export function report(extra = {}) {
  const turn = (dc, dr, side, rotate) => {
    if (side === "bottom") dc = -dc;
    for (let k = 0; k < rotate / 90; k++) [dc, dr] = [-dr, dc];
    return [dc, dr];
  };
  const poses = {};
  for (const side of ["top", "bottom"]) {
    for (const rotate of [0, 90, 180, 270]) {
      const [c, r] = turn(2, 0, side, rotate);
      poses[`${side} ${rotate}`] = { pins: [["1", 0, 0], ["2", c, r]], body: [-1, -1, 1 + Math.abs(c) * 2.54, 1 + Math.abs(r) * 2.54] };
    }
  }
  const cols = 10;
  const rows = 8;
  const letters = "ABCDEFGHIJ";
  return {
    problems: [],
    todo: "",
    ratsnest: [],
    unplaced: [],
    parts: {},
    boards: {
      A: {
        name: "test", cols, rows, pitch: 2.54, width: 30, height: 25, first_hole: [3.57, 3.61], hole: 1, pad: 2,
        copper: "both", mounting_holes: [], groups: [],
        col_labels: [...Array(cols)].map((_, c) => String(c + 1)),
        row_labels: [...Array(rows)].map((_, r) => letters[r]),
        names: [...Array(rows)].map((_, r) => [...Array(cols)].map((_, c) => letters[r] + (c + 1))),
      },
    },
    catalog: { A: { R1: { value: "10k", offboard: false, poses, offboard_poses: poses, nets: { 1: "N1", 2: "GND" } } } },
    ...extra,
  };
}

// The editor on a page, with layout.json holding `text` (null for no file). Returns handles to drive it. `server`
// changes how the fake server answers a write: `down` makes it fail as a network failure does, `slow` holds each
// write that many ms, and `before` runs as a write arrives. `stored` is what the browser kept for the page, in
// sessionStorage and localStorage both.
export function editor(text, rep = report(), { confirm = () => true, stored = {} } = {}) {
  const disk = { text };
  const server = { down: false, slow: 0, before: null };
  const puts = [];
  const els = {};
  const el = (id) =>
    (els[id] ||= {
      id, hidden: false, textContent: "", innerHTML: "", className: "", disabled: false, style: {}, options: [],
      value: "proto-70x30", l: {},
      attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute() {}, addEventListener(type, f) { this.l[type] = f; }, focus() {},
      setPointerCapture() {},
      // The screen is the drawing: a point on screen is the same point in the drawing's px.
      createSVGPoint: () => ({ x: 0, y: 0, matrixTransform() { return { x: this.x, y: this.y }; } }),
      getScreenCTM: () => ({ inverse() {} }),
    });
  el("editor-data").textContent = JSON.stringify({
    layout: "/layout.json", report: "/out/layout-report.json", layoutPage: "/out/layout.html", schematics: null,
    presets: { "proto-70x30": { width: 70, height: 30, cols: 24, rows: 10 } },
  });
  el("start").hidden = true;
  const on = {};
  const events = {};
  const respond = (status, body = "", tag = null) => ({
    status, ok: status >= 200 && status < 300,
    headers: { get: (name) => (name.toLowerCase() === "etag" ? tag : null) },
    text: async () => body,
  });
  const globals = {
    document: { getElementById: el, querySelectorAll: () => [], addEventListener: (type, f) => (on[type] = f) },
    window: { addEventListener: (type, f) => (on[`window ${type}`] = f) },
    sessionStorage: { getItem: (k) => stored[k] ?? null, setItem() {} },
    localStorage: { getItem: (k) => stored[k] ?? null, setItem: (k, v) => (stored[k] = v) },
    HTMLInputElement: class {}, HTMLSelectElement: class {}, HTMLTextAreaElement: class {}, HTMLButtonElement: class {},
    EventSource: class { addEventListener(type, f) { events[type] = f; } },
    confirm,
    fetch: async (url, opt = {}) => {
      if (url === "/layout.json" && opt.method === "PUT") {
        if (server.before) server.before();
        if (server.down) throw new TypeError("Failed to fetch");
        if (server.slow) await wait(server.slow);
        const want = opt.headers && opt.headers["If-Match"];
        if (want !== undefined && want !== tagOf(disk.text)) return respond(412, "layout.json changed on disk.");
        disk.text = opt.body;
        puts.push(opt.body);
        return respond(204, "", tagOf(disk.text));
      }
      if (url === "/layout.json") return disk.text === null ? respond(404, "", MISSING) : respond(200, disk.text, tagOf(disk.text));
      if (url === "/out/layout-report.json") return rep ? respond(200, JSON.stringify(rep)) : respond(404);
      throw new Error(`unexpected fetch ${url}`);
    },
  };
  new Function(...Object.keys(globals), SRC)(...Object.values(globals));

  const key = (k, extra = {}) =>
    on["window keydown"]({ key: k, target: {}, preventDefault() {}, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, ...extra });
  const click = (dataset, extra = {}) => on.click({ target: { closest: () => ({ dataset, ...extra }) } });
  return {
    disk, puts, el, key, click, server, stored,
    on,
    // The pointer at a hole of board A, as report() makes it, in the top view or the bottom view.
    at: (c, r, bottom = false) => {
      const x = 3.57 + c * 2.54;
      return [(10 + (bottom ? 30 - x : x)) * 8, (16 + 3.61 + r * 2.54) * 8];
    },
    pointer: (type, [x, y], target = "board") => {
      const e = { button: 0, clientX: x, clientY: y, pointerId: 1, preventDefault() {} };
      if (target === "window") on[`window ${type}`](e);
      else el(target).l[type](e);
    },
    status: () => el("status").textContent,
    // Whether the page asks before it closes.
    unload: () => {
      const e = { prevented: false, preventDefault() { this.prevented = true; } };
      on["window beforeunload"](e);
      return e.prevented;
    },
    built: () => events.built(),
    layout: () => JSON.parse(disk.text),
  };
}
