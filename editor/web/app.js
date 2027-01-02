"use strict";

const token = document.querySelector('meta[name="editor-token"]').content;
const APP_NAME = document.title;
const $ = (id) => document.getElementById(id);
const POSITIONS = { C: "Center", LW: "Left wing", RW: "Right wing", D: "Defenseman", G: "Goalie" };
const FEW = 60;  // lists up to this long are always drawn whole
const ROW = 24; // row height in pixels, the same as --row in style.css

let state = { file: null, recent: [], projects: [], project: null, unsaved: [] };
let db = null;

// ── Helpers ────────────────────────────────────────────────────────────────

/** Builds an element. Children are added as text or nodes, never as HTML. */
function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "style") Object.assign(node.style, value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, body) {
  const options = { headers: { "X-Editor-Token": token } };
  if (body !== undefined) Object.assign(options, { method: "POST", body: JSON.stringify(body) });
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("The editor has stopped. Start it again.");
  }
  const data = await response.json();
  if (!response.ok) throw Object.assign(new Error(data.error), { confirm: data.confirm });
  return data;
}

function showProblem(error) {
  $("problem").textContent = error ? error.message : "";
  $("problem").hidden = !error;
}

/** A short message in the status bar. It goes away when the list changes. */
const note = (text) => { $("status").textContent = text; };

function setUnsaved(names) {
  state.unsaved = names;
  $("save").disabled = !names.length;
  $("unsaved").textContent = names.length ? "Unsaved changes" : "";
  $("unsaved").title = names.join(", ");
}

