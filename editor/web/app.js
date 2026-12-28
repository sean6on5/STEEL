"use strict";

const token = document.querySelector('meta[name="editor-token"]').content;
const APP_NAME = document.title;
const $ = (id) => document.getElementById(id);
const POSITIONS = { C: "Center", LW: "Left wing", RW: "Right wing", D: "Defense", G: "Goalie" };
const PAGE = 150; // table rows added at a time

let state = { file: null, recent: [] };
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
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, body) {
  const options = { headers: { "X-Editor-Token": token } };
  if (body !== undefined) Object.assign(options, { method: "POST", body: JSON.stringify(body) });
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("The editor has stopped. Start it again, then reload this page.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

function showProblem(error) {
  $("problem").textContent = error ? error.message : "";
  $("problem").hidden = !error;
}

const number = (n) => n.toLocaleString("en-US");
const count = (n, one, many = one + "s") => `${number(n)} ${n === 1 ? one : many}`;
/** Lowercase without accents, so "Karpat" finds "Kärpät". */
const fold = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const byText = (a, b) => a.localeCompare(b, "en", { sensitivity: "base", numeric: true });
const feet = (inches) => `${Math.floor(inches / 12)}′${inches % 12}″`;
const birthday = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("en-US",
  { year: "numeric", month: "long", day: "numeric" });

function group(items, key) {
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
  const byId = (items) => new Map(items.map((item) => [item.id, item]));
  const data = {
    ...raw,
    player: byId(raw.players), team: byId(raw.teams), arena: byId(raw.arenas), league: byId(raw.leagues),
    roster: group(raw.memberships, (m) => m.team),
    playerTeams: group(raw.memberships, (m) => m.player),
    arenaTeams: group(raw.teams.filter((t) => t.arena !== null), (t) => t.arena),
  };
  for (const p of data.players) {
    p.name = `${p.first} ${p.last}`.trim();
    p.key = fold(p.name);
    p.lastKey = fold(p.last);
  }
  for (const t of data.teams) t.key = fold(`${t.name} ${t.abbr}`);
  for (const a of data.arenas) a.key = fold(`${a.name} ${a.city}`);
  return data;
}

const teamName = (p) => p.team !== null ? db.team.get(p.team).name : p.freeAgent ? "Free agent" : "No team";
const homeTeams = (arena) => db.arenaTeams.get(arena.id) || [];
const rosterOf = (team) => db.roster.get(team.id) || [];

async function loadRoster() {
  db = state.file ? prepare(await api("/api/index")) : null;
  $("search").hidden = !db;
  $("open").hidden = !db; // the home page has its own button when nothing is open
  if (db) {
    $("open").textContent = state.file.name;
    $("open").title = `${state.file.path}\nClick to open another roster`;
  }
}

async function openRoster(path) {
  showProblem(null);
  const buttons = document.querySelectorAll("button");
  buttons.forEach((b) => { b.disabled = true; });
  try {
    const result = path ? await api("/api/open", { path }) : await api("/api/pick", {});
    state = result;
    if (result.opened) {
      await loadRoster();
      if (location.hash === "#/" || !location.hash) render();
      else location.hash = "#/";
    }
  } catch (error) {
    showProblem(error);
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
}

// ── Recently viewed, kept per roster file ──────────────────────────────────

const viewedKey = () => "viewed:" + state.file.path;

function readViewed() {
  try {
    return JSON.parse(localStorage.getItem(viewedKey())) || [];
  } catch {
    return [];
  }
}

function markViewed(kind, id) {
  const rest = readViewed().filter((v) => v.kind !== kind || v.id !== id);
  localStorage.setItem(viewedKey(), JSON.stringify([{ kind, id }, ...rest].slice(0, 9)));
}

// ── Shared pieces ──────────────────────────────────────────────────────────

function crest(team, large) {
  const [main, trim] = team.colors;
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(main.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const light = 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.18;
  return el("span", {
    class: large ? "crest large" : "crest", "aria-hidden": "true",
    style: { backgroundColor: main, borderColor: trim, color: light ? "#14232e" : "#fff" },
  }, team.abbr.slice(0, 5));
}

const badge = (text) => el("span", { class: "badge", "aria-hidden": "true" }, text);

/** Icon, name and a line that tells same-named entries apart. */
function summary(kind, item) {
  if (kind === "player") {
    return [badge(item.pos), el("span", { class: "who" }, el("span", {}, item.name),
      el("span", { class: "sub" }, `#${item.jersey}, ${teamName(item)}`))];
  }
  if (kind === "team") {
    return [crest(item), el("span", { class: "who" }, el("span", {}, item.name),
      el("span", { class: "sub" }, db.league.get(item.league).name))];
  }
  const teams = homeTeams(item);
  return [badge("ICE"), el("span", { class: "who" }, el("span", {}, item.name),
    el("span", { class: "sub" }, [item.city, teams.length === 1 ? teams[0].name : count(teams.length, "home team")]
      .filter(Boolean).join(", ")))];
}

/**
 * A sortable table that adds rows as you scroll.
 * columns: { label, value(row) for sorting, cell(row) for display, right, main, descFirst }
 */
function table(columns, rows, { sort = 0, descending = false, onSort, empty = "Nothing here." } = {}) {
  if (!rows.length) return el("div", { class: "table" }, el("p", { class: "empty" }, empty));
  const body = el("tbody");
  const more = el("div", {});
  let sorted, shown;

  const addRows = () => {
    body.append(...sorted.slice(shown, shown + PAGE).map((row) => el("tr", {}, columns.map((c) =>
      el("td", { class: [c.right && "right", c.main && "main-cell"].filter(Boolean).join(" ") || null },
        c.cell ? c.cell(row) : c.value(row) ?? "")))));
    shown += PAGE;
  };
  const headers = columns.map((c, i) => el("th", { class: c.right ? "right" : null, scope: "col" },
    el("button", { type: "button", onclick: () => {
      descending = i === sort ? !descending : Boolean(c.descFirst);
      sort = i;
      apply();
      if (onSort) onSort(sort, descending);
    } }, c.label)));
  function apply() {
    const { value } = columns[sort];
    const blank = (v) => v === null || v === undefined || v === "";
    sorted = [...rows].sort((a, b) => {
      const [x, y] = [value(a), value(b)];
      if (blank(x) || blank(y)) return blank(x) - blank(y); // blanks last either way
      const order = typeof x === "number" ? x - y : byText(x, y);
      return descending ? -order : order;
    });
    headers.forEach((th, i) => {
      if (i === sort) th.setAttribute("aria-sort", descending ? "descending" : "ascending");
      else th.removeAttribute("aria-sort");
    });
    shown = 0;
    body.replaceChildren();
    addRows();
  }
  apply();
  new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting) && shown < sorted.length) addRows();
  }, { rootMargin: "800px" }).observe(more);
  return el("div", {}, el("div", { class: "table" },
    el("table", {}, el("thead", {}, el("tr", {}, headers)), body)), more);
}

