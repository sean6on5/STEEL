"use strict";

// ── Transactions ───────────────────────────────────────────────────────────
// Two teams side by side, or a team and the free agents. Checked players go to the other side.

const FREE = "free"; // the choice for free agency in the team lists

/** What is on each side, kept until a roster is opened. */
let deal = null;
const newDeal = () => ({ sides: [{ team: null, checked: new Set(), q: "" }, { team: FREE, checked: new Set(), q: "" }], state: null });

const plural = (n, what) => `${number(n)} ${what}${n === 1 ? "" : "s"}`;
const sideName = (team) => team === FREE ? "Free agency" : db.team.get(team).name;

function transactionsPage(node) {
  const mine = deal ||= newDeal();
  const draw = () => { if (deal === mine && current === "transactions") node.replaceChildren(...dealPage(mine)); };
  node.replaceChildren();
  // Lines, imports and other tabs can change who is where.
  queue.then(() => api("/api/transactions")).then((state) => { mine.state = state; draw(); }).catch(showProblem);
}

/** The players on one side, by their number and letter there. */
function playersOn(side, state) {
  if (side.team === FREE) {
    return state.freeAgents.map((id) => db.player.get(id)).filter(Boolean).map((p) => ({ key: String(p.id), item: p, jersey: p.jersey }));
  }
  return (db.roster.get(side.team) || []).filter((m) => db.player.has(m.player))
    .map((m) => ({ key: String(m.player), item: db.player.get(m.player), jersey: m.jersey, captaincy: m.captaincy }));
}

function dealPage(mine) {
  const { sides, state } = mine;
  const clubs = new Set(state.clubs);
  const leagues = db.leagues.map((l) => [l.name, db.teams.filter((t) => t.league === l.id && clubs.has(t.id))
    .sort((a, b) => collator.compare(a.name, b.name))]).filter(([, teams]) => teams.length);
  sides[0].team ??= (views.teams?.row && clubs.has(views.teams.row.item.id) ? views.teams.row.item : leagues[0]?.[1][0])?.id ?? FREE;

  const footer = el("div", { class: "deal-footer" });
  const changed = () => footer.replaceChildren(...dealFooter(mine));

  const pane = (side, i) => {
    const rows = playersOn(side, state);
    const there = new Set(rows.map((r) => r.item.id));
    side.checked = new Set([...side.checked].filter((id) => there.has(id)));
    const toggle = (row) => {
      if (!side.checked.delete(row.item.id)) side.checked.add(row.item.id);
      list.draw();
      changed();
    };
    const list = new List([
      { label: "", width: "32px", value: (r) => side.checked.has(r.item.id) ? 0 : 1, node: (r) => {
        const box = el("input", { type: "checkbox", tabindex: "-1", "aria-label": `Move ${nameOf(r.item)}`, onclick: () => toggle(r), ondblclick: (e) => e.stopPropagation() });
        box.checked = side.checked.has(r.item.id);
        return box;
      } },
      { label: "#", width: "44px", right: true, value: (r) => r.jersey },
      { label: "Player", value: (r) => r.item.last, text: (r) => nameOf(r.item) + (r.captaincy ? ` (${r.captaincy})` : "") },
      { label: "Pos", width: "52px", value: (r) => Object.keys(POSITIONS).indexOf(r.item.pos), text: (r) => r.item.pos },
      { label: "Est. Ovr", width: "84px", right: true, value: (r) => r.item.overall },
    ], { label: `${sideName(side.team)} players`, sort: 4, onOpen: toggle });
    list.descending = true;
    list.none.textContent = side.team === FREE ? "No free agents here." : "Nobody is on this team.";
    list.scroller.addEventListener("keydown", (e) => {
      const row = e.key === " " && e.target === list.scroller && list.rows.find((r) => r.key === list.selected);
      if (row) { e.preventDefault(); toggle(row); }
    });
    const show = () => {
      const words = fold(side.q).split(/\s+/).filter(Boolean);
      list.setRows(rows.filter((r) => words.every((w) => r.item.key.includes(w))));
    };
    const choose = el("select", { "aria-label": i ? "Second team" : "First team", onchange: (e) => {
      const team = e.target.value === FREE ? FREE : Number(e.target.value);
      // Choosing the other side's team swaps the two, so nobody is traded to their own team.
      const other = sides[1 - i];
      if (team === other.team) [sides[0], sides[1]] = [sides[1], sides[0]];
      else Object.assign(side, { team, checked: new Set(), q: "" });
      $("transactions").replaceChildren(...dealPage(mine));
      $("transactions").querySelectorAll(".deal-side select")[i].focus();
    } }, el("option", { value: FREE }, "Free agents"),
      leagues.map(([name, teams]) => el("optgroup", { label: name }, teams.map((t) => el("option", { value: t.id }, t.name)))));
    choose.value = side.team;
    const search = el("input", { type: "search", placeholder: "Search", "aria-label": `Search ${sideName(side.team)}`,
      oninput: (e) => { side.q = e.target.value; list.scroller.scrollTop = 0; show(); } });
    search.value = side.q;
    show();
    return el("section", { class: "deal-side", "aria-label": sideName(side.team) }, el("div", { class: "filters" }, choose, search), list.node);
  };
  changed();
  return [el("div", { class: "deal-sides" }, sides.map(pane)), footer];
}

