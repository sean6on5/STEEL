"use strict";
// The Power Ring tab of an arena. Loaded before app.js, which has the helpers used here. ringart.js does the drawing.

const ringWork = new Map(); // by ring number, the design on screen, kept while other tabs are open
let ringRound = 0; // goes up when a file has changed
let ringSpeed = 15; // frames a second. The game's own speed isn't known.
let ringsMoving = !matchMedia("(prefers-reduced-motion: reduce)").matches;

const RING_COLORS = { main: "Main", line: "Line", lower: "Lower", text: "Text", outline: "Outline" };

// ── Designs ────────────────────────────────────────────────────────────────

/** The team's name without its city and season, as rings have it. */
function ringWord(team) {
  const [name, city] = [team.name, team.city].map((text) => text.replace(/^\D?\d{4}\s+/, ""));
  return (city && fold(name).startsWith(`${fold(city)} `) ? name.slice(city.length + 1) : name).toUpperCase();
}

/** Black or white, whichever is easier to see on a color. */
function overColor(hex) {
  const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
  return r * 2 + g * 5 + b > 1500 ? "#000000" : "#ffffff";
}

function teamRingColors(team) {
  const [main, lower] = team.colors;
  return { main, lower, line: "#e6e6e6", text: overColor(main), outline: overColor(main) === "#ffffff" ? "#000000" : "#ffffff" };
}

async function bitmapOf(blob) {
  const picture = await createImageBitmap(blob);
  const logo = RingArt.trim(picture);
  picture.close();
  return logo;
}

/** The team's main logo from the game files, or null. */
async function gameLogo(team) {
  try {
    const answer = await fetch(`/picture/largelogomain/${team.art}`);
    return answer.ok ? await bitmapOf(await answer.blob()) : null;
  } catch {
    return null;
  }
}

const bytesOf = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

function base64(bytes) {
  let text = "";
  for (let at = 0; at < bytes.length; at += 0x8000) text += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  return btoa(text);
}

/** Puts the fonts of the `ring fonts` folder in the list, before the last choice. */
function addRingFonts(fonts) {
  for (const { file, name } of fonts) {
    const family = `ring font ${file}`;
    if (RingArt.FONTS.some(([known]) => known === family)) continue;
    document.fonts.add(new FontFace(family, `url("/ringfont/${encodeURIComponent(file)}")`));
    RingArt.FONTS.splice(-1, 0, [family, name, 400]);
  }
}

/** The design a ring was last made with, or one in the home team's name, colors and logo. */
async function ringDesign(page) {
  const team = page.teams[0], stock = RingArt.STOCK[page.number], saved = page.design;
  const plain = {
    word: team ? ringWord(team) : stock?.[0] || "TEAM", font: RingArt.FONTS[0][0], cfont: "", edge: false, line: false,
    colors: teamRingColors(team || { colors: stock ? [stock[1], stock[3]] : ["#0b2a5b", "#b01020"] }), rings: RingArt.originalRings(),
  };
  if (!saved) return { ...plain, logo: team ? await gameLogo(team) : null };
  let logo = null;
  try { logo = saved.logo ? await bitmapOf(new Blob([bytesOf(saved.logo)])) : null; } catch { /* a damaged file */ }
  return { ...plain, ...saved, colors: { ...plain.colors, ...saved.colors }, logo,
    rings: plain.rings.map((ring, i) => ({ ...ring, ...saved.rings?.[i] })) };
}

/** Draws the rings that were picked and puts them in the mod. Returns the names of the files. */
async function saveRings(number, design, picked) {
  const made = {};
  for (const i of picked) {
    made[i] = base64(RingArt.pack(await RingArt.render(design, design.rings[i])));
    await new Promise((resolve) => setTimeout(resolve)); // lets the window draw
  }
  const logo = design.logo ? design.logo.toDataURL("image/png").split(",")[1] : "";
  return (await api(`/api/ring/${number}`, { rings: made, design: { ...design, logo } })).files;
}

// ── The tab ────────────────────────────────────────────────────────────────

