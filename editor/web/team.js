"use strict";
// The Team Data, Jerseys and Equipment tabs of a team. Loaded before app.js, which has the helpers used here.

let teamSheet = null; // the team whose values are on screen, with what player.js needs of a page
const teamView = { gear: "gloves", chosen: { gloves: "default", helmet: "default" }, model: {} }; // kept from team to team
const GEAR_TITLES = { gloves: "Gloves", helmet: "Helmet", masks: "Goalie masks" };
// Named by Heck You Man's Stock Team Equipment Editor. Helmets only use three of the nine.
const ZONES = {
  gloves: ["Main", "Middle", "Middle piping", "Thumb piping", "Lower cuff", "Wrist main", "Wrist logo", "Thumb", "Extra piping"],
  helmet: ["Main", "Strap", "Logo"],
};
const OWN_NAME = 6; // a jersey whose name is in the language file, by its numbers

/** A page of one team's values. `build` runs once they've arrived, and again after changes that add or remove things. */
function teamPage(t, build, kind) {
  const node = el("div", { class: `page ${kind || ""}` });
  if (teamSheet?.id !== t.id) {
    const mine = teamSheet = { id: t.id, data: null, fields: schema.team.fields, redraw: [],
      send: (changes) => sendTeam(mine, "", { changes }, ["name", "city", "abbr", "artAbbr"].some((key) => key in changes)) }; // the menu texts go by these
    mine.arrived = api(`/api/team/${t.id}`).then((data) => { mine.data = data; });
  }
  const mine = teamSheet;
  mine.fields = schema.team.fields;
  const draw = () => {
    const using = document.activeElement?.closest?.("[data-focus]");
    const focus = node.contains(using) ? using.dataset.focus : null;
    const top = node.scrollTop;
    mine.redraw = [];
    mine.build = draw;
    node.replaceChildren(...build(mine).flat(Infinity).filter(Boolean));
    node.scrollTop = top;
    if (focus) [...node.querySelectorAll("[data-focus]")].find((one) => one.dataset.focus === focus)?.focus({ preventScroll: true });
  };
  if (mine.data) draw();
  else mine.arrived.then(() => { if (teamSheet === mine && node.isConnected) draw(); }).catch(showProblem);
  return node;
}

/** Sends a change. `rebuild` is for those that change what is on the page, not only the values. */
function sendTeam(sheet, path, body, rebuild) {
  return inTurn(async () => {
    let answer = null;
    try {
      answer = await api(`/api/team/${sheet.id}${path}`, body);
      sheet.data = answer;
      setUnsaved(answer.unsaved);
      showProblem(null);
      if (path === "/loc") texts = null; // the Language section has the old ones
      await tookTeam(answer);
    } catch (error) {
      showProblem(error);
    }
    if (teamSheet !== sheet) return answer;
    if (rebuild) sheet.build();
    else sheet.redraw.forEach((draw) => draw()); // a refused change goes back to what it was
    return answer;
  });
}

/** Puts a team's new values in the lists. */
async function tookTeam({ team, leagues }) {
  const mine = db.team.get(team.id);
  const changed = Object.keys(team).filter((key) => JSON.stringify(team[key]) !== JSON.stringify(mine[key]));
  if (!changed.length) return;
  Object.assign(mine, team);
  mine.key = fold(`${mine.name} ${mine.abbr}`);
  db.arenaTeams = groupBy(db.teams, (t) => t.arena);
  if (changed.includes("league") || changed.includes("group")) {
    db.leagues = leagues;
    db.league = new Map(leagues.map((l) => [l.id, l]));
    // The league filters are made with the lists, so they're made again.
    delete views.players;
    const old = views.teams;
    delete views.teams;
    showSection("teams");
    views.teams.tab = old.tab;
    goTo("teams", mine);
  }
  for (const name of ["teams", "players"]) views[name]?.list.draw();
  if (changed.includes("name")) await newSchema();
}

/** Gets the lists to choose from again, as they have the names of teams in them. */
async function newSchema() { schema = await api("/api/schema"); }

// ── Team Data ──────────────────────────────────────────────────────────────

function teamData(t) {
  return teamPage(t, (page) => {
    const line = (key) => [about(page, key)?.label, control(page, key)];
    const color = (i) => {
      const key = `color:${i}`;
      const input = el("input", { type: "color", class: "team-color", "aria-label": `Color ${i + 1}`, onchange: () => page.send({ [key]: input.value }) });
      const code = el("span");
      live(page, () => { input.value = code.textContent = valueOf(page, key); });
      return el("div", { class: "unit" }, input, code);
    };
    const arena = el("div", { class: "unit" }, control(page, "arena"), el("button", { type: "button", onclick: () => {
      const found = db.arena.get(valueOf(page, "arena"));
      if (found) goTo("arenas", found);
    } }, "Go to arena"));
    const logo = el("div", { class: "team-logo" });
    live(page, () => logo.replaceChildren(pictureOf("logo", valueOf(page, "art")) || ""));
    return [
      logo,
      el("div", { class: "row-buttons" }, el("button", { type: "button", "data-focus": "copy-look", onclick: () => copyLook(page, t) }, "Copy the look of another team…"),
        el("button", { type: "button", "data-focus": "make-logos", onclick: () => makeLogos(page, t) }, "Make all logos from one…")),
      artBox(page, "logo", String(valueOf(page, "art")), "Logo textures"),
      crowdBoxes(page),
      fieldsOf(page, ["name", "abbr", "city", ["Arena", arena], ["Color 1", color(0)], ["Color 2", color(1)]].map((entry) => typeof entry === "string" ? line(entry) : entry)),
      teamTexts(page, t),
      box("League", fieldsOf(page, ["league", "group", "conference", "division", "rival1", "rival2", "affiliate"].map(line)), control(page, "active")),
      box("Numbers the game uses", fieldsOf(page, [["Team ID", fixed(String(t.id))],
        ...["artAbbr", "art", "coach", "audio", "audio2", "tunnel", "spotlight"].map(line)])),
    ];
  }, "team-data");
}

