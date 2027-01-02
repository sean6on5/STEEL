"use strict";
// The four player tabs. Loaded before app.js, which has the helpers used here.

let schema = null; // what can be edited, and the lists to choose from
let sheet = null;  // the player whose values are on screen

// ── Editing ────────────────────────────────────────────────────────────────

/** Changes run one after another, so the last one typed is the last one kept. */
let queue = Promise.resolve();
function inTurn(work) {
  const result = queue.then(work);
  queue = result.catch(() => {});
  return result;
}

function sendEdit(page, changes) {
  if (page.send) return page.send(changes); // a page of something else, such as a team
  return inTurn(async () => {
    try {
      took(page, await api(`/api/player/${page.id}`, { changes }));
      showProblem(null);
    } catch (error) {
      showProblem(error);
    }
    page.redraw.forEach((draw) => draw()); // a refused change goes back to what it was
  });
}

/** Puts a player's new values on the page and in the lists. */
function took(page, answer) {
  page.data = answer;
  renewed(answer);
  views.players?.list.draw();
  setUnsaved(answer.unsaved);
}

/** Puts a player's new values in the lists. */
function renewed(answer) {
  const player = db.player.get(answer.player.id);
  Object.assign(player, answer.player);
  player.key = fold(`${player.first} ${player.last}`);
  for (const row of db.playerRows) {
    if (row.item === player) row.jersey = answer.jerseys[row.team?.id] ?? player.jersey;
  }
  for (const m of db.memberships) if (m.player === player.id) m.jersey = answer.jerseys[m.team];
}

/** A page of one player's values. `build` runs once they've arrived. */
function playerPage(p, build) {
  const node = page();
  const draw = () => { sheet.redraw = []; node.replaceChildren(...build(sheet).flat(Infinity).filter(Boolean)); };
  if (sheet?.id !== p.id) {
    const mine = sheet = { id: p.id, data: null, redraw: [] };
    mine.arrived = api(`/api/player/${p.id}`).then((data) => { mine.data = data; });
  }
  if (sheet.data) {
    draw();
  } else {
    const mine = sheet;
    // By then another player or tab may have been chosen.
    mine.arrived.then(() => { if (sheet === mine && node.isConnected) draw(); }).catch(showProblem);
  }
  return node;
}

const about = (page, key) => (page.fields || schema[page.data.goalie ? "goalie" : "skater"].fields)[key];
const valueOf = (page, key) => page.data.values[key];
const listOf = (field) => field.options || schema.lists[field.list] || [];

/** Runs `draw` now, and again whenever the player's values change. */
function live(page, draw) {
  page.redraw.push(draw);
  draw();
}

/** The control for one value, or null if this player or this game doesn't have it. */
function control(page, key, { label, options } = {}) {
  const field = about(page, key);
  if (!field || valueOf(page, key) === undefined) return null;
  const name = label || field.label;
  const send = (value) => { if (value !== valueOf(page, key)) sendEdit(page, { [key]: value }); };

  if (field.kind === "flag") {
    const box = el("input", { type: "checkbox", onchange: () => send(box.checked) });
    live(page, () => { box.checked = valueOf(page, key); });
    return el("label", { class: "check" }, box, name);
  }
  if (field.kind === "text") {
    const box = el("input", { type: "text", "aria-label": name, onchange: () => send(box.value.trim()) });
    live(page, () => { box.value = valueOf(page, key); });
    return box;
  }
  if (field.kind === "number") {
    const box = el("input", {
      type: "number", "aria-label": name, min: field.min, max: field.max, step: field.step,
      onchange: () => {
        if (box.value === "" && !box.validity.badInput && field.optional) return send(null);
        if (box.value === "" || !Number.isInteger(box.valueAsNumber)) box.value = valueOf(page, key) ?? "";
        else send(box.valueAsNumber);
      },
    });
    live(page, () => { box.value = valueOf(page, key) ?? ""; });
    return box;
  }
  const select = el("select", {
    "aria-label": name,
    onchange: async () => {
      if (select.value !== "other") return send(Number(select.value));
      const typed = await askNumber(`${name} number`, valueOf(page, key), field.max);
      if (typed === null) select.value = String(valueOf(page, key));
      else send(typed);
    },
  });
  live(page, () => {
    const value = valueOf(page, key);
    const all = listOf(field);
    const shown = options ? options(all, value) : [...all];
    if (!shown.some((o) => o.value === value)) {
      shown.unshift(all.find((o) => o.value === value) || { value, label: `${value} (not in the list)` });
    }
    select.replaceChildren(...shown.map((o) => el("option", { value: o.value }, optionText(o))),
      ...(field.list && !/Teams$/.test(field.list) ? [el("option", { value: "other" }, "Other number…")] : []));
    select.value = String(value);
  });
  return select;
}

const optionText = (o) => o.from ? `${o.label} (${o.from}-${o.to})` : o.label;

/** Label and control pairs in two columns. Entries are keys, or [label, node]. */
function fieldsOf(page, entries) {
  return el("div", { class: "form" }, entries.map((entry) => {
    const [label, node] = typeof entry === "string"
      ? [about(page, entry)?.label, control(page, entry)] : entry;
    return node && [el("span", {}, label), el("div", { class: "field" }, node)];
  }));
}

const box = (title, ...children) => el("fieldset", {}, el("legend", {}, title), children);
const fixed = (text) => el("div", { class: "fixed" }, text);

// ── Dialogs ────────────────────────────────────────────────────────────────

/** Shows a dialog. It resolves to what the pressed button gives, or null if closed. */
function dialog(title, body, buttons, { wide, tool, only } = {}) {
  return new Promise((resolve) => {
    let result = null;
    const node = el("dialog", { class: tool ? "tool" : wide ? "wide" : null, "aria-label": title, onclose: () => { node.remove(); resolve(result); } },
      el("h2", {}, title), body,
      el("div", { class: "buttons" }, buttons.map(({ label, give, main, node: made }) => {
        const button = made || el("button", { type: "button" });
        button.textContent = label;
        if (main) button.classList.add("main");
        button.addEventListener("click", () => { result = give(); if (result !== undefined) node.close(); else result = null; });
        return button;
      }), only ? null : el("button", { type: "button", onclick: () => node.close() }, "Cancel")));
    node.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && e.target.matches("input:not([type=checkbox])")) {
        e.preventDefault();
        node.querySelector("button.main:enabled")?.click();
      }
    });
    document.body.append(node);
    node.showModal();
  });
}

function askNumber(title, value, max) {
  const input = el("input", { type: "number", min: 0, max, step: 1, "aria-label": title });
  input.value = value;
  return dialog(title, el("p", {}, input, ` 0 to ${number(max)}`), [
    { label: "OK", main: true, give: () => input.value !== "" && input.validity.valid ? input.valueAsNumber : undefined },
  ]);
}

let pictureRound = 0; // goes up when a file behind a picture has changed, as the window keeps the pictures it has shown

/** A picture from the game, or null if there is none. `n` is a number, or for masks "style_paint". */
function pictureOf(kind, n) {
  if (!(schema.pictures[kind] || []).includes(n)) return null;
  const img = el("img", { src: `/picture/${kind}/${n}?${pictureRound}`, alt: "", loading: "lazy" });
  // Real players' faces are flat textures. This frame narrows them to about the shape of a face.
  return kind === "head" && schema.faces.includes(n) ? el("span", { class: "face" }, img) : img;
}

const lastName = (label) => label.slice(label.indexOf(" ") + 1);

/** Pick a head by picture, name or number. */
function pickHead(p, value) {
  return new Promise((resolve) => {
    let chosen = null;
    const pick = (n) => { chosen = n; node.close(); };
    const search = el("input", { type: "search", placeholder: "Search by player or number", "aria-label": "Search heads", oninput: () => draw() });
    const results = el("div", { class: "results" });
    const real = new Map(schema.heads.map((h) => [h.value, h.label]));
    const named = schema.heads.filter((h) => h.label).sort((a, b) => collator.compare(lastName(a.label), lastName(b.label)) || collator.compare(a.label, b.label));
    const unnamed = schema.heads.filter((h) => !h.label);
    // The create-a-player heads come before the few odd ones.
    const created = (schema.pictures.head || []).filter((n) => !real.has(n)).sort((a, b) => (b >= 60000) - (a >= 60000) || a - b)
      .map((n) => ({ value: n, label: "" }));
    const mine = fold(nameOf(p));
    const button = (h) => el("button", { type: "button", "aria-pressed": String(h.value === value), onclick: () => pick(h.value) },
      pictureOf("head", h.value) || el("span", { class: "blank" }, "No picture"), h.label && el("span", {}, h.label), el("span", { class: "quiet" }, String(h.value)));
    const draw = () => {
      const text = fold(search.value.trim());
      const words = text.split(/\s+/).filter(Boolean);
      const wanted = (h) => words.every((w) => fold(h.label).includes(w) || String(h.value).includes(w));
      const typed = /^\d+$/.test(text) && Number(text) <= 65535 ? Number(text) : null;
      const known = typed === null || [named, unnamed, created].some((list) => list.some((h) => h.value === typed));
      const groups = [
        [`Named ${nameOf(p)}`, text ? [] : named.filter((h) => fold(h.label) === mine)],
        ["Create-a-player heads", created.filter(wanted)],
        ["Real players", named.filter(wanted)],
        ["Real players without a name in head.txt", unnamed.filter(wanted)],
      ];
      if (text) groups.splice(1, 0, groups.splice(2, 1)[0]); // a search is mostly for a player
      results.replaceChildren(
        ...(known ? [] : [el("button", { type: "button", onclick: () => pick(typed) }, `Use head number ${typed}`)]),
        ...groups.filter(([, list]) => list.length).flatMap(([title, list]) => [el("h3", {}, title), el("div", { class: "heads" }, list.map(button))]));
      if (!results.children.length) results.append(el("p", {}, "Nothing matches."));
    };
    const node = el("dialog", { class: "wide", "aria-label": "Choose a head", onclose: () => { node.remove(); resolve(chosen); } },
      el("h2", {}, `Head for ${nameOf(p)}`), search, results,
      el("div", { class: "buttons" }, el("button", { type: "button", onclick: () => node.close() }, "Cancel")));
    draw();
    document.body.append(node);
    node.showModal();
    results.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: "center" });
  });
}

