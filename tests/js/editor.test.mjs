// The layout editor's reading and saving of layout.json, and its edits, run under node. tests/test_editor_js.py
// runs this file.
import assert from "node:assert/strict";
import { test } from "node:test";
import { editor, report, saved, wait } from "./harness.mjs";

const LAYOUT = {
  version: 1,
  boards: [{ id: "A", preset: "proto-70x30" }],
  parts: { R1: { board: "A", at: [3, 3] } },
  traces: [],
  blobs: [],
};
const text = (layout) => JSON.stringify(layout, null, 1) + "\n";

// Select R1 and move it one hole right, which saves layout.json.
async function nudge(ed) {
  ed.click({ ref: "R1" });
  ed.key("ArrowRight");
  await saved();
}

test("Start the layout writes layout.json once", async () => {
  const ed = editor(null);
  await wait(50);
  assert.equal(ed.el("start").hidden, false);
  ed.el("start-go").l.click();
  await wait(50);
  assert.equal(ed.puts.length, 1);
  assert.deepEqual(ed.layout().boards, [{ id: "A", preset: "proto-70x30" }]);
  assert.match(ed.status(), /^Started layout\.json\./);
});

test("an outside edit back to an older text is loaded, not written over", async () => {
  const ed = editor(text(LAYOUT));
  await wait(50);
  await nudge(ed);
  const older = ed.disk.text; // R1 at [4, 3], as the editor wrote it
  await nudge(ed);
  assert.deepEqual(ed.layout().parts.R1.at, [5, 3]);
  ed.disk.text = older; // as `git checkout layout.json` would
  ed.built();
  await wait(50);
  assert.match(ed.status(), /changed outside the editor/);
  assert.equal(ed.disk.text, older);
  await nudge(ed); // the next change starts from the file on disk
  assert.deepEqual(ed.layout().parts.R1.at, [5, 3]);
});

test("a save after an outside edit gets a 412, and the file on disk wins", async () => {
  const ed = editor(text(LAYOUT));
  await wait(50);
  ed.click({ ref: "R1" });
  ed.key("ArrowRight"); // a save is now waiting
  const outside = text({ ...LAYOUT, parts: { R1: { board: "A", at: [7, 7] } } });
  ed.disk.text = outside; // before the editor saves, and before any build event
  await saved();
  assert.equal(ed.puts.length, 0);
  assert.equal(ed.disk.text, outside);
  assert.equal(
    ed.status(),
    "Your last change was not saved. layout.json changed on disk, so the editor loaded the file from disk. Undo starts again from here.",
  );
  assert.equal(ed.el("save-state").textContent, "");
  await nudge(ed);
  assert.deepEqual(ed.layout().parts.R1.at, [8, 7]);
});

for (const [name, bad, words] of [
  ["a list", "[]\n", /must hold one object/],
  ["boards as an object", '{"boards": {}}\n', /boards must be a list/],
  ["parts as a list", '{"parts": []}\n', /parts must be an object/],
  ["a trace that is not an object", '{"traces": [1]}\n', /traces entry 1 must be an object/],
]) {
  test(`a layout.json with ${name} is refused, not replaced`, async () => {
    const ed = editor(bad);
    await wait(50);
    assert.match(ed.status(), words);
    assert.match(ed.status(), /changes nothing until the file is fixed/);
    ed.click({ act: "add-board" });
    ed.key("ArrowRight");
    await saved();
    assert.equal(ed.puts.length, 0);
    assert.equal(ed.disk.text, bad);
  });
}

test("Add board on a layout with no boards adds board A", async () => {
  const ed = editor(text({ ...LAYOUT, boards: [], parts: {} }));
  await wait(50);
  ed.click({ act: "add-board" });
  await saved();
  assert.deepEqual(ed.layout().boards, [{ id: "A", preset: "proto-70x30" }]);
});