// ── Jerseys ────────────────────────────────────────────────────────────────

const jerseyKey = (j) => `${j.cut}_${j.art}_${j.variant}`;
const calledName = (n) => schema.team.jersey.called?.options.find((o) => o.value === n)?.label ?? `Name ${n}`;

function jerseyName(page, j) {
  return j.called === OWN_NAME ? page.data.jerseyNames[jerseyKey(j)] || "No name" : calledName(j.called);
}

const jerseyPicture = (key) => pictureOf("jersey", key) || el("span", { class: "blank" }, "No picture");

function teamJerseys(t) {
  return teamPage(t, (page) => {
    const { jerseys, isStorage, hasStorage } = page.data;
    if (!schema.team.jersey.called) return ["This roster has no jersey list."];
    openStages.clear();
    const defaults = jerseys.filter((j) => j.default).map((j) => calledName(j.called));
    const problem = !isStorage && !(defaults.length === 2 && defaults.includes("Home") && defaults.includes("Away"));
    return [
      el("div", { class: "row-buttons" },
        el("button", { type: "button", "data-focus": "add", onclick: () => addJersey(page, t) }, "Add jersey…"),
        el("button", { type: "button", "data-focus": "previews", onclick: (event) => makePreviews(page, event.currentTarget) }, "Make menu pictures…"),
        el("span", { class: "quiet" }, isStorage ? `${number(jerseys.length)} jerseys that no team uses are kept on this team.`
          : `${jerseys.length} ${jerseys.length === 1 ? "jersey" : "jerseys"}, in the order the game lists them.`)),
      problem && el("p", { class: "warn" }, "The game's own teams have one Home and one Away jersey marked Default, and no others."),
      el("div", { class: "jerseys" }, jerseys.map((j, i) => jerseyRow(page, t, j, i, jerseys.length, hasStorage && !isStorage, isStorage))),
    ];
  });
}

function jerseyRow(page, t, j, i, count, stores, isStorage) {
  const name = `${jerseyName(page, j)} jersey`;
  const send = (path, body) => sendTeam(page, `/jersey/${j.row}${path}`, body, true);
  // The controls of player.js, for the values of this jersey.
  const mine = { fields: schema.team.jersey, data: { values: j }, redraw: [], send: (changes) => send("", { changes }) };
  const made = (key) => {
    const node = control(mine, key);
    if (node) (node.matches("label") ? node.firstChild : node).dataset.focus = `${j.row}:${key}`;
    return node;
  };
  const labeled = (key) => { const node = made(key); return node && el("label", {}, el("span", {}, about(mine, key).label), node); };
  const press = (label, what, on, title) => el("button", { type: "button", disabled: !on, "aria-label": title, title, "data-focus": `${j.row}:${label}`, onclick: what }, label);
  const missing = schema.pictures.jersey?.length && !schema.pictures.jersey.includes(jerseyKey(j));
  return el("section", { class: "jersey", "aria-label": name },
    el("div", { class: "jersey-picture" }, jerseyPicture(jerseyKey(j))),
    el("div", { class: "jersey-body" },
      el("div", { class: "row-buttons" }, el("strong", {}, jerseyName(page, j)), el("span", { class: "quiet" }, `jersey_${jerseyKey(j)}`),
        el("span", { class: "row-buttons jersey-actions" },
          !isStorage && [press("▲", () => send("/move", { step: -1 }), i > 0, `Move ${name} up`), press("▼", () => send("/move", { step: 1 }), i < count - 1, `Move ${name} down`)],
          !isStorage && press("Glove and helmet colors", () => {
            teamView.chosen = { gloves: j.row, helmet: j.row };
            if (teamView.gear === "masks") teamView.gear = "gloves";
            views.teams.tab = "Equipment";
            showDetail();
          }, true),
          press(isStorage ? "Delete" : "Remove", () => send("/remove", {}), count > 1, stores ? `Take ${name} off this team and keep it in storage` : `Remove ${name}`))),
      el("div", { class: "jersey-fields" }, ["called", "cut", "art", "variant"].map(labeled)),
      el("div", { class: "row-buttons" }, ["default", "light", "helmetLogo", "helmetNumbers", "laces", "locked"].map(made)),
      missing && el("p", { class: "quiet" }, "Your game files have no menu picture for these numbers, so check the art ID and variant."),
      j.called === OWN_NAME && ownName(page, j),
      artBox(page, "uniform", jerseyKey(j), "Textures", j)));
}

// ── Textures ───────────────────────────────────────────────────────────────

const openArt = new Set(); // which boxes of textures are open, as "uniform/1_0_0"
const openStages = new Map(); // what draws the 3D preview in each open box, by the row of its jersey
let shownUniform = null; // the row of the one that has it
let withLettering = true;
// The files a uniform is made of, by the first texture of each.
const PIECES = { uniformmenu: "Menu picture", uniformjersey: "Jersey", uniformplaces: "Name map", uniformpants: "Pants", uniformsocks: "Socks", uniformhelmet: "Helmet logos" };
const FORMATS = { BGRA: "32-bit" };