const audioName = (a) => a.first ? `${a.first} ${a.last}` : `${a.last} (last name only)`;

/** Pick what the announcer calls a player. Resolves to a number, 0 for nothing, or null if closed. */
function pickAudio(p, value) {
  const why = ["Same name", "Same last name", "Another player's", ""];
  const [name, last] = [fold(nameOf(p)), fold(p.last)];
  const rows = schema.audio.map((a, i) => {
    const same = fold(a.last) === last;
    const rank = !same ? 3 : !a.first ? 1 : fold(`${a.first} ${a.last}`) === name ? 0 : 2;
    return { key: String(i), item: a, rank, text: `${fold(`${a.first} ${a.last}`)} ${a.value}` };
  }).sort((a, b) => a.rank - b.rank || collator.compare(a.item.last, b.item.last) || collator.compare(a.item.first, b.item.first));
  const use = el("button", { type: "button" });
  const list = new List([
    { label: "Match", width: "140px", value: (r) => r.rank, text: (r) => why[r.rank] },
    { label: "Name", value: (r) => `${r.item.last} ${r.item.first}`, text: (r) => r.item.first ? `${r.item.last}, ${r.item.first}` : r.item.last },
    { label: "Says", width: "130px", value: (r) => r.item.first ? "Player's own" : "Last name only" },
    { label: "ID", width: "72px", right: true, value: (r) => r.item.value },
  ], { label: "Name audio", onSelect: () => { use.disabled = false; }, onOpen: () => use.click() });
  const search = el("input", { type: "search", placeholder: "Search by name or number", "aria-label": "Search name audio", oninput: () => filter(),
    onkeydown: (e) => { if (e.key === "ArrowDown") { e.preventDefault(); list.scroller.focus(); } } });
  const filter = () => {
    const text = search.value.trim();
    const words = fold(text).split(/\s+/).filter(Boolean);
    const found = rows.filter((r) => words.every((w) => r.text.includes(w)));
    // A number that isn't in the lists can still be used.
    const typed = /^\d+$/.test(text) && Number(text) > 0 && Number(text) <= about(sheet, "audio").max ? Number(text) : null;
    if (typed !== null && !found.some((r) => r.item.value === typed)) {
      found.unshift({ key: "typed", rank: -1, item: { value: typed, last: `Number ${typed} (not in the lists)`, first: "" } });
    }
    list.scroller.scrollTop = 0;
    list.setRows(found);
    // Start on the one in use, or else on the best match. A search starts on its first result.
    const start = (!text && list.rows.find((r) => r.item.value === value))
      || (text || list.rows[0]?.rank < 2 ? list.rows[0] : null);
    list.selected = start?.key ?? null;
    use.disabled = !start;
    list.reveal();
  };
  filter();
  return dialog(`Name audio for ${nameOf(p)}`, [search, el("div", { class: "pick" }, list.node)], [
    { label: "Use this one", main: true, node: use, give: () => list.rows.find((r) => r.key === list.selected)?.item.value },
    { label: "No name audio", give: () => 0 },
  ], { wide: true });
}

// ── Personal Data ──────────────────────────────────────────────────────────

function personalData(p, row) {
  return playerPage(p, (page) => {
    const goalie = page.data.goalie;
    const height = el("select", { "aria-label": "Height", onchange: () => sendEdit(page, { height: Number(height.value) }) },
      Array.from({ length: about(page, "height").max - 53 }, (_, i) => i + 54)
        .map((h) => el("option", { value: h }, `${Math.floor(h / 12)}' ${h % 12}"`)));
    live(page, () => { height.value = String(valueOf(page, "height")); });
    const born = el("input", { type: "date", "aria-label": "Birth Date", min: "1900-01-01", max: "2155-12-31",
      onchange: () => { if (born.value) sendEdit(page, { born: born.value }); } });
    live(page, () => { born.value = valueOf(page, "born") || ""; });

    const eye = el("span", { class: "eye" });
    live(page, () => eye.replaceChildren(pictureOf("eyecolor", valueOf(page, "eyes") + 1) || ""));
    const head = el("button", { type: "button", class: "head", title: "Choose a head",
      onclick: async () => {
        const chosen = await pickHead(p, valueOf(page, "head"));
        if (chosen !== null && chosen !== valueOf(page, "head")) sendEdit(page, { head: chosen });
      } });
    live(page, () => {
      const n = valueOf(page, "head");
      const owner = schema.heads.find((h) => h.value === n);
      head.replaceChildren(pictureOf("head", n) || el("span", { class: "blank" }, "No picture"),
        el("span", {}, owner?.label ? `${owner.label} (${n})` : String(n)), el("span", { class: "arrow" }, "▾"));
    });

    const audio = el("button", { type: "button", class: "chooser", title: "Choose the name audio", onclick: async () => {
      const chosen = await pickAudio(p, valueOf(page, "audio"));
      if (chosen !== null && chosen !== valueOf(page, "audio")) sendEdit(page, { audio: chosen });
    } });
    live(page, () => {
      const n = valueOf(page, "audio");
      const known = schema.audio.find((a) => a.value === n);
      audio.replaceChildren(el("span", {}, !n ? "None" : known ? `${audioName(known)} (${n})` : `${n} (not in the lists)`),
        el("span", { class: "arrow" }, "▾"));
    });

    const card = cardPicture(page);

    const bring = async () => { await queue; importPlayer(p); };
    return [
      el("div", { class: "row-buttons top" }, el("button", { type: "button", onclick: bring }, "Import player from FHM…"),
        copyButtons(page, wholePlayer(page), "whole player")),
      fieldsOf(page, [
        "first", ["Height", height],
        "last", ["Weight", el("span", { class: "unit" }, control(page, "weight"), "lbs")],
        ["Position", control(page, "position") || fixed("Goalie")], ["Birth Date", born],
        [goalie ? "Catches" : "Shoots", control(page, "hand")], "city",
        "jersey", "state",
        ["Player ID", fixed(String(p.id))], "nation",
        ["Team", fixed(row.team ? linkTo("teams", row.team) : noTeam(p))],
      ]),
      box("Appearance", fieldsOf(page, [
        ["Head", head], ["Eye Color", el("span", { class: "eyes" }, control(page, "eyes"), eye)],
        "skin", ["Player Card", el("span", { class: "unit" }, control(page, "card"), control(page, "hasCard", { label: "Has a card" }))],
        ["Name Audio", schema.audio.length ? audio : control(page, "audio")],
      ]), card, el("div", { class: "row-buttons", style: { marginTop: "12px" } }, copyButtons(page, [["head", "Head"], ["eyes", "Eye Color"], ["skin", "Skin Color"],
        ["card", "Player Card"], ["audio", "Name Audio"]].filter(([key]) => valueOf(page, key) !== undefined), "appearance"))),
    ];
  });
}

const LONGEST_SIDE = 1200; // of a photo. A card is much smaller, so larger ones only take longer

/** The player's card. A photo dropped on it becomes the new one, in the mod folder. */
function cardPicture(page) {
  let busy = false;
  const shown = el("div");
  const hint = el("p", { class: "quiet" });
  const node = el("div", { class: "card" }, shown, hint);
  const over = (on) => node.classList.toggle("over", on);
  node.addEventListener("dragover", (event) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = busy ? "none" : "copy";
    over(!busy);
  });
  node.addEventListener("dragleave", (event) => { if (!node.contains(event.relatedTarget)) over(false); });
  node.addEventListener("drop", (event) => {
    event.preventDefault();
    over(false);
    if (!busy) make([...event.dataTransfer.files]);
  });
  live(page, () => {
    const n = valueOf(page, "card");
    node.hidden = !schema.pictures.card || n === undefined;
    shown.replaceChildren(pictureOf("card", n) || el("p", { class: "quiet" }, `No player card p${n}.big in your game files.`));
    hint.textContent = busy ? "Making the card…" : "Drop a photo here to make a new card.";
  });
  return node;

  async function make(files) {
    busy = true;
    note("");
    hint.textContent = "Making the card…";
    try {
      if (!files.length) throw new Error("Your browser only gave a link to that photo. Save the photo first, then drag its file here.");
      const photo = await photoPixels(files[0]);
      const answer = await inTurn(() => api(`/api/card/${page.id}`, photo));
      const { number, given, replaced, shared } = answer.card;
      schema = await api("/api/schema"); // the card can be new
      pictureRound++;
      took(page, answer);
      showProblem(null);
      note([`${replaced ? "Replaced" : "Added"} p${number}.big in playerheads and playerheadssmall in your mod folder.`,
        given && `This player had no card number, so they got ${number}.`,
        shared.length && `${shared.join(" and ")} ${shared.length === 1 ? "has" : "have"} the same card number, so that card changed too.`,
      ].filter(Boolean).join(" "));
    } catch (error) {
      showProblem(error);
    }
    busy = false;
    page.redraw.forEach((draw) => draw());
  }
}

