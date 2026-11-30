// The board colors on layout.html and in the editor: the theme picker and, on layout.html, the Custom panel. The page
// writes no files. It remembers the choice in this browser only, and works without that memory. The editor shares
// the choice with layout.html: it names that page's path in the data as storeAs, so both
// pages use one key.
(() => {
  const D = JSON.parse(document.getElementById("theme-data").textContent);
  const KEY = "uglyboard.theme " + (D.storeAs || location.pathname);
  const dark = matchMedia("(prefers-color-scheme: dark)");
  const $ = (id) => document.getElementById(id);
  const style = $("theme-now");
  const select = $("theme");
  const panel = $("custom");
  const HEX = /^#[0-9a-f]{6}$/i;

  function remembered() {
    try {
      return JSON.parse(localStorage.getItem(KEY)) || {};
    } catch {
      return {};
    }
  }
  function remember() {
    try {
      localStorage.setItem(KEY, JSON.stringify({ choice, custom }));
    } catch {
      // The page works the same without it.
    }
  }

  const saved = remembered();
  let custom = saved.custom && saved.custom.colors ? saved.custom : null;
  let choice = [...select.options].some((o) => o.value === saved.choice) ? saved.choice : D.start;
  if (choice === "custom" && !custom) choice = D.start;

  const mode = () => (dark.matches ? "dark" : "light");
  // A choice by its name, for the middle of a sentence.
  const title = (id) => (id === "project" ? "this project's colors" : D.themes[id].title);

  // A choice's colors: { light, dark, opacity, base }. base is the built-in theme it starts from.
  function sets(id) {
    if (id === "project") return D.project;
    if (id === "custom") return { light: custom.colors, dark: custom.colors, opacity: custom.opacity, base: custom.base };
    const t = D.themes[id];
    return { light: t.light, dark: t.dark || t.light, opacity: t.opacity, base: id };
  }

  const decl = (colors, opacity) =>
    Object.entries(colors)
      .map(([k, v]) => `--${k.replaceAll("_", "-")}:${v}`)
      .join(";") + `;--body-opacity:${opacity}`;

  function apply() {
    const s = sets(choice);
    style.textContent =
      `.wrap .lay{${decl({ ...s.light, ...D.page.light }, s.opacity)}}` +
      `@media (prefers-color-scheme: dark){.wrap .lay{${decl({ ...s.dark, ...D.page.dark }, s.opacity)}}}`;
  }

  // Contrast, as uglyboard build measures it.
  function lum(c) {
    const v = [1, 3, 5].map((i) => {
      const x = parseInt(c.slice(i, i + 2), 16) / 255;
      return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
  }
  function ratio(a, b) {
    const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  }
  function blend(top, under, alpha) {
    const ch = (c, i) => parseInt(c.slice(i, i + 2), 16);
    return "#" + [1, 3, 5].map((i) => Math.round(alpha * ch(top, i) + (1 - alpha) * ch(under, i)).toString(16).padStart(2, "0")).join("");
  }
  function measure(colors, opacity) {
    const c = { ...colors, ...D.page[mode()] };
    for (const [through, under] of Object.entries(D.through)) c[through] = blend(c.body, c[under], opacity);
    const out = [];
    const seen = new Set();
    for (const [fg, under, kind, outline] of D.pairs) {
      const need = D.needs[kind];
      out.push({ fg, under, need, ratio: Math.max(ratio(c[fg], c[under]), outline ? ratio(c[outline], c[under]) : 0) });
      if (outline && !seen.has(fg + " " + outline)) {
        seen.add(fg + " " + outline);
        out.push({ fg, under: outline, need, ratio: ratio(c[fg], c[outline]) });
      }
    }
    return out;
  }

  // One line per pair. The ratio is rounded down, so a ratio just under the need never reads as the need.
  function line(r) {
    const li = document.createElement("li");
    const ok = r.ratio >= r.need;
    const tag = document.createElement("span");
    tag.className = ok ? "pass" : "fail";
    tag.textContent = ok ? "Passes" : "Fails";
    const shown = (Math.floor(r.ratio * 10) / 10).toFixed(1);
    li.append(tag, ` ${D.names[r.fg]} on the ${D.names[r.under].toLowerCase()}: ${shown}:1. It needs ${r.need}:1.`);
    return li;
  }

  function showRatios() {
    const rows = measure(custom.colors, custom.opacity);
    const low = rows.filter((r) => r.ratio < r.need);
    const ok = rows.filter((r) => r.ratio >= r.need);
    $("ratios-low").replaceChildren(...low.map(line));
    $("ratios-ok").replaceChildren(...ok.map(line));
    $("ratios-ok-sum").textContent = `${ok.length} pairs that pass`;
    $("ratio-sum").textContent = low.length
      ? `${low.length} of ${rows.length} color pairs are too hard to read.`
      : `All ${rows.length} color pairs are easy enough to read.`;
  }

  function settings() {
    const base = D.themes[custom.base];
    const light = base.light;
    const darkSet = base.dark || base.light;
    const lines = [`[tool.uglyboard]`, `theme = "${custom.base}"`];
    const changed = Object.keys(D.names).filter((k) => k in light && (custom.colors[k] !== light[k] || custom.colors[k] !== darkSet[k]));
    if (changed.length) lines.push("", "[tool.uglyboard.colors]", ...changed.map((k) => `${k} = "${custom.colors[k]}"`));
    return lines.join("\n");
  }

  function fill() {
    for (const input of panel.querySelectorAll("input[data-name]")) input.value = custom.colors[input.dataset.name];
    $("reset-note").textContent = `Reset starts the custom colors again from ${title(custom.from)}.`;
    $("settings").textContent = settings();
    showRatios();
  }

  function startCustom(from) {
    const s = sets(from);
    const colors = { ...(mode() === "dark" ? s.dark : s.light) };
    custom = { from, base: s.base, colors, opacity: s.opacity };
  }

  function choose(id) {
    if (id === "custom" && !custom) startCustom(choice);
    choice = id;
    if (panel) {
      panel.hidden = id !== "custom";
      if (id === "custom") fill();
    }
    apply();
    remember();
  }

  function change(name, value) {
    custom.colors[name] = value.toLowerCase();
    for (const input of panel.querySelectorAll(`input[data-name="${name}"]`)) {
      if (input.value.toLowerCase() !== custom.colors[name]) input.value = custom.colors[name];
      input.removeAttribute("aria-invalid");
    }
    $("settings").textContent = settings();
    showRatios();
    apply();
    remember();
  }

  select.addEventListener("change", () => choose(select.value));
  // A choice made in another tab, as on layout.html while the editor is open, shows here too.
  addEventListener("storage", (e) => {
    if (e.key !== KEY) return;
    const now = remembered();
    custom = now.custom && now.custom.colors ? now.custom : custom;
    if ([...select.options].some((o) => o.value === now.choice) && (now.choice !== "custom" || custom)) {
      choice = now.choice;
      select.value = choice;
      if (panel) {
        panel.hidden = choice !== "custom";
        if (choice === "custom") fill();
      }
      apply();
    }
  });

  select.value = choice;
  $("colors").hidden = false;
  if (!panel) {
    choose(choice);
    return;
  }

  for (const input of panel.querySelectorAll("input[data-name]")) {
    input.addEventListener("input", () => {
      if (HEX.test(input.value)) change(input.dataset.name, input.value);
      else input.setAttribute("aria-invalid", "true");
    });
  }
  $("reset").addEventListener("click", () => {
    startCustom(custom.from);
    choose("custom");
    $("copied").textContent = `The custom colors are back to ${title(custom.from)}.`;
  });
  $("copy").addEventListener("click", async () => {
    const text = settings();
    try {
      await navigator.clipboard.writeText(text);
      $("copied").textContent = "Copied the settings. Paste them into the project's pyproject.toml.";
    } catch {
      // An older way to copy, for a browser that keeps the clipboard from the page.
      getSelection().selectAllChildren($("settings"));
      let copied = false;
      try {
        copied = document.execCommand("copy");
      } catch {
        copied = false;
      }
      $("copied").textContent = copied
        ? "Copied the settings. Paste them into the project's pyproject.toml."
        : "This browser did not allow copying. The lines below are selected. Copy them by hand.";
    }
  });
  dark.addEventListener("change", () => {
    if (choice === "custom") showRatios();
  });

  choose(choice);
})();