const number = (n) => n.toLocaleString("en-US");
/** Lowercase without accents, so "Karpat" finds "Kärpät". */
const fold = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const collator = new Intl.Collator("en", { sensitivity: "base", numeric: true });
const birthday = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${m}/${d}/${y}`; };

function groupBy(items, key) {
  const groups = new Map();
  for (const item of items) {
    const k = key(item);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(item);
  }
  return groups;
}

// ── Roster data ────────────────────────────────────────────────────────────

function prepare(raw) {
  teamSheet = null; // the team tabs may have old values
  const byId = (items) => new Map(items.map((item) => [item.id, item]));
  const data = {
    ...raw,
    player: byId(raw.players), team: byId(raw.teams), arena: byId(raw.arenas), league: byId(raw.leagues),
    roster: groupBy(raw.memberships, (m) => m.team),
    arenaTeams: groupBy(raw.teams, (t) => t.arena),
  };
  for (const p of data.players) p.key = fold(`${p.first} ${p.last}`);
  for (const t of data.teams) t.key = fold(`${t.name} ${t.abbr}`);
  for (const a of data.arenas) a.key = fold(`${a.name} ${a.city}`);

  // Like NHLView, the player list has a row for each team a player is on.
  const teamsOf = groupBy(raw.memberships.filter((m) => data.team.has(m.team)), (m) => m.player);
  data.playerRows = data.players.flatMap((p) => {
    const jerseys = new Map((teamsOf.get(p.id) || []).map((m) => [m.team, m.jersey]));
    if (!jerseys.size) return [{ key: `${p.id}/`, item: p, team: null, jersey: p.jersey }];
    return [...jerseys].sort(([a], [b]) => (b === p.team) - (a === p.team)) // own club first
      .map(([team, jersey]) => ({ key: `${p.id}/${team}`, item: p, team: data.team.get(team), jersey }));
  });
  data.teamRows = data.teams.map((t) => ({ key: String(t.id), item: t }));
  data.arenaRows = data.arenas.map((a) => ({ key: String(a.id), item: a }));
  return data;
}

const noTeam = (player) => player.freeAgent ? "Free agent" : "None";

// ── List ───────────────────────────────────────────────────────────────────

/** A sortable list. Only the rows in view are in the page, so thousands stay fast. */
class List {
  /** columns: { label, width, right, value(row) for sorting, text(row) or node(row) if shown differently, cell(row) for a control } */
  constructor(columns, { label, sort = 0, onSelect, onOpen, onDraw }) {
    Object.assign(this, { columns, sort, onSelect, onOpen, onDraw, descending: false, rows: [], selected: null });
    this.headers = columns.map((c, i) => el("th", { scope: "col", class: c.right ? "right" : null, style: { width: c.width || "auto" } },
      el("button", { type: "button", tabindex: "-1", onclick: () => this.sortBy(i) }, c.label)));
    this.body = el("tbody");
    this.scroller = el("div", { class: "scroll", tabindex: "0", onscroll: () => this.moved(), onkeydown: (e) => this.key(e) },
      el("table", { role: "grid", "aria-label": label }, el("thead", {}, el("tr", {}, this.headers)), this.body));
    this.none = el("p", { class: "none", hidden: true }, "Nothing matches.");
    this.node = el("div", { class: "list" }, this.none, this.scroller);
    new ResizeObserver(() => this.moved()).observe(this.scroller);
  }

  setRows(rows) {
    this.rows = [...rows];
    this.none.hidden = rows.length > 0;
    this.order();
  }

  sortBy(column) {
    this.descending = column === this.sort && !this.descending;
    this.sort = column;
    this.order();
    this.reveal();
  }

  order() {
    const { value } = this.columns[this.sort];
    const blank = (v) => v === null || v === undefined || v === "";
    this.rows.sort((a, b) => {
      const [x, y] = [value(a), value(b)];
      if (blank(x) || blank(y)) return blank(x) - blank(y); // blanks stay last either way
      const order = typeof x === "number" ? x - y : collator.compare(x, y);
      return this.descending ? -order : order;
    });
    this.headers.forEach((th, i) => {
      if (i === this.sort) th.setAttribute("aria-sort", this.descending ? "descending" : "ascending");
      else th.removeAttribute("aria-sort");
    });
    this.draw();
  }

  /** Draws the rows that came into view. A short list has them all, and keeps the control that is being used. */
  moved() {
    if (this.rows.length > FEW) this.draw();
  }

  draw() {
    this.onDraw?.();
    const few = this.rows.length <= FEW;
    const first = few ? 0 : Math.max(0, Math.floor(this.scroller.scrollTop / ROW) - 10);
    const last = few ? this.rows.length : Math.min(this.rows.length, first + Math.ceil(this.scroller.clientHeight / ROW) + 20);
    const gap = (rows) => el("tr", { "aria-hidden": "true" },
      el("td", { colspan: this.columns.length, style: { height: `${rows * ROW}px`, padding: "0" } }));
    this.body.replaceChildren(
      ...(first ? [gap(first)] : []),
      ...this.rows.slice(first, last).map((row) => el("tr", {
        class: "row", "aria-selected": String(row.key === this.selected),
        onclick: () => this.select(row), ondblclick: () => this.onOpen?.(row),
      }, this.columns.map((c) => {
        if (c.cell) return el("td", { class: "cell", onclick: (e) => e.stopPropagation(), ondblclick: (e) => e.stopPropagation() }, c.cell(row));
        if (c.node) return el("td", {}, c.node(row));
        const text = String((c.text || c.value)(row) ?? "");
        return el("td", { class: c.right ? "right" : null, title: text }, text);
      }))),
      ...(last < this.rows.length ? [gap(this.rows.length - last)] : []));
  }

  select(row) {
    this.selected = row.key;
    this.reveal();
    this.onSelect?.(row);
  }

  /** Scrolls just enough to show the selected row. */
  reveal() {
    const index = this.rows.findIndex((row) => row.key === this.selected);
    if (index >= 0) {
      const top = index * ROW;
      const room = this.scroller.clientHeight - this.scroller.querySelector("thead").offsetHeight - ROW;
      this.draw(); // sets the full height first, so there is somewhere to scroll to
      if (top < this.scroller.scrollTop) this.scroller.scrollTop = top;
      else if (top > this.scroller.scrollTop + room) this.scroller.scrollTop = top - room;
    }
    this.draw();
  }

  key(event) {
    if (event.target.matches("input, select")) return;
    const page = Math.max(1, Math.floor(this.scroller.clientHeight / ROW) - 2);
    const steps = { ArrowUp: -1, ArrowDown: 1, PageUp: -page, PageDown: page, Home: -Infinity, End: Infinity };
    const index = this.rows.findIndex((row) => row.key === this.selected);
    if (event.key in steps && this.rows.length) {
      event.preventDefault();
      this.select(this.rows[Math.min(this.rows.length - 1, Math.max(0, index + steps[event.key]))]);
    } else if (event.key === "Enter" && index >= 0 && event.target === this.scroller) {
      this.onOpen?.(this.rows[index]);
    }
  }
}

// ── Sections ───────────────────────────────────────────────────────────────

const id = { label: "ID", width: "64px", right: true, value: (r) => r.item.id };
const leagueFilter = () => ({ name: "league", all: "All leagues", options: db.leagues.map((l) => [l.id, l.number === null ? l.name : `${l.number}: ${l.name}`]) });

const SECTIONS = {
  players: {
    label: "Players", one: "player", rows: () => db.playerRows, total: () => db.players.length, sort: 3,
    columns: [
      { label: "First Name", value: (r) => r.item.first },
      { label: "Last Name", value: (r) => r.item.last },
      { label: "Pos", width: "52px", value: (r) => r.item.pos },
      id,
      { label: "Team", width: "72px", value: (r) => r.team?.abbr },
    ],
    filters: () => [
      { name: "pos", all: "All positions", options: Object.entries(POSITIONS) },
      leagueFilter(),
    ],
    matches: (r, v) => (!v.pos || r.item.pos === v.pos) && (!v.league || r.team?.league === v.league),
    tabs: { "Personal Data": personalData, Attributes: attributes, Equipment: equipment, "Career Data": careerData },
  },
  teams: {
    label: "Teams", one: "team", rows: () => db.teamRows, total: () => db.teams.length, sort: 2,
    columns: [
      { label: "Team", value: (r) => r.item.name },
      { label: "Abbr", width: "72px", value: (r) => r.item.abbr },
      id,
    ],
    filters: () => [leagueFilter()],
    matches: (r, v) => !v.league || r.item.league === v.league,
    tabs: { "Team Data": teamData, Jerseys: teamJerseys, Equipment: teamEquipment, Roster: teamRoster, Lines: teamLines, Strategy: teamStrategy },
  },
  arenas: {
    label: "Arenas", one: "arena", rows: () => db.arenaRows, total: () => db.arenas.length, sort: 2,
    columns: [
      { label: "Arena", value: (r) => r.item.name },
      { label: "City", value: (r) => r.item.city },
      id,
    ],
    filters: () => [],
    matches: () => true,
    tabs: { "Arena Data": arenaData, Textures: arenaTextures, "Power Ring": arenaRing },
  },
  music: MUSIC_SECTION,
  loc: LANGUAGE_SECTION,
};

/** Sections without a list of their own. Each fills the element with its name. */
const PAGES = {
  transactions: { label: "Transactions", draw: (node) => transactionsPage(node) },
  textures: { label: "Other Textures", draw: (node) => otherTextures(node) },
};

let current = "players";
/** Per section: its list, filter values, open tab and selected row. Kept while you switch. */
let views = {};
/** How the lists looked before they were read again, until each is shown again. */
let remembered = {};

function makeView(name) {
  const section = SECTIONS[name];
  const view = { values: {}, tab: Object.keys(section.tabs)[0], row: null };
  view.list = new List(section.columns, {
    label: section.label, sort: section.sort,
    onSelect: (row) => { view.row = row; showDetail(); },
  });
  const old = remembered[name];
  delete remembered[name];
  if (old) {
    Object.assign(view, { values: old.values, tab: old.tab, row: section.rows().find((r) => r.key === old.key) || null });
    Object.assign(view.list, { sort: old.sort, descending: old.descending, selected: view.row?.key ?? null });
  }
  const search = el("input", {
    type: "search", placeholder: "Search", "aria-label": `Search ${section.label.toLowerCase()}`,
    oninput: (e) => { view.values.q = e.target.value; applyFilters(name); },
    onkeydown: (e) => {
      if (e.key === "ArrowDown" || e.key === "Enter") { e.preventDefault(); view.list.scroller.focus(); }
    },
  });
  view.controls = [search, ...section.filters().map((f) => el("select", {
    "aria-label": f.all, onchange: (e) => { view.values[f.name] = e.target.value; applyFilters(name); },
  }, el("option", { value: "" }, f.all), f.options.map(([value, label]) => el("option", { value }, label))))];
  search.value = view.values.q || "";
  section.filters().forEach((f, i) => {
    const select = view.controls[i + 1];
    select.value = view.values[f.name] || "";
    if (select.selectedIndex < 0) select.value = view.values[f.name] = ""; // a league that is gone
  });
  return view;
}

function applyFilters(name) {
  const section = SECTIONS[name];
  const view = views[name];
  const words = fold(view.values.q || "").split(/\s+/).filter(Boolean);
  const rows = section.rows().filter((r) => words.every((w) => r.item.key.includes(w)) && section.matches(r, view.values));
  view.list.scroller.scrollTop = 0;
  view.list.setRows(rows);
  view.shown = new Set(rows.map((r) => r.item)).size;
  // Keep the selection if it's still listed, or else move to the first match.
  if (!rows.some((r) => r.key === view.row?.key)) {
    view.row = view.list.rows[0] || null;
    view.list.selected = view.row?.key ?? null;
  }
  view.list.reveal();
  if (name === current) { showDetail(); showStatus(); }
}

function showStatus() {
  if (PAGES[current]) return note("");
  const section = SECTIONS[current];
  const total = `${number(section.total())} ${section.one}s`;
  $("status").textContent = views[current].shown === section.total() ? total : `${number(views[current].shown)} of ${total}`;
}

function tabBar(node, names, selected, choose) {
  node.replaceChildren(...names.map(([key, label]) => el("button", {
    type: "button", role: "tab", "aria-selected": String(key === selected), tabindex: key === selected ? "0" : "-1",
    onclick: () => choose(key),
  }, label)));
  node.onkeydown = (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    const index = names.findIndex(([key]) => key === selected);
    choose(names[(index + step + names.length) % names.length][0]);
    // Choosing redraws the tabs, so look the bar up again.
    (node.id ? $(node.id) : $("detail").querySelector(".tabs")).querySelector('[aria-selected="true"]').focus();
  };
}

function showSection(name) {
  current = name;
  tabBar($("sections"), Object.entries({ ...SECTIONS, ...PAGES }).map(([key, s]) => [key, s.label]), name, showSection);
  $("panes").hidden = name in PAGES;
  for (const key in PAGES) $(key).hidden = key !== name;
  if (PAGES[name]) { showStatus(); return PAGES[name].draw($(name)); }
  if (SECTIONS[name].load && !SECTIONS[name].ready()) {
    for (const part of ["filters", "list", "detail"]) $(part).replaceChildren();
    note("Loading…");
    return queue.then(SECTIONS[name].load).then(() => {
      const old = views[name];
      if (old) { applyFilters(name); }
      if (current === name) showSection(name);
    });
  }
  if (!views[name]) {
    views[name] = makeView(name);
    $("filters").replaceChildren(...views[name].controls);
    $("list").replaceChildren(views[name].list.node);
    applyFilters(name);
  } else {
    $("filters").replaceChildren(...views[name].controls);
    $("list").replaceChildren(views[name].list.node);
    views[name].list.reveal();
    showDetail();
    showStatus();
  }
}

function showDetail() {
  if (PAGES[current]) return PAGES[current].draw($(current));
  const view = views[current];
  const { tabs } = SECTIONS[current];
  if (!view) return; // still loading
  if (!view.row) return $("detail").replaceChildren(SECTIONS[current].empty?.() || el("div", { class: "page" }));
  const bar = el("div", { class: "tabs", role: "tablist", "aria-label": "Details" });
  tabBar(bar, Object.keys(tabs).map((label) => [label, label]), view.tab, (label) => { view.tab = label; showDetail(); });
  $("detail").replaceChildren(bar, tabs[view.tab](view.row.item, view.row));
}

/** Opens a player, team or arena in its own section, clearing filters that would hide it. */
function goTo(name, item) {
  showSection(name);
  const view = views[name];
  const find = () => view.list.rows.find((r) => r.item === item);
  if (!find()) {
    view.values = {};
    view.controls.forEach((control) => { control.value = ""; });
    applyFilters(name);
  }
  view.list.select(find());
}

// ── Detail tabs ────────────────────────────────────────────────────────────

const page = (...children) => el("div", { class: "page" }, children);
const linkTo = (section, item) => el("button", { type: "button", class: "link", onclick: () => goTo(section, item) }, item.name);

function teamRoster(t) {
  const rows = (db.roster.get(t.id) || []).filter((m) => db.player.has(m.player))
    .map((m) => ({ member: m, key: String(m.player), item: db.player.get(m.player) }));
  const name = (r) => `${r.item.first} ${r.item.last}`.trim();
  const showing = new Map(); // what puts the current value in each control
  const summary = el("p", { class: "summary" });

  const send = (r, control, changes) => inTurn(async () => {
    let failed = false;
    try {
      const answer = await api(`/api/team/${t.id}/player/${r.item.id}`, changes);
      const now = new Map(answer.members.map((m) => [m.player, m]));
      for (const row of rows) Object.assign(row.member, now.get(row.item.id));
      Object.assign(r.item, answer.player);
      for (const row of db.playerRows) if (row.item === r.item && (row.team || t) === t) row.jersey = r.member.jersey;
      if (sheet?.id === r.item.id) sheet = null; // the player tabs have the old number
      setUnsaved(answer.unsaved);
      showProblem(null);
    } catch (error) {
      failed = true;
      showProblem(error);
    }
    // Leave alone what is being typed in another box.
    for (const [node, show] of showing) if (failed || node === control || node !== document.activeElement) show();
    summarize();
  });

  function numberOf(r) {
    const input = el("input", { type: "number", min: 0, max: 99, step: 1, "aria-label": `Number of ${name(r)}`,
      onchange: () => {
        if (Number.isInteger(input.valueAsNumber)) send(r, input, { number: input.valueAsNumber });
        else input.value = r.member.jersey;
      } });
    const show = () => { input.value = r.member.jersey; };
    showing.set(input, show);
    show();
    return input;
  }

  function captaincyOf(r) {
    const select = el("select", { "aria-label": `Captaincy of ${name(r)}`,
      onchange: () => send(r, select, { captaincy: select.value || null }) },
    [["", ""], ["C", "C"], ["A", "A"]].map(([value, label]) => el("option", { value }, label)));
    const show = () => { select.value = r.member.captaincy || ""; };
    showing.set(select, show);
    show();
    return select;
  }

  function summarize() {
    const count = (letter) => rows.filter((r) => r.member.captaincy === letter).length;
    const [captains, alternates] = [count("C"), count("A")];
    const shared = [...groupBy(rows, (r) => r.member.jersey)].filter(([, who]) => who.length > 1)
      .map(([n, who]) => `#${n} is shared by ${new Intl.ListFormat("en").format(who.map(name))}.`);
    summary.className = `summary${shared.length || !captains ? " warn" : " quiet"}`;
    summary.textContent = [`${captains || "No"} captain, ${alternates || "no"} ${alternates === 1 ? "alternate" : "alternates"}.`, ...shared].join(" ");
  }

  const list = new List([
    { label: "#", width: "64px", value: (r) => r.member.jersey, cell: numberOf },
    { label: "First Name", value: (r) => r.item.first },
    { label: "Last Name", value: (r) => r.item.last },
    { label: "Pos", width: "52px", value: (r) => Object.keys(POSITIONS).indexOf(r.item.pos), text: (r) => r.item.pos },
    { label: "C/A", width: "64px", value: (r) => ({ C: 0, A: 1 })[r.member.captaincy], cell: captaincyOf },
    { label: "Est. Ovr", width: "80px", right: true, value: (r) => r.item.overall },
  ], {
    label: `${t.name} roster`, sort: 3,
    onOpen: (r) => goTo("players", r.item),
    onDraw: () => showing.clear(),
  });
  list.none.textContent = "Nobody is on this team.";
  list.setRows(rows);
  if (rows.length) summarize();
  return el("div", { class: "page table" }, rows.length ? summary : null, list.node);
}

