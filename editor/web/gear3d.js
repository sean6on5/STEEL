// The 3D preview of goalie gear, drawn with WebGL. Each part has a texture with its details and up to
// three color masks. The red, green and blue in a mask say where the next three colors go.
"use strict";

const gear3d = (() => {
  const VERTEX = `#version 300 es
    layout(location=0) in vec3 position; layout(location=1) in vec3 facing; layout(location=2) in vec2 place;
    uniform mat4 view; uniform mat3 turn, pose; uniform vec3 from, to; out vec3 normal; out vec2 spot;
    void main() {
      normal = turn * (pose * facing);
      spot = place;
      gl_Position = view * vec4(pose * (position - from) + to, 1.0);
    }`;
  const FRAGMENT = `#version 300 es
    precision highp float;
    in vec3 normal; in vec2 spot; out vec4 result;
    uniform sampler2D details, mask0, mask1, mask2; uniform vec3 colors[9], under;
    vec3 dye(vec3 under, vec3 mask, vec3 a, vec3 b, vec3 c) {
      float all = mask.r + mask.g + mask.b;
      mask /= max(all, 1.0);
      return under * (1.0 - min(all, 1.0)) + mask.r * a + mask.g * b + mask.b * c;
    }
    void main() {
      vec3 color = dye(under, texture(mask0, spot).rgb, colors[0], colors[1], colors[2]);
      color = dye(color, texture(mask1, spot).rgb, colors[3], colors[4], colors[5]);
      color = dye(color, texture(mask2, spot).rgb, colors[6], colors[7], colors[8]);
      vec4 top = texture(details, spot);
      color = mix(color, top.rgb, top.a);
      vec3 n = normalize(gl_FrontFacing ? normal : -normal);
      float light = 0.62 + 0.13 * n.y + 0.36 * max(dot(n, normalize(vec3(0.35, 0.55, 0.9))), 0.0);
      result = vec4(min(color * light, 1.0), 1.0);
    }`;
  const SAMPLERS = ["details", "mask0", "mask1", "mask2"];
  let gl, formats, uniforms, blank, clear;
  const shapes = new Map(); // by model name
  const skins = new Map(); // by model name and number

  /** The canvas is kept and moved from player to player, as a browser only allows a few. */
  const canvas = document.createElement("canvas");
  canvas.className = "gear3d";
  canvas.tabIndex = 0;
  canvas.setAttribute("role", "img");
  canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); gl = undefined; shapes.clear(); skins.clear(); });
  canvas.addEventListener("webglcontextrestored", () => self.restored?.());

  /** False if this browser can't draw it. */
  function start() {
    if (gl !== undefined) return Boolean(gl);
    gl = canvas.getContext("webgl2", { antialias: true, alpha: true, premultipliedAlpha: false }) || null;
    const packed = gl?.getExtension("WEBGL_compressed_texture_s3tc");
    if (!packed) { gl = null; return false; }
    formats = { DXT1: packed.COMPRESSED_RGB_S3TC_DXT1_EXT, DXT3: packed.COMPRESSED_RGBA_S3TC_DXT3_EXT, DXT5: packed.COMPRESSED_RGBA_S3TC_DXT5_EXT };
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) { gl = null; return false; }
    gl.useProgram(program);
    uniforms = Object.fromEntries(["view", "turn", "pose", "from", "to", "colors", "under", ...SAMPLERS].map((name) => [name, gl.getUniformLocation(program, name)]));
    SAMPLERS.forEach((name, i) => gl.uniform1i(uniforms[name], i));
    gl.enable(gl.DEPTH_TEST);
    // Stand in for a mask or the details that something doesn't have.
    [blank, clear] = [255, 0].map((solid) => {
      const made = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, made);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([0, 0, 0, solid]));
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
      return made;
    });
    return true;
  }

  async function get(path) {
    const response = await fetch(path, { headers: { "X-Editor-Token": token } });
    return response.ok ? response : null;
  }

  /** Downloads something once. A failed try isn't kept, so it's tried again next time. */
  function once(kept, key, load) {
    if (!kept.has(key)) {
      const work = load().catch(() => null);
      kept.set(key, work);
      work.then((found) => { if (!found && kept.get(key) === work) kept.delete(key); });
    }
    return kept.get(key);
  }

  const shape = (model) => once(shapes, model, async () => {
    const response = await get(`/api/model/${model}`);
    if (!response) return null;
    const corners = Number(response.headers.get("X-Corners"));
    const data = await response.arrayBuffer();
    if (!start()) return null;
    const floats = new Float32Array(data, 0, corners * 8);
    const triangles = new Uint16Array(data, corners * 32);
    const vertices = gl.createVertexArray();
    gl.bindVertexArray(vertices);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, floats, gl.STATIC_DRAW);
    [[3, 0], [3, 12], [2, 24]].forEach(([size, at], i) => {
      gl.enableVertexAttribArray(i);
      gl.vertexAttribPointer(i, size, gl.FLOAT, false, 32, at);
    });
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, triangles, gl.STATIC_DRAW);
    const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < floats.length; i++) {
      if (i % 8 > 2) continue;
      low[i % 8] = Math.min(low[i % 8], floats[i]);
      high[i % 8] = Math.max(high[i % 8], floats[i]);
    }
    return { vertices, count: triangles.length, low, high };
  });

  const skin = (model, number) => once(skins, `${model}/${number}`, async () => {
    const response = await get(`/api/layers/${model}/${number}`);
    if (!response) return null;
    const layers = JSON.parse(response.headers.get("X-Layers"));
    const data = await response.arrayBuffer();
    if (!start()) return null;
    let at = 0;
    return layers.map(([kind, width, height, copies]) => {
      const made = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, made);
      for (let level = 0; level < copies; level++) {
        const [wide, high] = [Math.max(1, width >> level), Math.max(1, height >> level)];
        const size = Math.ceil(wide / 4) * Math.ceil(high / 4) * (kind === "DXT1" ? 8 : 16);
        gl.compressedTexImage2D(gl.TEXTURE_2D, level, formats[kind], wide, high, 0, new Uint8Array(data, at, size));
        at += size;
      }
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAX_LEVEL, copies - 1);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      return made;
    });
  });

  /** Frees the textures of gear that is no longer shown. */
  function forget(wanted) {
    for (const [key, work] of skins) {
      if (wanted.has(key)) continue;
      skins.delete(key);
      work.then((made) => made?.forEach((one) => gl?.deleteTexture(one)));
    }
  }

  /** parts: [{ shape, skin, colors, turned, at }], with nine [red, green, blue] from 0 to 1, or for something
      without textures { shape, plain }, with one. `around` is the shape whose middle it turns around, if not its own. `pose` has
      the columns of its rotation, and `at` is where the middle of the part goes. */
  function draw(parts, { turn, tilt, zoom }) {
    if (!start()) return;
    const ratio = window.devicePixelRatio || 1;
    const [width, height] = [Math.round(canvas.clientWidth * ratio), Math.round(canvas.clientHeight * ratio)];
    if (!width || !height) return;
    if (canvas.width !== width || canvas.height !== height) [canvas.width, canvas.height] = [width, height];
    gl.viewport(0, 0, width, height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (!parts.length) return;
    const centers = parts.map(({ shape, around = shape }) => around.low.map((v, i) => (v + around.high[i]) / 2));
    const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    parts.forEach(({ shape, pose, at }, n) => at.forEach((v, row) => {
      let middle = v, reach = 0;
      shape.low.forEach((from, i) => {
        middle += pose[i * 3 + row] * ((from + shape.high[i]) / 2 - centers[n][i]);
        reach += Math.abs(pose[i * 3 + row]) * (shape.high[i] - from) / 2;
      });
      low[row] = Math.min(low[row], middle - reach);
      high[row] = Math.max(high[row], middle + reach);
    }));
    const middle = low.map((v, i) => (v + high[i]) / 2);
    const [sizeX, sizeY, sizeZ] = low.map((v, i) => high[i] - v);
    const lens = 1 / Math.tan(0.24);
    const far = lens * Math.max(sizeY, sizeX * height / width) * 0.58 + sizeZ / 2;
    const distance = far / zoom;
    const [ct, st, cl, sl] = [Math.cos(turn), Math.sin(turn), Math.cos(tilt), Math.sin(tilt)];
    // Rows of the rotation: around the upright axis, then towards the viewer.
    const rows = [[ct, 0, st], [sl * st, cl, -sl * ct], [-cl * st, sl, cl * ct]];
    const moved = rows.map((row) => -row.reduce((sum, v, i) => sum + v * middle[i], 0));
    moved[2] -= distance;
    const [near, back] = [Math.max(0.01, distance - 3), distance + 3];
    const [a, b] = [(near + back) / (near - back), 2 * near * back / (near - back)];
    const view = [];
    for (let i = 0; i < 4; i++) {
      const [x, y, z] = rows.map((row, r) => i < 3 ? row[i] : moved[r]);
      view.push(x * lens * height / width, y * lens, z * a + (i === 3 ? b : 0), -z);
    }
    gl.uniformMatrix4fv(uniforms.view, false, view);
    gl.uniformMatrix3fv(uniforms.turn, false, [0, 1, 2].flatMap((i) => rows.map((row) => row[i])));
    parts.forEach((part, n) => {
      SAMPLERS.forEach((_, i) => {
        gl.activeTexture(gl.TEXTURE0 + i);
        gl.bindTexture(gl.TEXTURE_2D, part.skin ? part.skin[i] || blank : i ? blank : clear);
      });
      gl.uniformMatrix3fv(uniforms.pose, false, part.pose);
      gl.uniform3fv(uniforms.from, centers[n]);
      gl.uniform3fv(uniforms.to, part.at);
      gl.uniform3fv(uniforms.colors, (part.colors || Array(9).fill([0, 0, 0])).flat());
      gl.uniform3fv(uniforms.under, part.plain || [0, 0, 0]);
      gl.bindVertexArray(part.shape.vertices);
      gl.drawElements(gl.TRIANGLES, part.shape.count, gl.UNSIGNED_SHORT, 0);
    });
  }

  const self = { canvas, start, shape, skin, forget, draw, restored: null };
  return self;
})();