test("Remove board asks first, with what it removes", async () => {
  let asked = "";
  const two = { ...LAYOUT, boards: [...LAYOUT.boards, { id: "B", preset: "proto-70x30" }], parts: { R1: { board: "B", at: [1, 1] } } };
  const ed = editor(text(two), report(), { confirm: (q) => ((asked = q), false) });
  await wait(50);
  ed.click({ act: "remove-board" });
  await saved();
  assert.equal(asked, "Remove board B? This also removes 1 part, 0 wires and 0 blobs from layout.json.");
  assert.equal(ed.puts.length, 0);
  assert.equal(ed.status(), "Board B stays.");
});

const LEGGED = { ...LAYOUT, traces: [{ type: "leg", board: "A", part: "R1", pin: "2", path: [[5, 3], [5, 5]] }] };

test("Turn takes the part's legs with it", async () => {
  const ed = editor(text(LEGGED));
  await wait(50);
  ed.click({ ref: "R1" });
  ed.key("r"); // a quarter turn clockwise, seen from the top: pin 2 goes from [5, 3] to [3, 5]
  await saved();
  const lay = ed.layout();
  assert.equal(lay.parts.R1.rotate, 90);
  assert.deepEqual(lay.traces[0].path, [[3, 5], [1, 5]]);
});

test("Flip takes the part's legs with it", async () => {
  const ed = editor(text(LEGGED));
  await wait(50);
  ed.click({ ref: "R1" });
  ed.key("f"); // flipped over, pin 2 goes from [5, 3] to [1, 3]
  await saved();
  const lay = ed.layout();
  assert.equal(lay.parts.R1.side, "bottom");
  assert.deepEqual(lay.traces[0].path, [[1, 3], [1, 5]]);
});

test("a locked leg stays where it is, and the editor says so", async () => {
  const locked = { ...LEGGED, traces: [{ ...LEGGED.traces[0], locked: true }] };
  const ed = editor(text(locked));
  await wait(50);
  ed.click({ ref: "R1" });
  ed.key("r");
  await saved();
  assert.deepEqual(ed.layout().traces[0].path, [[5, 3], [5, 5]]);
  assert.match(ed.status(), /Its locked leg stays where it is\./);
});

test("a trace type from disk is never drawn as markup", async () => {
  const evil = { ...LAYOUT, traces: [{ type: '"><img src=x onerror=alert(1)>', board: "A", path: [[0, 0], [1, 0]] }] };
  const ed = editor(text(evil));
  await wait(50);
  const drawn = ed.el("layer-board").innerHTML + ed.el("layer-items").innerHTML;
  assert.ok(drawn.includes('class="pcb"'), "the board is drawn");
  assert.ok(!drawn.includes("<img"));
});

test("Undo clears the selection, so Delete never removes another wire", async () => {
  // Two wires. Delete the first, select the second (now first in the list), then Undo. The selection must not now
  // point at the first wire, which Undo put back in that place.
  const two = { ...LAYOUT, traces: [{ type: "bare", board: "A", path: [[0, 0], [0, 2]] }, { type: "bare", board: "A", path: [[2, 0], [2, 2]] }] };
  const ed = editor(text(two));
  await wait(50);
  ed.key("ArrowRight"); // nothing is selected, so this puts the cursor on the first hole, A1
  ed.key("Enter"); // selects the wire at A1
  ed.key("Delete");
  ed.key("ArrowRight");
  ed.key("ArrowRight"); // the cursor to A3
  ed.key("Enter"); // selects the other wire
  ed.key("z", { metaKey: true }); // Undo: the first wire is back
  ed.key("Delete");
  await saved();
  assert.equal(ed.layout().traces.length, 2);
});

test("a save that fails on the network says so, and is tried again", async () => {
  const ed = editor(text(LAYOUT));
  await wait(50);
  ed.server.down = true;
  await nudge(ed);
  assert.equal(ed.el("save-state").textContent, "Not saved");
  assert.match(ed.status(), /^The editor could not save layout\.json\. Failed to fetch\. It tries again in a few seconds\.$/);
  assert.ok(ed.unload(), "the page asks before it closes");
  ed.server.down = false;
  ed.built(); // the next build tries again
  await saved();
  assert.deepEqual(ed.layout().parts.R1.at, [4, 3]);
  assert.equal(ed.el("save-state").textContent, "Saved");
  assert.ok(!ed.unload());
});