// ── Opening a roster ───────────────────────────────────────────────────────

async function loadRoster() {
  $("game-files").hidden = !state.file; // the start screen has them already
  const [index, lists] = state.file ? await Promise.all([api("/api/index"), api("/api/schema")]) : [];
  db = index ? prepare(index) : null;
  texts = null;
  forgetSongs();
  forgetFiles();
  handPicked = { picks: new Map(), done: new Map() };
  schema = lists;
  sheet = null;
  setUnsaved(state.unsaved);
  $("save").hidden = $("save-as").hidden = $("career-tool").hidden = !db;
  views = {};
  remembered = {};
  deal = null;
  showFile();
  $("settings").hidden = true;
  $("start").hidden = Boolean(db);
  $("editor").hidden = !db;
  if (db) return showSection("players");
  const recent = state.recent.filter((r) => !state.projects.some((p) => p.roster === r.path));
  $("start").replaceChildren(el("h1", {}, "Projects"), projectList(), ...(recent.length ? [
    el("h1", {}, state.projects.length ? "Other recent rosters" : "Recent rosters"),
    el("ul", {}, recent.map((r) => el("li", {},
      el("button", { type: "button", class: "link", title: r.path, onclick: () => openRoster(r.path) }, r.name),
      el("span", {}, r.folder)))),
  ] : []), el("h1", {}, "Game files"), gameFolders());
}