function arenaRing(a) {
  const node = el("div", { class: "page power-ring" }, el("p", { class: "hint" }, "Reading the power ring…"));
  let page, design, busy = false;
  let strips = []; // { canvas, frames } for each animation on screen

  // ── Playing ──
  let shown = -1;
  const paint = (strip) => {
    const pen = strip.canvas.getContext("2d"), { W, H } = RingArt, top = Math.max(0, shown) * H;
    for (const x of [0, W]) pen.drawImage(strip.frames, 0, top, W, H, x, 0, W, H);
  };
  const play = (now) => {
    if (!node.isConnected && shown >= 0) return; // another tab is open
    const frame = ringsMoving ? Math.floor(now / 1000 * ringSpeed) % RingArt.N : Math.max(0, shown);
    if (frame !== shown) {
      shown = frame;
      strips.forEach((strip) => strip.frames && paint(strip));
    }
    requestAnimationFrame(play);
  };
  const strip = (label) => {
    const one = { frames: null, canvas: el("canvas", { width: RingArt.W * 2, height: RingArt.H, role: "img", "aria-label": label }) };
    strips.push(one);
    return one;
  };
  const fill = (one, frames) => { one.frames = frames; paint(one); };

  // ── Drawing ──
  const redraws = [];
  const redrawAll = () => redraws.forEach((draw) => draw());

  async function load() {
    try {
      page = await api(`/api/arena/${a.id}/ring`);
      addRingFonts(page.fonts);
      design = ringWork.get(page.number) || await ringDesign(page);
      ringWork.set(page.number, design);
      const top = node.scrollTop;
      build();
      node.scrollTop = top;
    } catch (error) {
      if (node.isConnected) showProblem(error);
    }
  }

  /** Runs one thing at a time, with the buttons off. */
  async function run(work) {
    if (busy) return;
    busy = true;
    node.inert = true;
    showProblem(null);
    try {
      await work();
    } catch (error) {
      note("");
      showProblem(error);
    }
    node.inert = false;
    busy = false;
  }

  const changed = async (text) => {
    ringRound++;
    await load();
    note(text);
  };

  const picker = (list, value, label, change) => {
    const input = el("select", { "aria-label": label, onchange: () => change(input.value) }, list.map(function option([key, name]) {
      return Array.isArray(name) ? el("optgroup", { label: key }, name.map(option)) : el("option", { value: key }, name);
    }));
    input.value = value;
    return input;
  };
  const tick = (label, value, change) => {
    const input = el("input", { type: "checkbox", onchange: () => change(input.checked) });
    input.checked = value;
    return el("label", { class: "check" }, input, label);
  };
  const labelled = (label, control) => el("label", { class: "ring-field" }, el("span", {}, label), control);
  const colorRow = (colors, change) => el("div", { class: "ring-colors" }, Object.entries(RING_COLORS).map(([key, name]) => {
    const input = el("input", { type: "color", class: "team-color", oninput: () => { colors[key] = input.value; change(); } });
    input.value = colors[key];
    return labelled(name, input);
  }));

  // ── The whole ring ──
  function team() {
    const home = page.teams[0], stock = RingArt.STOCK[page.number];
    const word = el("input", { type: "text", maxlength: 40, oninput: () => { design.word = word.value; redrawAll(); } });
    word.value = design.word;
    const installed = el("input", { type: "text", placeholder: "Impact", maxlength: 60, oninput: () => { design.cfont = installed.value; redrawAll(); } });
    installed.value = design.cfont;
    const own = labelled("Installed font's name", installed);
    own.hidden = design.font !== "*";
    const missing = RingArt.FONTS.some(([key]) => key === design.font) ? [] : [[design.font, `${design.font.replace("ring font ", "")} (missing)`]];
    const font = picker([...RingArt.FONTS, ...missing], design.font, "Font", (value) => { design.font = value; own.hidden = value !== "*"; redrawAll(); });

    const logo = el("div", { class: "ring-logo" });
    const colors = el("div");
    const drawColors = () => colors.replaceChildren(colorRow(design.colors, redrawAll));
    const recolor = (made) => { Object.assign(design.colors, made); drawColors(); redrawAll(); };
    const drawLogo = () => {
      logo.replaceChildren(design.logo || el("span", {}, "Drop a logo here"));
    };
    const setLogo = (made) => { design.logo = made; drawLogo(); redrawAll(); };
    const open = async (file) => {
      if (!file) return;
      try {
        setLogo(await bitmapOf(file));
        showProblem(null);
      } catch {
        showProblem(new Error(`${file.name} isn't a picture the editor can read. Use a PNG with a transparent background.`));
      }
    };
    const file = el("input", { type: "file", accept: "image/png,image/jpeg,image/webp", hidden: true, onchange: () => { open(file.files[0]); file.value = ""; } });
    const over = (on) => (event) => { event.preventDefault(); logo.classList.toggle("over", on); };
    logo.addEventListener("dragover", over(true));
    logo.addEventListener("dragleave", over(false));
    logo.addEventListener("drop", (event) => { over(false)(event); open(event.dataTransfer.files[0]); });
    drawLogo();
    drawColors();
    return box("Design",
      el("div", { class: "ring-team" },
        el("div", {}, logo, file, el("div", { class: "row-buttons" },
          el("button", { type: "button", onclick: () => file.click() }, "Choose logo…"),
          home && el("button", { type: "button", onclick: async () => {
            const found = await gameLogo(home);
            if (found) setLogo(found); else showProblem(new Error(`Your game files have no main logo for ${home.name}.`));
          } }, "Team's logo"),
          el("button", { type: "button", onclick: () => setLogo(null) }, "None"))),
        el("div", { class: "ring-options" },
          el("div", { class: "ring-row" }, labelled("Name on the ring", word), labelled("Font", font), own),
          colors,
          el("div", { class: "row-buttons" },
            page.teams.map((one) => el("button", { type: "button", onclick: () => recolor(teamRingColors(one)) }, `Colors of ${one.name}`)),
            stock && el("button", { type: "button", onclick: () => recolor({ main: stock[1], line: stock[2], lower: stock[3], text: "#ffffff", outline: "#000000" }) }, "Colors of the original ring")),
          el("div", { class: "row-buttons" }, tick("White edge around the logo", design.edge, (on) => { design.edge = on; redrawAll(); }),
            tick("Outline the text", design.line, (on) => { design.line = on; redrawAll(); })))));
  }

  // ── One of the seven ──
  function ringCard(about, i) {
    const ring = design.rings[i];
    const fresh = strip(`${about.title}, new`);
    let round = 0;
    const draw = async () => {
      const mine = ++round;
      const frames = await RingArt.render(design, ring);
      if (mine === round) fill(fresh, frames);
    };
    redraws.push(() => { sync(); draw(); });

    const now = el("div", { class: "ring-strip" }, el("span", {}, "Now"));
    if (about.from) {
      const old = strip(`${about.title}, as it is now`);
      now.append(old.canvas);
      const picture = el("img", { src: `/picture/ring/${page.number}/${i}?${ringRound}`, alt: "" });
      picture.decode().then(() => fill(old, picture)).catch(() => old.canvas.replaceWith(el("em", {}, "This file can't be read.")));
    } else now.append(el("em", {}, "Neither game folder has this file."));

    const speed = picker([[1, "Normal"], [2, "Fast"], [4, "Very fast"]], ring.speed, "Speed", (value) => { ring.speed = Number(value); draw(); });
    const text = el("input", { type: "text", maxlength: 80, oninput: () => { ring.text = text.value; draw(); } });
    text.value = ring.text;
    const secondColor = el("input", { type: "color", class: "team-color", oninput: () => { ring.second = secondColor.value; draw(); } });
    secondColor.value = ring.second || "#ffd23c";
    const second = labelled("Changes to", secondColor);
    const sync = () => { speed.disabled = !/scroll|flash|pulse|wave|swap/.test(ring.anim);
      const two = RingArt.TWO_COLORS.includes(ring.anim);
      second.hidden = !two;
      if (two && !ring.second) secondColor.value = RingArt.second({ ...design.colors, ...ring.own }); };
    sync();
    const size = el("input", { type: "range", min: 50, max: 250, step: 5, oninput: () => { ring.size = size.valueAsNumber; draw(); } });
    size.value = ring.size;
    const colors = el("div");
    const drawColors = () => colors.replaceChildren(...(ring.own ? [colorRow(ring.own, draw)] : []));
    drawColors();
    const options = el("div", { class: "ring-options" },
      el("div", { class: "ring-strip" }, el("span", {}, "New"), fresh.canvas),
      el("div", { class: "ring-row" }, labelled("Text", text),
        labelled("Show", picker(RingArt.SHOWS, ring.show, "Show", (value) => { ring.show = value; draw(); })),
        labelled("Animation", picker(RingArt.ANIMS, ring.anim, "Animation", (value) => { ring.anim = value; sync(); draw(); })),
        labelled("Background", picker(RingArt.BACKS, ring.back, "Background", (value) => { ring.back = value; draw(); })), second),
      el("details", {}, el("summary", {}, "More options"),
        el("div", { class: "ring-row" }, labelled("Size", size), labelled("Speed", speed),
          labelled("Copies", picker([[0, "Automatic"], ...[1, 2, 3, 4].map((n) => [n, n])], ring.copies, "Copies", (value) => { ring.copies = Number(value); draw(); }))),
        el("div", { class: "row-buttons" }, tick("Speakers", ring.speakers, (on) => { ring.speakers = on; draw(); }),
          tick("Its own colors", !!ring.own, (on) => { ring.own = on ? { ...design.colors } : null; drawColors(); draw(); })),
        colors));
    const make = tick("Make a new one", !ring.skip, (on) => { ring.skip = !on; options.hidden = !on; count(); });
    options.hidden = !!ring.skip;
    const work = (way) => run(async () => {
      const answer = await api(`/api/ring/${way}/${page.number}/${i}`, {});
      if (!answer.done) return;
      if (way === "import") await changed(`Saved ${answer.file} and its light to your mod folder.`);
      else note(`Exported ${answer.file}.`);
    });
    return box(about.title, el("div", { class: "row-buttons" }, make,
      el("button", { type: "button", disabled: !page.mod, "aria-label": `Import ${about.title}`, onclick: () => work("import") }, "Import DDS…"),
      el("button", { type: "button", disabled: !about.from, "aria-label": `Export ${about.title}`, onclick: () => work("export") }, "Export DDS…"),
      el("span", { class: "quiet" }, about.file, { mod: ", from your mod", original: ", from the original game" }[about.from] || "")),
    now, options);
  }

  // ── Saving ──
  const save = el("button", { type: "button", class: "main", onclick: () => run(async () => {
    note("Making the rings…");
    const files = await saveRings(page.number, design, picked());
    await changed(`Saved ${files.length / 2} ${files.length === 2 ? "ring" : "rings"} and their light to your mod folder.`);
  }) }, "Save to mod folder");
  const picked = () => design.rings.flatMap((ring, i) => ring.skip ? [] : [i]);
  const count = () => { save.disabled = !page.mod || !picked().length; };

  /** Gives this arena a number no other has, so its ring can be its own. */
  const separate = () => run(async () => {
    const answer = await api(`/api/arena/${a.id}`, { changes: { ring: page.free } });
    setUnsaved(answer.unsaved);
    ringWork.set(page.free, design);
    design.rings.forEach((ring) => { ring.skip = false; });
    await changed(`${a.name} now has power ring ${page.free}. Save the rings to your mod folder, and the roster too.`);
  });

  /** Makes the same seven rings for other arenas, in their own teams' names, colors and logos. */
  const spread = () => run(async () => {
    const found = [];
    for (const arena of db.arenas) {
      if (arena.id === a.id || !db.arenaTeams.has(arena.id)) continue;
      const other = await api(`/api/arena/${arena.id}/ring`);
      if (other.number !== page.number) found.push({ arena, page: other });
    }
    const alone = found.filter((one) => !one.page.others.length), shared = found.length - alone.length;
    const boxes = alone.map((one) => {
      const input = el("input", { type: "checkbox" });
      return { ...one, input, node: el("label", { class: "check" }, input, el("span", {}, `${one.arena.name}, ring ${one.page.number} `,
        el("span", { class: "quiet" }, one.page.teams.map((t) => t.name).join(", ")))) };
    });
    const all = el("button", { type: "button", class: "link", onclick: () => {
      const on = !boxes.every((one) => one.input.checked);
      boxes.forEach((one) => { one.input.checked = on; });
    } }, "Tick all or none");
    const chosen = await dialog("Make these rings for other arenas", el("div", { class: "look-body" },
      el("p", {}, "Text, animations, backgrounds and font are copied. Each arena keeps its own team's name, colors and logo."),
      all, el("div", { class: "ring-arenas" }, boxes.map((one) => one.node)),
      shared > 0 && el("p", { class: "hint" }, `${number(shared)} more arenas share their ring with others. Give one its own on its Power Ring tab to have it here.`),
      el("p", { class: "hint" }, "Files go into your mod folder right away. The first time one is replaced, the old one is kept as a .bak file.")),
    [{ label: "Make rings", main: true, give: () => { const on = boxes.filter((one) => one.input.checked); return on.length ? on : undefined; } }], { wide: true });
    if (!chosen) return;
    for (const [at, one] of chosen.entries()) {
      note(`Making the rings of ${one.arena.name}, ${at + 1} of ${chosen.length}…`);
      const theirs = ringWork.get(one.page.number) || await ringDesign(one.page);
      Object.assign(theirs, { font: design.font, cfont: design.cfont, edge: design.edge, line: design.line,
        rings: design.rings.map((ring) => ({ ...ring, own: null, second: null })) });
      await saveRings(one.page.number, theirs, picked());
      ringWork.set(one.page.number, theirs);
    }
    await changed(`Made the rings of ${chosen.length} ${chosen.length === 1 ? "arena" : "arenas"} in your mod folder.`);
  });

  function build() {
    strips = [];
    redraws.length = 0;
    const speed = el("input", { type: "range", min: 5, max: 30, oninput: () => { ringSpeed = speed.valueAsNumber; } });
    speed.value = ringSpeed;
    const everything = picker([["", "Choose…"], ["original", "Like the original game"], ["old", "Old scoreboard mix"], ...RingArt.ANIMS], "", "Set all animations", (value) => {
      const original = RingArt.originalRings();
      if (value) design.rings.forEach((ring, i) => { ring.anim = { original: original[i].anim, old: RingArt.OLD_BOARD[i] }[value] || value; });
      build();
    });
    const names = page.others.length > 3 ? `${page.others.slice(0, 3).join(", ")} and ${number(page.others.length - 3)} others` : new Intl.ListFormat("en").format(page.others);
    node.replaceChildren(...[
      !page.ready && el("p", { class: "hint warn" }, "Choose your game folders under Game files… to see the rings as they are."),
      page.ready && !page.mod && el("p", { class: "hint warn" }, "Choose your mod folder under Game files… to save rings."),
      el("div", { class: "row-buttons" }, el("strong", {}, `Power ring ${page.number}`),
        page.others.length > 0 && el("span", {}, `Also used by ${names}, so a change shows there too.`),
        page.others.length > 0 && page.free !== null && el("button", { type: "button", onclick: separate }, `Give this arena its own (${page.free})`)),
      team(),
      el("div", { class: "row-buttons ring-bar" }, save, el("button", { type: "button", disabled: !page.mod, onclick: spread }, "Make for other arenas…"),
        labelled("All animations", everything), labelled("Preview speed", speed), tick("Play", ringsMoving, (on) => { ringsMoving = on; })),
      ...page.rings.map(ringCard),
      el("p", { class: "hint" }, "Each strip shows the picture twice, the way it repeats around the arena. {TEAM} is the name on the ring, and [square brackets] dim a word."),
    ].filter(Boolean));
    count();
    redrawAll();
  }

  load().then(() => requestAnimationFrame(play));
  return node;
}
