"use strict";
// Moving the name, numbers and patches of a jersey by dragging their areas over a picture of it. Loaded before app.js.

const AREA_COLORS = { 0: "#ff4fd8", 1: "#27c4ff", 2: "#3ddc5b", 3: "#ff9d2e", 5: "#ffe23d", 6: "#ff5c5c", 7: "#a98bff" };
// How far things on a jersey are turned in its texture. The back is upside down, and the arms point at the collar.
const AREA_TURNS = { 0: 180, 1: 180, 2: 90, 3: -90, 5: 0, 6: 0 };
const [NAME_AREA, BACK_AREA, RIGHT_ARM, LEFT_ARM, CAPTAIN_AREA] = [0, 1, 2, 3, 5];
const HANDLES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];

function svg(tag, props, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(props || {})) if (value !== null && value !== undefined && value !== false) node.setAttribute(key, value);
  node.append(...children.flat().filter(Boolean));
  return node;
}

const loadedImage = (src) => new Promise((resolve) => {
  const image = new Image();
  image.onload = () => resolve(image);
  image.onerror = () => resolve(null);
  image.src = src;
});

/** The name and number of a team's best player with two digits, to try a jersey with. */
function exampleLettering(team) {
  const wearer = db.players.filter((p) => p.team === team && p.jersey > 9).sort((a, b) => b.overall - a.overall)[0];
  return { name: (wearer?.last || "Player").toUpperCase(), number: String(wearer?.jersey || 88), letter: "C" };
}

/** Whether an area is more than a rectangle with a few pixels missing. */
const isBent = (a) => Boolean(a.rows) && a.rows.flat().reduce((sum, [from, to]) => sum + to - from, 0) < 0.9 * a.rows.length * Math.max(...a.rows.flat().map(([, to]) => to));

/** Draws a name, numbers and captain's letter in the areas of a name map, as big as fits. The game may space them a
    little differently. */
function paintLettering(paint, map, font, areas, shown) {
  const lettering = (a, names) => {
    const cells = names.map((name) => map.letters[name]);
    if (!font || !cells.length || cells.some((cell) => !cell)) return;
    const boxes = cells.map(([x, y, w, h]) => [x * font.naturalWidth, y * font.naturalHeight, w * font.naturalWidth, h * font.naturalHeight]);
    const turn = AREA_TURNS[a.kind];
    const [along, across] = Math.abs(turn) === 90 ? [a.h, a.w] : [a.w, a.h];
    const tall = Math.max(...boxes.map((b) => b[3])), gap = tall * 0.08;
    const long = boxes.reduce((sum, b) => sum + b[2], gap * (boxes.length - 1));
    const scale = Math.min(across / tall, along / long);
    paint.save();
    paint.translate(a.x + a.w / 2, a.y + a.h / 2);
    paint.rotate(turn * Math.PI / 180);
    let x = -long * scale / 2;
    for (const [left, top, w, h] of boxes) {
      paint.drawImage(font, left, top, w, h, x, (tall / 2 - h) * scale, w * scale, h * scale);
      x += (w + gap) * scale;
    }
    paint.restore();
  };
  const digits = [...shown.number], small = digits.map((d) => map.letters[`small${d}`] ? `small${d}` : d);
  for (const a of areas) {
    if (isBent(a)) continue; // we don't know how the game bends lettering
    if (a.kind === NAME_AREA) lettering(a, [...shown.name].filter((c) => map.letters[c]));
    else if (a.kind === BACK_AREA) lettering(a, digits);
    else if (a.kind === CAPTAIN_AREA) lettering(a, [`patch${shown.letter}`]);
    else if (a.kind in AREA_TURNS) lettering(a, small);
  }
}