/** The open file and project in the header and the window's title. */
function showFile() {
  const project = state.projects.find((p) => p.id === state.project);
  $("project").hidden = !state.file;
  $("project").textContent = project ? `Project: ${project.name}` : "Projects…";
  $("file").textContent = state.file ? state.file.path : "";
  document.title = [project?.name, state.file?.name, APP_NAME].filter(Boolean).join(" - ");
}

// ── The person's own game ──────────────────────────────────────────────────

const FOLDERS = { mod: "Your mod files", original: "Original game files" };

/** Fields for the folders with the mod and the original game. `changed` runs when one of them did. */
function gameFolders(changed = () => {}) {
  const node = el("div", { class: "folders" });
  let wrong = null; // a folder that was refused
  const draw = () => node.replaceChildren(
    el("p", {}, "Player cards, equipment and league names come from your mod, and from the original game where your mod has none. "
      + (state.project ? "The mod folder is this project's own, and all projects share the original game. "
        : state.projects.length ? "Each project has its own mod folder. The one here is for rosters that aren't in a project. " : "")
      + "Use an exported PS3 or Xbox 360 game. The editor only reads these folders, except that masks you import, and songs and texts you change, are saved in your mod."),
    ...state.folders.map(({ kind, path, problem, found }) => {
      if (wrong?.kind === kind) [path, problem] = [wrong.path ?? path, wrong.message];
      const input = el("input", { type: "text", id: `folder-${kind}`, spellcheck: "false", placeholder: "No folder chosen",
        onchange: () => choose(kind, input.value) });
      input.value = path;
      return el("div", { class: "folder" },
        el("label", { for: input.id }, FOLDERS[kind]), input,
        el("button", { type: "button", onclick: () => choose(kind) }, "Choose…"),
        path && el("button", { type: "button", onclick: () => choose(kind, "") }, "Clear"),
        problem ? el("p", { class: "warn" }, problem) : found && el("p", { class: "quiet" }, foundText(found)));
    }));
  const choose = async (kind, path) => {
    wrong = null;
    try {
      const answer = await api(`/api/folder/${kind}`, path === undefined ? {} : { path });
      Object.assign(state, { folders: answer.folders, projects: answer.projects });
      if (answer.chosen) await changed();
    } catch (error) {
      wrong = { kind, path, message: error.message };
    }
    draw();
  };
  draw();
  return node;
}

