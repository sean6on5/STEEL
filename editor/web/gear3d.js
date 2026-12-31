// The 3D preview of what players wear, drawn with WebGL. Most gear has a texture with its details and up to
// three color masks. The red, green and blue in a mask say where the next three colors go.
"use strict";

const gear3d = (() => {
  const VERTEX = `#version 300 es
    layout(location=0) in vec3 position; layout(location=1) in vec3 facing; layout(location=2) in vec2 place;
    uniform mat4 view; uniform mat3 turn, pose; uniform vec3 from, to; out vec3 normal, point; out vec2 spot;
    void main() {
      normal = turn * (pose * facing);
      spot = place;
      point = turn * (pose * (position - from) + to);
      gl_Position = view * vec4(pose * (position - from) + to, 1.0);
    }`;
  const FRAGMENT = `#version 300 es
    precision highp float;
    in vec3 normal, point; in vec2 spot; out vec4 result;
    uniform sampler2D details, mask0, mask1, mask2, folds, print; uniform vec3 colors[9], under; uniform vec4 lens; uniform bool folded;
    // The way a fold faces is stored along the texture, so this finds which way the texture runs here.
    vec3 fold(vec3 n) {
      // Some maps are darker than the game's own, so flat is what the whole map is on average: its smallest copy.
      vec2 lean = (texture(folds, spot).ag - textureLod(folds, spot, 16.0).ag) * 2.0;
      vec3 px = dFdx(point), py = dFdy(point);
      vec2 sx = dFdx(spot), sy = dFdy(spot);
      vec3 across = cross(py, n) * sx.x + cross(n, px) * sy.x, down = cross(py, n) * sx.y + cross(n, px) * sy.y;
      float size = inversesqrt(max(max(dot(across, across), dot(down, down)), 1e-20));
      return normalize(across * size * lean.x - down * size * lean.y + n * sqrt(max(1.0 - dot(lean, lean), 0.05)));
    }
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
      float solid = lens.a > 0.0 ? max(top.a, lens.a) : 1.0;
      if (lens.a > 0.0) color = lens.rgb;
      color = mix(color, top.rgb, top.a);
      vec4 ink = texture(print, spot); // the name and numbers
      color = color * (1.0 - ink.a) + ink.rgb;
      vec3 n = normalize(gl_FrontFacing ? normal : -normal);
      if (folded) {
        if (gl_FrontFacing) n = fold(n);
        else color *= 0.35; // the inside of the clothes
      }
      float light = 0.62 + 0.13 * n.y + 0.36 * max(dot(n, normalize(vec3(0.35, 0.55, 0.9))), 0.0);
      float shine = lens.a > 0.0 ? 0.45 * pow(max(dot(n, normalize(vec3(0.18, 0.28, 0.95))), 0.0), 40.0) : 0.0;
      result = vec4(min(color * light + shine, 1.0), min(solid + shine, 1.0));
    }`;
  const BACKGROUND = [0.349, 0.38, 0.42]; // glass needs something behind it. The same as in style.css.
  const SAMPLERS = ["details", "mask0", "mask1", "mask2", "folds", "print"];
  const [FOLDS, PRINT] = [4, 5];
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
    formats = { CLEAR: packed.COMPRESSED_RGBA_S3TC_DXT1_EXT, DXT1: packed.COMPRESSED_RGB_S3TC_DXT1_EXT, DXT3: packed.COMPRESSED_RGBA_S3TC_DXT3_EXT, DXT5: packed.COMPRESSED_RGBA_S3TC_DXT5_EXT };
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
    uniforms = Object.fromEntries(["view", "turn", "pose", "from", "to", "colors", "under", "lens", "folded", ...SAMPLERS].map((name) => [name, gl.getUniformLocation(program, name)]));
    SAMPLERS.forEach((name, i) => gl.uniform1i(uniforms[name], i));
    gl.enable(gl.DEPTH_TEST);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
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

  /** The textures of one item. One that comes in its own colors has a single layer. */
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
        if (kind === "BGRA") {
          const pixels = new Uint8Array(data.slice(at, at += wide * high * 4));
          for (let i = 0; i < pixels.length; i += 4) [pixels[i], pixels[i + 2]] = [pixels[i + 2], pixels[i]];
          gl.texImage2D(gl.TEXTURE_2D, level, gl.RGBA, wide, high, 0, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
          continue;
        }
        const size = Math.ceil(wide / 4) * Math.ceil(high / 4) * (kind === "DXT1" ? 8 : 16);
        gl.compressedTexImage2D(gl.TEXTURE_2D, level, formats[model === "visor" && kind === "DXT1" ? "CLEAR" : kind], wide, high, 0, new Uint8Array(data, at, size));
        at += size;
      }
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAX_LEVEL, copies - 1);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      return made;
    });
  });

  /** Something the page has drawn, to go over a texture. `paint` gives a canvas, or null. */
  const print = (key, paint) => once(skins, key, async () => {
    const picture = await paint();
    if (!picture || !start()) return null;
    const made = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, made);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, picture);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    return [made];
  });

  /** Lets go of the textures of one item, as its file has changed. */
  function renew(model, number) {
    const key = `${model}/${number}`;
    skins.get(key)?.then((made) => made?.forEach((one) => gl?.deleteTexture(one)));
    skins.delete(key);
  }

  /** Frees the textures of gear that is no longer shown. */
  function forget(wanted) {
    for (const [key, work] of skins) {
      if (wanted.has(key)) continue;
      skins.delete(key);
      work.then((made) => made?.forEach((one) => gl?.deleteTexture(one)));
    }
  }

  /** parts: [{ shape, skin, colors, pose, at }], with nine [red, green, blue] from 0 to 1, or for something
      without textures { shape, plain }, with one. Clothes have `cloth`: their second texture is their folds, and they
      may have a `print`, from the function of that name, over the first. A visor's `lens` is its color and how solid it is.
      `around` is the shape whose middle it turns around, if not its own. `pose` has
      the columns of its rotation, and `at` is where the middle of the part goes. */
  function draw(parts, { turn, tilt, zoom }) {
    if (!start()) return;
    const ratio = window.devicePixelRatio || 1;
    const [width, height] = [Math.round(canvas.clientWidth * ratio), Math.round(canvas.clientHeight * ratio)];
    if (!width || !height) return;
    if (canvas.width !== width || canvas.height !== height) [canvas.width, canvas.height] = [width, height];
    gl.viewport(0, 0, width, height);
    gl.clearColor(...BACKGROUND, 1);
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
    // Glass goes last, over what is behind it.
    const order = parts.map((_, n) => n).sort((a, b) => Boolean(parts[a].lens) - Boolean(parts[b].lens));
    for (const n of order) {
      const part = parts[n];
      gl[part.lens ? "enable" : "disable"](gl.BLEND);
      gl.depthMask(!part.lens);
      gl.uniform4fv(uniforms.lens, part.lens || [0, 0, 0, 0]);
      SAMPLERS.forEach((_, i) => {
        gl.activeTexture(gl.TEXTURE0 + i);
        const own = i === PRINT ? part.print?.[0] || clear : i === FOLDS ? part.cloth && part.skin?.[1] || blank
          : part.cloth && i ? blank : part.skin ? part.skin[i] || blank : i ? blank : clear;
        gl.bindTexture(gl.TEXTURE_2D, own);
      });
      gl.uniform1i(uniforms.folded, part.cloth && part.skin?.[1] ? 1 : 0);
      gl.uniformMatrix3fv(uniforms.pose, false, part.pose);
      gl.uniform3fv(uniforms.from, centers[n]);
      gl.uniform3fv(uniforms.to, part.at);
      gl.uniform3fv(uniforms.colors, (part.colors || Array(9).fill([0, 0, 0])).flat());
      gl.uniform3fv(uniforms.under, part.plain || [0, 0, 0]);
      gl.bindVertexArray(part.shape.vertices);
      gl.drawElements(gl.TRIANGLES, part.shape.count, gl.UNSIGNED_SHORT, 0);
    }
    gl.depthMask(true); // clearing needs it
  }

  const self = { canvas, get, start, shape, skin, print, renew, forget, draw, restored: null };
  return self;
})();

