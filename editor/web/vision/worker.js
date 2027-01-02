"use strict";
// Cuts a player out of a portrait photo, in its own thread so the editor keeps working.
// The cutout always has the same size, with the eyes and chin in the same place. editor/cards.py puts it on the card.

const WIDTH = 640, HEIGHT = 576, EYES = [320, 246], EYES_TO_CHIN = 148.5; // the same as in cards.py
const LEFT_EYE = [33, 133, 159, 145], RIGHT_EYE = [362, 263, 386, 374], CHIN = 152; // points of MediaPipe's face
const DETECT_SIDE = 1280;

let ready = null;
function load() {
  ready ||= (async () => {
    importScripts("/vision/ort.wasm.min.js");
    ort.env.wasm.numThreads = 1;
    ort.env.wasm.wasmPaths = "/vision/";
    const { FaceLandmarker, FilesetResolver } = await import("/vision/vision_bundle.mjs");
    const files = await FilesetResolver.forVisionTasks("/vision");
    const [faces, matting] = await Promise.all([
      FaceLandmarker.createFromOptions(files, {
        baseOptions: { modelAssetPath: "/vision/face_landmarker.task", delegate: "CPU" }, runningMode: "IMAGE", numFaces: 1 }),
      ort.InferenceSession.create("/vision/modnet.onnx", { executionProviders: ["wasm"] }),
    ]);
    return { faces, matting };
  })();
  ready.catch(() => { ready = null; });
  return ready;
}

/** A canvas's pen. */
function paper(width, height) {
  const pen = new OffscreenCanvas(width, height).getContext("2d", { willReadFrequently: true });
  pen.imageSmoothingQuality = "high";
  return pen;
}

onmessage = async ({ data: photo }) => {
  try {
    const pixels = await cutOut(photo);
    postMessage({ width: WIDTH, height: HEIGHT, pixels }, [pixels.buffer]);
  } catch (error) {
    postMessage({ error: error.forPerson ? error.message : `The portrait couldn't be made: ${error.message || error}` });
  }
};

function fail(message) {
  throw Object.assign(new Error(message), { forPerson: true });
}

async function cutOut(photo) {
  const { faces, matting } = await load();
  const { eyes, chin, cleared } = findFace(faces, photo);
  // Put the eyes and the chin where they belong.
  const scale = EYES_TO_CHIN / (chin - eyes[1]);
  const left = EYES[0] - eyes[0] * scale, top = EYES[1] - eyes[1] * scale;
  const pen = paper(WIDTH, HEIGHT);
  pen.drawImage(photo, left, top, photo.width * scale, photo.height * scale);
  const pixels = pen.getImageData(0, 0, WIDTH, HEIGHT).data;
  if (cleared) return pixels;
  const inside = [Math.max(0, Math.ceil(left)), Math.max(0, Math.ceil(top)),
    Math.min(WIDTH, Math.floor(left + photo.width * scale)), Math.min(HEIGHT, Math.floor(top + photo.height * scale))];
  stretch(pixels, inside);
  return clean(pixels, await matte(matting, pixels), inside);
}

/** Where the eyes and the chin are, and whether the photo has a see-through background already. */
function findFace(faces, photo) {
  const scale = Math.min(1, DETECT_SIDE / Math.max(photo.width, photo.height));
  const width = Math.max(1, Math.round(photo.width * scale)), height = Math.max(1, Math.round(photo.height * scale));
  const pen = paper(width, height);
  pen.drawImage(photo, 0, 0, width, height);
  const { data } = pen.getImageData(0, 0, width, height);
  let empty = 0;
  for (let i = 3; i < data.length; i += 4) empty += data[i] < 5;
  // Behind a cut out player, one of these is different enough from the hair.
  for (const shade of ["#7f7f7f", "#dcdcdc", "#232323"]) {
    pen.globalCompositeOperation = "copy";
    pen.fillStyle = shade;
    pen.fillRect(0, 0, width, height);
    pen.globalCompositeOperation = "source-over";
    pen.drawImage(photo, 0, 0, width, height);
    const [points] = faces.detect(pen.canvas).faceLandmarks;
    if (!points) continue;
    const middle = [...LEFT_EYE, ...RIGHT_EYE].map((i) => points[i]);
    const eyes = ["x", "y"].map((way) => middle.reduce((sum, point) => sum + point[way], 0) / middle.length);
    eyes[0] *= photo.width;
    eyes[1] *= photo.height;
    const chin = points[CHIN].y * photo.height;
    if (chin - eyes[1] < 8) break;
    return { eyes, chin, cleared: empty > data.length / 4 * 0.02 };
  }
  return fail("No face was found in that photo. Use one where the player looks at the camera, or choose Vintage card.");
}