/** A photo's size and its pixels, as base64. */
async function photoPixels(file) {
  let picture;
  try {
    picture = await createImageBitmap(file);
  } catch {
    throw new Error(`${file.name} isn't a photo the editor can read. Use a JPG, PNG or WebP file.`);
  }
  const scale = Math.min(1, LONGEST_SIDE / Math.max(picture.width, picture.height));
  const width = Math.max(1, Math.round(picture.width * scale)), height = Math.max(1, Math.round(picture.height * scale));
  const canvas = el("canvas", { width, height });
  const pen = canvas.getContext("2d");
  pen.imageSmoothingQuality = "high";
  pen.drawImage(picture, 0, 0, width, height);
  picture.close();
  const { data } = pen.getImageData(0, 0, width, height);
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(new Blob([data]));
  });
  return { width, height, pixels: url.slice(url.indexOf(",") + 1) };
}

// A photo dropped beside its place would otherwise open in the window instead of the editor.
for (const kind of ["dragover", "drop"]) {
  window.addEventListener(kind, (event) => {
    if (event.defaultPrevented || !event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "none";
  });
}

// ── Attributes ─────────────────────────────────────────────────────────────

function attributes(p) {
  return playerPage(p, (page) => {
    if (valueOf(page, "traits") === undefined) return ["This player has no ratings in the roster."];
    const kind = schema[page.data.goalie ? "goalie" : "skater"];
    const line = (key) => {
      const made = control(page, key);
      return made && el("label", {}, el("span", {}, about(page, key).label), made);
    };
    const overall = fixed("");
    overall.title = "Estimated from the ratings. The game works out its own.";
    live(page, () => { overall.textContent = page.data.player.overall ?? ""; });
    return [
      el("div", { class: "row-buttons top" }, copyButtons(page, skills(page), "ratings")),
      fieldsOf(page, [["Overall (est.)", overall], "style", "potential", "accuracy", "fights", "consistency", "puckPlaying",
        ...(about(page, "paddleDown") ? [["", control(page, "paddleDown")]] : [])]),
      el("div", { class: "groups" }, kind.ratings.map((group) => box(group.name, group.keys.map(line)))),
      about(page, "shootPass") && box("Biases", ["shootPass", "defOff", "passCarry"].map((key) => bias(page, key))),
      traits(page),
    ];
  });
}

/** A slider between two habits. */
function bias(page, key) {
  const field = about(page, key);
  if (!field) return null;
  const [low, high] = field.label.split(" / ");
  const out = el("output");
  const slider = el("input", { type: "range", min: field.min, max: field.max, "aria-label": field.label,
    oninput: () => { out.textContent = slider.value; },
    onchange: () => sendEdit(page, { [key]: slider.valueAsNumber }) });
  live(page, () => { slider.value = valueOf(page, key); out.textContent = valueOf(page, key); });
  return el("div", { class: "bias" }, el("span", {}, low), slider, el("span", {}, high), out);
}

function traits(page) {
  if (!valueOf(page, "traits")) return null;
  const goalie = page.data.goalie;
  // Goalies have their own traits. Only two of the numbers have even a likely name.
  const all = goalie ? [1, 2, 3, 4, 5, 6, 7].map((n) => ({ value: n, label: { 1: "Feisty (likely)", 2: "Floppy (likely)" }[n] || `Trait ${n}` }))
    : schema.traits;
  const list = el("ul", { class: "traits" });
  const add = el("select", { "aria-label": "Add a trait", onchange: () => {
    sendEdit(page, { traits: [...valueOf(page, "traits"), Number(add.value)] });
  } });
  live(page, () => {
    const have = valueOf(page, "traits");
    const nameOf = (n) => all.find((t) => t.value === n)?.label || `Trait ${n}`;
    list.replaceChildren(...have.map((n) => el("li", {}, nameOf(n), el("button", {
      type: "button", title: "Remove", "aria-label": `Remove ${nameOf(n)}`,
      onclick: () => sendEdit(page, { traits: have.filter((t) => t !== n) }),
    }, "×"))));
    add.replaceChildren(el("option", { value: "" }, "Add a trait"),
      ...all.filter((t) => !have.includes(t.value)).map((t) => el("option", { value: t.value }, t.label)));
  });
  return box("Traits", list, el("div", { class: "row-buttons" }, add,
    copyButtons(page, [["traits", "Traits"]])));
}

// ── Copying between players ────────────────────────────────────────────────

/** What can be copied from the Attributes tab. */
function skills(page) {
  return [["ratings", "Ratings"], ["potential", "Potential"], ["style", about(page, "style").label],
    ["habits", page.data.goalie ? "Fights and habits" : "Fights and biases"], ["traits", "Traits"]];
}

/** Everything about a player but the teams they're on. */
function wholePlayer(page) {
  const has = (keys) => Object.keys(keys).some((key) => valueOf(page, key) !== undefined);
  return [
    ["bio", page.data.goalie ? "Name and bio" : "Name, bio and position"], ["appearance", "Appearance"], ["jersey", "Jersey Number"],
    ...(valueOf(page, "traits") ? skills(page) : []),
    ...(has(EQUIPMENT[page.data.goalie ? "goalie" : "skater"]) ? [["equipment", "Equipment"]] : []),
    ["draft history", "Draft and rookie status"], ["contract", "Contract"], ["career", "Career stats"],
  ];
}

/** With a `what`, the buttons name it, and there is none for the team, as teammates don't share those. */
function copyButtons(page, items, what = "") {
  const copy = what ? `Copy ${what}` : "Copy";
  return [
    el("button", { type: "button", onclick: () => copyWith(page, items, "from", what) }, `${copy} from…`),
    el("button", { type: "button", onclick: () => copyWith(page, items, "to", what) }, `${copy} to…`),
    !what && el("button", { type: "button", onclick: () => copyToTeam(page, items) }, "Copy to rest of team…"),
  ];
}

const nameOf = (p) => `${p.first} ${p.last}`.trim();

/** Tick boxes for what to copy. Returns the node and a function giving the ticked keys. */
function whatToCopy(items) {
  const boxes = items.map(([key, label]) => [key, el("input", { type: "checkbox", checked: true }), label]);
  return [items.length > 1 && el("div", { class: "what" }, boxes.map(([, input, label]) => el("label", { class: "check" }, input, label))),
    () => boxes.filter(([, input]) => input.checked).map(([key]) => key)];
}

async function copyWith(page, items, direction, kind) {
  const me = db.player.get(page.id);
  const whole = kind === "whole player";
  if (whole) {
    try {
      // Career stats are in a file of their own, which may not be chosen yet.
      if (!(await api(`/api/career/${page.id}`)).file) items = items.filter(([key]) => key !== "career");
    } catch (error) {
      return showProblem(error);
    }
  }
  const [what, keys] = whatToCopy(items);
  const list = new List([
    { label: "Match", width: "130px", value: (r) => r.rank, text: (r) => r.why },
    { label: "First Name", value: (r) => r.item.first },
    { label: "Last Name", value: (r) => r.item.last },
    { label: "Pos", width: "52px", value: (r) => r.item.pos },
    // The same player can be in the roster for several seasons, or for a club and a country.
    { label: "Team", width: "72px", value: (r) => r.team?.abbr },
    { label: "League", width: "120px", value: (r) => db.league.get(r.team?.league)?.name },
    { label: "OVR", width: "52px", right: true, value: (r) => r.item.overall },
    { label: "ID", width: "64px", right: true, value: (r) => r.item.id },
  ], { label: "Players" });
  const reasons = ["Same name", "Teammate", "Same last name", ""];
  const rows = db.players.filter((p) => p !== me && (p.pos === "G") === (me.pos === "G")).map((p) => {
    const rank = p.key === me.key ? 0 : me.team !== null && p.team === me.team ? 1 : fold(p.last) === fold(me.last) ? 2 : 3;
    const team = db.team.get(p.team);
    const text = fold(`${nameOf(p)} ${team?.name ?? ""} ${team?.abbr ?? ""} ${db.league.get(team?.league)?.name ?? ""}`);
    return { key: String(p.id), item: p, team, text, rank, why: reasons[rank] };
  });
  const search = el("input", { type: "search", placeholder: "Search by name, team or league", "aria-label": "Search players", oninput: () => filter() });
  const filter = () => {
    const words = fold(search.value).split(/\s+/).filter(Boolean);
    list.setRows(rows.filter((r) => words.every((w) => r.text.includes(w))));
    if (!list.rows.some((r) => r.key === list.selected)) {
      // Nobody is chosen for them when it would replace a whole other player.
      const first = list.rows[0];
      list.selected = first && (!whole || words.length || first.rank === 0) ? first.key : null;
      list.reveal();
    }
  };
  filter();
  const found = await dialog(direction === "from" ? `Copy to ${nameOf(me)} from` : `Copy from ${nameOf(me)} to`,
    [whole && el("p", {}, direction === "from" ? `This replaces what you tick for ${nameOf(me)}. They stay on their own teams.`
      : "This replaces what you tick for the player you choose. They stay on their own teams."),
    search, el("div", { class: "pick" }, list.node), what].filter(Boolean),
    [{ label: "Copy", main: true, give: () => list.selected && keys().length ? { other: Number(list.selected), keys: keys() } : undefined }], { wide: true });
  if (!found) return;
  await copyNow(page, direction === "from" ? found.other : me.id, [direction === "from" ? me.id : found.other], found.keys);
}

async function copyToTeam(page, items) {
  const me = db.player.get(page.id);
  const team = views.players.row.team || db.team.get(me.team);
  if (!team) return showProblem(new Error("This player isn't on a team."));
  const mates = [...new Set((db.roster.get(team.id) || []).map((m) => m.player))]
    .filter((id) => id !== me.id && db.player.has(id) && (db.player.get(id).pos === "G") === (me.pos === "G"));
  const kind = me.pos === "G" ? "goalie" : "skater";
  if (!mates.length) return showProblem(new Error(`${team.name} has no other ${kind}s.`));
  const [what, keys] = whatToCopy(items);
  const chosen = await dialog("Copy to rest of team",
    [el("p", {}, `This replaces it for ${mates.length} other ${kind}${mates.length > 1 ? "s" : ""} on ${team.name}.`), what],
    [{ label: "Copy", main: true, give: () => keys().length ? keys() : undefined }]);
  if (chosen) await copyNow(page, me.id, mates, chosen);
}

function copyNow(page, from, to, keys) {
  return inTurn(async () => {
    try {
      const answer = await api("/api/copy", { from, to, keys });
      showProblem(null);
      setUnsaved(answer.unsaved);
      const names = nameOf(db.player.get(to[0])); // before a name that was copied
      answer.players.forEach(renewed);
      note([`Copied to ${answer.copied === 1 ? names : `${answer.copied} players`}.`, ...answer.kept].join(" "));
      views.players?.list.draw();
      if (to.includes(page.id)) page.data = { ...page.data, ...(await api(`/api/player/${page.id}`)) };
    } catch (error) {
      showProblem(error);
    }
    page.redraw.forEach((draw) => draw());
  });
}

// ── Equipment ──────────────────────────────────────────────────────────────

const gearFilter = { era: "", brand: "" }; // kept from player to player

function equipment(p) {
  return playerPage(p, (page) => {
    const items = Object.keys(EQUIPMENT[page.data.goalie ? "goalie" : "skater"]).filter((key) => valueOf(page, key) !== undefined);
    if (!items.length) return ["This player has no equipment in the roster."];
    return page.data.goalie ? goalieEquipment(page, items) : skaterEquipment(page, items);
  });
}

const EQUIPMENT = {
  skater: { stick: 1, tape: 1, skates: 1, tongue: 1, gloves: "gloves", helmet: "helmet", visor: 1, tint: 1, tuck: 1, pants: 1 },
  goalie: { pads: "pads", blocker: "blocker", trapper: "trapper", goalieStick: "goaliestick", tape: 0, maskStyle: 0, mask: "mask", tuck: 0, neck: 0 },
};

/** The filters for the lists of gear, and `narrow`, which is for a list's `options`. */
function gearFilters(page, keys) {
  const all = keys.flatMap((key) => listOf(about(page, key)));
  const decades = [...new Set(all.filter((o) => o.from).flatMap((o) =>
    Array.from({ length: Math.floor(o.to / 10) - Math.floor(o.from / 10) + 1 }, (_, i) => (Math.floor(o.from / 10) + i) * 10)))].sort((a, b) => a - b);
  const brands = [...new Set(all.map((o) => o.brand).filter((b) => b && b !== "None"))].sort(collator.compare);
  const pick = (name, first, options) => {
    const select = el("select", { "aria-label": first, onchange: () => { gearFilter[name] = select.value; page.redraw.forEach((draw) => draw()); } },
      el("option", { value: "" }, first), options.map(([value, label]) => el("option", { value }, label)));
    select.value = gearFilter[name];
    if (select.value !== gearFilter[name]) select.value = gearFilter[name] = "";
    return options.length > 0 && select;
  };
  const narrow = (list) => list.filter((o) =>
    (!gearFilter.era || !o.from || (o.from < Number(gearFilter.era) + 10 && o.to >= Number(gearFilter.era)))
    && (!gearFilter.brand || o.brand === gearFilter.brand));
  return { narrow, node: [pick("era", "All eras", decades.map((d) => [String(d), `${d}s`])), pick("brand", "All brands", brands.map((b) => [b, b]))] };
}

function skaterEquipment(page, items) {
  const filtered = ["stick", "skates", "gloves", "helmet"].filter((key) => items.includes(key));
  const { narrow, node: filters } = gearFilters(page, filtered);
  const line = (key) => [about(page, key).label, control(page, key, filtered.includes(key) ? { options: narrow } : {})];
  const some = (keys) => fieldsOf(page, keys.filter((key) => items.includes(key)).map(line));
  const [first, second, rest] = [["stick", "tape"], ["skates", "tongue"], ["gloves", "tuck", "helmet", "pants", "visor", "tint"]];
  const shown = skaterPreview(page, views.players.row.team || db.team.get(db.player.get(page.id).team));
  return [
    el("div", { class: "row-buttons top" }, filters, copyButtons(page, items.map((key) => [key, about(page, key).label]))),
    // Without the models, the flat pictures are the next best thing.
    shown ? [some([...first, ...second, ...rest]), shown.node] : [
      some(first), preview(page, "stick", "stick"),
      some(second), preview(page, "skates", "skate"),
      some(rest), gearPictures(page, "skater", items)],
  ];
}

/** Pictures of what a player wears, for the gear the game has them for. */
function gearPictures(page, who, items) {
  const node = el("div", { class: "gear" });
  live(page, () => node.replaceChildren(...items.map((key) => {
    const kind = EQUIPMENT[who][key];
    if (typeof kind !== "string") return "";
    const picture = pictureOf(kind, kind === "mask" ? `${valueOf(page, "maskStyle")}_${valueOf(page, key)}` : valueOf(page, key));
    return picture && el("figure", {}, picture, el("figcaption", {}, about(page, key).label));
  }).filter(Boolean)));
  return node;
}

/** The game's texture for the chosen stick or skates. */
function preview(page, key, kind) {
  const canvas = el("canvas", { class: `texture ${kind}`, role: "img", "aria-label": `${about(page, key)?.label} preview` });
  const missing = el("p", { class: "texture-none", hidden: true }, "No preview for this one.");
  let shown = null;
  live(page, async () => {
    const id = valueOf(page, key);
    if (id === shown) return;
    shown = id;
    const picture = schema.textures[kind].includes(id) ? await texture(kind, id).catch(() => null) : null;
    if (shown !== id) return;
    canvas.hidden = !picture;
    missing.hidden = Boolean(picture);
    if (!picture) return;
    [canvas.width, canvas.height] = [picture.width, picture.height];
    canvas.getContext("2d").putImageData(picture, 0, 0);
  });
  return el("div", { class: "preview" }, canvas, missing);
}

async function texture(kind, id) {
  const response = await fetch(`/api/texture/${kind}/${id}`, { headers: { "X-Editor-Token": token } });
  if (!response.ok) return null;
  const [format, width, height] = response.headers.get("X-Texture").split(" ");
  return decodeTexture(format, Number(width), Number(height), new DataView(await response.arrayBuffer()));
}

/** Turns DXT-compressed blocks of 4 by 4 pixels into a picture. */
function decodeTexture(format, width, height, data) {
  const picture = new ImageData(width, height);
  const size = format === "DXT1" ? 8 : 16;
  const wide = Math.ceil(width / 4);
  const color = new Uint8Array(12);
  for (let block = 0; block < wide * Math.ceil(height / 4); block++) {
    const at = block * size + size - 8;
    const [a, b] = [data.getUint16(at, true), data.getUint16(at + 2, true)];
    [a, b].forEach((c, i) => {
      const [red, green, blue] = [c >> 11, (c >> 5) & 63, c & 31];
      color.set([(red << 3) | (red >> 2), (green << 2) | (green >> 4), (blue << 3) | (blue >> 2)], i * 3);
    });
    const four = size === 16 || a > b;
    for (let i = 0; i < 3; i++) {
      color[6 + i] = four ? (2 * color[i] + color[3 + i]) / 3 : (color[i] + color[3 + i]) / 2;
      color[9 + i] = four ? (color[i] + 2 * color[3 + i]) / 3 : 0;
    }
    const picks = data.getUint32(at + 4, true);
    for (let i = 0; i < 16; i++) {
      const x = (block % wide) * 4 + (i % 4);
      const y = Math.floor(block / wide) * 4 + (i >> 2);
      if (x >= width || y >= height) continue;
      const pick = (picks >>> (2 * i)) & 3;
      const to = (y * width + x) * 4;
      picture.data.set(color.subarray(pick * 3, pick * 3 + 3), to);
      picture.data[to + 3] = !four && pick === 3 ? 0 : 255; // DXT3 and DXT5 alpha is shine, not see-through
    }
  }
  return picture;
}

/** Buttons that bring in a .dds as the chosen mask paint, or save the paint as one. */
function maskTexture(page, changed) {
  const chosen = () => [valueOf(page, "maskStyle"), valueOf(page, "mask")];
  const run = async (way) => {
    buttons.forEach((button) => { button.disabled = true; });
    try {
      await queue; // a mask picked just now
      const [style, paint] = chosen();
      const answer = await api(`/api/mask/${way}/${style}/${paint}`, {});
      showProblem(null);
      if (answer.done && way === "export") note(`Exported ${answer.file}.`);
      if (answer.done && way === "import") {
        schema = await api("/api/schema"); // the paint can be new
        pictureRound++;
        gear3d.renew(`mask_${style}`, paint);
        page.redraw.forEach((draw) => draw());
        changed();
        note([`${answer.replaced ? "Replaced" : "Added"} ${answer.file} in your mod folder.`, answer.note].filter(Boolean).join(" "));
      }
    } catch (error) {
      showProblem(error);
    }
    draw();
  };
  const buttons = [["import", "Import DDS…"], ["export", "Export DDS…"]].map(([way, label]) =>
    el("button", { type: "button", onclick: () => run(way) }, label));
  const draw = () => {
    const [style, paint] = chosen();
    buttons[0].disabled = style === NO_MASK;
    buttons[1].disabled = style === NO_MASK || !(schema.pictures.mask || []).includes(`${style}_${paint}`);
  };
  live(page, draw);
  return el("div", { class: "row-buttons" }, buttons);
}

const PARTS = { pads: "Pads", blocker: "Blocker", trapper: "Trapper", stick: "Stick" };

function goalieEquipment(page, items) {
  // Each mask style has its own paints.
  const paints = (all) => [...(schema.maskPaints[valueOf(page, "maskStyle")] || all)];
  const filtered = ["pads", "blocker", "trapper", "goalieStick"].filter((key) => items.includes(key));
  const { narrow, node: filters } = gearFilters(page, filtered);
  const options = (key) => key === "mask" ? { options: paints } : filtered.includes(key) ? { options: narrow } : {};
  const line = (key) => [about(page, key).label, control(page, key, options(key))];
  const copyable = [...items, "customColors", "customStick", "keepGear", "keepStick"]
    .filter((key) => about(page, key)).map((key) => [key, about(page, key).label]);
  const flags = (keys) => el("div", { class: "row-buttons" }, keys.map((key) => control(page, key)));
  const shown = goaliePreview(page);
  const parts = Object.entries(PARTS).filter(([part]) => valueOf(page, `color:${part}:0`) !== undefined);
  const chosen = chosenZone(page, parts);
  return [
    el("div", { class: "row-buttons top" }, filters, copyButtons(page, [...copyable, ["colors", "Colors"]])),
    fieldsOf(page, items.filter((key) => key !== "neck").flatMap((key) =>
      key === "mask" ? [line(key), ["Mask Texture", maskTexture(page, () => shown?.load())]] : [line(key)])), shown ? null : gearPictures(page, "goalie", items),
    flags(["neck", "keepGear", "keepStick"]),
    box("Colors", flags(["customColors", "customStick"]), shown?.node,
      el("div", { class: "groups" }, parts.map(([part, title]) => el("div", { class: "zones" }, el("h3", {}, title),
        Array.from({ length: schema.colorZones[part] }, (_, i) => zone(page, part, i, chosen, shown?.tint))))),
      parts.length > 0 && [teamColors(page, parts, chosen), imageColors(page, chosen)]),
  ];
}

/** The zone that gets the next team or image color. */
function chosenZone(page, parts, first) {
  const buttons = new Map();
  let key = parts.length ? `color:${parts[0][0]}:0` : null;
  if (parts.some(([part]) => first?.startsWith(`color:${part}:`))) key = first;
  return {
    buttons,
    get key() { return key; },
    get name() { return buttons.get(key)?.title || ""; },
    pick(next) {
      key = next;
      buttons.forEach((button, each) => button.setAttribute("aria-pressed", String(each === key)));
      this.changed.forEach((tell) => tell());
    },
    changed: [],
    fill(color) { if (color !== valueOf(page, key)) sendEdit(page, { [key]: color }); },
  };
}

function zone(page, part, i, chosen, tint, title) {
  const key = `color:${part}:${i}`;
  if (valueOf(page, key) === undefined) return null;
  const name = title || `${PARTS[part]} zone ${i + 1}`;
  const input = el("input", { type: "color", "aria-label": name,
    oninput: () => tint?.(key, input.value),
    onchange: () => sendEdit(page, { [key]: input.value }) });
  live(page, () => { input.value = valueOf(page, key); });
  const button = el("button", { type: "button", title: name, "aria-pressed": String(key === chosen.key),
    onclick: () => chosen.pick(key) }, title || `Zone ${i + 1}`);
  chosen.buttons.set(key, button);
  return el("div", { class: "zone" }, input, button);
}

/** Says which zone the next color goes to. */
function target(chosen) {
  const node = el("strong", {}, chosen.name);
  chosen.changed.push(() => { node.textContent = chosen.name; });
  return node;
}

/** White, gray and black, which stay as they are when gear gets team colors. */
function isPlain(hex) {
  const levels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return Math.max(...levels) - Math.min(...levels) < 24;
}

/** New colors for one part: each color in it becomes a team color, in turn. A part with none gets them from zone 2 on. */
function inTeamColors(current, team) {
  const own = [...new Set(current.filter((color) => !isPlain(color)))];
  return own.length
    ? current.map((color) => isPlain(color) ? color : team[own.indexOf(color) % team.length])
    : current.map((color, i) => i ? team[(i - 1) % team.length] : color);
}

function teamColors(page, parts, chosen) {
  const main = db.player.get(page.id)?.team;
  const teams = [...new Set([main, ...Object.keys(page.data.jerseys).map(Number)])].map((id) => db.team.get(id)).filter(Boolean);
  if (!teams.length) return null;
  let team = teams[0];
  const swatches = el("span", { class: "swatches" });
  const show = () => swatches.replaceChildren(...["Primary", "Secondary"].map((title, i) => {
    const button = el("button", { type: "button", onclick: () => chosen.fill(team.colors[i]) },
      el("span", { class: "swatch" }), title);
    button.firstChild.style.background = team.colors[i];
    return button;
  }));
  show();
  const apply = (list) => {
    const changes = {};
    for (const [part] of list) {
      const keys = Array.from({ length: schema.colorZones[part] }, (_, i) => `color:${part}:${i}`);
      inTeamColors(keys.map((key) => valueOf(page, key)), team.colors).forEach((color, i) => { changes[keys[i]] = color; });
    }
    sendEdit(page, changes);
  };
  const select = el("select", { "aria-label": "Team", onchange: () => { team = teams[select.selectedIndex]; show(); } },
    teams.map((t) => el("option", {}, t.name)));
  return el("div", { class: "color-source" }, el("h3", {}, "Team colors"),
    el("div", { class: "row-buttons" }, teams.length > 1 ? select : el("span", {}, team.name), swatches,
      el("span", { class: "quiet" }, "for ", target(chosen))),
    el("div", { class: "row-buttons" },
      parts.map(([part, title]) => el("button", { type: "button", onclick: () => apply([[part]]) }, `Recolor ${title.toLowerCase()}`)),
      el("button", { type: "button", onclick: () => apply(parts) }, "Recolor all")),
    el("p", { class: "quiet" }, "Recoloring keeps white, gray and black as they are."));
}

let colorImage = null; // kept from player to player

/** A picture from the person's computer. Clicking it gives the chosen zone that color. It never leaves the window. */
function imageColors(page, chosen) {
  const canvas = el("canvas", { class: "color-image", hidden: true, role: "img", "aria-label": "Your image. Click a color in it." });
  const under = el("span", { class: "swatch" });
  const hint = el("p", { class: "quiet", hidden: true }, under, "Click a color in the image for ", target(chosen), ".");
  const problem = el("p", { class: "texture-none", role: "status" });
  const pen = canvas.getContext("2d", { willReadFrequently: true });
  const show = () => {
    canvas.hidden = hint.hidden = !colorImage;
    if (!colorImage) return;
    const scale = Math.min(1, 1200 / Math.max(colorImage.width, colorImage.height));
    canvas.width = Math.max(1, Math.round(colorImage.width * scale));
    canvas.height = Math.max(1, Math.round(colorImage.height * scale));
    pen.drawImage(colorImage, 0, 0, canvas.width, canvas.height);
  };
  const open = async (file) => {
    if (!file) return;
    try {
      colorImage = await createImageBitmap(file);
      problem.textContent = "";
    } catch {
      problem.textContent = `${file.name || "That"} isn't an image this window can open.`;
    }
    show();
  };
  /** The average of a few pixels, so one odd pixel doesn't decide. Null on a see-through spot. */
  const colorAt = (event) => {
    const area = canvas.getBoundingClientRect();
    const x = Math.floor((event.clientX - area.left) / area.width * canvas.width);
    const y = Math.floor((event.clientY - area.top) / area.height * canvas.height);
    const { data } = pen.getImageData(x - 1, y - 1, 3, 3);
    const sum = [0, 0, 0];
    let count = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] < 128) continue;
      count++;
      sum.forEach((_, c) => { sum[c] += data[i + c]; });
    }
    return count ? `#${sum.map((v) => Math.round(v / count).toString(16).padStart(2, "0")).join("")}` : null;
  };
  canvas.onpointermove = (event) => { under.style.background = colorAt(event) || "none"; };
  canvas.onclick = (event) => { const color = colorAt(event); if (color) chosen.fill(color); };
  const input = el("input", { type: "file", accept: "image/*", hidden: true, onchange: () => { open(input.files[0]); input.value = ""; } });
  const node = el("div", { class: "color-source" }, el("h3", {}, "Colors from an image"),
    el("div", { class: "row-buttons" }, el("button", { type: "button", onclick: () => input.click() }, "Choose image…"), input,
      el("span", { class: "quiet" }, "or drop one here, or paste with Ctrl+V")),
    hint, canvas, problem);
  node.addEventListener("dragover", (event) => event.preventDefault());
  node.addEventListener("drop", (event) => { event.preventDefault(); open(event.dataTransfer.files[0]); });
  document.onpaste = (event) => {
    const file = [...event.clipboardData.files].find((f) => f.type.startsWith("image/"));
    if (node.isConnected && file) open(file);
  };
  show();
  node.open = open;
  return node;
}