test("Start the layout after another start wrote the file loads that file", async () => {
  const ed = editor(null);
  await wait(50);
  const other = text({ ...LAYOUT, boards: [{ id: "A", preset: "proto-60x40" }] });
  ed.server.before = () => {
    ed.disk.text ??= other; // written by another editor just before this one
  };
  ed.el("start-go").l.click();
  await wait(300);
  assert.equal(ed.puts.length, 0);
  assert.equal(ed.disk.text, other);
  assert.match(ed.status(), /^Your last change was not saved\. layout\.json changed on disk/);
});

test("a change made while a save is on its way is saved after it, with the new tag", async () => {
  const ed = editor(text(LAYOUT));
  await wait(50);
  ed.server.slow = 200;
  ed.click({ ref: "R1" });
  ed.key("ArrowRight");
  await wait(350); // the first save is on its way
  ed.key("ArrowRight");
  await wait(1500);
  assert.equal(ed.puts.length, 2);
  assert.deepEqual(ed.layout().parts.R1.at, [5, 3]);
  assert.equal(ed.el("save-state").textContent, "Saved");
});

test("a save queued behind a load from disk is dropped, not written over the file", async () => {
  const ed = editor(text(LAYOUT));
  await wait(50);
  ed.click({ ref: "R1" });
  ed.key("ArrowRight");
  const outside = '{"version": 1, "boards": [{"id": "A", "preset": "proto-70x30"}], "parts": {}}\n';
  ed.disk.text = outside;
  ed.built(); // the load runs before the save
  await saved();
  assert.equal(ed.disk.text, outside); // as written outside, not reformatted
  assert.equal(ed.puts.length, 0);
});

test("Clear the board asks first, and Undo brings it back", async () => {
  let asked = "";
  const ed = editor(text(LEGGED), report(), { confirm: (q) => ((asked = q), true) });
  await wait(50);
  ed.click({ act: "clear" });
  await saved();
  assert.equal(asked, "Clear the board? This takes 1 part off the board and removes 1 wire and 0 pieces of solder. The boards stay. Undo brings it all back.");
  assert.deepEqual(ed.layout().parts, {});
  assert.deepEqual(ed.layout().boards, LAYOUT.boards);
  ed.key("z", { metaKey: true });
  await saved();
  assert.deepEqual(ed.layout().parts.R1.at, [3, 3]);
});

test("the Wire tool writes bare or insulated wire on the side in view", async () => {
  const ed = editor(text({ ...LAYOUT, parts: {} }));
  await wait(50);
  ed.key("w"); // bare wire
  ed.key("ArrowRight"); // the cursor to A1
  ed.key("Enter"); // the wire starts
  ed.key("ArrowRight");
  ed.key("ArrowDown"); // a slant, to B2
  ed.key(" "); // a corner
  ed.key("Enter"); // done
  ed.key("w"); // insulated wire now
  ed.key("t"); // from the bottom
  ed.key("Enter");
  ed.key("ArrowLeft"); // left on screen, right on the board
  ed.key(" ");
  ed.key("Enter");
  await saved();
  assert.deepEqual(ed.layout().traces, [
    { type: "bare", board: "A", path: [[0, 0], [1, 1]], side: "top" },
    { type: "insulated", board: "A", path: [[1, 1], [2, 1]] },
  ]);
});

