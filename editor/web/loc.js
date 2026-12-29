"use strict";
// The game's language file, which modders call LOC: a section with every text, and a team's own on its Team Data tab.
// Loaded before app.js, which has the helpers used here.

/** Every text in the file, or null to get them again. Each is { id: its key, text, original, key: what search looks in }. */
let texts = null;

function textItem([key, text, original]) {
  const item = { id: key, original };
  setText(item, text);
  return item;
}

function setText(item, text) {
  item.text = text;
  item.key = fold(`${item.id} ${text}`);
}

async function loadTexts() {
  const found = { items: [], problem: null, hasOriginal: false, path: "" };
  try {
    const answer = await api("/api/loc");
    Object.assign(found, { items: answer.texts.map(textItem), hasOriginal: answer.hasOriginal, path: answer.path });
  } catch (error) {
    found.problem = error.message;
  }
  found.rows = found.items.map((item) => ({ key: item.id, item }));
  texts = found;
}

const TEAM_TEXT = /^(NHLTeamName_|NHLCityName_|TEAMLINE[12]_|NICKLINE[12]_|TXT_NICKNAME_|X_XLA_TEAM_)/i;
const JERSEY_TEXT = /^VINTAGE_/i;

const LANGUAGE_SECTION = {
  label: "Language (LOC)", one: "text", rows: () => texts?.rows || [], total: () => texts?.items.length || 0, sort: 0,
  ready: () => texts, load: loadTexts,
  columns: [
    { label: "Name in the file", width: "50%", value: (r) => r.item.id },
    { label: "Text", value: (r) => r.item.text },
  ],
  filters: () => [{ name: "kind", all: "All texts", options: [["team", "Team names"], ["jersey", "Jersey names"], ["changed", "Not the original's"]] }],
  matches: (r, v) => !v.kind || (v.kind === "team" ? TEAM_TEXT.test(r.item.id) : v.kind === "jersey" ? JERSEY_TEXT.test(r.item.id) : r.item.original !== undefined),
  tabs: { Text: textPage },
  empty: () => el("div", { class: "page" }, el("p", {}, texts?.problem || "Nothing matches."), texts && !texts.problem && addTextButton()),
};

/** Changes texts, and everything on screen that shows them. Returns whether it worked. */
function sendTexts(changes) {
  return inTurn(async () => {
    try {
      const answer = await api("/api/loc", { changes });
      setUnsaved(answer.unsaved);
      showProblem(null);
      teamSheet = null; // it has the old names
      for (const [key, text] of answer.texts) {
        const found = texts?.items.find((item) => item.id === key);
        if (found) setText(found, text);
        else if (texts) {
          texts.items.push(textItem([key, text]));
          texts.rows.push({ key, item: texts.items.at(-1) });
        }
      }
      if (JSON.stringify(answer.leagues) !== JSON.stringify(db.leagues)) {
        db.leagues = answer.leagues;
        db.league = new Map(db.leagues.map((l) => [l.id, l]));
        delete views.players; // their filters have the old names
        delete views.teams;
        await newSchema();
      }
      return true;
    } catch (error) {
      showProblem(error);
      return false;
    }
  });
}

function textPage(item) {
  const input = el("textarea", { "aria-label": "Text", rows: 6, spellcheck: "false", onchange: async () => {
    const changed = input.value !== item.text.replace(/\r\n?/g, "\n");
    if (changed && await sendTexts({ [item.id]: input.value })) {
      if (views.loc?.row?.item !== item) return views.loc?.list.draw();
      views.loc.list.draw();
      draw();
    } else input.value = item.text;
  } });
  const original = el("div");
  const draw = () => {
    input.value = item.text;
    const was = item.original;
    original.replaceChildren(...(was === undefined || was === item.text ? [] : [
      el("p", { class: "quiet" }, "In the original game:"), el("p", { class: "original-text" }, was || "(empty)"),
      el("button", { type: "button", onclick: () => { input.value = was; input.dispatchEvent(new Event("change")); } }, "Use the original's"),
    ]));
  };
  draw();
  return el("div", { class: "page loc-text" },
    el("div", { class: "row-buttons" }, el("strong", {}, item.id), addTextButton()), input,
    /<[^>]*>|%[\ds]/.test(item.text) && el("p", { class: "quiet" }, "Codes like <%1 pn> and %s are filled in by the game, so keep them."),
    original, el("p", { class: "quiet" }, `Saved in ${texts.path}`));
}