// ── Career Data ────────────────────────────────────────────────────────────

function careerData(p) {
  return playerPage(p, (page) => {
    const money = (key) => el("span", { class: "unit" }, "$", control(page, key));
    const own = db.team.get(p.team);
    const others = Object.keys(page.data.jerseys).filter((id) => Number(id) !== p.team && db.team.has(Number(id)));
    return [
      fieldsOf(page, [
        "jersey", ["Main Team", fixed(own ? linkTo("teams", own) : noTeam(p))],
        "junior", "ufa",
        ["Rookie", el("span", { class: "unit" }, ["rookieNHL", "rookieAHL", "rookieCHL"].map((key) => control(page, key)))],
        ...others.map((id) => [`# on ${db.team.get(Number(id)).abbr || "other team"}`, jerseyOn(page, id)]),
      ]),
      el("div", { class: "groups three" },
        box("Draft Information", fieldsOf(page, [["Team", control(page, "draftTeam")], ["Year", control(page, "draftYear")],
          ["Round", control(page, "draftRound")], ["Pos", control(page, "draftPick")]])),
        box("Pro Contract", fieldsOf(page, [["Pro Team", control(page, "proTeam")], ["Cap Hit", money("capHit")],
          ["Length", control(page, "length")], ["Status", control(page, "status")],
          ["", el("span", { class: "unit" }, control(page, "twoWay"), control(page, "multiYear"))]])),
        box("Contract Extension", fieldsOf(page, [["Cap Hit", money("extCapHit")], ["Length", control(page, "extLength")],
          ["", control(page, "extTwoWay")]]))),
      careerStats(page),
    ];
  });
}

