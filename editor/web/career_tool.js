"use strict";

// ── Career Stat Update Tool ────────────────────────────────────────────────

/** Matches chosen by hand and matches already used, by player ID. Kept until a roster is opened.
 * null as a match leaves the player as they are. */
let handPicked = { picks: new Map(), done: new Map() };

const NO_TEAM = "none"; // among the checked teams

const WHY = {
  "": () => "",
  several: (m) => `${m.count} people have this name`,
  similar: () => "Spelled differently",
  birthday: () => "Different birthday",
  none: () => "Nobody has this name",
};
const GROUPS = {
  check: { label: "To check", has: (r) => !r.item.same && !r.item.notNhl && (r.item.why || r.item.otherName) },
  matched: { label: "Matched", has: (r) => !r.item.same && !r.item.notNhl && !r.item.why && !r.item.otherName },
  same: { label: "Already up to date", has: (r) => r.item.same },
  notNhl: { label: "No NHL games", has: (r) => r.item.notNhl },
};

/** Picks a file with career stats if there is none yet. Returns whether there is one. */
async function needCareerFile() {
  const now = await api("/api/career-tool/file");
  if (now.file) return true;
  const path = await dialog("Choose the career stats file", el("p", {},
    "The game keeps career stats in nhlng.db, not in the roster. Choose the one that goes with this roster."), [
    ...(now.suggestion ? [{ label: `Use ${now.suggestion.name} from ${now.suggestion.folder}`, main: true, give: () => now.suggestion.path }] : []),
    { label: "Choose nhlng.db…", main: !now.suggestion, give: () => "" }]);
  if (path === null) return false;
  return (await api("/api/career-file", path ? { path } : {})).chosen;
}

/** Deletes the career stats of some players, after asking. Returns whether it did. */
async function clearCareers(players) {
  const many = players.length > 1;
  const who = many ? `${number(players.length)} players` : nameOf(players[0]);
  if (!await dialog("Clear career stats?", el("p", {}, `This deletes all regular season and playoff stats of ${who}. Nothing changes in the file until you save.`),
    [{ label: many ? `Clear ${number(players.length)} players` : "Clear", main: true, give: () => true }])) return false;
  let cleared = false;
  await inTurn(async () => {
    try {
      const answer = await api("/api/career-tool/clear", { players: players.map((p) => p.id) });
      players.forEach((p) => handPicked.done.delete(p.id));
      setUnsaved(answer.unsaved);
      showProblem(null);
      note(`Cleared the career stats of ${who}.`);
      cleared = true;
    } catch (error) { showProblem(error); }
  });
  return cleared;
}

