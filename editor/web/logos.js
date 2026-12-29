"use strict";
// Makes every size of a team's logo from the main one. Loaded before app.js, which has the helpers used here.

/** Asks for the main logo, shows what comes out of it, and puts what the person keeps in the mod. */
async function makeLogos(page, t) {
  const art = valueOf(page, "art");
  const work = (what, body) => api(`/api/logos/${art}/${what}`, body);
  const teamColors = [valueOf(page, "color:0"), valueOf(page, "color:1")];
  let color = teamColors[0];
  note("");
  try {
    const found = await work("choose", { color });
    showProblem(null);
    if (!found.done) return;
    const keys = await chooseLogos();
    if (!keys) return;
    note("Saving the logos…");
    const { made, problems } = await work("save", { keys });
    schema = await api("/api/schema"); // a new file can be the first picture of a logo
    pictureRound++;
    showProblem(problems.length ? new Error(problems.join(" ")) : null);
    note(made.length ? `Saved ${made.length} ${made.length === 1 ? "logo" : "logos"} to your mod folder.` : "");
    if (teamSheet === page) page.build();

    function chooseLogos() {
      return new Promise((resolve) => {
        let chosen = null;
        const now = { mod: "Replaces the one in your mod", original: "Your mod has none yet" };
        const tiles = found.logos.map((logo) => {
          const input = el("input", { type: "checkbox", value: logo.key, checked: true, onchange: () => { save.disabled = !picked().length; } });
          const picture = el("img", { src: `/picture/made/${logo.key}?${pictureRound++}`, alt: "" });
          return { logo, input, picture, node: el("div", { class: "art-tile" }, el("div", { class: "art-picture" }, picture),
            el("label", { class: "check" }, input, logo.title), el("span", { class: "quiet" }, logo.file),
            el("span", { class: "quiet" }, now[logo.from] || "New file")) };
        });
        const picked = () => tiles.filter((tile) => tile.input.checked).map((tile) => tile.logo.key);
        const wrong = el("p", { class: "warn", role: "alert", hidden: true });
        // One change at a time, so the picture is always of the last color.
        const paint = (value) => {
          color = box.value = value;
          save.disabled = true;
          return inTurn(async () => {
            try {
              await work("color", { color: value });
              wrong.hidden = true;
              const small = tiles.find((tile) => tile.logo.key === "logosmall");
              small.picture.src = `/picture/made/logosmall?${pictureRound++}`;
            } catch (error) {
              wrong.textContent = error.message;
              wrong.hidden = false;
            }
            save.disabled = color !== value || !picked().length;
          });
        };
        const box = el("input", { type: "color", class: "team-color", "aria-label": "Color behind the small logo", onchange: () => paint(box.value) });
        box.value = color;
        const save = el("button", { type: "button", class: "main", onclick: () => { chosen = picked(); node.close(); } }, "Save to mod folder");
        const node = el("dialog", { class: "wide", "aria-label": "Make all logos", onclose: () => { node.remove(); resolve(chosen); } },
          el("h2", {}, `Logos of ${t.name} from ${found.name}`),
          el("div", { class: "row-buttons" }, el("span", {}, "Color behind the small logo:"), box,
            teamColors.map((value, i) => el("button", { type: "button", onclick: () => paint(value) }, `Team color ${i + 1}`))),
          wrong, el("div", { class: "art-tiles logo-tiles" }, tiles.map((tile) => tile.node)),
          el("p", { class: "quiet" }, "The first time a file in your mod is replaced, the old one is kept beside it as a .bak file."),
          el("div", { class: "buttons" }, el("button", { type: "button", onclick: () => node.close() }, "Cancel"), save));
        document.body.append(node);
        node.showModal();
      });
    }
  } catch (error) {
    note("");
    showProblem(error);
  }
}