function foundText({ cards, gear, names }) {
  const parts = [[cards, "player card"], [gear, "equipment texture"]]
    .filter(([n]) => n).map(([n, what]) => `${number(n)} ${what}${n === 1 ? "" : "s"}`);
  if (names) parts.push("league names");
  return parts.length ? `Found ${new Intl.ListFormat("en").format(parts)}.` : "No player cards, equipment or league names here.";
}

/** The same folders while a roster is open. */
async function changeFolders() {
  await queue;
  await dialog("Game files", gameFolders(() => reloadLists()), [{ label: "Done", main: true, give: () => true }], { wide: true, only: true });
}
$("game-files").addEventListener("click", changeFolders);

/** The same projects while a roster is open. */
$("project").addEventListener("click", async () => {
  await queue;
  const body = projectList(() => body.closest("dialog").close());
  await dialog("Projects", body, [{ label: "Done", main: true, give: () => true }], { wide: true, only: true });
});

/** Gets the lists again, and shows one player, team or arena: the one on screen, or a player that was just added. */
async function reloadLists(name = current, id = views[name]?.row?.item.id) {
  texts = null;
  forgetSongs();
  forgetFiles();
  delete views.loc;
  delete views.music;
  if (PAGES[name] || SECTIONS[name].load) { schema = await api("/api/schema"); await refreshLists(); return showSection(name); }
  const [index, lists] = await Promise.all([api("/api/index"), api("/api/schema")]);
  db = prepare(index);
  schema = lists;
  sheet = null;
  for (const [key, view] of Object.entries(views)) {
    const { sort, descending } = view.list;
    remembered[key] = { values: view.values, tab: view.tab, key: view.row?.key, sort, descending };
  }
  views = {};
  await showSection(name);
  // The filters stay as they are, even if they hide the one to show. Its details are shown anyway.
  const view = views[name];
  if (!view || id === undefined || view.row?.item.id === id) return;
  const wanted = (r) => r.item.id === id;
  view.row = view.list.rows.find(wanted) || SECTIONS[name].rows().find(wanted) || view.row;
  view.list.selected = view.row?.key ?? null;
  view.list.reveal();
  showDetail();
}