const FRONT = { turn: -0.35, tilt: 0.2, zoom: 1 };
const angle = { ...FRONT };
const gearView = { goalie: "all", skater: "all", team: "all", uniform: "all" }; // kept from player to player
// Only goalies from before masks have this style, such as Terry Sawchuk, and the game has no model for it.
const NO_MASK = 8;
const UNTURNED = [1, 0, 0, 0, 1, 0, 0, 0, 1];
// The game's exact tape colors aren't known.
const TAPE = ["#222222", "#ececec", "#1f4fb5", "#c4202b", "#f0cf1d", "#1f8a45", "#ee7a1c", "#79bdea", "#f08bb4", "#6a3a9c"];
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
/** Turned around the upright axis, so that it's seen from `seen` when the view is reset. */
const upright = (seen) => {
  const [c, s] = [Math.cos(seen - FRONT.turn), Math.sin(seen - FRONT.turn)];
  return [c, 0, -s, 0, 1, 0, s, 0, c];
};

/** Gear in 3D, to turn around with the mouse. Null if there are no models for it, or this window can't draw it.
    `parts` has for each part { title, number, pieces }. `number` gives the one that's worn, and `pieces` the models
    it's made of: { model, skin, colors, plain, around, extra, pose, at, cloth, print }. `print` is a key and what
    draws it. `skin` is where its textures are, and an
    `extra` piece may be missing. `each` is the number of the model, for parts with several. `ready` gets what the colors need, if that has to be asked for first. */
