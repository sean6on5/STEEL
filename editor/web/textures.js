"use strict";
// The Other Textures section: every file of the mod and the original game that can have textures in it, by folder.
// Loaded before app.js, which has the helpers used here.

/** Every file, and where the person is among them. Null to get them again. */
let files = null;
let filesRound = 0; // goes up when a file has changed, as the window keeps the pictures it has shown

const IN_MOD = 1, IN_ORIGINAL = 2;
const GAMES = { "": "All files", mod: "Your mod", original: "Original game" };

function forgetFiles() {
  files = null;
}

/** The editor's list of files as a tree: {folder: {folders, files}}. Folders are only there if they have a file below. */
function fileTree(answer) {
  const tree = new Map([["", { folders: new Map(), files: [] }]]);
  const all = [];
  const at = (path) => {
    if (!tree.has(path)) {
      const cut = path.lastIndexOf("/");
      tree.set(path, { folders: new Map(), files: [] });
      at(path.slice(0, Math.max(cut, 0))).folders.set(path, path.slice(cut + 1));
    }
    return tree.get(path);
  };
  for (const [folder, inside] of answer.folders) {
    const node = at(folder);
    for (const [name, games] of inside) {
      const file = { path: `${folder}/${name}`, folder, name, games };
      file.key = fold(file.path);
      node.files.push(file);
      all.push(file);
    }
  }
  return { tree, all, has: answer.has };
}

async function loadFiles(old) {
  const found = fileTree(await api("/api/texture-files"));
  const folder = found.tree.has(old?.folder) ? old.folder : "";
  return { ...found, folder, game: found.has.includes(old?.game) ? old.game : "", query: old?.query || "",
    path: found.all.some((file) => file.path === old?.path) ? old.path : null, solid: Boolean(old?.solid) };
}