const link = (kind, item, text = item.name) => el("a", { href: `#/${kind}/${item.id}` }, text);

const COLUMNS = {
  playerName: { label: "Name", main: true, value: (p) => `${p.last} ${p.first}`, cell: (p) => link("player", p) },
  position: { label: "Position", value: (p) => Object.keys(POSITIONS).indexOf(p.pos), cell: (p) => p.pos },
  overall: { label: "Overall", right: true, descFirst: true, value: (p) => p.overall },
  jersey: { label: "Number", right: true, value: (p) => p.jersey },
  playerTeam: {
    label: "Team", value: (p) => p.team === null ? "" : teamName(p),
    cell: (p) => p.team === null ? el("span", { class: "sub" }, teamName(p)) : link("team", db.team.get(p.team)),
  },
  hand: { label: "Hand", value: (p) => p.hand },
  nation: { label: "Nationality", value: (p) => p.nation },
  playerId: { label: "ID", right: true, value: (p) => p.id },
};

const TEAM_COLUMNS = [
  { label: "Team", main: true, value: (t) => t.name, cell: (t) => [crest(t), link("team", t)] },
  { label: "League", value: (t) => db.leagues.findIndex((l) => l.id === t.league), cell: (t) => db.league.get(t.league).name },
  { label: "Arena", value: (t) => t.arena === null ? "" : db.arena.get(t.arena).name,
    cell: (t) => t.arena === null ? "" : link("arena", db.arena.get(t.arena)) },
  { label: "Players", right: true, descFirst: true, value: (t) => rosterOf(t).length },
  { label: "ID", right: true, value: (t) => t.id },
];