/** The textures of a logo or uniform, with buttons to replace each with a .dds. They're only read once it's opened. */
function artBox(page, what, numbers, title, jersey) {
  const id = `${what}/${numbers}`;
  const inside = el("div", { class: "art-pieces" });
  const stage = jersey && el("div", { class: "uniform-stage" });
  const show = () => {
    if (!jersey) return;
    openStages.set(jersey.row, show);
    if (!page.data.jerseys.some((j) => j.row === shownUniform && openArt.has(`uniform/${jerseyKey(j)}`))) shownUniform = jersey.row;
    // There is one canvas, so only one uniform is in 3D at a time.
    const preview = shownUniform === jersey.row ? uniformPreview(page, jersey) : null;
    stage.replaceChildren(preview?.node || el("button", { type: "button", "data-focus": `art:${id}:3d`,
      onclick: () => { const last = shownUniform; shownUniform = jersey.row; openStages.get(last)?.(); show(); } }, "Show this uniform in 3D"));
  };
  const fill = async () => {
    try {
      const { slots } = await api(`/api/art/${id}`);
      const tiles = (some) => el("div", { class: "art-tiles" }, some.map((s) => artTile(page, id, numbers, s, fill)));
      if (what === "crowd") return inside.replaceChildren(...await crowdHead(page, numbers), tiles(slots));
      if (what === "logo") return inside.replaceChildren(tiles(slots)); // each is a file of its own
      inside.replaceChildren(...[...groupBy(slots, (s) => s.file).values()].map((some) => {
        const title = PIECES[some[0].key];
        return el("section", { class: "art-group", "aria-label": title }, el("div", { class: "row-buttons" },
          el("strong", {}, title), el("span", { class: "quiet" }, some[0].file),
          el("button", { type: "button", "aria-label": `Copy ${title.toLowerCase()} from another uniform`, "data-focus": `art:${id}:${some[0].key}:copy`,
            onclick: () => copyPiece(page, numbers, some[0], title) }, "Copy from another uniform…"),
          some[0].key === "uniformplaces" && some[0].importable && el("button", { type: "button", "data-focus": `art:${id}:places:edit`,
            onclick: () => editNameMap(page, numbers) }, "Edit by dragging…"),
          some[0].key === "uniformmenu" && el("button", { type: "button", "data-focus": `art:${id}:make`, title: "Draws the jersey's textures on a player, with Blender",
            onclick: (event) => makePreviews(page, event.currentTarget, numbers) }, "Make from textures")), tiles(some));
      }));
    } catch (error) {
      showProblem(error);
    }
  };
  const remember = (key, open) => { if (open) openArt.add(key); else openArt.delete(key); };
  const node = el("details", { class: "art", open: openArt.has(id), ontoggle: () => {
    remember(id, node.open);
    if (node.open && !inside.firstChild) fill();
    if (node.open) show();
    else if (openStages.get(jersey?.row) === show) closeStage(jersey.row);
  } },
    el("summary", { "data-focus": `art:${id}` }, title), el("div", { class: jersey ? "art-box with-stage" : "art-box" }, inside, stage));
  return node;
}

// The game only looks for the crowd of art IDs below the first, and gives every other home team the second.
const OWN_CROWDS = 30, GENERIC_CROWD = 998;

/** What the crowd wears and holds at a team's home games. Teams without a crowd of their own also get the one they share. */
function crowdBoxes(page) {
  const art = valueOf(page, "art");
  if (art < OWN_CROWDS) return artBox(page, "crowd", String(art), "Crowd textures");
  return [art !== GENERIC_CROWD && artBox(page, "crowd", String(art), "Crowd textures"),
    artBox(page, "crowd", String(GENERIC_CROWD), `Generic crowd textures (${GENERIC_CROWD})`)];
}

/** What stands above the crowd textures: who else has them, and the button to copy others. */
async function crowdHead(page, numbers) {
  const { teams } = await api("/api/crowds");
  const art = Number(numbers);
  const others = db.teams.filter((team) => team.id !== page.id && teams[team.id] === art).map((team) => team.name);
  const text = art === GENERIC_CROWD ? `The game uses these at the home games of every team with an art ID of ${OWN_CROWDS} or more, so a change shows for all of them.`
    : art >= OWN_CROWDS ? `The original game never loads these. It only looks for a team's own crowd for art IDs 0 to ${OWN_CROWDS - 1}, and this team has ${art}, so its home games have the generic crowd below.`
      : others.length ? `${others.slice(0, 3).join(", ")}${others.length > 3 ? ` and ${others.length - 3} more` : ""} ${others.length === 1 ? "has" : "have"} art ID ${art} too, so a change also shows for ${others.length === 1 ? "that team" : "those teams"}.` : "";
  return [el("div", { class: "row-buttons" }, el("button", { type: "button", "data-focus": `art:crowd/${numbers}:copy`, onclick: () => copyCrowd(page, art) }, "Copy from another team…")),
    text && el("p", { class: art >= OWN_CROWDS && art !== GENERIC_CROWD ? "hint warn" : "hint" }, text)].filter(Boolean);
}