function jerseyOn(page, team) {
  const input = el("input", { type: "number", min: 0, max: 99, "aria-label": `Number on ${db.team.get(Number(team)).name}`,
    onchange: () => input.value !== "" && sendEdit(page, { [`jersey:${team}`]: input.valueAsNumber }) });
  live(page, () => { input.value = page.data.jerseys[team]; });
  return input;
}

const seasonName = (year) => `${year - 1}-${String(year % 100).padStart(2, "0")}`;
/** Accepts 2014-15, 2014-2015, or 2015 for the year the season ended. */
function seasonYear(text) {
  const m = /^\s*(\d{4})(?:\s*[-/]\s*(\d{2}|\d{4}))?\s*$/.exec(text);
  if (!m) return null;
  return m[2] ? (Number(m[2]) % 100 === (Number(m[1]) + 1) % 100 ? Number(m[1]) + 1 : null) : Number(m[1]);
}
const DECIMALS = { svp: 3, gaa: 2 };
const show = (key, value) => key in DECIMALS ? value.toFixed(DECIMALS[key]) : String(value);

function withTotals(row, changed) {
  if (changed === "g" || changed === "a") row.pts = row.g + row.a;
  if ((changed === "ga" || changed === "sa") && row.sa) row.svp = Math.round((1 - row.ga / row.sa) * 1000) / 1000;
  if ((changed === "ga" || changed === "min") && row.min) row.gaa = Math.round(row.ga * 6000 / row.min) / 100;
}