const ARENA_COLUMNS = [
  { label: "Arena", main: true, value: (a) => a.name, cell: (a) => link("arena", a) },
  { label: "City", value: (a) => a.city },
  { label: "Capacity", right: true, descFirst: true, value: (a) => a.capacity, cell: (a) => number(a.capacity) },
  { label: "Home teams", value: (a) => homeTeams(a).length || "",
    cell: (a) => {
      const teams = homeTeams(a);
      if (!teams.length) return el("span", { class: "sub" }, "None");
      return teams.length === 1 ? link("team", teams[0]) : count(teams.length, "team");
    } },
  { label: "ID", right: true, value: (a) => a.id },
];

/**
 * A page with filters over a table. Filters and sorting live in the address, so Back
 * returns to the same list.
 */
function listPage({ path, title, one, items, matches, filters, columns, sort = 0, descending = false, params }) {
  const values = Object.fromEntries(params);
  const results = el("div");
  const total = el("p", { role: "status" });
  const clear = el("button", { type: "button", onclick: () => { location.hash = `#/${path}`; } }, "Clear filters");

  const save = () => {
    const used = Object.entries(values).filter(([, v]) => v !== "");
    history.replaceState(null, "", `#/${path}` + (used.length ? "?" + new URLSearchParams(used) : ""));
  };
  const update = () => {
    const words = fold(values.q || "").split(/\s+/).filter(Boolean);
    const rows = items.filter((item) => words.every((w) => item.key.includes(w)) && matches(item, values));
    total.textContent = rows.length === items.length ? count(rows.length, one)
      : `${number(rows.length)} of ${count(items.length, one)}`;
    clear.hidden = !["q", ...filters.map((f) => f.name)].some((name) => values[name]);
    const column = columns[values.sort] ? Number(values.sort) : sort;
    results.replaceChildren(table(columns, rows, {
      sort: column,
      descending: values.dir ? values.dir === "desc" : column === sort && descending,
      empty: `No ${one}s match these filters.`,
      onSort: (i, desc) => {
        values.sort = String(i);
        values.dir = desc ? "desc" : "asc";
        save();
      },
    }));
  };
  const change = (name, value) => { values[name] = value; save(); update(); };

  const controls = [
    el("input", { type: "search", placeholder: `Filter by name`, "aria-label": `Filter ${one}s by name`,
      value: values.q, oninput: (e) => change("q", e.target.value) }),
    ...filters.map((f) => {
      const select = el("select", { "aria-label": f.label, onchange: (e) => change(f.name, e.target.value) },
        el("option", { value: "" }, f.all),
        f.options.map(([value, label]) => el("option", { value }, label)));
      select.value = values[f.name] || "";
      return select;
    }),
    clear,
  ];
  update();
  return [el("div", { class: "head" }, el("h1", {}, title), total), el("div", { class: "filters" }, controls), results];
}

// ── Pages ──────────────────────────────────────────────────────────────────

function zone(name, title, countText, below, center) {
  const inside = [el("h2", {}, title), countText && el("span", { class: "count num" }, countText)];
  return el("section", { class: center ? "zone center" : "zone" },
    db ? el("a", { class: "dot", href: `#/${name}` }, inside) : el("div", { class: "dot" }, inside), below);
}

const shortcuts = (items) => el("ul", { class: "shortcuts" }, items.filter(([, n]) => n > 0).map(([label, n, href]) =>
  el("li", {}, el("a", { href }, el("span", {}, label), el("span", { class: "num" }, number(n))))));