function otherTextures(node) {
  if (!files) {
    node.replaceChildren(el("p", { class: "page" }, "Looking through the game files…"));
    const started = files = loadFiles(null);
    started.then((found) => {
      if (files !== started) return; // another roster or folder was opened
      files = found;
      if (current === "textures") otherTextures(node);
    }).catch((error) => {
      if (files === started) files = null;
      showProblem(error);
    });
    return;
  }
  if (files instanceof Promise) return;
  if (!files.has.length) {
    node.replaceChildren(el("div", { class: "page" }, el("p", { class: "hint warn" }, "Choose the folders with your mod and the original game first. Everything in them that can have textures is then listed here."),
      el("div", { class: "row-buttons" }, el("button", { type: "button", onclick: changeFolders }, "Game files…"))));
    return;
  }

  const wanted = () => ({ mod: IN_MOD, original: IN_ORIGINAL })[files.game] || IN_MOD | IN_ORIGINAL;
  const inGame = (file) => file.games & wanted();
  const detail = el("section", { class: "detail-pane", "aria-label": "Textures" });
  const way = el("nav", { class: "file-way", "aria-label": "Folder" });
  const whose = (games) => ["", "Mod", "Original", "Both"][games];

  /** How many files of the chosen game are in a folder and all below it. */
  const count = (folder) => files.all.reduce((sum, file) => sum + (inGame(file) && file.path.startsWith(`${folder}/`) ? 1 : 0), 0);

  const list = new List([
    { label: "Name", value: (r) => `${r.item ? 1 : 0} ${r.label}`, node: (r) => r.item ? el("span", { title: r.item.path }, r.label, r.where && el("span", { class: "quiet" }, ` in ${r.where}`))
      : el("button", { type: "button", class: "link", tabindex: "-1", onclick: (e) => { e.stopPropagation(); enter(r.folder); } }, `${r.label}/`) },
    { label: "Files", width: "64px", right: true, value: (r) => r.item ? null : r.count, text: (r) => r.item ? "" : number(r.count) },
    { label: "In", width: "76px", value: (r) => r.item ? whose(r.item.games) : null },
  ], { label: "Files", onSelect: choose, onOpen: (r) => { if (!r.item) enter(r.folder); } });
  list.scroller.addEventListener("keydown", (e) => {
    if (e.key !== "Backspace" || !files.folder) return;
    e.preventDefault();
    enter(files.folder.slice(0, Math.max(files.folder.lastIndexOf("/"), 0)));
    list.scroller.focus();
  });

  function choose(row) {
    if (!row.item) return;
    files.path = row.item.path;
    showTextures();
  }

  function enter(folder) {
    const from = files.folder;
    files.folder = folder;
    files.query = search.value = "";
    draw();
    // Going up leaves the folder one came from selected.
    const back = list.rows.find((r) => !r.item && (from === r.folder || from.startsWith(`${r.folder}/`)));
    if (back) { list.selected = back.key; list.reveal(); }
  }

  function draw() {
    const words = fold(files.query).split(/\s+/).filter(Boolean);
    const here = files.folder ? `${files.folder}/` : "";
    let rows;
    if (words.length) {
      rows = files.all.filter((file) => inGame(file) && file.path.startsWith(here) && words.every((word) => file.key.includes(word)))
        .map((file) => ({ key: file.path, item: file, label: file.name, where: file.folder.slice(here.length) }));
    } else {
      const { folders, files: inside } = files.tree.get(files.folder);
      rows = [...[...folders].map(([folder, label]) => ({ key: `${folder}/`, folder, label, count: count(folder) })).filter((r) => r.count),
        ...inside.filter(inGame).map((file) => ({ key: file.path, item: file, label: file.name }))];
    }
    const parts = files.folder ? files.folder.split("/") : [];
    way.replaceChildren(...[["", "Game files"], ...parts.map((part, i) => [parts.slice(0, i + 1).join("/"), part])].flatMap(([folder, label], i) => [
      i ? " / " : "", folder === files.folder ? el("strong", {}, label) : el("button", { type: "button", class: "link", onclick: () => enter(folder) }, label)]));
    list.selected = files.path;
    list.scroller.scrollTop = 0;
    list.setRows(rows);
    list.reveal();
    const shown = rows.reduce((sum, r) => sum + (r.item ? 1 : 0), 0);
    note(`${number(shown)} file${shown === 1 ? "" : "s"}${words.length ? " found" : " here"}`);
  }

  async function showTextures() {
    const { path, game } = files;
    if (!path) {
      return detail.replaceChildren(el("div", { class: "page" }, el("p", {}, "Choose a file to see the textures in it."),
        el("p", { class: "quiet" }, "Models and sounds of the game aren't shown. The search looks in the open folder and everything below it.")));
    }
    try {
      const found = await api(`/api/texture-file?${new URLSearchParams({ path, from: game })}`);
      if (files?.path !== path || files.game !== game || !detail.isConnected) return;
      const top = detail.dataset.path === path ? detail.firstChild?.scrollTop : 0;
      detail.dataset.path = path;
      detail.replaceChildren(el("div", { class: "page" }, fileDetail(found)));
      detail.firstChild.scrollTop = top;
      showProblem(null);
    } catch (error) {
      if (!detail.isConnected) return;
      detail.replaceChildren(el("div", { class: "page" }));
      showProblem(error);
    }
  }

  function fileDetail(found) {
    // The original's own file can be looked at, but an import goes into the mod's.
    const hidden = found.from === "original" && found.inMod;
    const about = found.damaged ? "This file can't be read."
      : found.from === "mod" ? "From your mod."
        : hidden ? "From the original game. Your mod has its own version of this file, and that is the one an import would change."
          : "From the original game. Importing puts a changed copy in your mod.";
    const pictures = (t, large) => `/picture/file?${new URLSearchParams({ path: found.path, item: t.item, from: files.game,
      round: filesRound, ...(large && { large: 1 }), ...(files.solid && { solid: 1 }) })}`;
    const card = (t, i) => {
      const label = /^\d+$/.test(t.name) ? `Picture ${t.name}` : t.name || (found.textures.length > 1 ? `Texture ${i + 1}` : found.path.split("/").pop());
      const uses = t.materials.join(", ");
      const act = (text, run, off) => el("button", { type: "button", disabled: off, "aria-label": `${text} ${label}`, onclick: run }, text);
      const see = () => dialog(label, el("div", { class: "large-texture" }, el("img", { src: pictures(t, true), alt: "" })),
        [{ label: "Done", main: true, give: () => true }], { wide: true, only: true });
      return el("div", { class: "arena-texture" },
        t.kind ? el("button", { type: "button", class: "shown", title: "See it larger", "aria-label": `See ${label} larger`, onclick: see },
          el("img", { src: pictures(t), alt: "", loading: "lazy" })) : el("div", { class: "shown" }),
        el("strong", { title: label }, label),
        el("span", {}, t.kind ? `${t.width} × ${t.height}, ${t.kind === "BGRA" ? "uncompressed" : t.kind}` : "Another format"),
        uses && el("span", { class: "uses", title: uses }, uses),
        el("div", { class: "row-buttons" },
          act("Import", () => change("import", found, t), !t.kind || !found.mod || !found.ps3 || hidden),
          act("Export", () => change("export", found, t), !t.kind)));
    };
    const solid = el("input", { type: "checkbox", onchange: () => { files.solid = !solid.checked; showTextures(); } });
    solid.checked = !files.solid;
    return [el("h3", {}, found.path.split("/").pop()),
      el("p", { class: "hint" }, el("code", {}, found.path), ` ${about}`),
      hidden && el("div", { class: "row-buttons" }, el("button", { type: "button", onclick: () => { files.game = game.value = ""; draw(); showTextures(); } }, "Show your mod's version")),
      !found.mod && el("p", { class: "hint warn" }, "Choose your mod folder under Game files… to import textures."),
      !found.ps3 && found.textures.length > 0 && el("p", { class: "hint warn" }, "This is an Xbox 360 file. Only PS3 textures can be changed."),
      !found.damaged && !found.textures.length && el("p", {}, "There are no textures in this file. It can be a 3D model or a menu screen that takes its pictures from other files."),
      found.textures.length > 0 && [el("label", { class: "check" }, solid, "Show transparency"),
        el("div", { class: "arena-textures" }, found.textures.map(card))]];
  }

  let busy = false;
  async function change(what, found, t) {
    if (busy) return; // the file dialog is open
    busy = true;
    try {
      const answer = await api(`/api/texture-file/${what}`, { path: found.path, item: t.item, from: files.game });
      showProblem(null);
      if (answer.done && what === "import") {
        filesRound++;
        arenaRound++;
        const file = files?.all?.find((one) => one.path === found.path);
        if (file) file.games |= IN_MOD;
        list.draw();
        await showTextures();
        note([`${answer.replaced ? "Changed" : "Added"} ${answer.file} in your mod folder.`, answer.note].filter(Boolean).join(" "));
      } else if (answer.done) note(`Exported ${answer.file}.`);
    } catch (error) {
      showProblem(error);
    }
    busy = false;
  }

  const search = el("input", { type: "search", placeholder: "Search this folder", "aria-label": "Search files",
    oninput: () => { files.query = search.value; draw(); },
    onkeydown: (e) => { if (e.key === "ArrowDown" || e.key === "Enter") { e.preventDefault(); list.scroller.focus(); } } });
  search.value = files.query;
  const game = el("select", { "aria-label": "Which game", onchange: () => {
    files.game = game.value;
    if (files.folder && !count(files.folder)) files.folder = "";
    const chosen = files.all.find((file) => file.path === files.path);
    if (chosen && !inGame(chosen)) files.path = null;
    draw();
    showTextures();
  } }, Object.entries(GAMES).filter(([key]) => !key || files.has.includes(key)).map(([key, label]) => el("option", { value: key }, label)));
  game.value = files.game;
  const again = el("button", { type: "button", title: "Look for files that were added since", onclick: async () => {
    again.disabled = true;
    try {
      const old = files;
      const found = await loadFiles(old);
      if (files !== old) return;
      files = found;
      filesRound++;
      if (current === "textures") otherTextures(node);
    } catch (error) {
      again.disabled = false;
      showProblem(error);
    }
  } }, "Refresh");

  node.replaceChildren(el("div", { class: "panes" },
    el("section", { class: "list-pane", "aria-label": "Files" }, el("div", { class: "filters" }, search, game, again), way, list.node), detail));
  draw();
  showTextures();
}