function gearPreview(page, who, parts, { ready, note } = {}) {
  const { canvas } = gear3d;
  const kinds = Object.keys(parts).filter((part) => parts[part].number() !== undefined);
  // Parts without `models` have theirs in the game files.
  if (!gear3d.start() || !kinds.some((part) => !parts[part].models || schema.models.some((name) => parts[part].models.test(name)))) return null;

  const missing = el("p", { class: "texture-none", role: "status" });
  const holder = el("div", { class: "gear3d-holder" });
  let shown = [], waiting = 0, round = 0;

  const redraw = () => {
    waiting ||= requestAnimationFrame(() => {
      waiting = 0;
      if (canvas.parentNode !== holder) return;
      gear3d.draw(shown.map((piece) => ({ ...piece, colors: piece.colors?.().map(rgb), plain: piece.plain && rgb(piece.plain()) })), angle);
    });
  };
  const load = async () => {
    const mine = ++round;
    const view = kinds.includes(gearView[who]) ? gearView[who] : "all";
    if (!gear3d.start()) { canvas.hidden = true; missing.textContent = "This window can't draw 3D previews."; return; }
    const wanted = kinds.filter((part) => view === "all" || part === view);
    const [found] = await Promise.all([Promise.all(wanted.map(async (part) => {
      const pieces = await Promise.all(parts[part].pieces().map(async (piece) => {
        const [shape, skin, around, print] = await Promise.all([gear3d.shape(piece.model), piece.skin && gear3d.skin(...piece.skin),
          piece.around && gear3d.shape(piece.around), piece.print && gear3d.print(...piece.print)]);
        return { ...piece, shape, skin, around: around || shape, print };
      }));
      return { part, pieces };
    })), ready?.()]);
    if (mine !== round || canvas.parentNode !== holder) return;
    const works = (piece) => piece.shape && (piece.skin || piece.plain);
    const lacking = [];
    shown = [];
    for (const { part, pieces } of found) {
      const bad = pieces.find((piece) => !piece.extra && !works(piece));
      if (!bad) shown.push(...pieces.filter(works));
      else if (!parts[part].models) lacking.push(`Your game files have no ${bad.shape ? "texture" : "3D model"} for the ${parts[part].title.toLowerCase()}.`);
      else lacking.push(bad.shape ? `Your game files have no textures for ${part} #${parts[part].number()}.`
        : `There is no model for ${part}${parts[part].each ? ` #${parts[part].each()}` : ""} in the equipment models folder.`);
    }
    gear3d.forget(new Set(kinds.flatMap((part) => parts[part].pieces().flatMap((piece) => [piece.skin?.join("/"), piece.print?.[0]]).filter(Boolean))));
    missing.textContent = [...lacking, shown.length || !lacking.length ? note?.(view) : ""].filter(Boolean).join(" ");
    canvas.hidden = !shown.length;
    canvas.setAttribute("aria-label", `3D preview: ${view === "all" ? "full set" : parts[view].title}`);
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

  const views = [["all", who === "uniform" ? "Full uniform" : "Full set"], ...kinds.filter((part) => !parts[part].hidden).map((part) => [part, parts[part].title])].map(([key, title]) =>
    el("button", { type: "button", "data-view": key, onclick: () => { gearView[who] = key; press(); load(); } }, title));
  const press = () => views.forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.view === gearView[who])));
  const node = el("div", { class: "preview3d" },
    el("div", { class: "row-buttons" }, kinds.length > 1 && el("div", { class: "switch" }, views),
      el("button", { type: "button", onclick: () => zoomBy(1.25), "aria-label": "Zoom in" }, "+"),
      el("button", { type: "button", onclick: () => zoomBy(1 / 1.25), "aria-label": "Zoom out" }, "\u2212"),
      el("button", { type: "button", onclick: () => { Object.assign(angle, FRONT); redraw(); } }, "Reset view"),
      el("span", { class: "quiet" }, "Drag to turn")),
    holder, missing);
  holder.append(canvas);
  press();

  let last = "";
  live(page, () => {
    const worn = JSON.stringify([valueOf(page, "hand"), ...kinds.flatMap((part) => parts[part].pieces().map((piece) => [piece.model, piece.skin]))]);
    if (worn !== last) { last = worn; load(); } else redraw();
  });
  return { node, redraw, load };
}