let phase = "season"; // kept from player to player
const PHASES = { season: "Regular season", playoffs: "Playoffs" };

function careerStats(page) {
  const node = box("Career Stats");
  const body = el("div", { class: "career" }, "Loading…");
  node.append(body);

  const chooseFile = async (path) => {
    try {
      await api("/api/career-file", path ? { path } : {});
      showProblem(null);
      load();
    } catch (error) { showProblem(error); }
  };
  const load = () => api(`/api/career/${page.id}`).then(draw).catch(showProblem);
  const store = (changes) => inTurn(async () => {
    try {
      const answer = await api(`/api/career/${page.id}`, changes);
      setUnsaved(answer.unsaved);
      showProblem(null);
      draw(answer);
      return true;
    } catch (error) {
      showProblem(error);
      await load();
      return false;
    }
  });

  const draw = (career) => {
    if (!career.file) {
      return body.replaceChildren(
        el("p", {}, "The game keeps career stats in nhlng.db, not in the roster. Choose the one that goes with this roster."),
        el("div", { class: "row-buttons" },
          career.suggestion && el("button", { type: "button", title: career.suggestion.path, onclick: () => chooseFile(career.suggestion.path) },
            `Use ${career.suggestion.name} from ${career.suggestion.folder}`),
          el("button", { type: "button", onclick: () => chooseFile() }, "Choose nhlng.db…")));
    }
    const rows = career.rows[phase];
    const columns = career.columns[phase];
    const change = (row, key, value) => { row[key] = value; withTotals(row, key); store({ [phase]: rows }); };
    const cell = (row, c) => {
      if (c.key === "pts") return el("td", { class: "right" }, String(row.pts));
      const input = el("input", { type: "text", inputmode: "decimal", "aria-label": `${c.title}, ${seasonName(row.year)}`,
        onchange: () => {
          const value = Number(input.value || 0);
          if (Number.isFinite(value) && (c.key in DECIMALS || Number.isInteger(value))) change(row, c.key, value);
          else input.value = show(c.key, row[c.key]);
        } });
      input.value = show(c.key, row[c.key]);
      return el("td", {}, input);
    };
    const line = (row) => {
      const year = el("input", { type: "text", class: "year", "aria-label": "Season", onchange: () => {
        const typed = seasonYear(year.value);
        if (typed) change(row, "year", typed); else year.value = seasonName(row.year);
      } });
      year.value = seasonName(row.year);
      const league = el("select", { "aria-label": "League", onchange: () => change(row, "league", league.value) },
        ["NHL", "AHL"].map((name) => el("option", { value: name }, name)));
      league.value = row.league;
      const team = el("input", { type: "text", class: "team", maxlength: 11, "aria-label": "Team", onchange: () => change(row, "team", team.value.trim()) });
      team.value = row.team;
      return el("tr", {}, el("td", {}, year), el("td", {}, league), el("td", {}, team), columns.map((c) => cell(row, c)),
        el("td", {}, el("button", { type: "button", class: "remove", title: "Delete this season", "aria-label": `Delete ${seasonName(row.year)}`,
          onclick: () => store({ [phase]: rows.filter((r) => r !== row) }) }, "×")));
    };
    const addSeason = () => {
      const born = page.data.values.born;
      const year = rows.length ? rows[0].year + 1 : born ? Number(born.slice(0, 4)) + 19 : new Date().getFullYear();
      store({ [phase]: [{ row: null, year, league: "NHL", team: "", ...Object.fromEntries(columns.map((c) => [c.key, 0])) }, ...rows] });
    };
    const total = (c) => {
      const nhl = rows.filter((r) => r.league === "NHL");
      const sum = (key) => nhl.reduce((n, r) => n + (r[key] || 0), 0);
      if (c.key === "svp") return sum("sa") ? (1 - sum("ga") / sum("sa")).toFixed(3) : "";
      if (c.key === "gaa") return sum("min") ? (sum("ga") * 60 / sum("min")).toFixed(2) : "";
      return String(sum(c.key));
    };
    body.replaceChildren(
      ...(career.otherName !== null ? [el("p", { class: "warn" }, career.otherName
        ? `Player ${page.id} is ${career.otherName} in ${career.file.name}. Career stats you add here would go to them.`
        : `${career.file.name} has no player with ID ${page.id}, so the game may not show these stats.`)] : []),
      el("div", { class: "row-buttons" },
        el("div", { class: "switch", role: "group" }, Object.entries(PHASES).map(([key, label]) => el("button", {
          type: "button", "aria-pressed": String(key === phase), onclick: () => { phase = key; draw(career); } }, label))),
        el("button", { type: "button", onclick: addSeason }, "Add season"),
        el("button", { type: "button", onclick: () => importCareer(page, career, store) }, "Import career from FHM…"),
        el("button", { type: "button", onclick: () => pasteCareer(page, career, store) }, "Paste from Elite Prospects…"),
        el("button", { type: "button", disabled: !career.rows.season.length && !career.rows.playoffs.length, onclick: async () => {
          if (await clearCareers([db.player.get(page.id)])) load();
        } }, "Clear career stats…")),
      rows.length ? el("div", { class: "table-scroll" }, el("table", { class: "stats" },
        el("thead", {}, el("tr", {}, ["Season", "Lg", "Team"].map((name) => el("th", { scope: "col" }, name)),
          columns.map((c) => el("th", { scope: "col", class: "right", title: c.title }, c.label)), el("th"))),
        el("tbody", {}, rows.map(line)),
        el("tfoot", {}, el("tr", {}, el("th", { scope: "row", colspan: 3 }, "NHL total"), columns.map((c) => el("td", { class: "right" }, total(c))), el("td")))))
        : el("p", {}, `No ${PHASES[phase].toLowerCase()} stats.`),
      el("p", { class: "quiet" }, career.own ? "Saved in this file." : ["Saved in ", el("span", { title: career.file.path }, `${career.file.folder}/${career.file.name}`), ". ",
        el("button", { type: "button", class: "link", onclick: () => chooseFile() }, "Change")]));
  };
  load();
  return node;
}

/** Runs `ready` once the FHM exports have been read, and says how far it is until then. */
async function whenFhmReady(status, ready) {
  do {
    let now;
    try { now = await api("/api/fhm"); } catch (error) { status.textContent = error.message; return; }
    if (now.state === "ready") { status.hidden = true; return ready(); }
    if (now.state === "missing") { status.textContent = `No FHM exports found. Put the season folders in ${now.folder}.`; return; }
    if (now.state === "failed") { status.textContent = `Couldn't read the FHM exports: ${now.message}`; return; }
    status.textContent = `Reading the FHM exports. This only happens once. ${now.done} of ${now.total || "…"} seasons`;
    await new Promise((resolve) => setTimeout(resolve, 400));
  } while (status.isConnected); // until the dialog is closed
}

// ── Importing careers ──────────────────────────────────────────────────────

/** The seasons found for a player, each with a box to tick, and what to do with the ones already there.
 * `go` is the button that imports them. */
