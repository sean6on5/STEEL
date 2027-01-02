"use strict";

// The Settings page: how FHM ratings become the game's, and what the FHM import starts with.
// Every change is kept as soon as it's made.

const ROLES = { skater: "Skaters", goalie: "Goalies" };
const SCALE = { middle: "15 becomes", below: "Each point below", above: "Each point above" };
/** What is being looked at, kept while the page is closed. */
const looking = { role: "skater", person: null, year: null };

const settingsOpen = () => !$("settings").hidden;

async function openSettings() {
  document.activeElement?.blur();
  await queue;
  let prefs;
  try { prefs = await api("/api/settings"); } catch (error) { return showProblem(error); }
  showProblem(null);
  $("start").hidden = $("editor").hidden = true;
  $("settings").hidden = false;
  note("");
  $("settings").replaceChildren(settingsPage(prefs));
}

function closeSettings() {
  document.activeElement?.blur();
  $("settings").hidden = true;
  $("settings").replaceChildren();
  $("start").hidden = Boolean(db);
  $("editor").hidden = !db;
  if (db) showSection(current);
}

$("settings-button").addEventListener("click", () => (settingsOpen() ? closeSettings() : openSettings()));

function settingsPage(prefs) {
  let tried = null;   // someone's ratings with the formula
  let asked = 0;
  let rows = [];      // what shows the newest numbers in each row
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const table = el("div", { class: "table-scroll" });
  const roles = el("div", { class: "switch" });
  const resetAll = el("button", { type: "button", onclick: () => startOver() }, "Put the original formula back…");

  /** Sends what `change` does to a copy of the formula. `undo` runs if that is refused. */
  const send = (change, undo) => inTurn(async () => {
    const formula = structuredClone(prefs.formula);
    change(formula);
    try {
      prefs = await api("/api/settings", { formula });
      showProblem(null);
    } catch (error) {
      showProblem(error);
      return undo?.();
    }
    drawWhose();
    show();
    await tryAgain();
  });

  // ── Whose formula it is ──────────────────────────────────────────────────

  const title = el("h2");
  const whose = el("p", { class: "quiet" });
  const copyFrom = el("button", { type: "button", onclick: () => copyFormula() }, "Copy a formula…");
  function drawWhose() {
    const { project, copies } = prefs;
    title.textContent = project ? `Rating formula of ${project.name}` : "Shared rating formula";
    whose.textContent = !project ? "Projects use this one until you change theirs. Open a project to give it a formula of its own."
      : project.own ? "This project has its own formula. Changes here leave your other projects alone."
      : "This project still uses the shared formula. Change something here and it gets its own, which leaves your other projects alone.";
    copyFrom.hidden = !copies.length || (copies.length === 1 && !copies[0].id && !project.own); // it's the same one
  }

  const copyFormula = async () => {
    const from = el("select", { "aria-label": "Copy from" }, prefs.copies.map((p) => el("option", { value: p.id }, p.name)));
    const chosen = await dialog("Copy a formula", el("div", { class: "import" }, from,
      el("p", {}, `It replaces ${prefs.project ? `the formula of ${prefs.project.name}` : "the shared formula"}, for skaters and goalies. Later changes to one don't change the other.`)),
    [{ label: "Copy", main: true, give: () => from.value }]);
    if (chosen === null) return;
    await inTurn(async () => {
      try {
        prefs = await api("/api/settings", { copy: chosen });
        showProblem(null);
      } catch (error) { return showProblem(error); }
      drawWhose();
      drawScale();
      drawTable();
      await tryAgain();
    });
  };

  const startOver = async () => {
    const sure = await dialog("Put the original formula back?", el("p", {}, `Every change you made to ${prefs.project ? `the formula of ${prefs.project.name}` : "the shared formula"} is lost, for skaters and goalies. Players you have imported stay as they are.`),
      [{ label: "Put it back", main: true, give: () => true }]);
    if (!sure) return;
    await send((formula) => Object.assign(formula, structuredClone(prefs.original)));
    drawScale();
    drawTable();
  };

  /** A box for a number. `take` gets it, or null if it's left empty and may be. */
  const numberBox = (label, value, [min, max], take, { empty = false } = {}) => {
    const input = el("input", { type: "number", min, max, step: "any", "aria-label": label, required: !empty,
      onchange: () => {
        if (!input.validity.valid) return showProblem(new Error(`${label}: use a number from ${min} to ${max}.`));
        take(input.value === "" ? null : input.valueAsNumber);
      } });
    input.value = value ?? "";
    return input;
  };

  // ── The usual scale ──────────────────────────────────────────────────────

  const LIMITS = { middle: [36, 99], below: [0, 20], above: [0, 20] };
  const scale = el("div", { class: "row-buttons settings-scale" });
  const drawScale = () => scale.replaceChildren(...[["middle", "An FHM 15 becomes"], ["below", "Each point below 15 takes off"], ["above", "Each point above 15 adds"]]
    .map(([name, label]) => el("label", {}, label,
      numberBox(label, prefs.formula[name], LIMITS[name], (value) => send((f) => { f[name] = value; }, drawScale)))));

  // ── Each rating ──────────────────────────────────────────────────────────

  const original = (code) => prefs.original[looking.role][code];
  const rule = (code) => prefs.formula[looking.role][code];

  function ratingRow([code, name]) {
    const role = looking.role;
    const row = el("tr");
    const draw = (focus) => {
      const now = rule(code);
      const put = (change, undo = () => draw()) => send((f) => change(f[role], f[role][code]), undo);
      const option = ([value, label]) => el("option", { value }, label);
      const change = async (source) => {
        await put((all, old) => {
          if (source === "fixed") all[code] = { fixed: original(code).fixed ?? Math.round(prefs.formula.middle) };
          else if (source === "penalties") all[code] = structuredClone(original(code));
          else all[code] = { middle: null, below: null, above: null, ...(old.from ? old : {}), from: [source, ...(old.from || []).slice(1)] };
        });
        draw(true);
      };
      const first = el("select", { "aria-label": `${name} is made from`, onchange: () => change(first.value) },
        option(["fixed", "A fixed number"]),
        original(code).clean !== undefined && option(["penalties", "Penalty minutes"]),
        el("optgroup", { label: "FHM rating" }, prefs.skills[role].map(option)));
      first.value = now.from ? now.from[0] : now.clean !== undefined ? "penalties" : "fixed";
      const second = now.from && el("select", { "aria-label": `${name} is the average with`,
        onchange: () => put((all, old) => { old.from = [old.from[0], second.value].filter(Boolean); }).then(() => draw()) },
      option(["", "Nothing else"]), el("optgroup", { label: "Averaged with" }, prefs.skills[role].filter(([skill]) => skill !== now.from[0]).map(option)));
      if (second) second.value = now.from[1] || "";

      const boxes = {};
      const numbers = now.from
        ? Object.keys(SCALE).map((part) => {
          boxes[part] = numberBox(`${name}, ${SCALE[part]}`, now[part], LIMITS[part], (value) => put((all, old) => { old[part] = value; }), { empty: true });
          return el("td", {}, boxes[part]);
        })
        : [el("td", { colspan: 3 }, el("div", { class: "row-buttons" }, now.fixed !== undefined
          ? ["Always", numberBox(`${name}, always`, now.fixed, [36, 99], (value) => put((all, old) => { old.fixed = Math.round(value); }).then(() => draw()))]
          : [numberBox(`${name} without penalties`, now.clean, [36, 130], (value) => put((all, old) => { old.clean = value; })),
            "less", numberBox(`${name} lost per minute`, now.perMinute, [0, 50], (value) => put((all, old) => { old.perMinute = value; })),
            "× PIM per game"]))];
      const reset = el("button", { type: "button", class: "remove", title: "Put the original back", "aria-label": `Put the original back for ${name}`,
        onclick: () => put((all) => { all[code] = structuredClone(original(code)); }).then(() => draw(true)) }, "↺");
      const results = el("td", { hidden: true });
      row.replaceChildren(el("th", { scope: "row" }, name), el("td", {}, first), el("td", {}, second), ...numbers, results, el("td", {}, reset));
      row.show = () => {
        for (const [part, box] of Object.entries(boxes)) box.placeholder = prefs.formula[part];
        const changed = !same(rule(code), original(code));
        row.classList.toggle("changed", changed);
        reset.style.visibility = changed ? "" : "hidden";
        row.querySelectorAll(".result").forEach((cell) => cell.remove());
        results.after(...resultCells(code));
      };
      row.show();
      if (focus) first.focus();
    };
    draw();
    return row;
  }

  /** What the formula gives: for the person it's tried on, or else for a few FHM ratings. */
  const resultCells = (code) => {
    const cell = (value, strong) => el("td", { class: `right result${strong ? " strong" : ""}` }, value ?? "");
    if (!tried) return prefs.examples[looking.role][code]?.map((value) => cell(value)) ?? prefs.levels.map(() => cell(rule(code).fixed));
    return [cell(tried.now.ratings[code], true), cell(tried.original.ratings[code]), tried.roster && cell(tried.roster.ratings[code])].filter(Boolean);
  };
  const resultHeads = () => (tried ? ["Your formula", "Original formula", tried.roster && "In this roster"].filter(Boolean)
    : prefs.levels.map((level) => `FHM ${level}`)).map((label) => el("th", { scope: "col", class: "right" }, label));

  function drawTable() {
    const groups = prefs.ratings[looking.role];
    const columns = 7 + resultHeads().length;
    rows = [];
    table.replaceChildren(el("table", { class: "stats formula" },
      el("thead", {}, el("tr", {}, ["Rating", "Made from", "Averaged with", ...Object.values(SCALE)].map((label) => el("th", { scope: "col" }, label)),
        resultHeads(), el("th"))),
      groups.map(([group, ratings]) => el("tbody", {}, el("tr", {}, el("th", { scope: "colgroup", class: "group", colspan: columns }, group)),
        ratings.filter(([code]) => rule(code)).map((rating) => { const row = ratingRow(rating); rows.push(row); return row; })))));
    roles.replaceChildren(...Object.entries(ROLES).map(([role, label]) => el("button", { type: "button", "aria-pressed": String(role === looking.role),
      onclick: () => {
        looking.role = role;
        if (tried && tried.goalie !== (role === "goalie")) forget();
        drawTable();
      } }, label)));
    show();
  }

  /** Shows the newest numbers, and leaves the boxes alone as one may be in use. */
  function show() {
    rows.forEach((row) => row.show());
    resetAll.disabled = same(prefs.formula, prefs.original);
  }

  // ── Trying it on someone ─────────────────────────────────────────────────

  const status = el("p", { role: "status" });
  const search = el("input", { type: "search", placeholder: "Such as McDavid", "aria-label": "Search the FHM data", disabled: true });
  const people = el("select", { "aria-label": "Player to try it on", hidden: true, onchange: () => attempt(Number(people.value)) });
  const season = el("select", { "aria-label": "Season", hidden: true, onchange: () => attempt(looking.person.id, Number(season.value)) });
  const summary = el("p", { class: "quiet" });

  const forget = () => {
    asked++;
    tried = looking.person = looking.year = null;
    search.value = "";
    people.hidden = season.hidden = true;
    summary.textContent = "";
  };
  const listPeople = (found) => {
    people.replaceChildren(...found.map((p) => el("option", { value: p.id }, `${nameOf(p)} (${[PLACES[p.pos], p.born && `born ${birthday(p.born)}`].filter(Boolean).join(", ")})`)));
    people.hidden = !found.length;
  };
  const attempt = async (id, year) => {
    const mine = ++asked;
    try {
      const answer = await api(`/api/settings/try/${id}${year ? `?year=${year}` : ""}`);
      if (mine !== asked) return;
      const fresh = !tried || tried.goalie !== answer.goalie || Boolean(tried.roster) !== Boolean(answer.roster);
      tried = answer;
      looking.person = { id, options: [...people.options].map((o) => [o.value, o.textContent]) };
      looking.year = answer.year;
      looking.role = answer.goalie ? "goalie" : "skater";
      season.replaceChildren(...answer.seasons.map((s) => el("option", { value: s.year }, `${seasonName(s.year)} (est. overall ${s.overall})`)).reverse());
      season.value = String(answer.year);
      season.hidden = false;
      summary.textContent = `Estimated overall: ${answer.now.overall} with your formula, ${answer.original.overall} with the original`
        + (answer.roster ? `, and ${answer.roster.overall} in this roster now.` : ".");
      if (fresh) drawTable();
      else show();
    } catch (error) {
      if (mine !== asked) return;
      tried = looking.person = null;
      season.hidden = true;
      summary.textContent = error.message;
      drawTable();
    }
  };
  const tryAgain = () => (looking.person ? attempt(looking.person.id, looking.year) : null);

  let timer;
  search.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const query = search.value;
      if (!query.trim()) { forget(); return drawTable(); }
      try {
        const found = await api(`/api/settings/people?q=${encodeURIComponent(query)}`);
        if (query !== search.value) return;
        listPeople(found);
        if (found.length) return attempt(found[0].id);
        forget();
        search.value = query;
        summary.textContent = "Nobody in the FHM data matches.";
        drawTable();
      } catch (error) { summary.textContent = error.message; }
    }, 250);
  });
  whenFhmReady(status, () => {
    search.disabled = false;
    if (!looking.person) return;
    people.replaceChildren(...looking.person.options.map(([value, label]) => el("option", { value }, label)));
    people.value = String(looking.person.id);
    people.hidden = false;
    tryAgain();
  });

  // ── What the import starts with ──────────────────────────────────────────

  const starts = el("div", { class: "row-buttons settings-starts" });
  const drawStarts = () => {
    const keep = (name, value) => inTurn(async () => {
      try {
        prefs = await api("/api/settings", { import: { ...prefs.import, [name]: value } });
        showProblem(null);
      } catch (error) { showProblem(error); drawStarts(); }
    });
    const tick = (name, label) => {
      const box = el("input", { type: "checkbox", checked: prefs.import[name], onchange: () => keep(name, box.checked) });
      return el("label", { class: "check" }, box, label);
    };
    const which = el("select", { onchange: () => keep("season", which.value) },
      el("option", { value: "best" }, "Their best season"), el("option", { value: "latest" }, "Their latest season"));
    which.value = prefs.import.season;
    starts.replaceChildren(el("label", {}, "Ratings from", which), tick("bio", "Bio and draft"), tick("attributes", "Attributes"),
      tick("career", "Career stats"), tick("sameAge", "Same age in the game as in that season"));
  };

  drawWhose();
  drawScale();
  drawStarts();
  drawTable();
  return el("div", { class: "settings" },
    el("div", { class: "row-buttons" }, el("h1", {}, "Settings"), el("button", { type: "button", onclick: closeSettings }, db ? "Back to the roster" : "Back")),
    el("p", { class: "quiet" }, "Changes are kept as you make them. They count for players you import from now on."),
    el("h2", {}, "Importing a player from FHM"),
    el("p", {}, "What is chosen when you start an import. You can still change it each time. These are the same for all your projects."),
    starts,
    title,
    whose,
    el("p", {}, "How an FHM rating becomes a rating in the game. Results always stay from 36 to 99."),
    scale,
    el("h3", {}, "Try it on a player"),
    status,
    el("div", { class: "row-buttons settings-try" }, search, people, season),
    summary,
    el("div", { class: "row-buttons" }, roles, copyFrom, resetAll),
    el("p", { class: "quiet" }, "A rating with its own numbers ignores the ones above. Leave its boxes empty to use those. Changed ratings are in bold."),
    table);
}