/** What a goalie's mask, pads, blocker, trapper and stick look like in their colors. Its `tint` shows a color that
    isn't chosen yet. */
function goaliePreview(page) {
  const trying = {};
  live(page, () => { for (const key of Object.keys(trying)) delete trying[key]; });
  const colors = (part) => () => Array.from({ length: 9 }, (_, i) => {
    const key = `color:${part}:${i}`;
    return trying[key] || valueOf(page, key) || "#000000";
  });
  // The models are posed for a goalie's arms. Here the gloves go beside the pads, with their fronts to the viewer:
  // the angle each is first seen from, and where its middle goes, for one on the left hand.
  const glove = (part, seen, [x, y, z]) => () => {
    // Models are named for the hand they go on: 0 is the left, 1 the right.
    const right = (part === "trapper") === (valueOf(page, "hand") === 1);
    const [flip, model] = right ? [-1, `${part}_1`] : [1, `${part}_0`];
    return [{ model, skin: [model, valueOf(page, part)], colors: colors(part), pose: upright(seen * flip), at: [x * flip, y, z] }];
  };
  // The stick is modeled lying flat. Here it stands on its edge below the rest, with the side of the blade to the
  // viewer. Its taped blade and knob are a model of their own.
  const lying = { pose: [1, 0, 0, 0, 0, -1, 0, 1, 0], at: [0, -0.68, 0] };
  // Everything of a mask is drawn in its paint, and a little larger than it is.
  const style = () => valueOf(page, "maskStyle") ?? 0;
  const mask = () => {
    const n = style();
    if (n === NO_MASK) return [];
    const worn = { around: `mask_${n}`, skin: [`mask_${n}`, valueOf(page, "mask")], pose: UNTURNED.map((v) => v * 1.25), at: [-0.66, 0.42, 0] };
    return [{ ...worn, model: `mask_${n}` }, { ...worn, model: `cage_${n}`, extra: true },
      ...(valueOf(page, "neck") ? [{ ...worn, model: `neck_${n}`, extra: true }] : [])];
  };
  const shown = gearPreview(page, "goalie", {
    mask: { title: "Mask", models: /^mask_/, each: style, number: () => valueOf(page, "mask"), pieces: mask },
    pads: { title: "Pads", models: /^pads$/, number: () => valueOf(page, "pads"),
      pieces: () => [{ model: "pads", skin: ["pads", valueOf(page, "pads")], colors: colors("pads"), pose: UNTURNED, at: [0, 0, 0] }] },
    blocker: { title: "Blocker", models: /^blocker_/, number: () => valueOf(page, "blocker"), pieces: glove("blocker", -1.4, [0.68, -0.02, 0]) },
    trapper: { title: "Trapper", models: /^trapper_/, number: () => valueOf(page, "trapper"), pieces: glove("trapper", -0.5, [0.64, -0.02, 0]) },
    stick: { title: "Stick", models: /^stick$/, number: () => valueOf(page, "goalieStick"), pieces: () => [
      { ...lying, model: "stick", skin: ["stick", valueOf(page, "goalieStick")], colors: colors("stick") },
      { ...lying, model: "blade", around: "stick", plain: () => TAPE[valueOf(page, "tape")] || TAPE[1], extra: true }] },
  }, { note: (view) => style() === NO_MASK && ["all", "mask"].includes(view) ? "This goalie wears no mask." : "" });
  return shown && { node: shown.node, load: shown.load, tint(key, value) { trying[key] = value; shown.redraw(); } };
}

