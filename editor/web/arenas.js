"use strict";
// The Arena Data and Textures tabs of an arena. Loaded before app.js, which has the helpers used here.

let arenaRound = 0; // goes up when a file has changed, as the window keeps the pictures it has shown

// ── Arena Data ─────────────────────────────────────────────────────────────

function arenaData(a) {
  const node = el("div", { class: "page arena-data" });
  const show = (answer) => {
    page.data = answer;
    setUnsaved(answer.unsaved);
    Object.assign(a, answer.arena);
  };
  const page = { id: a.id, data: null, fields: schema.arena.fields, redraw: [], send: (changes) => inTurn(async () => {
    try {
      const answer = await api(`/api/arena/${a.id}`, { changes });
      const renamed = a.name !== answer.arena.name || a.city !== answer.arena.city;
      show(answer);
      showProblem(null);
      if (renamed) {
        a.key = fold(`${a.name} ${a.city}`);
        views.arenas?.list.draw();
        await newSchema(); // the list of arenas for teams has the names
      }
    } catch (error) {
      showProblem(error);
    }
    page.redraw.forEach((draw) => draw()); // a refused change goes back to what it was
  }) };

  /** A number, and which game has the file it's for. */
  const withFile = (key) => {
    const input = control(page, key);
    if (!input) return null;
    const file = el("span", { class: "quiet" });
    live(page, () => {
      const found = page.data.ready && page.data.files[key];
      file.textContent = !found ? "" : { mod: "In your mod", original: "In the original game" }[found.from] || "No file";
      file.title = found ? found.name : "";
    });
    return el("div", { class: "unit" }, input, file);
  };
  const lines = (keys) => fieldsOf(page, keys.map((key) => [about(page, key)?.label, withFile(key)]));

  function build() {
    const teams = db.arenaTeams.get(a.id) || [];
    return [
      fieldsOf(page, ["name", "city", "capacity", "attendance", "type", ["Arena ID", fixed(String(a.id))],
        ["Home Teams", el("div", {}, teams.length ? teams.map((t) => el("div", {}, linkTo("teams", t))) : "None")]]),
      control(page, "stanchion"),
      el("div", { class: "row-buttons" }, el("button", { type: "button", onclick: () => copyArena(a, (answer) => {
        show(answer);
        page.redraw.forEach((draw) => draw());
      }) }, "Copy from another arena…")),
      box("Art", lines(["art", "line", "logo", "bounce", "ring", "puck"])),
      box("Sound", lines(["cityAudio", "arenaAudio", "chant", "goal", "period"])),
    ].filter(Boolean);
  }

  queue.then(() => api(`/api/arena/${a.id}/data`)).then((data) => {
    page.data = data;
    node.replaceChildren(...build());
  }).catch((error) => { if (node.isConnected) showProblem(error); });
  return node;
}

// ── Textures ───────────────────────────────────────────────────────────────

function arenaTextures(a) {
  const node = el("div", { class: "page" }, el("p", { class: "hint" }, "Reading the arena's files…"));
  const open = new Set(); // groups that are unfolded
  let busy = false;

  async function load() {
    try {
      const found = await api(`/api/arena/${a.id}`);
      const top = node.scrollTop;
      node.replaceChildren(...build(found).flat(Infinity).filter(Boolean));
      node.scrollTop = top;
    } catch (error) {
      if (node.isConnected) showProblem(error);
    }
  }

  async function run(way, file, index) {
    if (busy) return; // the file dialog is open
    busy = true;
    try {
      const answer = await api(`/api/arena/${way}/${file.kind}/${file.number}/${index}`, {});
      showProblem(null);
      if (answer.done && way === "import") {
        arenaRound++;
        await load();
        note([`${answer.replaced ? "Changed" : "Added"} ${answer.file} in your mod folder.`, answer.note].filter(Boolean).join(" "));
      } else if (answer.done) note(`Exported ${answer.file}.`);
    } catch (error) {
      showProblem(error);
    }
    busy = false;
  }

  const card = (file, t, mod) => {
    const label = t.label || file.title;
    const [size, uses] = [`${t.width} × ${t.height}, ${t.kind || "another format"}`, t.materials.join(", ")];
    const act = (way, text) => el("button", { type: "button", disabled: !t.kind || (way === "import" && !mod),
      "aria-label": `${text} ${label}, ${uses || file.title}`, onclick: () => run(way, file, t.index) }, text);
    return el("div", { class: "arena-texture" },
      el("div", { class: "shown" }, t.kind && el("img", { src: `/picture/arena/${file.kind}/${file.number}/${t.index}?${arenaRound}`, alt: "", loading: "lazy" })),
      el("strong", {}, label), el("span", {}, size),
      uses && el("span", { class: "uses", title: uses }, uses),
      el("div", { class: "row-buttons" }, act("import", "Import"), act("export", "Export")));
  };

  const list = (names, most = 3) => names.length > most + 1
    ? `${names.slice(0, most).join(", ")} and ${number(names.length - most)} others` : new Intl.ListFormat("en").format(names);

  function about(file) {
    const from = { mod: "From your mod.", original: "From the original game. Importing puts a changed copy in your mod.",
      damaged: "This file can't be read." }[file.from]
      || (file.xbox ? "This is an Xbox 360 file. Only PS3 textures can be changed." : "Neither game folder has this file.");
    return [el("p", { class: "hint" }, el("code", {}, file.file), ` ${from}`),
      file.others.length ? el("p", { class: "hint warn" }, `Also used by ${list(file.others)}, so a change shows there too.`) : null];
  }

  function build(found) {
    if (!found.ready) return [el("p", { class: "hint warn" }, "Choose your game folders under Game files… to see this arena's textures.")];
    const titles = found.files.map((file) => file.title);
    const parts = found.files.map((file) => {
      const several = titles.filter((title) => title === file.title).length > 1;
      const heading = el("h3", {}, several ? `${file.title}: ${list(file.teams)}` : file.title);
      const cards = (textures) => el("div", { class: "arena-textures" }, textures.map((t) => card(file, t, found.mod)));
      if (file.kind !== "building") {
        const add = !file.from && file.new && !file.xbox && el("div", { class: "row-buttons" },
          el("button", { type: "button", disabled: !found.mod, onclick: () => run("import", file, "new") }, "Import DDS as a new file…"));
        return [heading, about(file), file.textures.length ? cards(file.textures) : null, add];
      }
      return [heading, about(file), found.groups.map((group) => {
        const inside = file.textures.filter((t) => t.group === group).sort((x, y) => collator.compare(x.label, y.label));
        const id = `${file.number} ${group}`;
        return inside.length ? el("details", { open: open.has(id), ontoggle: (e) => { open[e.target.open ? "add" : "delete"](id); } },
          el("summary", {}, `${group} (${inside.length})`), cards(inside)) : null;
      })];
    });
    return [found.mod ? null : el("p", { class: "hint warn" }, "Choose your mod folder under Game files… to import textures."),
      parts, found.files.some((file) => file.kind === "center") ? null
        : el("p", { class: "hint" }, "No team plays here, so there is no center logo, tunnel or spotlight.")];
  }

  load();
  return node;
}