test("a wire that starts at a pin can be the pin's own leg", async () => {
  const ed = editor(text(LAYOUT));
  await wait(50);
  ed.key("w");
  ed.key("t"); // from the bottom
  for (let i = 0; i < 4; i++) ed.key("ArrowLeft"); // to D4, R1 pin 1, at [3, 3] (mirrored on screen)
  for (let i = 0; i < 3; i++) ed.key("ArrowDown");
  ed.key("Enter");
  assert.equal(ed.el("ask").hidden, false);
  assert.match(ed.el("ask").innerHTML, /This wire starts at R1 pin 1\. Use the pin's own leg\?/);
  ed.click({ act: "leg", refPin: "R1", pin: "1" });
  ed.key("ArrowDown");
  ed.key(" ");
  ed.key("Enter");
  await saved();
  assert.deepEqual(ed.layout().traces, [{ type: "leg", board: "A", path: [[3, 3], [3, 4]], part: "R1", pin: "1" }]);
});

test("Solder next to other solder joins it into one piece", async () => {
  const ed = editor(text({ ...LAYOUT, parts: {}, traces: [{ type: "bridge", board: "A", path: [[0, 0], [1, 0]] }] }));
  await wait(50);
  ed.key("s");
  ed.key("t"); // the bottom, where the bridge is
  for (let i = 0; i < 3; i++) ed.key("ArrowLeft"); // the cursor to A3, mirrored on screen
  ed.key("Enter"); // A3, then A4 beside it
  ed.key("ArrowLeft");
  ed.key("Enter");
  ed.key("Enter");
  await saved();
  const lay = ed.layout();
  assert.deepEqual(lay.traces, []);
  assert.equal(lay.blobs.length, 1);
  assert.deepEqual(lay.blobs[0].holes.map(String).sort(), ["0,0", "1,0", "2,0", "3,0"]);
});

test("the line at the top says what to do next", async () => {
  const ed = editor(text({ ...LAYOUT, parts: {} }));
  await wait(50);
  assert.equal(ed.el("next").textContent, "Drag a part from the list onto the board. Start with R1.");
  ed.click({ ref: "R1" }); // in hand
  assert.match(ed.el("next").textContent, /^Click a hole for R1's pin 1/);
});

// ---- the pointer on the board ------------------------------------------------- //

const BASE = { ...LAYOUT, parts: {} };

// A press and a release at one spot, or a drag from one hole to another through the holes between.
function clickAt(ed, xy) {
  ed.pointer("pointermove", xy);
  ed.pointer("pointerdown", xy);
  ed.pointer("pointerup", xy);
}
function dragFrom(ed, from, ...to) {
  ed.pointer("pointermove", from);
  ed.pointer("pointerdown", from);
  for (const xy of to) ed.pointer("pointermove", xy);
  ed.pointer("pointerup", to[to.length - 1]);
}
const between = ([x1, y1], [x2, y2], t = 0.5) => [x1 + (x2 - x1) * t, y1 + (y2 - y1) * t];

test("a click on a wire selects it and changes nothing", async () => {
  const slant = { type: "bare", board: "A", path: [[0, 0], [3, 1]] };
  const straight = { type: "bare", board: "A", path: [[0, 2], [5, 2]] };
  const before = text({ ...BASE, traces: [slant, straight] });
  const ed = editor(before);
  await wait(50);
  clickAt(ed, between(ed.at(0, 0), ed.at(3, 1))); // the middle of the slant, between holes
  clickAt(ed, between(ed.at(0, 2), ed.at(1, 2), 0.45)); // near one end of the straight wire
  await saved();
  assert.equal(ed.puts.length, 0);
  assert.equal(ed.disk.text, before);
  assert.match(ed.el("selected").innerHTML, /Bare wire/);
});

test("dragging a corner moves it", async () => {
  const ed = editor(text({ ...BASE, traces: [{ type: "bare", board: "A", path: [[0, 0], [3, 0], [3, 3]] }] }));
  await wait(50);
  dragFrom(ed, ed.at(3, 0), ed.at(4, 1), ed.at(5, 1));
  await saved();
  assert.deepEqual(ed.layout().traces[0].path, [[0, 0], [5, 1], [3, 3]]);
});

test("dragging the middle of a wire to another hole adds a corner there", async () => {
  const ed = editor(text({ ...BASE, traces: [{ type: "bare", board: "A", path: [[0, 0], [4, 0]] }] }));
  await wait(50);
  dragFrom(ed, ed.at(2, 0), ed.at(2, 1), ed.at(2, 2));
  await saved();
  assert.deepEqual(ed.layout().traces[0].path, [[0, 0], [2, 2], [4, 0]]);
});

test("a drag from the middle of a wire onto its end adds no corner", async () => {
  const before = text({ ...BASE, traces: [{ type: "bare", board: "A", path: [[0, 0], [4, 0]] }] });
  const ed = editor(before);
  await wait(50);
  dragFrom(ed, ed.at(2, 0), ed.at(3, 0), ed.at(4, 0));
  await saved();
  assert.equal(ed.puts.length, 0);
});

test("a corner dragged onto the next one leaves one hole there", async () => {
  const ed = editor(text({ ...BASE, traces: [{ type: "bare", board: "A", path: [[0, 0], [2, 0], [4, 0]] }] }));
  await wait(50);
  dragFrom(ed, ed.at(2, 0), ed.at(3, 0), ed.at(4, 0));
  await saved();
  assert.deepEqual(ed.layout().traces[0].path, [[0, 0], [4, 0]]);
});

// R1 as an off-board part, its pin 2 landing 2 holes right of pin 1.
function offboard() {
  const rep = report();
  rep.catalog.A.R1.offboard = true;
  return rep;
}

test("dragging a flying lead's tag moves the hole it lands at", async () => {
  const ed = editor(text({ ...BASE, parts: { R1: { board: "A", at: [2, 2] } } }), offboard());
  await wait(50);
  dragFrom(ed, ed.at(4, 2), ed.at(5, 3), ed.at(6, 5));
  await saved();
  assert.deepEqual(ed.layout().parts.R1, { board: "A", at: [2, 2], lands: { 2: [6, 5] } });
  dragFrom(ed, ed.at(2, 2), ed.at(1, 3)); // pin 1 lands at at
  await saved();
  assert.deepEqual(ed.layout().parts.R1, { board: "A", at: [1, 3], lands: { 2: [6, 5] } });
});

test("an off-board part placed in the bottom view lands where it showed", async () => {
  const ed = editor(text(BASE), offboard());
  await wait(50);
  ed.key("t");
  ed.click({ ref: "R1" }); // in hand, with the cursor on A1
  for (let i = 0; i < 5; i++) ed.key("ArrowLeft"); // to [5, 0], mirrored on screen
  ed.key("ArrowDown");
  const shown = [...ed.el("layer-items").innerHTML.matchAll(/class="land" cx="([\d.]+)" cy="([\d.]+)"/g)].map((m) => [+m[1], +m[2]]);
  ed.key("Enter");
  await saved();
  const r1 = ed.layout().parts.R1;
  assert.deepEqual(r1, { board: "A", at: [5, 1] });
  const landed = [ed.at(5, 1, true), ed.at(7, 1, true)].map(([x, y]) => [+x.toFixed(1), +y.toFixed(1)]);
  assert.deepEqual(shown, landed);
});

// ---- resistors, off-board parts and solder ----------------------------------------------- //

function axial() {
  const rep = report();
  rep.catalog.A.R1.axial = { length: 6.3, diameter: 2.5, flat: 4, span: 9.3, pins: ["1", "2"] };
  return rep;
}

test("P takes pin 2's legs with pin 2", async () => {
  const leg = { type: "leg", board: "A", part: "R1", pin: "2", path: [[8, 3], [8, 5]] };
  const ed = editor(text({ ...BASE, parts: { R1: { board: "A", at: [3, 3], to: [8, 3] } }, traces: [leg] }), axial());
  await wait(50);
  ed.click({ ref: "R1" });
  ed.key("p"); // flat to standing on pin 1: pin 2 next to pin 1
  await saved();
  assert.deepEqual(ed.layout().parts.R1, { board: "A", at: [3, 3], to: [4, 3] });
  assert.deepEqual(ed.layout().traces[0].path, [[4, 3], [4, 5]]);
  assert.equal(ed.status(), "R1 stands on pin 1.");
});

test("Off the board takes away a part's ends", async () => {
  const ed = editor(text({ ...BASE, parts: { R1: { board: "A", at: [3, 3], to: [4, 3], stand: "2" } } }), axial());
  await wait(50);
  ed.click({ ref: "R1" });
  ed.click({ act: "offboard" }, { checked: true });
  await saved();
  assert.deepEqual(ed.layout().parts.R1, { board: "A", at: [3, 3], offboard: true });
});

test("solder that joins other solder keeps its notes", async () => {
  const bridge = { type: "bridge", board: "A", path: [[0, 0], [1, 0]], note: "ground strap" };
  const ed = editor(text({ ...BASE, traces: [bridge], blobs: [{ board: "A", holes: [[3, 0], [4, 0]], note: "spare" }] }));
  await wait(50);
  ed.key("s");
  ed.key("t");
  for (let i = 0; i < 3; i++) ed.key("ArrowLeft"); // A3, between the bridge and the blob
  ed.key("Enter");
  ed.key("Enter");
  await saved();
  const lay = ed.layout();
  assert.deepEqual(lay.traces, []);
  assert.deepEqual(lay.blobs.map((b) => [b.holes.map(String).sort(), b.note]), [[["0,0", "1,0", "2,0", "3,0", "4,0"], "spare / ground strap"]]);
});

test("solder never joins a locked piece", async () => {
  const bridge = { type: "bridge", board: "A", path: [[0, 0], [1, 0]], locked: true };
  const before = text({ ...BASE, traces: [bridge] });
  const ed = editor(before);
  await wait(50);
  ed.key("s");
  ed.key("t");
  for (let i = 0; i < 3; i++) ed.key("ArrowLeft");
  ed.key("Enter");
  ed.key("Enter");
  await saved();
  assert.equal(ed.disk.text, before);
  assert.equal(ed.status(), "The solder at hole A1 is locked, so new solder does not join it. Unlock it in layout.json first.");
});

test("a view the browser kept is used only when it is top or bottom", async () => {
  const ed = editor(text(BASE), report(), { stored: { "uglyboard.editor view": '<img src=x onerror="alert(1)">' } });
  await wait(50);
  assert.equal(ed.el("view").textContent, "Top");
});

// ---- round 4: the wire kind, panning, and what to place next ------------------- //

test("Bare and Insulated each pick that kind of wire, with the Wire tool on", async () => {
  const ed = editor(text(BASE));
  await wait(50);
  ed.click({ tool: "wire" });
  assert.equal(ed.el("wire-kind").hidden, false); // the choice shows only with the Wire tool
  const wire = (kind, row) => {
    ed.click({ kind });
    clickAt(ed, ed.at(0, row));
    clickAt(ed, ed.at(1, row));
    ed.key("Enter");
  };
  wire("bare", 0);
  wire("insulated", 1);
  wire("bare", 2);
  await saved();
  assert.deepEqual(ed.layout().traces.map((t) => t.type), ["bare", "insulated", "bare"]);
  ed.click({ tool: "select" });
  assert.equal(ed.el("wire-kind").hidden, true);
});

test("a drag on the empty canvas moves the view with any tool, and a click there clears the selection", async () => {
  const ed = editor(text(LAYOUT));
  await wait(50);
  for (const tool of ["wire", "solder", "select"]) {
    ed.click({ tool });
    const before = ed.el("board").attrs.viewBox;
    dragFrom(ed, [5, 5], [25, 15], [45, 25]);
    assert.notEqual(ed.el("board").attrs.viewBox, before, tool);
  }
  ed.click({ ref: "R1" });
  assert.match(ed.el("selected").innerHTML, /R1/);
  clickAt(ed, [5, 5]);
  assert.match(ed.el("selected").innerHTML, /Nothing is selected/);
  await saved();
  assert.equal(ed.puts.length, 0);
});

// U1 placed. J1 shares 2 nets with U1, J3 and R1 one each.
function parts(extra = {}) {
  const rep = report(extra);
  const poses = rep.catalog.A.R1.poses;
  const part = (nets) => ({ value: "", offboard: false, poses, offboard_poses: poses, nets });
  Object.assign(rep.catalog.A, {
    U1: part({ 1: "N1", 2: "N2" }),
    J1: part({ 1: "N1", 2: "N2" }),
    J3: part({ 1: "N2", 2: "X" }),
  });
  return rep;
}
const U1 = { ...BASE, parts: { U1: { board: "A", at: [1, 1] } } };

test("with U1 placed and nothing to wire, the editor says which part to place next", async () => {
  const ed = editor(text(U1), parts());
  await wait(50);
  assert.equal(ed.el("next").textContent, "U1 is placed. Next, place J1. J1 has 2 connections to U1.");
  assert.match(ed.el("parts").innerHTML, /data-ref="J1"[^]*?<span class="tag"[^>]*>Next<\/span><span class="why">2 connections to placed parts<\/span>/);
  ed.click({ ref: "U1" });
  assert.equal(ed.el("next").textContent, "U1 is placed. Next, place J1. J1 has 2 connections to U1. Arrow keys move U1 one hole.");
  const panel = ed.el("selected").innerHTML;
  assert.match(panel, /U1 connects to parts not placed yet:/);
  assert.deepEqual([...panel.matchAll(/data-ref="(\w+)">([^<]*)</g)].map((m) => m[2]), ["J1 (2 connections)", "J3 (1)", "R1 (1)"]);
  ed.click({ ref: "J3" }); // picks J3 up
  assert.match(ed.el("next").textContent, /^Click a hole for J3's pin 1/);
});

test("By sheet groups the parts under the sheets that draw them, and the choice is kept", async () => {
  const sheets = [{ title: "Hookup", refs: ["U1"] }, { title: "Jacks", refs: ["J3", "J1", "U1"] }];
  const ed = editor(text(U1), parts({ sheets }));
  await wait(50);
  assert.equal(ed.el("order-row").hidden, false);
  ed.on.change({ target: { id: "order", value: "sheet", dataset: {} } });
  const html = ed.el("parts").innerHTML;
  const order = [...html.matchAll(/<h[34]>(?:<span>)?([^<]+)|data-ref="(\w+)"/g)].map((m) => m[1] || m[2]);
  // Within a sheet, the next to place comes first. U1 shows under the first sheet that draws it.
  assert.deepEqual(order, ["Not placed (3)", "Jacks", "J1", "J3", "Not on a sheet", "R1", "Placed (1)", "Hookup", "U1"]);
  assert.equal(ed.stored["uglyboard.editor order"], "sheet");
});

test("a project with no sheets has no By sheet choice", async () => {
  const ed = editor(text(U1), parts({ sheets: [] }), { stored: { "uglyboard.editor order": "sheet" } });
  await wait(50);
  assert.equal(ed.el("order-row").hidden, true);
  assert.doesNotMatch(ed.el("parts").innerHTML, /<h4>/);
});

test("View connections takes the old name for Selected", async () => {
  const ed = editor(text(BASE), report(), { stored: { "uglyboard.editor lines": "part" } });
  await wait(50);
  assert.equal(ed.el("lines").value, "selected");
});

// ---- turning the view ----------------------------------------------------------- //

// Where hole (c, r) of board A shows on screen, at `turn` quarter turns right, from the top or the bottom. Worked out
// from which way the columns and rows run on screen, not from the editor's own mapping. Board A of report() is
// 30 × 25 mm. Its middle shows at the middle of the turned board, below the title.
const RIGHT = [1, 0];
const DOWN = [0, 1];
const LEFT = [-1, 0];
const UP = [0, -1];
const COLS = { top: [RIGHT, DOWN, LEFT, UP], bottom: [LEFT, UP, RIGHT, DOWN] }; // the way column numbers grow
const ROWS = [DOWN, LEFT, UP, RIGHT]; // the way row letters grow, from the top or the bottom
function seen(c, r, turn, side) {
  const [sw, sh] = turn % 2 ? [25, 30] : [30, 25];
  const x = 3.57 + c * 2.54 - 15;
  const y = 3.61 + r * 2.54 - 12.5;
  const [cx, cy] = COLS[side][turn];
  const [rx, ry] = ROWS[turn];
  return [(10 + sw / 2 + cx * x + rx * y) * 8, (16 + sh / 2 + cy * x + ry * y) * 8];
}

for (const side of ["top", "bottom"]) {
  for (const turn of [0, 1, 2, 3]) {
    test(`placing, wiring and solder land on the right holes, ${side} view, ${turn} quarter turns right`, async () => {
      const ed = editor(text(BASE));
      await wait(50);
      if (side === "bottom") ed.key("t");
      for (let k = 0; k < turn; k++) ed.key("e");
      const at = (c, r) => seen(c, r, turn, side);
      ed.click({ ref: "R1" }); // in hand
      clickAt(ed, at(2, 3));
      ed.click({ tool: "wire" });
      clickAt(ed, at(0, 5));
      clickAt(ed, at(3, 6));
      ed.key("Enter");
      ed.click({ tool: "solder" });
      dragFrom(ed, at(5, 1), at(6, 1), at(7, 1));
      await saved();
      const lay = ed.layout();
      assert.deepEqual(lay.parts.R1, side === "top" ? { board: "A", at: [2, 3] } : { board: "A", at: [2, 3], side: "bottom" });
      assert.deepEqual(lay.traces.map((t) => t.path), [[[0, 5], [3, 6]]]);
      assert.deepEqual(lay.blobs.map((x) => x.holes.map(String).sort()), [["5,1", "6,1", "7,1"]]);
      assert.equal(ed.stored["uglyboard.editor turn A"], turn ? String(turn) : undefined);
    });
  }
}

test("an arrow key moves a part the way it looks on screen, on a turned board", async () => {
  const ed = editor(text(LAYOUT)); // R1 at D4, [3, 3]
  await wait(50);
  ed.key("e"); // a quarter turn right: columns run down the screen, rows run to the left
  ed.click({ ref: "R1" });
  ed.key("ArrowRight"); // right on screen is back one row
  ed.key("ArrowDown"); // down on screen is on one column
  await saved();
  assert.deepEqual(ed.layout().parts.R1.at, [4, 2]);
  ed.key("t"); // from the bottom: columns now run up the screen
  ed.key("ArrowDown");
  await saved();
  assert.deepEqual(ed.layout().parts.R1.at, [3, 2]);
});

test("turning the view changes nothing in layout.json, and the browser keeps the turn", async () => {
  const ed = editor(text(LAYOUT));
  await wait(50);
  ed.key("q"); // a quarter turn left
  assert.equal(ed.status(), "The board is turned a quarter turn left.");
  ed.click({}, { id: "turn-right" }); // back the right way up
  ed.click({}, { id: "turn-right" });
  assert.equal(ed.status(), "The board is turned a quarter turn right.");
  await saved();
  assert.equal(ed.puts.length, 0);
  const again = editor(text(LAYOUT), report(), { stored: { "uglyboard.editor turn A": "1" } });
  await wait(50);
  again.click({ ref: "R1" });
  again.key("ArrowDown"); // kept turn: down on screen is on one column
  await saved();
  assert.deepEqual(again.layout().parts.R1.at, [4, 3]);
});

test("each view button on the canvas does what its key does", async () => {
  const byKey = editor(text(LAYOUT));
  const byButton = editor(text(LAYOUT));
  await wait(50);
  const press = (id) => byButton.click({}, { id });
  const same = (what) => {
    assert.equal(byButton.el("view").textContent, byKey.el("view").textContent, what);
    assert.equal(byButton.status(), byKey.status(), what);
    assert.equal(byButton.el("board").attrs.viewBox, byKey.el("board").attrs.viewBox, what);
  };
  assert.equal(byButton.el("view").textContent, "Top");
  assert.equal(byButton.el("view").attrs["aria-label"], "Viewing the top. Show the bottom (T)");
  byKey.key("t");
  press("view");
  same("T");
  assert.equal(byButton.el("view").textContent, "Bottom");
  byKey.key("e");
  press("turn-right");
  same("E");
  byKey.key("q");
  byKey.key("q");
  press("turn-left");
  press("turn-left");
  same("Q");
  const fitted = byButton.el("board").attrs.viewBox;
  press("zoom-in");
  assert.notEqual(byButton.el("board").attrs.viewBox, fitted);
  press("zoom-out");
  press("zoom-out");
  assert.notEqual(byButton.el("board").attrs.viewBox, fitted);
  press("fit");
  assert.equal(byButton.el("board").attrs.viewBox, fitted);
  await saved();
  assert.equal(byButton.puts.length, 0);
});