/** Replaces crowd textures with those of another team. */
async function copyCrowd(page, art) {
  let known, slots;
  try { [known, { slots }] = await Promise.all([api("/api/crowds"), api(`/api/art/crowd/${art}`)]); } catch (error) { return showProblem(error); }
  const all = Object.keys(known.have).map(Number).filter((n) => n !== art).map((n) => {
    const names = db.teams.filter((team) => known.teams[team.id] === n).map((team) => team.name);
    const name = n === GENERIC_CROWD ? "Generic" : names.slice(0, 2).join(", ") + (names.length > 2 ? ` and ${names.length - 2} more` : "") || "No team";
    return { art: n, name, have: known.have[n], text: fold(`${name} ${names.join(" ")} ${n}`) };
  }).sort((a, b) => (a.art === GENERIC_CROWD) - (b.art === GENERIC_CROWD) || collator.compare(a.name, b.name));
  const picked = await new Promise((resolve) => {
    let chosen = null;
    const ticks = slots.map((slot) => el("input", { type: "checkbox", value: slot.key, checked: true, onchange: () => draw() }));
    const search = el("input", { type: "search", placeholder: "Search by team or art ID", "aria-label": "Search teams", oninput: () => draw() });
    const results = el("div", { class: "results" });
    const node = el("dialog", { class: "wide", "aria-label": "Copy crowd textures", onclose: () => { node.remove(); resolve(chosen); } },
      el("h2", {}, "Copy crowd textures from another team"),
      el("p", {}, "Tick what to copy, then choose a team. The files go into your mod folder right away, and the first old one of each is kept as a .bak file."),
      el("div", { class: "row-buttons" }, slots.map((slot, i) => el("label", { class: "check" }, ticks[i], slot.title))),
      search, results,
      el("div", { class: "buttons" }, el("button", { type: "button", onclick: () => node.close() }, "Cancel")));
    const draw = () => {
      const keys = ticks.filter((tick) => tick.checked).map((tick) => tick.value);
      const words = fold(search.value).split(/\s+/).filter(Boolean);
      const found = all.filter((one) => words.every((w) => one.text.includes(w)));
      results.replaceChildren(el("div", { class: "heads art-choices crowd-choices" }, found.map((one) => {
        const ready = keys.filter((key) => one.have.includes(key));
        const shown = ready[0] || one.have[0];
        return el("button", { type: "button", disabled: !ready.length, onclick: () => { chosen = { ...one, keys: ready }; node.close(); } },
          el("span", { class: "art-picture" }, el("img", { src: `/picture/${shown}/${one.art}?${pictureRound}`, alt: "", loading: "lazy" })),
          el("span", {}, one.name), el("span", { class: "quiet" }, `Art ID ${one.art}`),
          ready.length > 0 && ready.length < keys.length && el("span", { class: "quiet" }, `Has ${ready.length} of these ${keys.length}`));
      })));
      if (!found.length) results.replaceChildren(el("p", {}, all.length ? "No team matches." : "Your game files have no other crowd textures."));
    };
    draw();
    document.body.append(node);
    node.showModal();
  });
  if (!picked) return;
  note("Copying…");
  const done = [];
  try {
    for (const key of picked.keys) done.push(await api(`/api/art/copy/${key}/${art}`, { from: String(picked.art) }));
    showProblem(null);
  } catch (error) {
    showProblem(error);
  }
  const replaced = done.filter((one) => one.replaced).length;
  note(done.length ? `Copied ${done.length} crowd ${done.length === 1 ? "texture" : "textures"} from ${picked.name} into your mod folder${replaced ? `, ${replaced} in place of old ones` : ""}.` : "");
  pictureRound++;
  if (teamSheet === page) page.build();
}

/** Another open box gets the 3D preview when the one that had it closes. */
function closeStage(row) {
  openStages.delete(row);
  if (shownUniform !== row) return;
  const [next] = openStages.keys();
  shownUniform = next ?? null;
  openStages.get(next)?.();
}

/** A uniform on a player in 3D, from the textures as they are in the game files now. Null if this window can't. */
function uniformPreview(page, j) {
  const numbers = jerseyKey(j), cut = j.cut === 0 ? 0 : 1;
  const round = `${numbers}?${pictureRound}`; // an imported texture has the name of the one before it
  const { gear, worn } = page.data;
  let missing = "";
  const lettering = async () => {
    const map = await api(`/api/name-map/${numbers}`).catch(() => null);
    missing = !map || map.from ? "This jersey has no name map, so the name and numbers aren't shown."
      : map.areas.some((a) => a.kind === NAME_AREA && isBent(a)) ? "The name isn't shown, because its area on this jersey isn't a rectangle." : "";
    const font = map && !map.from && await loadedImage(`/picture/largeuniformfont/${round}`);
    if (!font) return null;
    const canvas = el("canvas", { width: 2048, height: 2048 });
    const paint = canvas.getContext("2d");
    paint.scale(canvas.width / map.width, canvas.height / map.height);
    paint.imageSmoothingQuality = "high";
    paintLettering(paint, map, font, map.areas, exampleLettering(page.id));
    return canvas;
  };
  // Every model is posed for the same player, so they all go around the middle of the jersey.
  const placed = { around: `jersey_${cut}`, pose: UNTURNED, at: [0, 0, 0] };
  const cloth = (model, key) => ({ ...placed, model: `${model}_${cut}`, skin: [key, round], cloth: true });
  const dyes = (kind) => {
    const set = gear[kind].sets.find((s) => s.row === (gear[kind].jerseys[j.row] ?? gear[kind].default));
    return () => set?.colors || Array(9).fill("#3a3c40");
  };
  const helmet = { ...placed, skin: ["helmet", worn.helmet], colors: dyes("helmet"), extra: true };
  const gloves = { ...placed, skin: ["gloves", worn.gloves], colors: dyes("gloves"), extra: true };
  const parts = {
    jersey: { title: "Jersey", number: () => numbers, pieces: () => {
      const jersey = { ...cloth("jersey", "uniformjersey"), print: withLettering ? [`print/${round}`, lettering] : undefined };
      return [jersey, ...(j.laces ? [{ ...jersey, model: `collarlaces_${cut}`, extra: true }] : [])];
    } },
    pants: { title: "Pants", number: () => numbers, pieces: () => [cloth("pants", "uniformpants")] },
    socks: { title: "Socks", number: () => numbers, pieces: () => [cloth("socks", "uniformsocks")] },
    // Not part of the uniform, but they show how its colors go together.
    gear: { title: "Gear", hidden: true, number: () => numbers, pieces: () => [
      ...(worn.helmet === undefined ? [] : [{ ...helmet, model: `helmet_${worn.helmet}` }, { ...helmet, model: `chinstrap_${worn.helmet}` }]),
      ...(worn.gloves === undefined ? [] : [{ ...gloves, model: "gloves_0" }, { ...gloves, model: "gloves_1" }]),
      { ...placed, model: "skates", plain: () => "#26282c", extra: true }] },
  };
  const preview = gearPreview(page, "uniform", parts, { note: (view) => withLettering && ["all", "jersey"].includes(view) ? missing : "" });
  if (!preview) return null;
  const box = el("input", { type: "checkbox", "data-focus": `art:uniform/${numbers}:lettering`, onchange: () => { withLettering = box.checked; preview.load(); } });
  box.checked = withLettering;
  preview.node.append(el("label", { class: "check" }, box, "Name and numbers"));
  return preview;
}