function homePage() {
  let players, teams, arenas, under;
  if (db) {
    const at = (pos) => db.players.filter((p) => p.pos === pos).length;
    const inLeague = group(db.teams, (t) => t.league);
    const topLeagues = ["0", "7", "20", "31", "27", "38"].map((id) => db.league.get(id)).filter(Boolean);
    players = shortcuts([
      ["Centers", at("C"), "#/players?pos=C"],
      ["Left wings", at("LW"), "#/players?pos=LW"],
      ["Right wings", at("RW"), "#/players?pos=RW"],
      ["Defense", at("D"), "#/players?pos=D"],
      ["Goalies", at("G"), "#/players?pos=G"],
      ["Free agents", db.players.filter((p) => p.freeAgent).length, "#/players?on=free"],
    ]);
    teams = shortcuts(topLeagues.map((l) => [l.name, inLeague.get(l.id).length, `#/teams?league=${l.id}`]));
    const homes = db.arenas.map((a) => homeTeams(a).length);
    arenas = shortcuts([
      ["One home team", homes.filter((n) => n === 1).length, "#/arenas?use=one"],
      ["Shared by teams", homes.filter((n) => n > 1).length, "#/arenas?use=shared"],
      ["No home team", homes.filter((n) => n === 0).length, "#/arenas?use=none"],
    ]);
    const viewed = readViewed().filter((v) => db[v.kind]?.has(v.id));
    under = viewed.length > 0 && el("section", { class: "under" }, el("h2", {}, "Recently viewed"),
      el("ul", { class: "recent" }, viewed.map((v) => el("li", {},
        el("a", { href: `#/${v.kind}/${v.id}` }, summary(v.kind, db[v.kind].get(v.id)))))));
  } else {
    teams = el("div", { class: "start" },
      el("p", {}, "Open a roster .db file to start."),
      el("button", { class: "primary", type: "button", onclick: () => openRoster() }, "Open roster"));
    under = state.recent.length > 0 && el("section", { class: "under" }, el("h2", {}, "Recent rosters"),
      el("ul", { class: "recent" }, state.recent.map((r) => el("li", {},
        el("button", { type: "button", title: r.path, onclick: () => openRoster(r.path) }, badge("DB"),
          el("span", { class: "who" }, el("span", {}, r.name), el("span", { class: "sub" }, r.folder)))))));
  }
  return [
    el("div", { class: "rink" },
      zone("players", "Players", db && number(db.players.length), players),
      el("div", { class: "line" }),
      zone("teams", "Teams", db && number(db.teams.length), teams, true),
      el("div", { class: "line" }),
      zone("arenas", "Arenas", db && number(db.arenas.length), arenas)),
    under,
  ];
}

const leagueFilter = () => ({
  name: "league", label: "League", all: "All leagues", options: db.leagues.map((l) => [l.id, l.name]),
});

function playersPage(params) {
  const nations = [...new Set(db.players.map((p) => p.nation).filter(Boolean))].sort(byText);
  return listPage({
    path: "players", title: "Players", one: "player", items: db.players, params,
    columns: [COLUMNS.playerName, COLUMNS.position, COLUMNS.overall, COLUMNS.jersey, COLUMNS.playerTeam,
      COLUMNS.hand, COLUMNS.nation, COLUMNS.playerId],
    filters: [
      { name: "pos", label: "Position", all: "All positions", options: Object.entries(POSITIONS) },
      leagueFilter(),
      { name: "on", label: "Team status", all: "On a team or not",
        options: [["team", "On a team"], ["free", "Free agents"], ["none", "No team"]] },
      { name: "nation", label: "Nationality", all: "All nationalities", options: nations.map((n) => [n, n]) },
    ],
    matches: (p, v) => (!v.pos || p.pos === v.pos)
      && (!v.league || (p.team !== null && db.team.get(p.team).league === v.league))
      && (!v.on || v.on === (p.team !== null ? "team" : p.freeAgent ? "free" : "none"))
      && (!v.nation || p.nation === v.nation),
  });
}

function teamsPage(params) {
  return listPage({
    path: "teams", title: "Teams", one: "team", items: db.teams, params, columns: TEAM_COLUMNS, sort: 1,
    filters: [leagueFilter()],
    matches: (t, v) => !v.league || t.league === v.league,
  });
}

function arenasPage(params) {
  return listPage({
    path: "arenas", title: "Arenas", one: "arena", items: db.arenas, params, columns: ARENA_COLUMNS,
    filters: [{ name: "use", label: "Home teams", all: "Any home teams",
      options: [["one", "One home team"], ["shared", "Shared by teams"], ["none", "No home team"]] }],
    matches: (a, v) => !v.use || v.use === ["none", "one"][homeTeams(a).length] || (v.use === "shared" && homeTeams(a).length > 1),
  });
}