/** Repeats the photo's edges outwards, so that where it ends doesn't look like something in it. */
function stretch(pixels, [left, top, right, bottom]) {
  const all = new Uint32Array(pixels.buffer), old = all.slice();
  for (let y = 0; y < HEIGHT; y++) {
    const from = Math.min(Math.max(y, top), bottom - 1) * WIDTH;
    for (let x = 0; x < WIDTH; x++) all[y * WIDTH + x] = old[from + Math.min(Math.max(x, left), right - 1)];
  }
}

/** How much of each pixel is the player, from 0 to 1. */
async function matte(matting, pixels) {
  const size = WIDTH * HEIGHT, input = new Float32Array(size * 3);
  for (let i = 0; i < size; i++) for (let c = 0; c < 3; c++) input[c * size + i] = pixels[i * 4 + c] / 127.5 - 1;
  const answer = await matting.run({ [matting.inputNames[0]]: new ort.Tensor("float32", input, [1, 3, HEIGHT, WIDTH]) });
  return answer[matting.outputNames[0]].data;
}

/** The player alone. The background's color is taken out of hair and edges too, as it would show as a glow. */
function clean(pixels, matte, [left, top, right, bottom]) {
  const size = WIDTH * HEIGHT;
  const alpha = matte.map((a) => Math.min(1, Math.max(0, (a - 0.12) / 0.8)));
  if (alpha[EYES[1] * WIDTH + EYES[0]] < 0.9) fail("The player couldn't be told apart from the background in that photo. Try another one.");
  const colors = [0, 1, 2].map((c) => Float32Array.from({ length: size }, (_, i) => pixels[i * 4 + c] / 255));
  const behind = nearby(colors, alpha.map((a) => (a < 0.02 ? 1 : 0)), 6.4);
  const solid = nearby(colors, alpha.map((a) => (a > 0.97 ? 1 : 0)), 2.6);
  const out = new Uint8ClampedArray(size * 4);
  for (let y = top; y < bottom; y++) {
    for (let x = left; x < right; x++) {
      const i = y * WIDTH + x, a = alpha[i];
      if (!a) continue;
      const own = Math.min(1, Math.max(0, (a - 0.2) / 0.6));
      for (let c = 0; c < 3; c++) {
        const seen = colors[c][i];
        const freed = Math.min(1, Math.max(0, (seen - (1 - a) * behind[c][i]) / Math.max(a, 0.05)));
        out[i * 4 + c] = 255 * (a > 0.995 ? seen : freed * own + solid[c][i] * (1 - own));
      }
      out[i * 4 + 3] = 255 * a;
    }
  }
  return out;
}

/** For every pixel, the color around it of those that count. Where none are close, it's from farther away. */
function nearby(colors, counts, sigma) {
  let found = null;
  for (const wide of [sigma * 8, sigma * 2.5, sigma]) {
    const weight = blurred(counts, wide);
    const now = colors.map((color) => blurred(color.map((v, i) => v * counts[i]), wide));
    found = now.map((color, c) => color.map((v, i) => {
      const sure = found ? Math.min(1, weight[i] * 20) : 1;
      return sure * v / Math.max(weight[i], 1e-5) + (found ? (1 - sure) * found[c][i] : 0);
    }));
  }
  return found;
}

/** Three box blurs come close to a Gaussian one. */
function blurred(values, sigma) {
  const reach = Math.max(1, Math.round((Math.sqrt(4 * sigma * sigma + 1) - 1) / 2));
  let now = values;
  for (let round = 0; round < 3; round++) {
    now = boxed(now, WIDTH, HEIGHT, 1, WIDTH, reach);
    now = boxed(now, HEIGHT, WIDTH, WIDTH, 1, reach);
  }
  return now;
}

function boxed(values, length, lines, step, next, reach) {
  const out = new Float32Array(values.length), whole = 2 * reach + 1;
  for (let line = 0; line < lines; line++) {
    const start = line * next, at = (i) => values[start + Math.min(length - 1, Math.max(0, i)) * step];
    let sum = 0;
    for (let i = -reach; i <= reach; i++) sum += at(i);
    for (let i = 0; i < length; i++) {
      out[start + i * step] = Math.max(0, sum / whole);
      sum += at(i + reach + 1) - at(i - reach);
    }
  }
  return out;
}