/** Replaces a piece of a uniform, with all its textures, with the one from another of the team's uniforms. */
async function copyPiece(page, numbers, slot, title) {
  const others = [...new Map(page.data.jerseys.map((j) => [jerseyKey(j), j]))].filter(([key]) => key !== numbers);
  const from = await new Promise((resolve) => {
    let chosen = null;
    const choices = others.map(([key, j]) => {
      const button = el("button", { type: "button", disabled: true, onclick: () => { chosen = key; node.close(); } });
      const picture = el("img", { src: `/picture/${slot.key}/${key}?${pictureRound}`, alt: "", onload: () => { button.disabled = false; },
        onerror: () => picture.replaceWith(el("span", { class: "blank" }, "Not in your game files")) });
      button.append(el("span", { class: "art-picture" }, picture), el("span", {}, jerseyName(page, j)), el("span", { class: "quiet" }, key));
      return button;
    });
    const node = el("dialog", { class: "wide", "aria-label": `Copy ${title.toLowerCase()}`, onclose: () => { node.remove(); resolve(chosen); } },
      el("h2", {}, `Copy ${title.toLowerCase()} from another uniform`),
      el("p", {}, others.length ? `Every texture in ${slot.file} is replaced in your mod folder.` : "This team has no other uniforms."),
      el("div", { class: "results" }, el("div", { class: "heads art-choices" }, choices)),
      el("div", { class: "buttons" }, el("button", { type: "button", onclick: () => node.close() }, "Cancel")));
    document.body.append(node);
    node.showModal();
  });
  if (!from) return;
  note("");
  try {
    const answer = await api(`/api/art/copy/${slot.key}/${numbers}`, { from });
    showProblem(null);
    schema = await api("/api/schema");
    pictureRound++;
    note(`${answer.replaced ? "Replaced" : "Added"} ${answer.file} in your mod folder with a copy of ${from}.`);
    if (teamSheet === page) page.build();
  } catch (error) {
    showProblem(error);
  }
}

/** Makes the menu pictures of jerseys from their textures. It asks which, unless it's for `only` one and all is ready. */
async function makePreviews(page, button, only) {
  button.disabled = true;
  try {
    const found = await api(`/api/previews/${page.id}`);
    const chosen = only && found.blender && found.scene && found.jerseys[only] ? [only] : await choosePreviews(page, found, only);
    if (!chosen?.length) return;
    note(chosen.length === 1 ? "Drawing the menu picture in Blender…" : `Drawing ${chosen.length} menu pictures in Blender…`);
    const { made, problems } = await api("/api/previews", { jerseys: chosen });
    schema = await api("/api/schema");
    pictureRound++;
    const failed = Object.entries(problems);
    showProblem(failed.length ? new Error(failed.map(([key, text]) => `jersey_${key}: ${text}`).join(" ")) : null);
    note(made.length === 1 ? `${made[0].replaced ? "Replaced" : "Added"} ${made[0].file} in your mod folder.`
      : made.length ? `Put ${made.length} menu pictures in your mod folder.` : "");
    if (teamSheet === page) page.build();
  } catch (error) {
    note("");
    showProblem(error);
  } finally {
    button.disabled = false;
  }
}

/** Asks which jerseys get a new menu picture, and for Blender and the scene. Gives their numbers, or null. */
function choosePreviews(page, found, only) {
  return new Promise((resolve) => {
    let chosen = null;
    const jerseys = [...new Map(page.data.jerseys.map((j) => [jerseyKey(j), j]))].filter(([key]) => !only || key === only);
    const boxes = jerseys.map(([key, j]) => {
      const from = found.jerseys[key];
      // Those with the original game's textures already have its picture.
      const input = el("input", { type: "checkbox", value: key, disabled: !from, checked: Boolean(from) && (from === "mod" || key === only), onchange: () => draw() });
      return el("label", { class: "preview-choice" }, input, el("span", { class: "gear-jersey" }, pictureOf("jersey", key) || ""),
        el("span", {}, jerseyName(page, j), el("span", { class: "quiet" }, key)),
        el("span", { class: "quiet" }, { mod: "Textures from your mod", original: "Textures from the original game" }[from] || "No jersey texture in your game files"));
    });
    const picked = () => boxes.map((b) => b.querySelector("input")).filter((input) => input.checked).map((input) => input.value);
    const tools = el("div", { class: "preview-tools" });
    const go = el("button", { type: "button", class: "main", onclick: () => { chosen = picked(); node.close(); } }, "Make pictures");
    const tool = (kind, label, missing) => el("div", { class: "row-buttons" }, el("strong", {}, label),
      el("span", { class: found[kind] ? "quiet" : "warn" }, found[kind] || missing),
      el("button", { type: "button", "aria-label": `Choose ${label}`, onclick: async () => {
        try { Object.assign(found, await api(`/api/previews/choose/${kind}`, {})); } catch (error) { showProblem(error); }
        draw();
      } }, "Choose…"));
    const draw = () => {
      tools.replaceChildren(tool("blender", "Blender", "Not found. The pictures need Blender 5.2 or newer."),
        tool("scene", "Scene", "Not found. It's the .blend file in the Jersey Preview Creator folder."));
      go.disabled = !(found.blender && found.scene && picked().length);
    };
    const node = el("dialog", { class: "wide", "aria-label": "Make menu pictures", onclose: () => { node.remove(); resolve(chosen); } },
      el("h2", {}, "Make menu pictures"),
      el("p", {}, "Each picture is drawn from the jersey's own textures and replaces the one in your mod folder. The first old one is kept as a .bak file."),
      el("div", { class: "results" }, boxes), tools,
      el("div", { class: "buttons" }, el("button", { type: "button", onclick: () => node.close() }, "Cancel"), go));
    draw();
    document.body.append(node);
    node.showModal();
  });
}