/** The moves the checked players make. */
const movesOf = ({ sides }) => sides.flatMap((side, i) => [...side.checked].map((player) => ({
  player, from: side.team === FREE ? null : side.team, to: sides[1 - i].team === FREE ? null : sides[1 - i].team })));

function dealFooter(mine) {
  const { sides, state } = mine;
  const moves = movesOf(mine);
  const names = (side) => [...side.checked].map((id) => nameOf(db.player.get(id))).join(", ");
  const [left, right] = sides;
  const label = !moves.length ? "Make trade"
    : moves.every((m) => m.to === null) ? `Release ${plural(moves.length, "player")}`
    : moves.every((m) => m.from === null) ? `Sign ${plural(moves.length, "player")}`
    : moves.some((m) => m.from === null) ? "Sign and release" : "Make trade";

  const summary = sides.map((side, i) => {
    const from = sides[1 - i];
    if (side.team === FREE) return from.checked.size ? el("p", {}, el("b", {}, "Released: "), names(from)) : null;
    const now = playersOn(side, state);
    const goalies = (rows) => rows.filter((p) => p.pos === "G").length;
    const after = [...now.map((r) => r.item).filter((p) => !side.checked.has(p.id)), ...[...from.checked].map((id) => db.player.get(id))];
    const short = moves.length && (after.length < 20 || goalies(after) < 2);
    return [
      el("p", {}, el("b", {}, `${sideName(side.team)} get: `), names(from) || "Nobody",
        el("span", { class: "quiet" }, ` (${now.length === after.length ? plural(now.length, "player") : `${now.length} players now, ${after.length} after`})`)),
      short ? el("p", { class: "warn" }, `This leaves ${sideName(side.team)} with ${plural(after.length, "player")} and ${plural(goalies(after), "goalie")}. `
        + "A team dresses 18 skaters and 2 goalies.") : null,
    ];
  });

  // The free agents side needs no choosing for a release while two teams are on screen.
  const release = left.team !== FREE && right.team !== FREE && moves.length
    ? el("button", { type: "button", onclick: () => transact(mine, "", { moves: moves.map((m) => ({ ...m, to: null })) }) }, `Release ${plural(moves.length, "player")} instead`) : null;
  return [
    el("div", { class: "deal-now" }, moves.length ? summary.flat() : el("p", { class: "quiet" }, "Check the players to move. They go to the team on the other side."),
      el("div", { class: "row-buttons" },
        el("button", { type: "button", class: "main", disabled: !moves.length, onclick: () => transact(mine, "", { moves }) }, label),
        release,
        moves.length ? el("button", { type: "button", onclick: () => { sides.forEach((s) => s.checked.clear()); $("transactions").replaceChildren(...dealPage(mine)); } }, "Uncheck all") : null)),
    el("section", { class: "deal-log", "aria-label": "Moves since you opened this roster" },
      el("div", { class: "row-buttons" }, el("h3", {}, "Moves since you opened this roster"),
        state.log.length ? el("button", { type: "button", onclick: () => transact(mine, "/undo", {}) }, "Undo last") : null),
      state.log.length ? el("ul", {}, state.log.map(({ moves: made, notes }) => el("li", {}, describe(made),
        notes.map((text) => el("div", { class: "quiet" }, text))))) : el("p", { class: "quiet" }, "None yet.")),
  ];
}

/** "Boston Bruins get Wayne Gretzky. Edmonton Oilers get Ray Bourque." */
function describe(moves) {
  return [...groupBy(moves, (m) => m.to)].map(([to, group]) => {
    const names = new Intl.ListFormat("en").format(group.map((m) => m.name));
    if (to !== null) return `${db.team.get(to).name} get ${names}${group.every((m) => m.from === null) ? " from free agency" : ""}.`;
    return `${[...new Set(group.map((m) => db.team.get(m.from).name))].join(" and ")} release ${names}.`;
  }).join(" ");
}

function transact(mine, path, body) {
  return inTurn(async () => {
    try {
      const answer = await api(`/api/transactions${path}`, body);
      mine.state = answer;
      mine.sides.forEach((side) => side.checked.clear());
      setUnsaved(answer.unsaved);
      showProblem(null);
      await refreshLists();
      if (current === "transactions") {
        $("transactions").replaceChildren(...dealPage(mine));
        note(path ? "Undone." : describe(answer.log[0].moves));
      }
    } catch (error) { showProblem(error); }
  });
}

/** Gets everybody's teams again, and leaves the other sections as they were. */
async function refreshLists() {
  db = prepare(await api("/api/index"));
  sheet = null;
  for (const [name, view] of Object.entries(views)) {
    const [old, top] = [view.row, view.list.scroller.scrollTop];
    applyFilters(name);
    const row = old && (view.list.rows.find((r) => r.key === old.key) || view.list.rows.find((r) => r.item.id === old.item.id));
    if (row) { view.row = row; view.list.selected = row.key; }
    view.list.scroller.scrollTop = top;
    view.list.draw();
  }
}