function seasonPicker(career, go) {
  const node = el("div", { class: "seasons" });
  let ticks = []; // [checkbox, phase, row]
  const count = () => { go.disabled = !ticks.some(([input]) => input.checked); };
  const clear = (...text) => { ticks = []; node.replaceChildren(...text); count(); };
  const draw = (found) => {
    ticks = [];
    const tables = Object.entries(PHASES).filter(([key]) => found[key].length).map(([key, label]) => {
      const columns = career.columns[key];
      const every = el("input", { type: "checkbox", checked: true, "aria-label": `All ${label.toLowerCase()}`, onchange: () => {
        ticks.filter(([, p]) => p === key).forEach(([input]) => { input.checked = every.checked; });
        count();
      } });
      return el("table", { class: "stats" }, el("caption", {}, label),
        el("thead", {}, el("tr", {}, el("th", {}, every), ["Season", "Lg", "Team"].map((name) => el("th", { scope: "col" }, name)),
          columns.map((c) => el("th", { scope: "col", class: "right", title: c.title }, c.label)))),
        el("tbody", {}, found[key].map((row) => {
          const input = el("input", { type: "checkbox", checked: true, "aria-label": seasonName(row.year), onchange: () => count() });
          ticks.push([input, key, row]);
          return el("tr", {}, el("td", {}, input), el("td", {}, seasonName(row.year)), el("td", {}, row.league), el("td", {}, row.team),
            columns.map((c) => el("td", { class: "right" }, show(c.key, row[c.key] ?? 0))));
        })));
    });
    node.replaceChildren(...(found.notes.length ? [el("p", { class: "warn" }, `Too big for the game: ${found.notes.join("; ")}.`)] : []), ...tables);
    count();
  };

  const replace = el("input", { type: "radio", name: "how", checked: true });
  const add = el("input", { type: "radio", name: "how" });
  const has = career.rows.season.length || career.rows.playoffs.length;
  const how = has ? el("div", { class: "row-buttons" }, el("label", { class: "check" }, replace, "Replace the stats already there"),
    el("label", { class: "check" }, add, "Only add seasons that aren't there")) : null;
  const changes = () => {
    const all = {};
    for (const key of Object.keys(PHASES)) {
      const old = has && add.checked ? career.rows[key] : [];
      const there = new Set(old.map((r) => `${r.year} ${r.league}`));
      all[key] = [...old, ...ticks.filter(([input, p, r]) => input.checked && p === key && !there.has(`${r.year} ${r.league}`))
        .map(([, , r]) => ({ ...r, row: null }))];
    }
    return all;
  };
  return { node, how, draw, clear, changes };
}

async function importCareer(page, career, store) {
  const me = db.player.get(page.id);
  const go = el("button", { type: "button", disabled: true });
  const status = el("p", { role: "status" });
  const seasons = seasonPicker(career, go);
  let asked = 0;

  const list = new List([
    { label: "Match", width: "210px", value: (r) => r.order, text: (r) => r.item.why },
    { label: "Name", value: (r) => r.item.last, text: (r) => nameOf(r.item) },
    { label: "Born", width: "96px", value: (r) => r.item.born, text: (r) => r.item.born && birthday(r.item.born) },
    { label: "Years", width: "96px", value: (r) => r.item.from, text: (r) => `${r.item.from}-${r.item.to}` },
    { label: "GP", width: "64px", right: true, value: (r) => r.item.gp },
  ], { label: "Players in the FHM data", onSelect: (r) => choose(r.item) });
  list.none.textContent = "Nobody in the FHM data has a similar name. Search for someone else.";

  const choose = async (person) => {
    const mine = ++asked;
    go.disabled = true;
    try {
      const found = await api(`/api/fhm/stats/${person.id}/${page.id}`);
      if (mine === asked) seasons.draw(found);
    } catch (error) { if (mine === asked) seasons.clear(error.message); }
  };
  const search = el("input", { type: "search", placeholder: "Search everyone in the FHM data", "aria-label": "Search the FHM data" });
  let timer;
  const find = async () => {
    try {
      const query = search.value;
      const people = await api(`/api/fhm/suggest/${page.id}?q=${encodeURIComponent(query)}`);
      if (query !== search.value) return;
      list.setRows(people.map((item, order) => ({ key: String(item.id), order, item })));
      const best = list.rows[0];
      // A likely match is chosen right away. Otherwise wait for a click.
      if (best?.item.recommended) list.select(best);
      else { list.selected = null; list.draw(); asked++; seasons.clear(); }
    } catch (error) { status.textContent = error.message; }
  };
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(find, 200); });

  whenFhmReady(status, find);

  const done = await dialog(`Import career stats for ${nameOf(me)}`, el("div", { class: "import" },
    status, search, el("div", { class: "pick" }, list.node), seasons.node, seasons.how),
  [{ label: "Import", main: true, node: go, give: seasons.changes }], { wide: true });
  if (done && await store(done)) note(`Imported ${nameOf(me)}'s career.`);
}

/** The rows of every table in something copied from a web page, as lists of the cells' text. */
function copiedTable(data) {
  const page = new DOMParser().parseFromString(data.getData("text/html"), "text/html");
  const rows = [];
  for (const table of page.querySelectorAll("table")) {
    if (table.querySelector("table")) continue; // one that only lays out others
    const grid = [...table.rows].map(() => []);
    [...table.rows].forEach((line, y) => {
      let x = 0;
      for (const cell of line.cells) {
        while (grid[y][x] !== undefined) x++;
        for (let down = 0; down < Math.max(cell.rowSpan, 1) && y + down < grid.length; down++) {
          for (let across = 0; across < cell.colSpan; across++) grid[y + down][x + across] = across ? "" : cell.textContent;
        }
      }
    });
    rows.push(...grid.map((line) => Array.from(line, (text) => text ?? "")));
  }
  return rows.length ? rows : data.getData("text/plain").split(/\r?\n/).map((line) => line.split("\t"));
}

const leagueWays = {}; // what someone chose for each league and team, kept from player to player
const teamShorts = {};

/** Career stats from a table that the person copied from a web page. Elite Prospects doesn't let programs
 * read its pages, so this only opens the page in the browser. */
async function pasteCareer(page, career, store) {
  const me = db.player.get(page.id);
  const go = el("button", { type: "button", disabled: true });
  const seasons = seasonPicker(career, go);
  const choices = el("div", { class: "paste-choices" });
  let table = null;
  let asked = 0;

  const read = async () => {
    const mine = ++asked;
    go.disabled = true;
    try {
      const found = await api(`/api/pasted-stats/${page.id}`, { table, leagues: leagueWays, teams: teamShorts });
      if (mine !== asked) return;
      const focused = choices.contains(document.activeElement) && document.activeElement.getAttribute("aria-label");
      choices.replaceChildren(
        el("div", {}, el("p", {}, "Save each league as"), found.leagues.map((league) => {
          const way = el("select", { "aria-label": `Save ${league.name} as`, onchange: () => { leagueWays[league.name] = way.value; read(); } },
            [["NHL", "NHL"], ["AHL", "AHL"], ["", "Leave out"]].map(([value, label]) => el("option", { value }, label)));
          way.value = league.as;
          return el("label", {}, way, `${league.name} (${league.gp} GP)`);
        })),
        found.teams.length ? el("div", {}, el("p", {}, "Team names in the game"), found.teams.map((team) => {
          const short = el("input", { type: "text", maxlength: 11, "aria-label": `Short name of ${team.name}`,
            onchange: () => { teamShorts[team.name] = short.value.trim(); read(); } });
          short.value = team.short;
          return el("label", {}, short, team.name);
        })) : null);
      if (focused) [...choices.querySelectorAll("input, select")].find((x) => x.getAttribute("aria-label") === focused)?.focus();
      seasons.draw(found);
      if (!found.season.length && !found.playoffs.length) seasons.clear("Every league is left out. Choose what to save one as.");
    } catch (error) {
      if (mine !== asked) return;
      choices.replaceChildren();
      seasons.clear(el("p", { class: "warn" }, error.message));
    }
  };
  const box = el("textarea", { rows: 2, placeholder: "Click here and press Ctrl+V", "aria-label": "Copied stats table",
    onpaste: (event) => {
      event.preventDefault();
      table = copiedTable(event.clipboardData);
      box.value = "";
      box.placeholder = "Pasted. Paste again to read another table.";
      read();
    },
    oninput: () => { box.value = ""; } });
  const search = `https://www.eliteprospects.com/search/player?q=${encodeURIComponent(nameOf(me))}`;
  const done = await dialog(`Paste career stats for ${nameOf(me)}`, el("div", { class: "import paste" },
    el("p", {}, "Open the player's page, select their stats table from the headings to the last season, and copy it. Then paste it here. ",
      el("a", { href: search, target: "_blank", rel: "noreferrer" }, "Find them on Elite Prospects")),
    box, choices, seasons.node, seasons.how),
  [{ label: "Import", main: true, node: go, give: seasons.changes }], { wide: true });
  if (done && await store(done)) note(`Imported ${nameOf(me)}'s career.`);
}

// ── Importing whole players ────────────────────────────────────────────────

const PLACES = ["C", "LW", "RW", "D", "G"]; // as the game numbers them
const BIO_ROWS = ["first", "last", "born", "height", "weight", "hand", "city", "state", "nation",
  "draftTeam", "draftYear", "draftRound", "draftPick"];