let opening = false;

/** Opens a roster, or with `project` the one of that project. Without either it asks for a file. */
async function openRoster(path, discard = false, project = null) {
  if (opening) return;
  opening = true;
  $("open").disabled = true;
  showProblem(null);
  let ask = false;
  try {
    await queue;
    const result = project ? await api(`/api/project/${project}/open`, { discard }) : path ? await api("/api/open", { path, discard }) : await api("/api/pick", { discard });
    state = result;
    if (result.opened) {
      await loadRoster();
      const mod = state.project && state.folders.find((f) => f.kind === "mod");
      if (mod?.problem) showProblem(new Error(`This project's mod folder can't be used now: ${mod.problem}`));
    }
  } catch (error) {
    if (error.confirm) ask = true;
    else showProblem(error);
  } finally {
    opening = false;
    $("open").disabled = false;
  }
  if (!ask) return;
  const answer = await dialog("Save your changes first?", el("p", {}, `There are unsaved changes in ${state.unsaved.join(" and ")}.`), [
    { label: "Save", main: true, give: () => "save" },
    { label: "Don't save", give: () => "discard" },
  ]);
  if (answer === "discard" || (answer === "save" && await save())) await openRoster(path, true, project);
}

/** Saves everything that changed. Returns whether it worked. */
async function save(force = false) {
  document.activeElement?.blur(); // finishes the value being typed
  await queue;
  if (!state.unsaved.length) return true;
  const names = state.unsaved.join(" and ");
  try {
    const result = await api("/api/save", { force });
    setUnsaved(result.unsaved);
    showProblem(null);
    if (songs?.items.some((song) => song.waiting)) await loadSongs();
    note(`Saved ${names}.`);
    return true;
  } catch (error) {
    if (!error.confirm) { showProblem(error); return false; }
    const go = await dialog("Save over the newer file?", el("p", {}, `${error.message} Saving now replaces those changes.`),
      [{ label: "Save anyway", give: () => true }]);
    return go ? save(true) : false;
  }
}