/** Opens the name map of a jersey, by its numbers such as "1_0_0", in a window of its own. */
async function editNameMap(page, numbers) {
  let map, jersey, font;
  try {
    map = await api(`/api/name-map/${numbers}`);
    [jersey, font] = await Promise.all(["jersey", "font"].map((part) =>
      (part === "font" ? map.letters.A || map.letters["0"] : map.jersey) ? loadedImage(`/picture/largeuniform${part}/${numbers}?${pictureRound}`) : null));
    showProblem(null);
  } catch (error) {
    return showProblem(error);
  }
  const { width, height } = map;
  const order = map.kinds.map((k) => k.kind);
  const titles = new Map(map.kinds.map((k) => [k.kind, k.title]));
  const sorted = (list) => list.sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
  let areas = sorted(map.areas.map((a, shape) => ({ ...a, shape: a.rows && shape, was: a })));
  let chosen = areas.find((a) => a.kind === BACK_AREA) || areas[0] || null;
  let turned = false, saving = false;
  const start = JSON.stringify(areas), past = [];
  const off = new Map(); // what each kind had when it was turned off
  const shown = exampleLettering(page.id);

  const mirrored = (a) => ({ x: width - a.x - a.w, y: a.y, w: a.w, h: a.h });
  const partner = (a) => a && [RIGHT_ARM, LEFT_ARM].includes(a.kind) ? areas.find((b) => b.kind === RIGHT_ARM + LEFT_ARM - a.kind) : null;
  const matches = (a, b) => ["x", "y", "w", "h"].every((key) => Math.abs(mirrored(a)[key] - b[key]) < 3);
  const rightArm = areas.find((a) => a.kind === RIGHT_ARM);
  const together = el("input", { type: "checkbox" });
  together.checked = !rightArm || !partner(rightArm) || matches(rightArm, partner(rightArm));

  // ── Changes ──
  const snapshot = () => JSON.stringify([areas, areas.indexOf(chosen)]);
  const remember = (before) => { if (before !== snapshot()) past.push(before); };
  const undo = () => {
    if (!past.length) return;
    const [old, at] = JSON.parse(past.pop());
    areas = old;
    chosen = areas[at] || null;
    draw(true);
  };
  /** Puts an area somewhere, inside the jersey, and moves the other arm along. */
  const place = (a, x, y, w = a.w, h = a.h) => {
    w = Math.max(2, Math.min(width, Math.round(w)));
    h = Math.max(2, Math.min(height, Math.round(h)));
    Object.assign(a, { x: Math.max(0, Math.min(width - w, Math.round(x))), y: Math.max(0, Math.min(height - h, Math.round(y))), w, h });
    const other = together.checked && partner(a);
    if (other) Object.assign(other, mirrored(a));
  };
  /** Turns a kind on, where it was before or else where jerseys mostly have it, or off. */
  const toggle = (kind) => change(() => {
    const had = areas.filter((a) => a.kind === kind);
    if (had.length) {
      off.set(kind, structuredClone(had));
      areas = areas.filter((a) => a.kind !== kind);
      if (had.includes(chosen)) chosen = null;
      return;
    }
    const back = structuredClone(off.get(kind)) || [{ kind, x: 0, y: 0, w: 2, h: 2, shape: null, rows: null }];
    areas = sorted([...areas, ...back]);
    chosen = back[0];
    const other = together.checked && partner(chosen);
    if (other) Object.assign(chosen, mirrored(other));
    else if (!off.has(kind)) place(chosen, ...map.kinds.find((k) => k.kind === kind).usual.map((value) => value * width / 256));
  });
  const change = (work) => { const before = snapshot(); work(); remember(before); draw(true); };

  // ── The picture ──
  const canvas = el("canvas", { width: 1024, height: Math.round(1024 * height / width) });
  const world = svg("g", {});
  const board = svg("svg", { viewBox: `0 0 ${width} ${height}`, tabindex: "0", role: "application",
    "aria-label": "The jersey, laid flat. Arrow keys move the chosen area, with Shift by 10." }, world);

  const paintJersey = () => {
    const paint = canvas.getContext("2d");
    paint.setTransform(1, 0, 0, 1, 0, 0);
    paint.fillStyle = "#59616b";
    paint.fillRect(0, 0, canvas.width, canvas.height);
    if (turned) paint.setTransform(-1, 0, 0, -1, canvas.width, canvas.height);
    paint.scale(canvas.width / width, canvas.height / height);
    paint.imageSmoothingQuality = "high";
    if (jersey) paint.drawImage(jersey, 0, 0, width, height);
    paintLettering(paint, map, font, areas, shown);
  };

  /** The outline of an area with a shape of its own, one line of pixels at a time. */
  const shapePath = (a) => a.rows.map((row, i) => row.map(([from, to]) => {
    const [x, y, w, h] = [a.x + from * a.w / a.was.w, a.y + i * a.h / a.was.h, (to - from) * a.w / a.was.w, a.h / a.was.h];
    return `M${x} ${y}h${w}v${h}h${-w}z`;
  }).join("")).join("");
  const handleAt = (a, handle) => [a.x + (handle.includes("w") ? 0 : handle.includes("e") ? a.w : a.w / 2), a.y + (handle.includes("n") ? 0 : handle.includes("s") ? a.h : a.h / 2)];

  const drawAreas = () => {
    world.setAttribute("transform", turned ? `rotate(180 ${width / 2} ${height / 2})` : "");
    const centered = chosen && 2 * chosen.x + chosen.w === width;
    const pixel = width / (board.clientWidth || 768);
    world.replaceChildren(...areas.map((a) => svg("g", { class: a === chosen ? "area chosen" : "area", "data-area": areas.indexOf(a), style: `--area: ${AREA_COLORS[a.kind]}` },
      svg("title", {}, titles.get(a.kind)),
      a.rows && svg("path", { d: shapePath(a), class: "shape" }),
      svg("rect", { x: a.x, y: a.y, width: a.w, height: a.h, class: a.rows ? "around" : "shape" }))),
    centered ? svg("line", { x1: width / 2, x2: width / 2, y1: 0, y2: height, class: "middle" }) : "",
    ...(chosen ? HANDLES.map((handle) => {
      const [x, y] = handleAt(chosen, handle), side = 9 * pixel;
      return svg("rect", { x: x - side / 2, y: y - side / 2, width: side, height: side, class: `handle ${handle}`, "data-handle": handle });
    }) : []));
  };

  // ── Dragging ──
  let drag = null;
  const spot = (event) => new DOMPoint(event.clientX, event.clientY).matrixTransform(world.getScreenCTM().inverse());
  board.addEventListener("pointerdown", (event) => {
    if (event.button || drag) return;
    const handle = event.target.dataset?.handle, at = event.target.closest?.("[data-area]")?.dataset.area;
    if (!handle && at === undefined) return;
    event.preventDefault();
    board.focus({ preventScroll: true });
    const before = snapshot();
    if (!handle) chosen = areas[at];
    const { x, y } = spot(event);
    drag = { handle, x, y, before, id: event.pointerId, from: { ...chosen } };
    board.setPointerCapture(event.pointerId);
    draw(true);
  });
  board.addEventListener("pointermove", (event) => {
    if (!drag || event.pointerId !== drag.id) return;
    const { x, y } = spot(event), { from, handle } = drag;
    const [dx, dy] = [x - drag.x, y - drag.y];
    if (!handle) {
      const middle = Math.floor((width - from.w) / 2);
      // The middle of the jersey is a little sticky. Alt turns that off.
      place(chosen, !event.altKey && Math.abs(from.x + dx - middle) < 2 ? middle : from.x + dx, from.y + dy);
    } else {
      let [left, top, right, bottom] = [from.x, from.y, from.x + from.w, from.y + from.h];
      if (handle.includes("w")) left = Math.max(0, Math.min(right - 2, Math.round(left + dx)));
      if (handle.includes("e")) right = Math.min(width, Math.max(left + 2, Math.round(right + dx)));
      if (handle.includes("n")) top = Math.max(0, Math.min(bottom - 2, Math.round(top + dy)));
      if (handle.includes("s")) bottom = Math.min(height, Math.max(top + 2, Math.round(bottom + dy)));
      place(chosen, left, top, right - left, bottom - top);
    }
    draw();
  });
  const drop = (event) => {
    if (!drag || event.pointerId !== drag.id) return;
    if (JSON.parse(drag.before)[0].some((a, i) => ["x", "y", "w", "h"].some((key) => a[key] !== areas[i][key]))) past.push(drag.before);
    drag = null;
    draw(true);
  };
  board.addEventListener("pointerup", drop);
  board.addEventListener("pointercancel", drop);
  board.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (!chosen || drag || event.ctrlKey || event.metaKey || !(step || event.key === "Delete")) return;
    event.preventDefault();
    const far = (event.shiftKey ? 10 : 1) * (turned ? -1 : 1);
    if (step) change(() => place(chosen, chosen.x + step[0] * far, chosen.y + step[1] * far));
    else remove();
  });

  // ── The side ──
  const remove = () => {
    if (areas.filter((a) => a.kind === chosen.kind).length === 1) return toggle(chosen.kind);
    change(() => { areas = areas.filter((a) => a !== chosen); chosen = null; });
  };
  const list = el("div", { class: "map-areas" }), about = el("div", { class: "map-about" }), hint = el("p", { class: "quiet", role: "status" });
  const undoButton = el("button", { type: "button", onclick: undo }, "Undo");
  const boxes = {};
  const drawSide = () => {
    const using = node.contains(document.activeElement) ? document.activeElement.dataset?.focus : null;
    list.replaceChildren(...map.kinds.flatMap(({ kind, title }) => {
      const mine = areas.filter((a) => a.kind === kind);
      const box = el("input", { type: "checkbox", "aria-label": `${title} on the jersey`, "data-focus": `on:${kind}`, onchange: () => toggle(kind) });
      box.checked = mine.length > 0;
      const button = (a, i) => el("button", { type: "button", disabled: !a, "aria-pressed": String(!!a && a === chosen), "data-focus": `area:${kind}:${i}`, onclick: () => { chosen = a; draw(true); } },
        el("span", { class: "dot", style: { backgroundColor: AREA_COLORS[kind] } }), title);
      return (mine.length ? mine : [null]).flatMap((a, i) => [i ? el("span") : box, button(a, i)]);
    }));
    const labels = { x: "Left", y: "Top", w: "Width", h: "Height" };
    about.replaceChildren(...(chosen ? [
      el("strong", {}, titles.get(chosen.kind)),
      el("div", { class: "map-numbers" }, Object.entries(labels).map(([key, label]) => {
        const input = boxes[key] = el("input", { type: "number", min: "xy".includes(key) ? 0 : 2, max: "xw".includes(key) ? width : height, step: 1, "data-focus": `box:${key}`,
          onchange: () => { if (input.value !== "" && Number.isFinite(input.valueAsNumber)) change(() => { const next = { ...chosen, [key]: input.valueAsNumber }; place(chosen, next.x, next.y, next.w, next.h); }); else draw(true); } });
        return el("label", {}, el("span", {}, label), input);
      })),
      chosen.rows && el("p", { class: "quiet" }, "This area has a shape of its own, which it keeps when you move or resize it." + (isBent(chosen) ? " Lettering isn't shown in it." : "")),
      el("div", { class: "row-buttons" },
        el("button", { type: "button", "data-focus": "center", onclick: () => change(() => place(chosen, Math.floor((width - chosen.w) / 2), chosen.y)) }, "Center"),
        chosen.rows && el("button", { type: "button", "data-focus": "plain", onclick: () => change(() => { chosen.rows = chosen.shape = null; }) }, "Make it a rectangle"),
        el("button", { type: "button", "data-focus": "remove", onclick: remove }, "Remove")),
    ] : [el("p", { class: "quiet" }, "Tick what this jersey has. Choose an area to move or resize it.")]).filter(Boolean));
    undoButton.disabled = !past.length;
    saveButton.disabled = saving || (!changed() && !map.from);
    if (using) [...node.querySelectorAll("[data-focus]")].find((one) => one.dataset.focus === using)?.focus({ preventScroll: true });
  };
  const overlaps = () => {
    const whole = areas.filter((a) => !a.rows), found = [];
    whole.forEach((a, i) => whole.slice(i + 1).forEach((b) => {
      if (a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h) found.push(`${titles.get(b.kind)} covers part of ${titles.get(a.kind).toLowerCase()}.`);
    }));
    return found.join(" ");
  };
  /** Draws the jersey and the areas, and with `side` everything beside them too. */
  const draw = (side) => {
    paintJersey();
    drawAreas();
    hint.textContent = overlaps();
    if (side) drawSide();
    if (chosen) for (const [key, input] of Object.entries(boxes)) input.value = chosen[key];
  };

  // ── The window ──
  const changed = () => JSON.stringify(areas) !== start;
  const save = async () => {
    saving = true;
    drawSide();
    try {
      const answer = await api(`/api/name-map/${numbers}`, { stamp: map.stamp, areas: areas.map(({ kind, x, y, w, h, shape, rows }) => ({ kind, x, y, w, h, shape: rows ? shape : null })) });
      node.close();
      showProblem(null);
      pictureRound++;
      note(`${answer.replaced ? "Replaced" : "Added"} ${answer.file} in your mod folder.`);
      if (teamSheet === page) page.build();
    } catch (error) {
      saving = false;
      problem.textContent = error.message;
      problem.hidden = false;
      drawSide();
    }
  };
  const leave = async () => {
    if (saving) return;
    if (changed() && !await dialog("Close without saving?", el("p", {}, "Your changes to this name map will be lost."), [{ label: "Close without saving", main: true, give: () => true }])) return;
    node.close();
  };
  const saveButton = el("button", { type: "button", class: "main", onclick: save }, "Save to mod folder");
  const problem = el("p", { class: "warn", role: "alert", hidden: true });
  const text = (key, label, props, clean) => {
    const input = el("input", { type: "text", ...props, oninput: () => { shown[key] = clean(input.value); paintJersey(); } });
    input.value = shown[key];
    return el("label", {}, el("span", {}, label), input);
  };
  const letter = el("select", { onchange: () => { shown.letter = letter.value; paintJersey(); } }, ["C", "A"].map((one) => el("option", {}, one)));
  const turn = el("input", { type: "checkbox", onchange: () => { turned = turn.checked; draw(); } });
  const node = el("dialog", { class: "tool map", "aria-label": "Edit the name map", onclose: () => node.remove(),
    oncancel: (event) => { event.preventDefault(); leave(); },
    onkeydown: (event) => { if ((event.ctrlKey || event.metaKey) && event.key === "z" && !event.target.matches("input[type=text]")) { event.preventDefault(); if (!drag) undo(); } } },
  el("h2", {}, `Name map of jersey ${numbers}`),
  el("div", { class: "map-body" },
    el("div", { class: "map-frame" }, el("div", { class: "map-board" }, canvas, board)),
    el("div", { class: "map-side" },
      map.from && el("p", { class: "warn" }, `This jersey has no name map yet, so this one starts as a copy of ${map.from}.`),
      list, about,
      el("label", { class: "check" }, together, "Keep both arms the same"),
      el("label", { class: "check" }, turn, "Turn the back upright"),
      el("fieldset", {}, el("legend", {}, "Try it with"), el("div", { class: "map-numbers map-try" },
        text("name", "Name", { maxlength: 16 }, (value) => value.toUpperCase()),
        text("number", "Number", { maxlength: 2, inputmode: "numeric" }, (value) => value.replace(/\D/g, "")),
        el("label", {}, el("span", {}, "Letter"), letter))),
      hint)),
  problem,
  el("div", { class: "buttons" }, undoButton, saveButton, el("button", { type: "button", onclick: leave }, "Cancel")));
  document.body.append(node);
  node.showModal();
  draw(true);
  board.focus({ preventScroll: true });
}