const facts = (pairs) => el("dl", { class: "facts" }, pairs.filter(([, v]) => v !== null && v !== undefined && v !== "")
  .map(([label, value]) => el("div", {}, el("dt", {}, label), el("dd", {}, value))));
const back = (path, label) => el("a", { class: "back", href: `#/${path}` }, label);

function playerPage(p) {
  const ratings = el("section", {}, el("h2", {}, "Ratings"));
  api(`/api/ratings/${p.id}`).then((groups) => ratings.append(groups.length
    ? el("div", { class: "ratings" }, groups.map((g) => el("div", {}, el("h3", {}, g.name), g.ratings.map((r) =>
      el("div", { class: "rating" }, el("span", {}, r.name),
        // Ratings run from 36 to 99.
        el("span", { class: "track" }, el("i", { style: { width: `${(r.value - 36) / 63 * 100}%` } })),
        el("b", {}, String(r.value)))))))
    : el("p", {}, "This player has no ratings in the roster."))).catch(showProblem);

  const team = p.team === null ? null : db.team.get(p.team);
  const others = (db.playerTeams.get(p.id) || []).map((m) => m.team).filter((id) => id !== p.team && db.team.has(id));
  return [
    back("players", "All players"),
    el("div", { class: "title" }, team && crest(team, true),
      el("div", {}, el("h1", {}, p.name), el("p", {}, `${POSITIONS[p.pos] || "Unknown position"}, #${p.jersey}, `,
        team ? link("team", team) : teamName(p))),
      p.overall !== null && el("div", { class: "overall" }, el("b", {}, String(p.overall)), el("span", {}, "Overall"))),
    facts([
      [p.pos === "G" ? "Catches" : "Shoots", p.hand === "R" ? "Right" : "Left"],
      ["Height", feet(p.height)],
      ["Weight", p.weight && `${p.weight} lb`],
      ["Born", p.born && birthday(p.born)],
      ["Birthplace", p.birthplace],
      ["Nationality", p.nation],
      ["Player ID", String(p.id)],
    ]),
    ratings,
    others.length > 0 && el("section", {}, el("h2", {}, "Also plays for"),
      table(TEAM_COLUMNS, others.map((id) => db.team.get(id)))),
  ];
}

function teamPage(t) {
  const rows = rosterOf(t).filter((m) => db.player.has(m.player)).map((m) => ({ ...db.player.get(m.player), ...m }));
  const arena = t.arena === null ? null : db.arena.get(t.arena);
  const name = { ...COLUMNS.playerName, cell: (p) => [link("player", p), p.captaincy && ` (${p.captaincy})`] };
  return [
    back("teams", "All teams"),
    el("div", { class: "title" }, crest(t, true), el("div", {}, el("h1", {}, t.name),
      el("p", {}, el("a", { href: `#/teams?league=${t.league}` }, db.league.get(t.league).name),
        arena && [", plays at ", link("arena", arena)]))),
    facts([["City", t.city], ["Abbreviation", t.abbr], ["Team ID", String(t.id)]]),
    el("section", {}, el("h2", {}, `Roster (${rows.length})`),
      table([name, COLUMNS.position, COLUMNS.overall, COLUMNS.jersey, COLUMNS.hand, COLUMNS.nation, COLUMNS.playerId], rows,
        { sort: 1, empty: "Nobody is on this team." })),
  ];
}

function arenaPage(a) {
  return [
    back("arenas", "All arenas"),
    el("div", { class: "title" }, el("div", {}, el("h1", {}, a.name), a.city && el("p", {}, a.city))),
    facts([["Capacity", number(a.capacity)], ["Average attendance", `${a.attendance}%`], ["Arena ID", String(a.id)]]),
    el("section", {}, el("h2", {}, "Home teams"),
      table(TEAM_COLUMNS.filter((c) => c.label !== "Arena"), homeTeams(a), { empty: "No team plays here." })),
  ];
}