async function saveAs() {
  document.activeElement?.blur();
  await queue;
  try {
    const result = await api("/api/save-as", {});
    if (!result.saved) return;
    Object.assign(state, result);
    setUnsaved(result.unsaved);
    showFile();
    if (songs?.items.some((song) => song.waiting)) await loadSongs();
    note(`Saved ${state.file.name}.${state.project ? " The project opens this file from now on." : ""}`);
  } catch (error) {
    showProblem(error);
  }
}

$("save").addEventListener("click", () => save());
$("save-as").addEventListener("click", saveAs);
window.addEventListener("beforeunload", (e) => { if (state.unsaved.length) e.preventDefault(); });
$("open").addEventListener("click", () => openRoster());
document.addEventListener("keydown", (e) => {
  if (!(e.ctrlKey || e.metaKey)) return;
  if (document.querySelector("dialog[open]")) {
    if ("os".includes(e.key)) e.preventDefault();
  } else if (e.key === "s") {
    e.preventDefault();
    if (db) save();
  } else if (e.key === "o") {
    e.preventDefault();
    openRoster();
  } else if (e.key === "f" && settingsOpen()) {
    e.preventDefault();
    $("settings").querySelector("input[type=search]").select();
  } else if (e.key === "f" && db) {
    e.preventDefault();
    (PAGES[current] ? $(current) : $("filters")).querySelector("input[type=search]")?.select();
  }
});

(async () => {
  try {
    state = await api("/api/state");
    await loadRoster();
  } catch (error) {
    showProblem(error);
  }
})();