const VIEWS = { all: "Full set", pads: "Pads", blocker: "Blocker", trapper: "Trapper", stick: "Stick" };
const FRONT = { turn: -0.35, tilt: 0.2, zoom: 1 };
// The models are posed for a goalie's arms. Here the gloves go beside the pads, with their fronts to the viewer:
// the angle each is first seen from, and where its middle goes, for one on the left hand.
const POSES = { pads: null, blocker: { seen: -1.4, at: [0.68, 0.12, 0] }, trapper: { seen: -0.5, at: [0.64, 0.12, 0] } };
// The taped blade and knob of a stick are a model of their own. The game's exact tape colors aren't known.
const TAPE = ["#222222", "#ececec", "#1f4fb5", "#c4202b", "#f0cf1d", "#1f8a45", "#ee7a1c", "#79bdea", "#f08bb4", "#6a3a9c"];
// The stick is modeled lying flat. Here it stands on its edge below the rest, with the side of the blade to the viewer.
const STICK = { pose: [1, 0, 0, 0, 0, -1, 0, 1, 0], at: [0, -0.68, 0] };
const angle = { ...FRONT };
let gearView = "all"; // kept from player to player

/** What a goalie's pads, blocker, trapper and stick look like in their colors, to turn around with the mouse.
    Null if there are no models. Its `tint` shows a color that isn't chosen yet. */