/** Bio, attributes and career stats of someone in the FHM data, over a player here or as a new one. */
async function importPlayer(selected) {
  const status = el("p", { role: "status" });
  const go = el("button", { type: "button", disabled: true });
  const options = el("div", { class: "import-options", hidden: true });
  const preview = el("div", { class: "seasons" });
  let person = null; // the row chosen in the list
  let found = null;  // what the game would get
  let asked = 0;
  let started = false; // the choices from the Settings page are in

  const list = new List([
    { label: "Match", width: "200px", value: (r) => r.order, text: (r) => r.item.why },
    { label: "Name", value: (r) => r.item.last, text: (r) => nameOf(r.item) },
    { label: "Pos", width: "52px", value: (r) => r.item.pos, text: (r) => PLACES[r.item.pos] },
    { label: "Born", width: "96px", value: (r) => r.item.born, text: (r) => r.item.born && birthday(r.item.born) },
    { label: "Years", width: "96px", value: (r) => r.item.from, text: (r) => r.item.from ? `${r.item.from}-${r.item.to}` : "" },
    { label: "GP", width: "64px", right: true, value: (r) => r.item.gp },
  ], { label: "Players in the FHM data", onSelect: (r) => choose(r.item) });
  list.none.textContent = "Search for a player.";

  const target = el("select", { "aria-label": "Import to", onchange: () => compare() });
  const mismatch = el("p", { class: "quiet", hidden: true });
  const season = el("select", { "aria-label": "Ratings from", onchange: () => load(Number(season.value)) });
  const parts = Object.fromEntries(["bio", "attributes", "career"].map((key) =>
    [key, el("input", { type: "checkbox", checked: true, onchange: () => draw() })]));
  const games = el("span");
  const sameAge = el("input", { type: "checkbox", checked: true, onchange: () => draw() });
  const ageLabel = el("label", { class: "check", title: "The game takes place in 2015-16 and works out ages from that." }, sameAge, el("span"));
  options.append(
    el("label", {}, el("span", {}, "Import to"), target),
    mismatch,
    el("label", {}, el("span", {}, "Ratings from"), season),
    el("div", { class: "row-buttons" }, el("label", { class: "check" }, parts.bio, "Bio and draft"),
      el("label", { class: "check" }, parts.attributes, "Attributes"), el("label", { class: "check" }, parts.career, games), ageLabel));

  const forget = () => { asked++; person = found = null; options.hidden = true; preview.replaceChildren(); go.disabled = true; };
  const choose = (item) => { forget(); person = item; load(); };
  const load = async (year) => {
    const mine = ++asked;
    go.disabled = true;
    try {
      const answer = await api(`/api/fhm/person/${person.id}${year ? `?year=${year}` : ""}`);
      if (mine !== asked) return;
      const first = !found;
      found = answer;
      if (first) fill();
      await compare();
    } catch (error) { if (mine === asked) preview.replaceChildren(error.message); }
  };

  /** Sets up the choices for a newly chosen person. */
  const fill = () => {
    if (!started) {
      started = true;
      parts.bio.checked = found.start.bio;
      sameAge.checked = found.start.sameAge;
    }
    const kind = found.goalie ? "goalie" : "skater";
    const fits = (p) => (p.pos === "G") === found.goalie;
    // The selected player comes first, then anyone in the roster with the same name.
    const over = db.players.filter((p) => fits(p) && p !== selected && p.key === fold(nameOf(person)));
    if (selected && fits(selected)) over.unshift(selected);
    const slots = schema.slots[kind];
    target.replaceChildren(...over.map((p) =>
      el("option", { value: p.id }, `Over ${nameOf(p)} (${db.team.get(p.team)?.abbr || noTeam(p)}, ID ${p.id})`)),
      el("option", { value: "", disabled: !slots }, `A new free agent (${slots} empty ${kind} slot${slots === 1 ? "" : "s"} left)`));
    if (!slots && !over.length) target.selectedIndex = -1;
    mismatch.hidden = !selected || fits(selected);
    if (selected) mismatch.textContent = `${nameOf(selected)} is a ${found.goalie ? "skater" : "goalie"}, so this ${kind} can't go over them.`;
    season.replaceChildren(...found.seasons.map((s) =>
      el("option", { value: s.year }, `${seasonName(s.year)} (${PLACES[s.position]}, est. overall ${s.overall})`)).reverse());
    if (!found.seasons.length) season.append(el("option", {}, "FHM has no ratings for this player"));
    season.disabled = !found.seasons.length;
    parts.attributes.disabled = !found.seasons.length;
    parts.attributes.checked = found.start.attributes && found.seasons.length > 0;
    const total = found.games.season + found.games.playoffs;
    parts.career.disabled = !total || !found.careerFile;
    parts.career.checked = found.start.career && !parts.career.disabled;
    games.textContent = !total ? "Career stats (none in the NHL)"
      : found.careerFile ? `Career stats (${number(found.games.season)} games, ${number(found.games.playoffs)} in the playoffs)`
      : "Career stats (choose nhlng.db on the Career Data tab first)";
    options.hidden = false;
  };

  let now = null; // the values of the player to import over
  const compare = async () => {
    if (found.year) season.value = String(found.year);
    const mine = asked;
    now = null;
    go.disabled = true;
    try {
      const answer = target.value ? await api(`/api/player/${target.value}`) : null;
      if (mine !== asked) return;
      now = answer?.values ?? null;
      draw();
    } catch (error) { if (mine === asked) preview.replaceChildren(error.message); }
  };
  const draw = () => {
    const kind = schema[found.goalie ? "goalie" : "skater"];
    const said = (key, value) => {
      const field = kind.fields[key];
      if (value === undefined) return "";
      if (value === null || value === "") return "None";
      if (key === "born") return birthday(value);
      if (key === "height") return `${Math.floor(value / 12)}' ${value % 12}"`;
      if (field.kind !== "choice") return String(value);
      return listOf(field).find((o) => o.value === value)?.label ?? String(value);
    };
    const table = (title, keys, values) => el("table", { class: "stats compare" }, el("caption", {}, title),
      el("thead", {}, el("tr", {}, el("th"), now && el("th", { scope: "col" }, "Now"), el("th", { scope: "col" }, "FHM"))),
      el("tbody", {}, keys.filter((key) => values[key] !== undefined).map((key) => {
        const [before, after] = [said(key, now?.[key]), said(key, values[key])];
        return el("tr", {}, el("th", { scope: "row" }, key === "born" ? "Birth Date" : kind.fields[key].label),
          now && el("td", {}, before), el("td", { class: now && before !== after ? "changed" : null }, after));
      })));
    const ratings = kind.ratings.flatMap((g) => g.keys);
    const moved = found.year && found.sameAge && found.sameAge !== found.bio.born;
    ageLabel.hidden = !moved || !parts.bio.checked;
    if (moved) ageLabel.lastChild.textContent = `Same age in the game as in ${seasonName(found.year)} (born ${found.sameAge.slice(0, 4)}, not ${found.bio.born.slice(0, 4)})`;
    const bio = moved && sameAge.checked ? { ...found.bio, born: found.sameAge } : found.bio;
    const rest = ["position", "style", "potential", "shootPass", "defOff", "passCarry", "fights"];
    preview.replaceChildren(
      el("div", { class: "side" },
        parts.bio.checked && table("Bio and draft", BIO_ROWS, bio),
        parts.attributes.checked && found.year && table("Ratings", ratings, found.attributes),
        parts.attributes.checked && found.year && table("Style", rest, found.attributes)),
      el("p", { class: "quiet" }, target.value ? "Equipment, traits, contract and team stay as they are." :
        "New players get default equipment, no traits and no team."));
    if (parts.attributes.checked && found.year) {
      const fixed = [...groupBy(ratings.filter((key) => key.slice(7) in found.fixed), (key) => found.fixed[key.slice(7)])]
        .map(([value, keys]) => `${new Intl.ListFormat("en").format(keys.map((key) => kind.fields[key].label))} at ${value}`);
      preview.append(el("p", { class: "quiet" }, fixed.length ? `The same for everyone, for you to adjust: ${fixed.join("; ")}. ` : "",
        "The Settings page has the formula for these ratings."));
    }
    parts.bio.disabled = !target.value;
    if (!target.value && !parts.bio.checked) { parts.bio.checked = true; return draw(); }
    go.disabled = target.selectedIndex < 0 || !Object.values(parts).some((input) => input.checked);
  };

  const search = el("input", { type: "search", placeholder: "Search everyone in the FHM data", "aria-label": "Search the FHM data" });
  let timer;
  const find = async () => {
    try {
      const query = search.value;
      const people = await api(`/api/fhm/people?q=${encodeURIComponent(query)}${selected ? `&over=${selected.id}` : ""}`);
      if (query !== search.value) return;
      list.none.textContent = query || selected ? "Nobody in the FHM data matches. Search for someone else." : "Search for a player.";
      list.setRows(people.map((item, order) => ({ key: String(item.id), order, item })));
      const best = list.rows[0];
      if (best && (best.item.recommended || (query && list.rows.length === 1))) list.select(best);
      else { list.selected = null; list.draw(); forget(); }
    } catch (error) { status.textContent = error.message; }
  };
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(find, 200); });
  whenFhmReady(status, find);

  const wanted = await dialog("Import a player from FHM", el("div", { class: "import" },
    status, search, el("div", { class: "pick" }, list.node), options, preview),
  [{ label: "Import", main: true, node: go, give: () => ({
    person: person.id, year: found.year, over: target.value ? Number(target.value) : null,
    sameAge: sameAge.checked,
    parts: Object.keys(parts).filter((key) => parts[key].checked),
  }) }], { wide: true });
  if (!wanted) return;
  await inTurn(async () => {
    try {
      const answer = await api("/api/fhm/import", wanted);
      showProblem(null);
      await reloadLists("players", answer.player);
      setUnsaved(answer.unsaved);
      note(`Imported ${nameOf(db.player.get(answer.player))} from FHM${wanted.over === null ? " as a new free agent" : ""}.`);
    } catch (error) { showProblem(error); }
  });
}