/** What a skater's helmet, gloves, skates and stick look like. Gloves and helmets are in the team's own colors. */
function skaterPreview(page, team) {
  const NO_VISOR = 2;
  const NO_TEAM = ["#9a9da1", "#3a3c40", "#d6d8da"]; // stand in for the colors of a team that has none
  let dyes = {}, asked = "";
  const colors = (part) => () => dyes[part] || Array.from({ length: 9 }, (_, i) => NO_TEAM[i % 3]);
  const ready = async () => {
    const wanted = team ? `/api/team-gear/${team.id}` : "";
    if (wanted === asked) return;
    const found = wanted ? await gear3d.get(wanted).then((response) => response?.json()).catch(() => null) : {};
    [dyes, asked] = [found || {}, found ? wanted : ""];
  };
  const note = (view) => {
    const dyed = ["gloves", "helmet"].filter((part) => valueOf(page, part) !== undefined && (view === "all" || view === part));
    const without = dyed.filter((part) => !dyes[part]);
    if (!dyed.length) return "";
    if (!team) return "This player has no team, so team colors are shown in gray.";
    return without.length ? `The roster has no ${without.join(" or ")} colors for ${team.name}, so they are shown in gray.` : "";
  };
  const hand = () => valueOf(page, "hand") === 1 ? 1 : 0;
  // Everything but the stick is drawn larger than it is, as the stick is so long.
  const larger = (pose) => pose.map((v) => v * 1.4);
  // Gloves are modeled with the fingers forward. Here they point down, with the back of the hand to the viewer.
  const glove = (side, x) => ({ model: `gloves_${side}`, skin: ["gloves", valueOf(page, "gloves")], colors: colors("gloves"),
    pose: larger([1, 0, 0, 0, 0, 1, 0, -1, 0]), at: [x, 0, 0] });
  const skates = { around: "skates", pose: larger(upright(-1.0)), at: [0.6, 0, 0] };
  const lying = { at: [0, -0.38, 0] };
  const flat = () => hand() ? [1, 0, 0, 0, 0, 1, 0, -1, 0] : [1, 0, 0, 0, 0, -1, 0, 1, 0];
  return gearPreview(page, "skater", {
    helmet: { title: "Helmet", models: /^helmet_/, each: () => valueOf(page, "helmet"), number: () => valueOf(page, "helmet"), pieces: () => {
      // A strap is drawn in the helmet's own texture. The lens is clear in a visor's texture, whatever its tint.
      const n = valueOf(page, "helmet");
      const worn = { around: `helmet_${n}`, skin: ["helmet", n], colors: colors("helmet"), pose: larger(upright(-0.6)), at: [-0.6, 0, 0] };
      const lens = valueOf(page, "tint") === 1 ? [0.06, 0.07, 0.09, 0.6] : [0.8, 0.87, 0.92, 0.16];
      return [{ ...worn, model: `helmet_${n}` }, { ...worn, model: `chinstrap_${n}`, extra: true },
        ...(valueOf(page, "visor") === NO_VISOR ? [] : [
          { ...worn, model: `visor_${n}_${valueOf(page, "visor") ?? 0}`, skin: ["visor", valueOf(page, "tint") ?? 0], colors: undefined, lens, extra: true }])];
    } },
    gloves: { title: "Gloves", models: /^gloves$/, number: () => valueOf(page, "gloves"), pieces: () => [glove(0, 0.16), glove(1, -0.16)] },
    skates: { title: "Skates", models: /^skates$/, number: () => valueOf(page, "skates"), pieces: () => [
      { ...skates, model: "skates", skin: ["skates", valueOf(page, "skates")] },
      { ...skates, model: `tongue_${valueOf(page, "tongue")}`, skin: ["skates", valueOf(page, "skates")], extra: true },
      { ...skates, model: "laces", plain: () => "#e4e4e0", extra: true }] },
    stick: { title: "Stick", models: /^playerstick_/, number: () => valueOf(page, "stick"), pieces: () => [
      { ...lying, pose: flat(), model: `playerstick_${hand()}`, around: `playerstick_${hand()}`, skin: ["playerstick", valueOf(page, "stick")] },
      { ...lying, pose: flat(), model: `playertape_${hand()}`, around: `playerstick_${hand()}`, plain: () => TAPE[valueOf(page, "tape")] || TAPE[0], extra: true }] },
  }, { ready, note });
}