function render() {
  const [path, query] = location.hash.replace(/^#\/?/, "").split("?");
  const [page, id] = path.split("/");
  const params = new URLSearchParams(query);
  const lists = { players: playersPage, teams: teamsPage, arenas: arenasPage };
  const details = { player: playerPage, team: teamPage, arena: arenaPage };
  let content, title;
  if (db && lists[page]) {
    content = lists[page](params);
    title = page[0].toUpperCase() + page.slice(1);
  } else if (db && details[page] && db[page].has(Number(id))) {
    const item = db[page].get(Number(id));
    markViewed(page, item.id);
    content = details[page](item);
    title = item.name;
  } else {
    content = homePage();
  }
  document.title = title ? `${title} | ${APP_NAME}` : APP_NAME;
  $("main").replaceChildren(...content.filter(Boolean));
  document.querySelectorAll(".bar nav a").forEach((a) => {
    a.hidden = !db;
    if (page && a.hash.slice(2).startsWith(page)) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}

// ── Search ─────────────────────────────────────────────────────────────────

/** Best matches first: name starts with the text, then a word does, then anywhere. */
function find(items, text, limit) {
  const words = text.split(/\s+/);
  return items.filter((item) => words.every((w) => item.key.includes(w))).map((item) => {
    const starts = item.key.startsWith(text) || item.lastKey === text;
    const word = item.key.split(" ").some((part) => part.startsWith(words[0]));
    return { item, rank: starts ? 0 : word ? 1 : 2 };
  }).sort((a, b) => a.rank - b.rank || (b.item.overall || 0) - (a.item.overall || 0) || byText(a.item.name, b.item.name))
    .slice(0, limit).map((match) => match.item);
}

let selected = -1;

function closeSearch() {
  $("results").hidden = true;
  $("q").setAttribute("aria-expanded", "false");
  $("q").removeAttribute("aria-activedescendant");
}

function select(index) {
  const options = [...$("results").querySelectorAll("a")];
  if (!options.length) return;
  selected = (index + options.length) % options.length;
  options.forEach((a, i) => a.setAttribute("aria-selected", String(i === selected)));
  options[selected].scrollIntoView({ block: "nearest" });
  $("q").setAttribute("aria-activedescendant", options[selected].id);
}

function search() {
  const text = fold($("q").value.trim());
  if (!text || !db) return closeSearch();
  const groups = [
    ["Players", "player", find(db.players, text, 6)],
    ["Teams", "team", find(db.teams, text, 4)],
    ["Arenas", "arena", find(db.arenas, text, 3)],
  ].filter(([, , items]) => items.length);
  let n = 0;
  const content = groups.flatMap(([label, kind, items]) => [
    el("div", { class: "group", role: "presentation" }, label),
    ...items.map((item) => el("a", {
      id: `match-${n++}`, href: `#/${kind}/${item.id}`, role: "option", tabindex: "-1", onclick: leaveSearch,
    }, summary(kind, item))),
  ]);
  $("results").replaceChildren(...(content.length ? content : [el("p", { class: "none" }, "No matches.")]));
  $("results").hidden = false;
  $("q").setAttribute("aria-expanded", "true");
  $("q").removeAttribute("aria-activedescendant");
  select(0);
}

function leaveSearch() {
  $("q").value = "";
  $("q").blur();
  closeSearch();
}

$("q").addEventListener("input", search);
$("q").addEventListener("focus", search);
$("q").addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    select(selected + (e.key === "ArrowDown" ? 1 : -1));
  } else if (e.key === "Enter") {
    if (!$("results").hidden) $("results").querySelectorAll("a")[selected]?.click();
  } else if (e.key === "Escape") {
    leaveSearch();
  }
});
document.addEventListener("pointerdown", (e) => { if (!$("search").contains(e.target)) closeSearch(); });
document.addEventListener("focusin", (e) => { if (!$("search").contains(e.target)) closeSearch(); });
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && db && !e.target.closest("input, select, textarea")) {
    e.preventDefault();
    $("q").focus();
  }
});

// ── Start ──────────────────────────────────────────────────────────────────

$("open").addEventListener("click", () => openRoster());
window.addEventListener("hashchange", () => {
  showProblem(null);
  render();
  window.scrollTo(0, 0);
  $("main").focus({ preventScroll: true });
});

(async () => {
  try {
    state = await api("/api/state");
    await loadRoster();
  } catch (error) {
    showProblem(error);
  }
  render();
})();