function artTile(page, id, numbers, slot, refill) {
  const run = async (way) => {
    buttons.forEach((button) => { button.disabled = true; });
    note(way === "import" ? "Importing. A large DDS in another format can take up to half a minute." : "");
    try {
      const answer = await api(`/api/art/${way}/${slot.key}/${numbers}`, {});
      showProblem(null);
      if (!answer.done) note("");
      if (answer.done && way === "export") note(`Exported ${answer.file}.`);
      if (answer.done && way === "import") {
        schema = await api("/api/schema"); // a new file can be the first picture of a jersey or logo
        pictureRound++;
        const done = answer.madeFrom ? `Added ${answer.file} to your mod folder. Anything else in that file is a copy of ${answer.madeFrom}, so import those textures too.`
          : `${answer.replaced ? "Replaced" : "Added"} ${answer.file} in your mod folder.`;
        note([done, answer.note].filter(Boolean).join(" "));
        if (teamSheet === page) return page.build();
      }
    } catch (error) {
      note("");
      showProblem(error);
    }
    refill();
  };
  const buttons = [["import", "Import DDS…", slot.importable], ["export", "Export", slot.from]].map(([way, label, on]) =>
    el("button", { type: "button", disabled: !on, "aria-label": `${label} ${slot.title}`, "data-focus": `art:${id}:${slot.key}:${way}`, onclick: () => run(way) }, label));
  const where = { mod: "Your mod", original: "Original game" }[slot.from] || "Not in your game files";
  return el("div", { class: "art-tile" },
    el("div", { class: "art-picture" }, slot.from && el("img", { src: `/picture/${slot.key}/${numbers}?${pictureRound}`, alt: "", loading: "lazy" })),
    el("strong", {}, slot.title),
    el("span", { class: "quiet" }, slot.from ? `${slot.width} × ${slot.height}, ${FORMATS[slot.kind] || slot.kind}` : slot.file),
    el("span", { class: "quiet" }, where),
    el("div", { class: "row-buttons" }, buttons));
}

/** The name of a jersey in the language file. */
function ownName(page, j) {
  const key = `VINTAGE_${jerseyKey(j)}`;
  const now = page.data.jerseyNames[jerseyKey(j)] || "";
  if (!page.data.loc.ready) return !now && el("p", { class: "quiet" }, `The game looks for its name under ${key} in the language file.`);
  const input = el("input", { type: "text", "aria-label": "Its own name", placeholder: "No name yet", "data-focus": `${j.row}:name`,
    onchange: () => { if (input.value.trim() !== now) sendTeam(page, "/loc", { changes: { [key]: input.value.trim() } }, true); } });
  input.value = now;
  return el("label", { class: "jersey-name" }, el("span", {}, "Its own name"), input, el("span", { class: "quiet" }, `${key} in the language file, for every team with this jersey`));
}

/** Choose a jersey by picture, or by its numbers. */
async function addJersey(page, t) {
  let known;
  try { known = await api("/api/jerseys"); } catch (error) { return showProblem(error); }
  const mine = new Set(page.data.jerseys.map(jerseyKey));
  const art = valueOf(page, "art");
  const teamsOf = (key) => [...new Set(known.owners[key] || [])].map((id) => db.team.get(id)?.name).filter(Boolean);
  const artTeams = new Map(); // who else has jerseys with the same art number, to find unused ones by team
  for (const key of Object.keys(known.owners)) {
    const n = key.split("_")[1];
    artTeams.set(n, new Set([...(artTeams.get(n) || []), ...teamsOf(key)]));
  }
  const all = [...new Set([...(schema.pictures.jersey || []), ...Object.keys(known.called)])].filter((key) => !mine.has(key)).map((key) => {
    const [, n] = key.split("_");
    const called = known.called[key];
    const name = called === undefined || called === OWN_NAME ? known.names[key] || "" : calledName(called);
    const teams = teamsOf(key);
    const near = teams.length ? teams : [...(artTeams.get(n) || [])];
    return { key, name, teams, used: teams.length > 0, own: Number(n) === art, text: fold(`${name} ${near.join(" ")} ${key}`) };
  }).sort((a, b) => collator.compare(a.key.slice(2), b.key.slice(2)) || collator.compare(a.key, b.key));

  const picked = await new Promise((resolve) => {
    let chosen = null;
    const pick = (key) => { chosen = key; node.close(); };
    const search = el("input", { type: "search", placeholder: "Search by team, name or number", "aria-label": "Search jerseys", oninput: () => draw() });
    const results = el("div", { class: "results" });
    const choice = (j) => el("button", { type: "button", onclick: () => pick(j.key) }, jerseyPicture(j.key),
      j.name && el("span", {}, j.name), j.teams.length > 0 && el("span", { class: "quiet" }, j.teams.slice(0, 2).join(", ")), el("span", { class: "quiet" }, j.key));
    const draw = () => {
      const words = fold(search.value).split(/\s+/).filter(Boolean);
      const found = all.filter((j) => words.every((w) => j.text.includes(w)));
      const groups = [
        [`Art ID ${art}, like this team`, found.filter((j) => j.own)],
        ["Not on any team", found.filter((j) => !j.own && !j.used)],
        ["On other teams", found.filter((j) => !j.own && j.used)],
      ];
      results.replaceChildren(...groups.filter(([, list]) => list.length).flatMap(([title, list]) =>
        [el("h3", {}, title), el("div", { class: "heads jersey-choices" }, list.map(choice))]));
      if (!found.length) results.append(el("p", {}, "Nothing matches. You can add one by its numbers below."));
    };
    const cut = el("select", { "aria-label": "Cut" }, schema.team.jersey.cut.options.map((o) => el("option", { value: o.value }, o.label)));
    cut.value = "1";
    const box = (label, value, max) => { const input = el("input", { type: "number", min: 0, max, step: 1, "aria-label": label }); input.value = value; return input; };
    const [artBox, variantBox] = [box("Art ID", art, 32767), box("Variant", 0, 31)];
    const node = el("dialog", { class: "wide", "aria-label": "Add a jersey", onclose: () => { node.remove(); resolve(chosen); } },
      el("h2", {}, `Add a jersey to ${t.name}`), search, results,
      el("div", { class: "row-buttons" }, el("span", {}, "By number:"), cut, el("label", { class: "check" }, "Art ID", artBox), el("label", { class: "check" }, "Variant", variantBox),
        el("button", { type: "button", onclick: () => { if (artBox.reportValidity() && variantBox.reportValidity() && artBox.value && variantBox.value) pick(`${cut.value}_${artBox.value}_${variantBox.value}`); } }, "Add")),
      el("div", { class: "buttons" }, el("button", { type: "button", onclick: () => node.close() }, "Cancel")));
    draw();
    document.body.append(node);
    node.showModal();
  });
  if (!picked) return;
  const [cut, n, variant] = picked.split("_").map(Number);
  sendTeam(page, "/jersey", { cut, art: n, variant }, true);
}

