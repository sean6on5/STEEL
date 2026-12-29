"use strict";
// The Lines tab of a team. Loaded before app.js, which has the helpers used here.

let lineGroup = 0; // which kind of lines is on screen, kept from team to team

function teamLines(t) {
  const node = el("div", { class: "page lines" });
  const groups = schema.lines;
  const spotOf = new Map(groups.flatMap((g) => g.units.flatMap((unit) => unit.slots.map((slot, i) => [slot.code, { unit, slot, i }]))));
  let team = null; // who is in each spot, and who is dressed
  let dragged = null; // { player, code }, without a code if it's from the list of players

  const change = (path, body) => inTurn(async () => {
    try {
      const answer = await api(path, body);
      setUnsaved(answer.unsaved);
      team = answer;
      showProblem(null);
    } catch (error) {
      showProblem(error);
    }
    if (node.isConnected) draw(); // a refused change goes back to what it was
  });
  const put = (spots) => change(`/api/lines/${t.id}`, { spots });
  const dress = (player, on) => change(`/api/lines/${t.id}`, { dressed: { [player]: on } });

  const name = (p) => `${p.first} ${p.last}`.trim();
  const order = Object.keys(POSITIONS);
  const everyone = () => team.players.map((id) => db.player.get(id)).filter(Boolean)
    .sort((a, b) => order.indexOf(a.pos) - order.indexOf(b.pos) || (b.overall ?? 0) - (a.overall ?? 0) || collator.compare(a.last, b.last));
  const isGoalieSpot = (code) => spotOf.get(code).unit.short === "G#";
  const fits = (player, code) => (db.player.get(player)?.pos === "G") === isGoalieSpot(code);
  const spotName = ({ unit, i }) => unit.short.replace("#", i + 1);

  /** Lets a spot or the list of players take what is dragged onto it. */
  function dropZone(target, takes, drop) {
    target.addEventListener("dragover", (e) => {
      if (!dragged || !takes()) return;
      e.preventDefault();
      target.classList.add("over");
    });
    target.addEventListener("dragleave", (e) => { if (!target.contains(e.relatedTarget)) target.classList.remove("over"); });
    target.addEventListener("drop", (e) => {
      target.classList.remove("over");
      if (!dragged || !takes()) return;
      e.preventDefault();
      drop();
    });
    return target;
  }

  const drags = (what) => ({
    draggable: "true",
    ondragstart: (e) => { dragged = what; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", ""); },
    ondragend: () => { dragged = null; },
  });

  function spot({ code, label }, unit, players) {
    const player = team.spots[code] ?? null;
    const p = db.player.get(player);
    // Being on two lines or two pairs is allowed, but it's usually a mistake.
    const twice = p && lineGroup === 0 && groups[0].units.filter((u) => u !== unit && u.slots.some((s) => team.spots[s.code] === player)).map((u) => u.name);
    const choices = players.filter((q) => fits(q.id, code));
    const option = (q) => el("option", { value: q.id },
      q === p ? name(q) : `${name(q)} (${q.pos}${q.overall === null ? "" : ` ${q.overall}`})`);
    const some = (title, list) => list.length ? el("optgroup", { label: title }, list.map(option)) : null;
    const select = el("select", { "aria-label": `${unit.name}, ${label}`, "data-code": code, title: p ? name(p) : null,
      onchange: () => put({ [code]: select.value ? Number(select.value) : null }) },
    el("option", { value: "" }, "Empty"),
    some("Dressed", choices.filter((q) => team.dressed.includes(q.id))),
    some("Scratched", choices.filter((q) => !team.dressed.includes(q.id))));
    select.value = player === null ? "" : String(player);
    const card = el("div", { class: `spot${p ? "" : " empty"}${label === "LD" ? " first" : ""}` },
      el("div", { class: "grip", ...(p ? drags({ player, code }) : {}) },
        el("strong", {}, label), p && el("span", { class: "quiet" }, `${p.pos} ${p.overall ?? ""}`)),
      select, twice?.length ? el("p", { class: "twice" }, `Also on ${twice.join(" and ").toLowerCase()}`) : null);
    return dropZone(card,
      () => dragged.code !== code && fits(dragged.player, code) && (!dragged.code || player === null || fits(player, dragged.code)),
      () => put(dragged.code ? { [code]: dragged.player, [dragged.code]: player } : { [code]: dragged.player }));
  }

  function playerList(players) {
    const spots = groupBy(Object.entries(team.spots).filter(([, player]) => player !== null), ([, player]) => player);
    const row = (p) => {
      const mine = (spots.get(p.id) || []).map(([code]) => spotName(spotOf.get(code)));
      const on = team.dressed.includes(p.id);
      const box = el("input", { type: "checkbox", "aria-label": `${name(p)} is dressed`, "data-code": `dress-${p.id}`, onchange: () => dress(p.id, box.checked) });
      box.checked = on;
      return el("tr", { class: on ? null : "scratched", ...drags({ player: p.id }) },
        el("td", {}, box), el("td", {}, name(p)), el("td", {}, p.pos), el("td", { class: "right" }, p.overall ?? ""),
        el("td", { class: "quiet" }, mine.join(" ") || (on ? "No spot" : "Scratched")));
    };
    return dropZone(el("div", { class: "line-players" }, el("table", {},
      el("thead", {}, el("tr", {}, ["Dressed", "Player", "Pos", "Ovr", "Spots"].map((label) => el("th", { scope: "col" }, label)))),
      el("tbody", {}, players.map(row)))),
    () => dragged.code, () => put({ [dragged.code]: null }));
  }

  function draw() {
    const focus = node.contains(document.activeElement) ? document.activeElement.dataset.code : null;
    const list = node.querySelector(".line-players");
    const [scroll, listScroll] = [node.scrollTop, list?.scrollTop ?? 0];
    const players = everyone();
    if (!players.length) return node.replaceChildren(el("p", { class: "quiet" }, "Nobody is on this team."));
    const goalies = team.dressed.filter((id) => db.player.get(id)?.pos === "G").length;
    const skaters = team.dressed.length - goalies;
    const empty = Object.values(team.spots).filter((player) => player === null).length;
    const usual = skaters === 18 && goalies === 2;
    node.replaceChildren(
      el("div", { class: "row-buttons" },
        el("div", { class: "switch", role: "group", "aria-label": "Lines" }, groups.map((group, i) => el("button", {
          type: "button", "aria-pressed": String(i === lineGroup), "data-code": `group-${i}`, onclick: () => { lineGroup = i; draw(); },
        }, group.name))),
        el("button", { type: "button", disabled: !empty, onclick: () => change(`/api/lines/${t.id}/fill`, {}) }, "Fill empty spots"),
        el("button", { type: "button", onclick: autoLines }, "Auto lines…")),
      el("p", { class: usual && !empty ? "quiet" : "warn" },
        `${skaters} skaters and ${goalies} goalies dressed${usual ? "" : ". The game's own teams dress 18 and 2"}. `
        + (empty ? `${empty} empty ${empty === 1 ? "spot" : "spots"} in all lines.` : "No empty spots.")),
      el("div", { class: "line-board" },
        el("div", { class: "units" }, groups[lineGroup].units.map((unit) => el("section", {},
          el("h3", {}, unit.name), el("div", { class: "spots" }, unit.slots.map((slot) => spot(slot, unit, players)))))),
        el("div", {}, el("p", { class: "quiet" }, "Drag a player to a spot, or one spot onto another to swap them."), playerList(players))));
    node.scrollTop = scroll;
    node.querySelector(".line-players").scrollTop = listScroll;
    if (focus) node.querySelector(`[data-code="${focus}"]`)?.focus({ preventScroll: true });
  }

  async function autoLines() {
    const go = await dialog(`Make new lines for ${t.name}?`,
      el("p", {}, "This replaces every line, and who is dressed, with the best players by estimated overall and position."),
      [{ label: "Make new lines", main: true, give: () => true }]);
    if (go) change(`/api/lines/${t.id}/fill`, { startOver: true });
  }

  // Wait for changes that are still being made, such as to another team.
  inTurn(() => api(`/api/lines/${t.id}`)).then((answer) => { team = answer; if (node.isConnected) draw(); }).catch(showProblem);
  return node;
}
