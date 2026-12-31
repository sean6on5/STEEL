"use strict";
// The Strategy tab of a team. Loaded before app.js, which has the helpers used here.

function teamStrategy(t) {
  return teamPage(t, (page) => {
    if (!page.data.strategy) return [el("p", { class: "quiet" }, "This roster has no strategies for this team.")];
    // The controls of player.js, for these values.
    const mine = { fields: schema.team.strategy, redraw: page.redraw, get data() { return { values: page.data.strategy }; },
      send: (changes) => sendTeam(page, "/strategy", { changes }) };
    const titled = (key) => about(mine, key) && el("div", { class: "strategy" }, el("span", {}, about(mine, key).label), rink(mine, key),
      about(mine, key).kind === "dial" ? dial(mine, key) : control(mine, key));
    const unit = (id, title) => box(title, titled(`${id}:style`),
      Object.keys(mine.fields).filter((key) => key.startsWith(`${id}:`) && key !== `${id}:style`).map((key) => dial(mine, key)));
    return [
      el("div", { class: "groups three" },
        box("Formations", ["forecheck", "neutral", "trap"].map(titled)),
        box("Offense and defense", ["defense", "offPressure", "defPressure"].map(titled)),
        box("Special teams", ["powerPlay", "ppCarry", "penaltyKill"].map(titled))),
      el("h3", {}, "Forward lines"),
      el("div", { class: "groups strategy-lines" }, [1, 2, 3, 4].map((n) => unit(`line${n}`, `Line ${n}`))),
      el("h3", {}, "Defensive pairs"),
      el("div", { class: "groups three" }, [1, 2, 3].map((n) => unit(`pair${n}`, `Pair ${n}`))),
    ];
  }, "team-strategy");
}

// The choices with a diagram of the rink, and the start of the names of its files. The number of the choice follows.
const RINKS = { forecheck: "forecheck", neutral: "neutral", defense: "defense", powerPlay: "powerPlay", penaltyKill: "penaltyKill",
  offPressure: "offPressure", defPressure: "defPressure", ...Object.fromEntries([1, 2, 3, 4].map((n) => [`line${n}:style`, "style"])) };

/** The diagram of what is chosen, or null if this kind of value has none. */
function rink(page, key) {
  if (!RINKS[key]) return null;
  const picture = el("img", { class: "rink", alt: "", width: 560, height: 190 });
  live(page, () => {
    const file = `/strategies/${RINKS[key]}_${valueOf(page, key)}.webp`;
    if (picture.getAttribute("src") !== file) picture.src = file; // it would start over
  });
  return picture;
}

/** A slider between the names of its two ends, with its value. It's sent when you let go. */
function dial(page, key) {
  const { label, min, max, ends, names } = about(page, key);
  const value = el("output");
  const show = (n) => { value.textContent = names?.[n] ?? String(n); slider.setAttribute("aria-valuetext", names?.[n] ?? `${n} of ${max}`); };
  const slider = el("input", { type: "range", min, max, step: 1, "aria-label": label, "data-focus": key,
    oninput: () => show(slider.valueAsNumber),
    onchange: () => { if (slider.valueAsNumber !== valueOf(page, key)) page.send({ [key]: slider.valueAsNumber }); } });
  live(page, () => { slider.value = valueOf(page, key); show(valueOf(page, key)); });
  return el("div", { class: "dial" }, el("span", {}, ends[0]), value, el("span", {}, ends[1]), slider);
}
