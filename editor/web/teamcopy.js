"use strict";
// Copies the look of another team: its logos, jerseys, colors and arena. Also copies one arena to another. Loaded before app.js, which has the helpers used here.

/** The team to copy from. Those with a word of this team's name, such as its other seasons, come first. */
async function chooseLook(t) {
  const words = (team) => fold(team.name).split(/\s+/).filter((w) => w.length > 2 && !/^\W?\d/.test(w));
  const mine = new Set(words(t));
  const near = (team) => words(team).filter((w) => mine.has(w)).length;
  const teams = db.teams.filter((team) => team.id !== t.id).sort((a, b) => near(b) - near(a) || collator.compare(a.name, b.name));
  return chooseSource("team", `Copy the look of which team to ${t.name}?`, teams.map((team) => ({ item: team, key: team.key, about: team.abbr })));
}

/** One of the `rows`, which are { item, key: what the search looks in, about }, or null. `one` is "team" or "arena". */
function chooseSource(one, title, rows) {
  return new Promise((resolve) => {
    let chosen = null;
    const search = el("input", { type: "search", placeholder: `Search ${one}s`, "aria-label": `Search ${one}s`, oninput: () => draw() });
    const results = el("div", { class: "results look-teams" });
    const node = el("dialog", { "aria-label": `Choose ${one === "arena" ? "an" : "a"} ${one} to copy from`, onclose: () => { node.remove(); resolve(chosen); } },
      el("h2", {}, title), search, results,
      el("div", { class: "buttons" }, el("button", { type: "button", onclick: () => node.close() }, "Cancel")));
    const draw = () => {
      const wanted = fold(search.value).split(/\s+/).filter(Boolean);
      const found = rows.filter((row) => wanted.every((w) => row.key.includes(w)));
      results.replaceChildren(...found.map((row) => el("button", { type: "button", onclick: () => { chosen = row.item; node.close(); } }, row.item.name, " ", el("span", { class: "quiet" }, row.about))));
      if (!found.length) results.append(el("p", {}, `No ${one} matches.`));
    };
    draw();
    document.body.append(node);
    node.showModal();
  });
}

async function copyLook(page, t) {
  const from = await chooseLook(t);
  if (!from) return;
  const picked = await pickParts(from, t, (keep) => api(`/api/team/${t.id}/look/${from.id}?keep=${keep ? 1 : 0}`));
  if (!picked) return;
  note("Copying…");
  const answer = await sendTeam(page, "/look", { from: from.id, keep: picked.keep, items: picked.items }, true);
  if (!answer) return note("");
  pictureRound++;
  arenaRound++;
  try { schema = await api("/api/schema"); } catch (error) { showProblem(error); } // there can be new pictures
  if (teamSheet === page) page.build();
  noteCopied(from, answer.copied);
}

/** Copies another arena to this one. `done` gets the answer. */
async function copyArena(a, done) {
  const rows = db.arenas.filter((arena) => arena.id !== a.id).sort((x, y) => collator.compare(x.name, y.name)).map((arena) => {
    const teams = (db.arenaTeams.get(arena.id) || []).map((team) => team.name);
    const about = [arena.city, teams.slice(0, 2).join(", ") + (teams.length > 2 ? ` and ${teams.length - 2} more` : "")].filter(Boolean).join(" · ");
    return { item: arena, key: fold([arena.name, arena.city, ...teams].join(" ")), about };
  });
  const from = await chooseSource("arena", `Copy which arena to ${a.name}?`, rows);
  if (!from) return;
  const teams = (db.arenaTeams.get(a.id) || []).map((team) => team.name);
  const hints = [teams.length > 1 ? `${teams.length} teams play at ${a.name}, and all of them would see the change.` : "",
    "The name, city, capacity and attendance stay. The center ice logo, banner, tunnel and spotlight go by the home team, so they stay too. Copy the look of another team, on Team Data, brings those."];
  const picked = await pickParts(from, a, () => api(`/api/arena/${a.id}/look/${from.id}`), hints);
  if (!picked) return;
  note("Copying…");
  const answer = await inTurn(async () => {
    try { return await api(`/api/arena/${a.id}/look`, { from: from.id, items: picked.items }); } catch (error) { showProblem(error); return null; }
  });
  if (!answer) return note("");
  showProblem(null);
  arenaRound++;
  done(answer);
  noteCopied(from, answer.copied);
}