function addTextButton() {
  return el("button", { type: "button", onclick: async () => {
    const name = el("input", { type: "text", "aria-label": "Name", placeholder: "Such as VINTAGE_1_11_5", spellcheck: "false" });
    const text = el("input", { type: "text", "aria-label": "Text" });
    const wrong = el("p", { class: "warn", hidden: true });
    const made = await dialog("Add a text", el("div", { class: "form one" }, el("span", {}, "Name"), name, el("span", {}, "Text"), text, wrong), [
      { label: "Add", main: true, give: () => {
        const key = name.value.trim();
        const there = texts.items.some((item) => item.id.toLowerCase() === key.toLowerCase());
        wrong.hidden = Boolean(key) && !there;
        wrong.textContent = there ? "The file has that name already." : "It needs the name the game looks for.";
        return key && !there ? [key, text.value] : undefined;
      } }]);
    if (!made || !await sendTexts({ [made[0]]: made[1] })) return;
    goTo("loc", texts.items.find((item) => item.id.toLowerCase() === made[0].toLowerCase()));
  } }, "Add text…");
}

// ── A team's names ─────────────────────────────────────────────────────────

const plain = (text) => fold(text || "").replace(/[®™]/g, "").replace(/\s+/g, " ").trim();

/** What a team's texts would be, going by its name, city and abbreviation on the Team Data tab. */
function textsFor(page) {
  const [name, city, abbr] = ["name", "city", "abbr"].map((key) => valueOf(page, key));
  const nick = city && plain(name).startsWith(`${plain(city)} `) ? name.slice(city.length).trim() : name;
  const now = Object.fromEntries(page.data.loc.texts.map((one) => [one.of, one.text]));
  // A short nickname such as Leafs goes with Maple Leafs, so it can stay.
  const short = now.TXT_NICKNAME_ALT && plain(nick).includes(plain(now.TXT_NICKNAME_ALT)) ? now.TXT_NICKNAME_ALT : nick;
  return { NHLTeamName: name, NHLCityName: city, NHLTeamName_Abbr3: abbr, TEAMLINE1: city || name, TEAMLINE2: city ? nick : "",
    TXT_NICKNAME: nick, TXT_NICKNAME_ALT: short, NICKLINE2: nick, X_XLA_TEAM: abbr };
}

/** The texts the game's menus use for a team, by its art abbreviation. */
function teamTexts(page, t) {
  const { loc } = page.data;
  const title = "Names in the game's menus (LOC)";
  if (!loc.ready) return box(title, el("p", { class: "quiet" }, "Set your mod's folder under Game files to edit these."));
  if (!loc.texts.length) return box(title, el("p", { class: "quiet" }, "The game finds these by the art abbreviation, and this team has none."));
  const send = (changes) => sendTeam(page, "/loc", { changes }, true);
  const entries = loc.texts.map(({ key, what, text }) => {
    const input = el("input", { type: "text", "aria-label": `${what} in the game's menus`, title: key, spellcheck: "false", "data-focus": `loc:${key}`,
      placeholder: text === null ? "Not in the file" : null,
      onchange: () => { if (input.value !== (text ?? "")) send({ [key]: input.value }); } });
    input.value = text ?? "";
    return [what, el("div", {}, input, el("span", { class: "quiet loc-key" }, key))];
  });
  const wanted = textsFor(page);
  const differ = loc.texts.filter(({ of, text }) => wanted[of] && plain(text) !== plain(wanted[of]));
  const sharing = loc.sharing.map((id) => db.team.get(id)?.name).filter(Boolean);
  return box(title,
    el("p", { class: "quiet" }, `These go with the art abbreviation, ${valueOf(page, "artAbbr")}. They're saved in your mod's language file.`),
    sharing.length > 0 && el("p", { class: "warn" }, `${new Intl.ListFormat("en").format(sharing.slice(0, 3))}${sharing.length > 3 ? ` and ${sharing.length - 3} more` : ""} `
      + `${sharing.length === 1 ? "has" : "have"} the same art abbreviation, so these are their names too.`),
    el("div", { class: "row-buttons" }, el("button", { type: "button", "data-focus": "loc-fill", disabled: !differ.length, onclick: async () => {
      const rows = differ.map((one) => {
        const check = el("input", { type: "checkbox", checked: true });
        return { one, check, node: el("label", { class: "loc-change" }, check, el("span", {}, one.what), el("span", { class: "quiet" }, one.text ?? "Not in the file"), el("span", {}, wanted[one.of])) };
      });
      const changes = await dialog(`Match the menus to ${t.name}`, el("div", {}, el("div", { class: "loc-change quiet" }, el("span"), el("span", {}, "Text"), el("span", {}, "Now"), el("span", {}, "New")), rows.map((r) => r.node)),
        [{ label: "Change", main: true, give: () => Object.fromEntries(rows.filter((r) => r.check.checked).map(({ one }) => [one.key, wanted[one.of]])) }], { wide: true });
      if (changes && Object.keys(changes).length) send(changes);
    } }, "Match to the team name…"),
    el("span", { class: "quiet" }, differ.length ? `${differ.length} ${differ.length === 1 ? "text differs" : "texts differ"} from the name, city and abbreviation above.` : "They match the name, city and abbreviation above.")),
    fieldsOf(page, entries));
}