function goaliePreview(page) {
  const { canvas } = gear3d;
  const side = (part) => {
    if (part === "pads" || part === "stick") return part;
    // Models are named for the hand they go on: 0 is the left, 1 the right.
    const catchesRight = valueOf(page, "hand") === 1;
    return `${part}_${(part === "trapper") === catchesRight ? 1 : 0}`;
  };
  const number = (part) => valueOf(page, part === "stick" ? "goalieStick" : part);
  const kinds = ["pads", "blocker", "trapper", "stick"].filter((part) => number(part) !== undefined);
  if (!schema.models.length || !kinds.length) return null;

  const trying = {};
  const missing = el("p", { class: "texture-none", role: "status" });
  const holder = el("div", { class: "gear3d-holder" });
  let parts = [], blade = null, waiting = 0, round = 0;

  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const colorsOf = (part) => Array.from({ length: 9 }, (_, i) => {
    const key = `color:${part}:${i}`;
    return rgb(trying[key] || valueOf(page, key) || "#000000");
  });
  const posed = (part) => {
    if (part === "stick") return STICK;
    if (!POSES[part]) return { pose: [1, 0, 0, 0, 1, 0, 0, 0, 1], at: [0, 0, 0] };
    const { seen, at: [x, y, z] } = POSES[part];
    const flip = side(part).endsWith("_1") ? -1 : 1;
    const [c, s] = [Math.cos(seen * flip - FRONT.turn), Math.sin(seen * flip - FRONT.turn)];
    return { pose: [c, 0, -s, 0, 1, 0, s, 0, c], at: [x * flip, y, z] };
  };
  const redraw = () => {
    waiting ||= requestAnimationFrame(() => {
      waiting = 0;
      if (canvas.parentNode !== holder) return;
      const drawn = parts.map((p) => ({ ...p, ...posed(p.part), colors: colorsOf(p.part) }));
      const stick = drawn.find((p) => p.part === "stick");
      if (stick && blade) drawn.push({ ...STICK, shape: blade, around: stick.shape, plain: rgb(TAPE[valueOf(page, "tape")] || TAPE[1]) });
      gear3d.draw(drawn, angle);
    });
  };
  const load = async () => {
    const mine = ++round;
    const shown = kinds.filter((part) => gearView === "all" || part === gearView);
    if (!gear3d.start()) { canvas.hidden = true; missing.textContent = "This window can't draw 3D previews."; return; }
    const found = await Promise.all(shown.map(async (part) => {
      const [shape, skin] = await Promise.all([gear3d.shape(side(part)), gear3d.skin(side(part), number(part))]);
      return { part, shape, skin };
    }));
    if (shown.includes("stick")) blade = await gear3d.shape("blade");
    if (mine !== round || canvas.parentNode !== holder) return;
    parts = found.filter((p) => p.shape && p.skin);
    gear3d.forget(new Set(kinds.map((part) => `${side(part)}/${number(part)}`)));
    const lacking = found.filter((p) => !parts.includes(p)).map((p) => p.shape
      ? `Your game files have no textures for ${p.part} #${number(p.part)}.`
      : `There is no ${p.part} model in the equipment models folder.`);
    missing.textContent = lacking.join(" ");
    canvas.hidden = !parts.length;
    canvas.setAttribute("aria-label", `3D preview: ${parts.map((p) => VIEWS[p.part]).join(", ")}`);
    redraw();
  };

  const turnBy = (across, down) => {
    angle.turn += across;
    angle.tilt = Math.max(-1.5, Math.min(1.5, angle.tilt + down));
    redraw();
  };
  const zoomBy = (times) => { angle.zoom = Math.max(0.6, Math.min(5, angle.zoom * times)); redraw(); };
  canvas.onpointerdown = (event) => { canvas.setPointerCapture(event.pointerId); };
  canvas.onpointermove = (event) => {
    if (canvas.hasPointerCapture(event.pointerId)) turnBy(event.movementX * 0.01, event.movementY * 0.01);
  };
  canvas.onkeydown = (event) => {
    const turns = { ArrowLeft: [-0.15, 0], ArrowRight: [0.15, 0], ArrowUp: [0, -0.15], ArrowDown: [0, 0.15] }[event.key];
    if (turns) turnBy(...turns);
    else if (event.key === "+" || event.key === "=") zoomBy(1.2);
    else if (event.key === "-") zoomBy(1 / 1.2);
    else return;
    event.preventDefault();
  };
  gear3d.restored = load;
  new ResizeObserver(redraw).observe(holder);

  const views = Object.entries(VIEWS).filter(([key]) => key === "all" || kinds.includes(key)).map(([key, title]) =>
    el("button", { type: "button", "data-view": key, onclick: () => { gearView = key; press(); load(); } }, title));
  const press = () => views.forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.view === gearView)));
  const node = el("div", { class: "preview3d" },
    el("div", { class: "row-buttons" }, el("div", { class: "switch" }, views),
      el("button", { type: "button", onclick: () => zoomBy(1.25), "aria-label": "Zoom in" }, "+"),
      el("button", { type: "button", onclick: () => zoomBy(1 / 1.25), "aria-label": "Zoom out" }, "\u2212"),
      el("button", { type: "button", onclick: () => { Object.assign(angle, FRONT); redraw(); } }, "Reset view"),
      el("span", { class: "quiet" }, "Drag to turn")),
    holder, missing);
  holder.append(canvas);
  press();

  let last = "";
  live(page, () => {
    for (const key of Object.keys(trying)) delete trying[key];
    const worn = JSON.stringify([valueOf(page, "hand"), ...kinds.map(number)]);
    if (worn !== last) { last = worn; load(); } else redraw();
  });
  return { node, tint(key, value) { trying[key] = value; redraw(); } };
}