function noteCopied(from, { files, replaced, notes }) {
  note([`Copied from ${from.name}.`, files ? `${number(files)} ${files === 1 ? "file" : "files"} went into your mod folder${replaced ? `, ${number(replaced)} in place of old ones` : ""}.` : "",
    "Save to keep the changes to the roster.", ...notes].filter(Boolean).join(" "));
}

/** What to copy to `t`: { items: keys, keep: whether its own jerseys are kept }, or null. `load` gets what there is. */
async function pickParts(from, t, load, hints = []) {
  let plan;
  try { plan = await load(false); } catch (error) { showProblem(error); return null; }

  const ticks = new Map(); // by key, what the person ticked. It's kept when the list is made again.
  const inside = el("div", { class: "look" });
  const go = el("button", { type: "button" });
  const items = () => plan.groups.flatMap((group) => group.items).filter((item) => item.ready);
  const on = (item) => ticks.get(item.key) ?? item.on;
  const count = () => { go.disabled = !items().some(on); };
  const row = (item) => {
    const box = el("input", { type: "checkbox", disabled: !item.ready, onchange: () => {
      ticks.set(item.key, box.checked);
      // What belongs with a building is ticked with it, and can be unticked after.
      if (box.checked) items().filter((other) => other.with === item.key).forEach((other) => ticks.set(other.key, true));
      draw();
    } });
    box.checked = item.ready && on(item);
    box.dataset.key = item.key;
    return el("label", { class: "look-item" }, box, item.jersey && el("span", { class: "gear-jersey" }, pictureOf("jersey", item.jersey) || ""),
      el("span", {}, item.title, item.about && el("span", { class: "quiet" }, item.about)));
  };
  const group = (one) => {
    const ready = one.items.filter((item) => item.ready);
    const all = ready.length > 0 && ready.every(on);
    return el("fieldset", {}, el("legend", {}, one.title), one.note && el("p", { class: "hint" }, one.note),
      ready.length > 1 && el("button", { type: "button", class: "link", "data-key": `all:${one.title}`, onclick: () => { ready.forEach((item) => ticks.set(item.key, !all)); draw(); } }, all ? "Untick all" : "Tick all"),
      one.title === "Jerseys" && keepRow, one.items.map(row));
  };
  const keep = el("input", { type: "checkbox", onchange: async () => {
    try { plan = await load(keep.checked); draw(); } catch (error) { showProblem(error); }
  } });
  const keepRow = el("label", { class: "check" }, keep, `Keep all jerseys ${t.name} has now, and add these as new ones`);
  const draw = () => {
    const focus = inside.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    inside.replaceChildren(...plan.groups.map(group));
    if (focus) [...inside.querySelectorAll("[data-key]")].find((one) => one.dataset.key === focus)?.focus({ preventScroll: true });
    count();
  };
  draw();
  const body = el("div", { class: "look-body" }, hints.filter(Boolean).map((hint) => el("p", { class: "hint" }, hint)), inside,
    el("p", { class: "hint" }, "Files go into your mod folder right away. The first time one is replaced, the old one is kept as a .bak file. Everything else is saved with the roster."));
  const chosen = await dialog(`Copy from ${from.name} to ${t.name}`, body,
    [{ label: "Copy", main: true, node: go, give: () => items().filter(on).map((item) => item.key) }], { wide: true });
  return chosen?.length ? { items: chosen, keep: keep.checked } : null;
}