// ── Equipment ──────────────────────────────────────────────────────────────

function teamEquipment(t) {
  return teamPage(t, (page) => [
    el("div", { class: "switch" }, Object.entries(GEAR_TITLES).map(([key, title]) => el("button", {
      type: "button", "aria-pressed": String(teamView.gear === key), "data-focus": `show:${key}`,
      onclick: () => { teamView.gear = key; page.build(); },
    }, title))),
    teamView.gear === "masks" ? teamMasks(page) : gearColors(page, t, teamView.gear),
  ]);
}

function teamMasks(page) {
  const styles = Object.entries(schema.team.maskStyles).filter(([style]) => about(page, `mask:${style}:starter`));
  // The numbers are chosen from the paints of the style.
  page.fields = { ...schema.team.fields };
  for (const [style] of styles) {
    for (const who of ["starter", "backup"]) {
      const key = `mask:${style}:${who}`;
      page.fields[key] = { ...schema.team.fields[key], kind: "choice", list: "mask", options: schema.maskPaints[style] || [] };
    }
  }
  return [
    el("p", { class: "quiet" }, "The paint this team's starter and backup get for each mask style."),
    el("div", { class: "groups three" }, styles.map(([style, title]) => box(title, ["starter", "backup"].map((who) => {
      const key = `mask:${style}:${who}`;
      const picture = el("div", { class: "mask-picture" });
      live(page, () => picture.replaceChildren(pictureOf("mask", `${style}_${valueOf(page, key)}`) || el("span", { class: "quiet" }, "No picture")));
      return el("div", { class: "team-mask" }, el("span", {}, who === "starter" ? "Starter" : "Backup"), control(page, key), picture);
    })))),
  ];
}