async function careerTool() {
  try {
    await queue;
    showProblem(null);
    if (!await needCareerFile()) return;
  } catch (error) { return showProblem(error); }
  const { picks, done } = handPicked;

  let everyone = new Map(); // player ID to what the server found
  let stored = null;
  const teams = new Set(); // the teams that are checked
  let shown = [];
  let group = "check";
  let chosen = null; // the row whose match is being looked at

  const personOf = (item) => picks.has(item.player) ? picks.get(item.player) : item.person;
  const changes = (item) => {
    const person = personOf(item);
    return Boolean(person) && !(item.same && person.id === item.person.id) && done.get(item.player) !== person.id;
  };

  // ── Leagues and teams ──
  const withTeams = db.leagues.filter((league) => db.teams.some((t) => t.league === league.id));
  const tree = el("ul", { class: "tree", "aria-label": "Leagues and teams" }, withTeams.map((league) => {
    const own = db.teams.filter((t) => t.league === league.id);
    const all = el("input", { type: "checkbox", onchange: () => {
      boxes.forEach((box) => { box.checked = all.checked; });
      own.forEach((t) => teams[all.checked ? "add" : "delete"](t.id));
      refresh();
    } });
    const boxes = own.map((t) => el("input", { type: "checkbox", onchange: (e) => {
      teams[e.target.checked ? "add" : "delete"](t.id);
      const checked = boxes.filter((box) => box.checked).length;
      all.checked = checked === boxes.length;
      all.indeterminate = checked > 0 && !all.checked;
      refresh();
    } }));
    const list = el("ul", { hidden: true }, own.map((t, i) => el("li", {}, el("label", { class: "check" }, boxes[i], t.name))));
    const open = el("button", { type: "button", class: "open", "aria-expanded": "false", "aria-label": `Teams in ${league.name}`, onclick: () => {
      list.hidden = !list.hidden;
      open.textContent = list.hidden ? "▸" : "▾";
      open.setAttribute("aria-expanded", String(!list.hidden));
    } }, "▸");
    return el("li", {}, open, el("label", { class: "check" }, all, `${league.name} (${own.length})`), list);
  }), el("li", {}, el("span"), el("label", { class: "check" }, el("input", { type: "checkbox", onchange: (e) => {
    teams[e.target.checked ? "add" : "delete"](NO_TEAM);
    refresh();
  } }), "Players on no team")));

  // ── Players ──
  const list = new List([
    { label: "Player", value: (r) => r.player.last, text: (r) => nameOf(r.player) },
    { label: "Pos", width: "48px", value: (r) => r.player.pos },
    { label: "Born", width: "92px", value: (r) => r.player.born, text: (r) => r.player.born && birthday(r.player.born) },
    { label: "Team", width: "60px", value: (r) => r.team },
    { label: "FHM player", value: (r) => personOf(r.item)?.last, text: (r) => {
      const person = personOf(r.item);
      return person ? `${nameOf(person)}, ${person.from}-${person.to}, ${number(person.gp)} GP` : "None";
    } },
    { label: "Note", width: "190px", value: (r) => picks.has(r.item.player) ? (personOf(r.item) ? "Your match" : "Leave as is")
      : r.item.notNhl ? "Only played in the AHL" : r.item.otherName ? `${r.item.otherName} in nhlng.db` : WHY[r.item.why](r.item) },
  ], { label: "Players on the teams you checked", onSelect: (r) => look(r) });
  const search = el("input", { type: "search", placeholder: "Search these players", "aria-label": "Search these players", oninput: () => draw() });
  const switcher = el("div", { class: "switch", role: "group" });

  const draw = () => {
    const words = fold(search.value).split(/\s+/).filter(Boolean);
    const rows = shown.filter((r) => GROUPS[group].has(r) && words.every((w) => r.player.key.includes(w)));
    list.none.textContent = !teams.size ? "Check a league or a team." : "No players here.";
    list.setRows(rows);
    switcher.replaceChildren(...Object.entries(GROUPS).map(([key, { label, has }]) => el("button", {
      type: "button", "aria-pressed": String(key === group), onclick: () => { group = key; list.scroller.scrollTop = 0; draw(); },
    }, `${label} (${number(shown.filter(has).length)})`)));
    if (!rows.includes(chosen)) look(null);
    count();
  };
  const refresh = () => {
    const teamOf = new Map();
    for (const m of db.memberships) if (teams.has(m.team) && !teamOf.has(m.player)) teamOf.set(m.player, db.team.get(m.team).abbr);
    if (teams.has(NO_TEAM)) {
      const placed = new Set(db.memberships.filter((m) => db.team.has(m.team)).map((m) => m.player));
      for (const p of db.players) if (!placed.has(p.id)) teamOf.set(p.id, "");
    }
    shown = [...teamOf].filter(([id]) => everyone.has(id) && db.player.has(id))
      .map(([id, team]) => ({ key: String(id), item: everyone.get(id), player: db.player.get(id), team }));
    draw();
  };

  // ── The match of one player ──
  const title = el("span");
  const leave = el("button", { type: "button", onclick: () => choose(null) }, "Leave this player as is");
  const query = el("input", { type: "search", placeholder: "Search everyone with NHL games in the FHM data", "aria-label": "Search the FHM data" });
  const candidates = new List([
    { label: "Likely matches", width: "200px", value: (r) => r.order, text: (r) => r.item.why },
    { label: "Name", value: (r) => r.item.last, text: (r) => nameOf(r.item) },
    { label: "Born", width: "92px", value: (r) => r.item.born, text: (r) => r.item.born && birthday(r.item.born) },
    { label: "Years", width: "92px", value: (r) => r.item.from, text: (r) => `${r.item.from}-${r.item.to}` },
    { label: "GP", width: "60px", right: true, value: (r) => r.item.gp },
  ], { label: "People in the FHM data", onSelect: (r) => choose(r.item) });
  candidates.node.classList.add("candidates");
  const matcher = el("div", { class: "row-buttons", hidden: true }, title, query, leave);

  const choose = (person) => {
    if (!chosen) return;
    picks.set(chosen.item.player, person);
    if (!person) { candidates.selected = null; candidates.draw(); }
    list.draw();
    count();
  };
  const look = (row) => {
    chosen = row;
    matcher.hidden = candidates.node.hidden = !row;
    if (!row) { list.selected = null; return list.draw(); }
    title.textContent = `Match for ${nameOf(row.player)}:`;
    query.value = "";
    find();
  };
  const find = async () => {
    const [row, words] = [chosen, query.value];
    try {
      const people = await api(`/api/fhm/suggest/${row.player.id}?q=${encodeURIComponent(words)}`);
      if (row !== chosen || words !== query.value) return;
      candidates.none.textContent = "Nobody similar. Search for someone else.";
      candidates.selected = String(personOf(row.item)?.id ?? "");
      candidates.scroller.scrollTop = 0;
      candidates.setRows(people.map((item, order) => ({ key: String(item.id), order, item })));
    } catch (error) { status.hidden = false; status.textContent = error.message; }
  };
  let timer;
  query.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => chosen && find(), 200); });
  look(null);

  // ── The whole update ──
  const status = el("p", { role: "status" });
  const summary = el("p");
  const clear = el("button", { type: "button", disabled: true, onclick: async () => {
    if (!await clearCareers(shown.filter((r) => r.item.stored).map((r) => r.player))) return;
    showDetail();
    await match();
  } });
  const go = el("button", { type: "button", disabled: true });
  const count = () => {
    // Players who only played in the AHL aren't missing a match, they have nothing to copy.
    const ready = shown.filter((r) => changes(r.item)).length;
    const left = shown.filter((r) => !personOf(r.item) && !(r.item.notNhl && !picks.has(r.item.player))).length;
    const stored = shown.filter((r) => r.item.stored).length;
    go.disabled = !ready;
    clear.disabled = !stored;
    clear.textContent = `Clear stats of ${number(stored)} player${stored === 1 ? "" : "s"}…`;
    summary.textContent = !shown.length ? "" : `${number(ready)} player${ready === 1 ? "" : "s"} will get their NHL seasons in place of their old career stats.${
      left ? ` ${number(left)} without a match stay${left === 1 ? "s" : ""} as is.` : ""}`;
  };
  const body = el("div", { class: "tool-body", hidden: true },
    el("div", {}, tree),
    el("div", {}, el("div", { class: "row-buttons" }, switcher, search), list.node, matcher, candidates.node));

  const match = async () => {
    try {
      status.hidden = false;
      status.textContent = "Matching your players…";
      const found = await api("/api/career-tool");
      everyone = new Map(found.players.map((p) => [p.player, p]));
      stored = found.stored;
      status.hidden = true;
      body.hidden = false;
      refresh();
    } catch (error) { status.hidden = false; status.textContent = error.message; }
  };
  whenFhmReady(status, match);

  const wanted = await dialog("Career Stat Update Tool", el("div", { class: "import tool-frame" }, status, body, el("div", { class: "row-buttons" }, clear, summary)),
    [{ label: "Update career stats", main: true, node: go, give: () =>
      Object.fromEntries(shown.filter((r) => changes(r.item)).map((r) => [r.item.player, personOf(r.item).id])) }], { wide: true, tool: true });
  if (!wanted) return;
  let answer = null;
  await inTurn(async () => {
    try {
      note("Updating career stats…");
      answer = await api("/api/career-tool", { picks: wanted });
      for (const [player, person] of Object.entries(wanted)) if (picks.has(Number(player))) done.set(Number(player), person);
      setUnsaved(answer.unsaved);
      showProblem(null);
      showDetail();
      note(`Updated the career stats of ${number(answer.updated)} player${answer.updated === 1 ? "" : "s"}.`);
    } catch (error) { showStatus(); showProblem(error); }
  });
  if (answer) await afterUpdate(answer, stored);
}

/** Says what the game may not take, if anything. */
async function afterUpdate({ updated, notes, stored }, before) {
  const grown = Object.keys(stored).filter((key) => stored[key].room > before[key].room);
  if (!notes.length && !grown.length) return;
  await dialog(`Updated ${number(updated)} player${updated === 1 ? "" : "s"}`, el("div", { class: "import" },
    grown.length ? el("p", { class: "warn" }, "This is more than nhlng.db had room for, so the file will get bigger when you save: ",
      grown.map((key) => `${number(stored[key].now)} ${key} rows, up from room for ${number(before[key].room)}`).join("; "),
      ". Try it in the game before you go on.") : null,
    notes.length ? el("p", {}, `${number(notes.length)} number${notes.length === 1 ? " was" : "s were"} too big for the game:`) : null,
    notes.length ? el("ul", { class: "notes" }, notes.map((text) => el("li", {}, text))) : null),
  [{ label: "OK", main: true, give: () => true }], { wide: true, only: true });
}

$("career-tool").addEventListener("click", careerTool);