/** Gloves or helmets: on the left every set of colors, on the right the chosen one. */
function gearColors(page, t, kind) {
  const { sets, default: main, jerseys: matched } = page.data.gear[kind];
  const jerseys = page.data.isStorage ? [] : page.data.jerseys;
  const byRow = new Map(sets.map((s) => [s.row, s]));
  const word = kind === "gloves" ? "glove" : "helmet";
  const send = (path, body) => sendTeam(page, `/gear/${kind}${path}`, body, true);
  const labels = new Map((schema.lists[word] || []).map((o) => [o.value, o.label]));
  const used = new Set([main, ...jerseys.map((j) => matched[j.row])]);
  const rest = sets.filter((s) => !used.has(s.row));
  const single = rest.filter((s) => s.only !== null);
  const others = rest.filter((s) => s.only === null);
  const cutName = (s) => s.cut === null ? "" : `, ${(schema.team.jersey.cut?.options.find((o) => o.value === s.cut)?.label ?? `cut ${s.cut}`)} only`;
  const otherName = (s) => (s.variant === null ? "Default" : `Variant ${s.variant}`) + cutName(s);
  const singleName = (s) => `${labels.get(s.only) || GEAR_TITLES[kind]} #${s.only}`;

  let chosen = teamView.chosen[kind];
  const jersey = jerseys.find((j) => j.row === chosen);
  if (typeof chosen === "string" && chosen.startsWith("set:") && !byRow.has(Number(chosen.slice(4)))) chosen = "default";
  if (typeof chosen === "number" && !jersey) chosen = "default";
  const set = chosen === "default" ? byRow.get(main) : jersey ? byRow.get(matched[jersey.row]) : byRow.get(Number(chosen.slice(4)));
  const choose = (next) => { teamView.chosen[kind] = next; page.build(); };
  const own = (j) => { const s = byRow.get(matched[j.row]); return s && s.variant !== null; };

  const dots = (s) => s && el("span", { class: "dots" }, [...new Set(s.colors.slice(0, ZONES[kind].length))].slice(0, 4).map((c) => el("span", { style: { backgroundColor: c } })));
  const item = (key, picture, name, about, s) => el("button", { type: "button", class: "gear-set", "data-focus": `set:${key}`, "aria-pressed": String(key === chosen), onclick: () => choose(key) },
    picture, el("span", { class: "gear-name" }, name, el("span", { class: "quiet" }, about)), dots(s));
  const list = el("div", { class: "gear-sets" },
    item("default", null, "Default", "Every jersey without its own colors", byRow.get(main)),
    jerseys.map((j) => item(j.row, el("span", { class: "gear-jersey" }, pictureOf("jersey", jerseyKey(j)) || ""), jerseyName(page, j), own(j) ? "Own colors" : "Default colors", byRow.get(matched[j.row]))),
    others.length > 0 && [el("h3", {}, "Not used by a jersey here"), others.map((s) => item(`set:${s.row}`, null, otherName(s), "", s))],
    single.length > 0 && [el("h3", {}, `Only for one ${word} model`),
      el("p", { class: "quiet" }, `Players wearing these keep these colors when you change the default.`),
      el("button", { type: "button", "data-focus": "clear-single", onclick: async () => {
        const go = await dialog(`Use the default for all ${word} models?`, el("p", {}, `This removes ${single.length} ${single.length === 1 ? "set" : "sets"} of colors that ${single.length === 1 ? "is" : "are"} only for one ${word} model. Those models then use the team's colors.`),
          [{ label: "Remove them", main: true, give: () => true }]);
        if (go) send("/remove", { rows: single.map((s) => s.row) });
      } }, "Use the default for all of these"),
      single.map((s) => item(`set:${s.row}`, null, singleName(s), "", s))]);

  if (!set) {
    return el("div", { class: "gear-board" }, list, el("div", {}, el("p", {}, `This team has no default ${kind} colors.`),
      el("button", { type: "button", "data-focus": "new", onclick: () => send("", {}) }, "Add them")));
  }

  // The controls of player.js, for the colors of this set.
  const mine = { fields: {}, redraw: [], data: { values: Object.fromEntries(set.colors.map((c, i) => [`color:${kind}:${i}`, c])) },
    send: (changes) => send(`/${set.row}`, { colors: Object.fromEntries(Object.entries(changes).map(([key, c]) => [key.split(":")[2], c])) }) };
  const picked = chosenZone(mine, [[kind, GEAR_TITLES[kind]]], teamView.zone);
  picked.changed.push(() => { teamView.zone = picked.key; });
  const trying = {};
  const models = (schema.lists[word] || []).filter((o) => kind === "gloves" || schema.models.includes(`helmet_${o.value}`));
  const wanted = set.only ?? teamView.model[kind] ?? page.data.worn[kind];
  const model = models.some((o) => o.value === wanted) ? wanted : models[0]?.value;
  mine.data.values[kind] = model;
  const preview = model === undefined ? null : teamGearPreview(mine, kind, trying);
  const modelBox = el("select", { "aria-label": `${GEAR_TITLES[kind]} in the preview`, "data-focus": "model",
    onchange: () => { teamView.model[kind] = mine.data.values[kind] = Number(modelBox.value); preview?.load(); } },
  models.map((o) => el("option", { value: o.value }, `${o.label} (#${o.value})`)));
  modelBox.value = String(model);

  const title = chosen === "default" ? `Default ${kind}` : jersey ? `${GEAR_TITLES[kind]} with the ${jerseyName(page, jersey)} jersey` : set.only !== null ? singleName(set) : otherName(set);
  const shares = jersey && !own(jersey);
  const inUse = [...new Set([...t.colors, "#ffffff", "#000000", ...sets.filter((s) => s.only === null).flatMap((s) => s.colors.slice(0, ZONES[kind].length))])].slice(0, 18);
  // Made before what says the name of the chosen zone.
  const zones = el("div", { class: "zones gear-zones" }, ZONES[kind].map((name, i) => zone(mine, kind, i, picked, (key, c) => { trying[key] = c; preview?.redraw(); }, name)));
  const picture = imageColors(mine, picked);
  const fromJersey = jersey && pictureOf("jersey", jerseyKey(jersey)) && el("button", { type: "button", onclick: async () => {
    const response = await fetch(`/picture/jersey/${jerseyKey(jersey)}`);
    if (response.ok) picture.open(await response.blob());
  } }, "Pick colors from this jersey");
  return el("div", { class: "gear-board" }, list, el("div", { class: "gear-detail" },
    el("div", { class: "row-buttons" }, el("strong", {}, title),
      jersey ? el("button", { type: "button", "data-focus": "own", onclick: () => own(jersey) ? send("/remove", { rows: [set.row] }) : send("", { jersey: jersey.row }) },
        own(jersey) ? "Use the default instead" : "Give it its own colors")
        : chosen !== "default" && el("button", { type: "button", "data-focus": "own", onclick: () => send("/remove", { rows: [set.row] }) }, "Remove these colors")),
    shares && el("p", { class: "warn" }, "These are the default colors. Changing them here changes every jersey that uses the default."),
    zones,
    el("div", { class: "color-source" }, el("div", { class: "row-buttons" }, el("span", {}, "Colors this team uses, for ", target(picked))),
      el("div", { class: "swatches team-swatches" }, inUse.map((c) => el("button", { type: "button", title: c, "aria-label": `Use ${c}`, style: { backgroundColor: c }, onclick: () => picked.fill(c) })), fromJersey)),
    picture, preview && el("div", { class: "row-buttons" }, el("span", {}, "Shown on"), modelBox), preview?.node));
}

/** The chosen gloves or helmet in 3D. Null if there are no models. */
function teamGearPreview(page, kind, trying) {
  live(page, () => { for (const key of Object.keys(trying)) delete trying[key]; });
  const number = () => valueOf(page, kind);
  const colors = () => Array.from({ length: 9 }, (_, i) => { const key = `color:${kind}:${i}`; return trying[key] || valueOf(page, key); });
  const glove = (side, x) => ({ model: `gloves_${side}`, skin: ["gloves", number()], colors, pose: [1, 0, 0, 0, 0, 1, 0, -1, 0], at: [x, 0, 0] });
  const helmet = () => {
    const worn = { around: `helmet_${number()}`, skin: ["helmet", number()], colors, pose: upright(-0.6), at: [0, 0, 0] };
    return [{ ...worn, model: `helmet_${number()}` }, { ...worn, model: `chinstrap_${number()}`, extra: true }];
  };
  return gearPreview(page, "team", { [kind]: kind === "gloves"
    ? { title: "Gloves", models: /^gloves/, number, pieces: () => [glove(0, 0.12), glove(1, -0.12)] }
    : { title: "Helmet", models: /^helmet_/, each: number, number, pieces: helmet } });
}
