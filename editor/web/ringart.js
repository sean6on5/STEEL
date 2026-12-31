"use strict";
// Draws the animations of a power ring and packs them for the game. From the Power Ring Maker of the recomp project.
// `t` is the design of all seven rings and `r` of one. rings.js has the page it's used on.

const RingArt = (() => {
  const W = 256,
    H = 32,
    N = 32; // the size of a frame, and how many there are
  const PACKED = 174792;
  const ANIMS = [
    [
      "Old scoreboard",
      [
        ["pop", "Words pop up one by one"],
        ["popflash", "Words pop up, then flash"],
        ["poppulse", "Words pop up, then pulse"],
        ["single", "One word at a time"],
        ["pulse", "Color pulse"],
        ["swap", "Color switch"],
        ["flash", "Flash"],
        ["still", "Still"],
      ],
    ],
    [
      "Modern",
      [
        ["zoom", "Zoom in and fade"],
        ["whip", "Whip across"],
        ["drop", "Drop in"],
        ["build", "Words fade in"],
        ["type", "Letter by letter"],
        ["scrollL", "Scroll left"],
        ["scrollR", "Scroll right"],
        ["scrollU", "Scroll up"],
        ["scrollD", "Scroll down"],
        ["wave", "Wave"],
        ["giant", "Giant pass"],
      ],
    ],
  ];
  const TWO_COLORS = ["pulse", "poppulse", "swap"]; // the ones that change to a second color
  /** Seven that a board without video could show. */
  const OLD_BOARD = ["popflash", "pulse", "poppulse", "pop", "single", "still", "flash"];
  const BACKS = [
    ["stripes", "Stripes"],
    ["bars", "Top and bottom bars"],
    ["fade", "Fade"],
    ["solid", "Solid"],
    ["logos", "Faded logos"],
  ];
  const SHOWS = [
    ["text", "Text"],
    ["logo", "Logo"],
    ["both", "Logo and text"],
  ];
  // Family, name in the list and weight. One without a bold of its own can be another family with thicker lines.
  const FONTS = [
    ["Source Sans 3", "Arena (like the original)", 800],
    ["Anton", "Anton", 400],
    ["Oswald", "Oswald", 700],
    ["Saira Condensed", "Saira Condensed", 800],
    ["Russo One", "Russo One", 400],
    ["Graduate", "Varsity", 400],
    ["Varsity Bold", "Varsity Bold", 400, "Graduate", 1.5],
    ["Press Start 2P", "Retro pixel", 400],
    ["*", "Installed font…", 700],
  ];
  /** The seven rings as the original game has them. */
  const originalRings = () =>
    [
      ["GOAL", "zoom"],
      ["POWERPLAY", "whip"],
      ["WE WIN", "zoom"],
      ["[GO] {TEAM} [GO]", "drop"],
      ["MAKE SOME NOISE", "build", { speakers: true }],
      ["{TEAM}", "zoom", { show: "logo" }],
      ["{TEAM}", "giant", { show: "logo", back: "logos" }],
    ].map(([text, anim, o]) =>
      Object.assign({ text, anim, show: "text", back: "stripes", size: 100, speed: 1, copies: 0, speakers: false, own: null, second: null }, o),
    );
  // By number: the name on the ring, and its main, line and lower color, read from the original game's files.
  const STOCK = {
    0: ["DUCKS", "#000000", "#857547", "#9c4c18"], // Anaheim Ducks
    1: ["JETS", "#08215a", "#a0a3a5", "#006dbd"], // Winnipeg Jets
    2: ["BRUINS", "#1d191a", "#1d191a", "#bd9518"], // Boston Bruins
    3: ["SABRES", "#00266a", "#00266a", "#cdaa39"], // Buffalo Sabres
    4: ["FLAMES", "#a62120", "#000000", "#deb208"], // Calgary Flames
    5: ["CANES", "#990002", "#d2d2d2", "#100000"], // Carolina Hurricanes
    6: ["HAWKS", "#121212", "#d5d6d5", "#b01820"], // Chicago Blackhawks
    7: ["AVS", "#0869ac", "#a0a3a5", "#4e1a20"], // Colorado Avalanche
    8: ["JACKETS", "#101f3f", "#c5c6c5", "#9c0c08"], // Columbus Blue Jackets
    9: ["STARS", "#00814c", "#737173", "#00150c"], // Dallas Stars
    10: ["WINGS", "#670d1a", "#670d1a", "#670d1a"], // Detroit Red Wings
    11: ["OILERS", "#003a96", "#e6eae6", "#ee7d18"], // Edmonton Oilers
    12: ["CATS", "#102d5c", "#c7243e", "#deaa10"], // Florida Panthers
    13: ["KINGS", "#000000", "#9e9da1", "#ffffff"], // Los Angeles Kings
    14: ["WILD", "#002310", "#a60e05", "#d5b65a"], // Minnesota Wild
    15: ["HABS", "#182c6a", "#cdcecd", "#9c0010"], // Montreal Canadiens
    16: ["PREDS", "#002462", "#002462", "#d5aa20"], // Nashville Predators
    17: ["DEVILS", "#000000", "#d5d6d5", "#b41420"], // New Jersey Devils
    18: ["ISLES", "#023d88", "#dedede", "#bd6918"], // New York Islanders
    19: ["RANGERS", "#105a9e", "#dedede", "#b40420"], // New York Rangers
    20: ["SENS", "#d51439", "#000000", "#cda120"], // Ottawa Senators
    21: ["FLYERS", "#020205", "#eeeae6", "#f68939"], // Philadelphia Flyers
    22: ["COYOTES", "#8e1020", "#000000", "#cdc6b4"], // Arizona Coyotes
    23: ["PENGUINS", "#1d1e1d", "#dedede", "#bdb28b"], // Pittsburgh Penguins
    24: ["BLUES", "#101a3e", "#cda539", "#084094"], // St. Louis Blues
    25: ["SHARKS", "#024d57", "#a48129", "#000000"], // San Jose Sharks
    26: ["BOLTS", "#123578", "#123578", "#bbbec5"], // Tampa Bay Lightning
    27: ["LEAFS", "#15306d", "#15306d", "#cdd2cd"], // Toronto Maple Leafs
    28: ["CANUCKS", "#002d75", "#b4b6b4", "#08774a"], // Vancouver Canucks
    29: ["CAPITALS", "#00215a", "#cdd2cd", "#bd1029"], // Washington Capitals
    30: ["ALL-STARS", "#293762", "#949194", "#641420"], // All-Stars (30)
    31: ["ALL-STARS", "#293762", "#949194", "#641420"], // All-Stars (31)
    999: ["EA SPORTS", "#004283", "#8b9194", "#941410"], // EA Sports (999)
  };
  const mk = (w, h) => {
    const c = document.createElement("canvas");
    c.width = Math.max(1, Math.ceil(w));
    c.height = Math.max(1, Math.ceil(h));
    return c;
  };
  function trim(im) {
    const k = Math.min(1, 512 / Math.max(im.width, im.height)),
      w = Math.round(im.width * k),
      h = Math.round(im.height * k),
      c = mk(w, h),
      x = c.getContext("2d", { willReadFrequently: true });
    x.imageSmoothingQuality = "high";
    x.drawImage(im, 0, 0, w, h);
    const d = x.getImageData(0, 0, w, h).data;
    let a = w,
      b = h,
      r = -1,
      s = -1;
    for (let i = 0; i < h; i++)
      for (let j = 0; j < w; j++)
        if (d[(i * w + j) * 4 + 3] > 12) {
          if (j < a) a = j;
          if (j > r) r = j;
          if (i < b) b = i;
          if (i > s) s = i;
        }
    if (r < 0) return c;
    const o = mk(r - a + 1, s - b + 1);
    o.getContext("2d").drawImage(c, -a, -b);
    return o;
  }
  function tint(c, col) {
    const o = mk(c.width, c.height),
      x = o.getContext("2d");
    x.drawImage(c, 0, 0);
    x.globalCompositeOperation = "source-in";
    x.fillStyle = col;
    x.fillRect(0, 0, o.width, o.height);
    return o;
  }
  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.substr(i, 2), 16));
  const mix = (a, b, t) => {
    a = hex(a);
    b = hex(b);
    return (
      "#" +
      a
        .map((v, i) =>
          Math.round(v + (b[i] - v) * t)
            .toString(16)
            .padStart(2, "0"),
        )
        .join("")
    );
  };
  const Q = 4; // sprites are drawn at 4x so zooms stay sharp
  function fontOf(t) {
    const f = FONTS.find((f) => f[0] === t.font) || FONTS[0];
    return f[0] === "*"
      ? [`"${(t.cfont || "Impact").replace(/["\\]/g, "")}",Impact,sans-serif`, 700]
      : [`"${f[3] || f[0]}",sans-serif`, f[2], f[4] || 0];
  }
  const meas = mk(1, 1).getContext("2d");
  /* Build the pieces of one ring: words, letters or a logo, each with its own little canvas and its place in the line */
  function pieces(t, r, logo, col, letters) {
    const [fam, wt, thick = 0] = fontOf(t),
      out = [];
    let x = 0;
    const big = r.anim === "giant" || r.anim === "scrollU" || r.anim === "scrollD";
    const wantLogo = r.show !== "text" && logo,
      wantText = r.show !== "logo" || !logo;
    if (wantLogo) {
      const hh = r.show === "logo" ? (big ? 46 : 27) : 25,
        k = Math.min(hh / logo.height, (big ? 80 : r.show === "logo" ? 90 : 60) / logo.width),
        w = logo.width * k,
        h = logo.height * k,
        p = 3;
      const c = mk((w + 2 * p) * Q, (h + 2 * p) * Q),
        g = c.getContext("2d");
      g.imageSmoothingQuality = "high";
      if (t.edge) {
        const m = tint(logo, "#ffffff");
        for (let a = 0; a < 16; a++)
          g.drawImage(m, (p + Math.cos((a * Math.PI) / 8) * 1.2) * Q, (p + Math.sin((a * Math.PI) / 8) * 1.2) * Q, w * Q, h * Q);
      }
      g.drawImage(logo, p * Q, p * Q, w * Q, h * Q);
      out.push({ c, w, h, p, x: w / 2, a: 1, logo: 1 });
      x = w + (wantText ? 6 : 0);
    }
    if (wantText) {
      const words = r.text
        .replace(/\{TEAM\}/gi, t.word)
        .trim()
        .split(/\s+/)
        .filter(Boolean);
      meas.font = `${wt} 100px ${fam}`;
      meas.letterSpacing = `${thick * 2.5}px`; // room for the thicker lines
      const cap = meas.measureText("H").actualBoundingBoxAscent || 70,
        fs = (2100 - thick * 100) / cap,
        cs = fs / 100,
        sp = Math.max(4, meas.measureText(" ").width * cs);
      let dim = false;
      words.forEach((word, wi) => {
        if (word[0] === "[") {
          dim = true;
          word = word.slice(1);
        }
        let end = false;
        if (word.endsWith("]")) {
          end = true;
          word = word.slice(0, -1);
        }
        if (wi) x += sp;
        const chars = letters ? [...word] : [word];
        let pre = "",
          lean = 0;
        for (const ch of chars) {
          const x0 = meas.measureText(pre).width * cs,
            w = meas.measureText(pre + ch).width * cs - x0,
            ink = meas.measureText(ch),
            over = Math.max(0, ink.actualBoundingBoxRight * cs - w), // slanted letters lean out of their own width
            p = Math.ceil(6 + Math.max(over, ink.actualBoundingBoxLeft * cs, 0));
          lean = over;
          pre += ch;
          const c = mk((w + 2 * p) * Q, 44 * Q),
            g = c.getContext("2d");
          g.scale(Q, Q);
          g.font = `${wt} ${fs}px ${fam}`;
          g.letterSpacing = `${thick * 2.5 * cs}px`;
          g.textBaseline = "alphabetic";
          g.lineJoin = "round";
          const by = 22 + 10.5 - thick / 2;
          g.shadowColor = "rgba(0,0,0,.65)";
          g.shadowBlur = 3 * Q;
          g.shadowOffsetX = g.shadowOffsetY = 1 * Q;
          if (t.line) {
            g.lineWidth = 3.2 + thick;
            g.strokeStyle = col.outline;
            g.strokeText(ch, p, by);
            g.shadowColor = "transparent";
          }
          const fill = (g, color) => {
            if (thick) {
              g.lineJoin = "miter";
              g.lineWidth = thick;
              g.strokeStyle = color;
              g.strokeText(ch, p, by);
              g.shadowColor = "transparent";
            }
            g.fillStyle = color;
            g.fillText(ch, p, by);
          };
          fill(g, col.text);
          // a second fill color for the color change
          let c2 = null;
          if (TWO_COLORS.includes(r.anim)) {
            c2 = mk(c.width, c.height);
            const g2 = c2.getContext("2d");
            g2.scale(Q, Q);
            g2.font = g.font;
            g2.letterSpacing = g.letterSpacing;
            g2.textBaseline = "alphabetic";
            fill(g2, r.second || pick(col));
          }
          out.push({ c, c2, w, h: 32, p, py: 6, x: x + x0 + w / 2, a: dim ? 0.45 : 1 });
        }
        x += meas.measureText(word).width * cs;
        if (wi === words.length - 1) x += lean;
        if (end) dim = false;
      });
    }
    if (r.anim === "single") {
      // each takes the place of the one before it, and none is dim
      x = Math.max(...out.map((o) => o.w));
      for (const o of out) Object.assign(o, { x: x / 2, a: 1 });
    }
    return { list: out, w: Math.max(1, x), h: Math.max(26, ...out.filter((o) => o.logo).map((o) => o.h)) };
  }
  const lum = (h) => {
    const [a, b, c] = hex(h);
    return (a * 2 + b * 5 + c) / 8;
  };
  const pick = (col) => {
    const l = lum(col.main);
    return (
      [col.lower, col.line, "#ffd23c"].find((c) => Math.abs(lum(c) - l) > 60 && c.toLowerCase() !== col.text.toLowerCase()) ||
      "#ffd23c"
    );
  };
  function backdrop(t, r, logo, col) {
    const c = mk(W, H),
      g = c.getContext("2d");
    const shade = (top, h, y) => {
      const m = g.createLinearGradient(0, y, 0, y + h);
      m.addColorStop(0, mix(top, "#ffffff", 0.06));
      m.addColorStop(1, mix(top, "#000000", 0.08));
      g.fillStyle = m;
      g.fillRect(0, y, W, h);
    };
    if (r.back === "stripes") {
      shade(col.main, 18, 0);
      g.fillStyle = col.line;
      g.fillRect(0, 18, W, 5);
      shade(col.lower, 9, 23);
    } else if (r.back === "bars") {
      shade(col.main, H, 0);
      g.fillStyle = col.lower;
      g.fillRect(0, 0, W, 3);
      g.fillRect(0, 29, W, 3);
      g.fillStyle = col.line;
      g.fillRect(0, 3, W, 1);
      g.fillRect(0, 28, W, 1);
    } else if (r.back === "fade") {
      const m = g.createLinearGradient(0, 0, 0, H);
      m.addColorStop(0, col.main);
      m.addColorStop(1, col.lower);
      g.fillStyle = m;
      g.fillRect(0, 0, W, H);
    } else shade(col.main, H, 0);
    if (r.back === "logos" && logo) {
      const n = 3,
        k = Math.min(29 / logo.height, 74 / logo.width);
      g.globalAlpha = 0.4;
      g.imageSmoothingQuality = "high";
      for (let i = 0; i < n; i++)
        g.drawImage(
          small(logo, logo.width * k * 2),
          ((i + 0.5) * W) / n - (logo.width * k) / 2,
          H / 2 - (logo.height * k) / 2,
          logo.width * k,
          logo.height * k,
        );
    }
    return c;
  }
  function small(c, w) {
    while (c.width > w * 2) {
      const o = mk(c.width / 2, c.height / 2),
        g = o.getContext("2d");
      g.imageSmoothingQuality = "high";
      g.drawImage(c, 0, 0, o.width, o.height);
      c = o;
    }
    return c;
  }
  function speaker(g, x, r) {
    const G = (a, b, q) => {
      const m = g.createLinearGradient(x - q, 16 - q, x + q, 16 + q);
      m.addColorStop(0, a);
      m.addColorStop(1, b);
      g.fillStyle = m;
      g.beginPath();
      g.arc(x, 16, q, 0, 7);
      g.fill();
    };
    G("#c9c9cc", "#77777b", r);
    G("#3a3a3d", "#1f1f22", r * 0.88);
    G("#5a5a5e", "#333336", r * 0.66);
    G("#2a2a2d", "#454549", r * 0.5);
    G("#e2e2e4", "#8b8b90", r * 0.22);
  }
  const ease = (x) => {
      x = Math.min(1, Math.max(0, x));
      return 1 - (1 - x) * (1 - x);
    },
    clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  /* All 32 frames, stacked top to bottom */
  async function render(t, r) {
    const logo = t.logo,
      col = { ...t.colors, ...(r.own || {}) },
      A = r.anim;
    const [fam, wt] = fontOf(t);
    try {
      await document.fonts.load(`${wt} 20px ${fam}`, "AZ");
    } catch (e) {}
    const P = pieces(t, r, logo, col, A === "type" || A === "wave"),
      bg = backdrop(t, r, logo, col),
      out = mk(W, H * N),
      g = out.getContext("2d", { willReadFrequently: true });
    g.imageSmoothingQuality = "high";
    const loop = /scroll|still|flash|pulse|wave|pop|single|swap/.test(A),
      sz = r.size / 100;
    let n = r.copies || (loop ? clamp(Math.floor(W / (P.w * sz + 22)), 1, 4) : A === "zoom" && P.w * sz < 130 ? 2 : 1);
    if (A === "giant") n = r.copies || 1;
    const room = W / n - (n > 1 || /scroll/.test(A) ? 14 : 8);
    // too wide: squeeze up to 20 percent first, then shrink
    let sy = sz,
      sx = sz;
    if (A === "giant") {
      sy = sx = Math.min(room / P.w, 130 / P.h) * sz;
    } else if (P.w * sx > room) {
      const k = room / (P.w * sx);
      sx *= k;
      sy *= Math.min(1, k / 0.8);
    }
    const step = W / n,
      spd = r.speed;
    // one piece at (x,y) with wrap-around
    const put = (p, cx, cy, k, a, img) => {
      if (a <= 0.004 || k <= 0.01) return;
      const px = sx * k,
        py = sy * k,
        pad = p.p,
        padY = p.py ?? p.p,
        w = (p.w + 2 * pad) * px,
        h = (p.h + 2 * padY) * py;
      let x = cx + (p.x - P.w / 2) * px - w / 2;
      x = ((((x + w) % W) + W) % W) - w;
      g.globalAlpha = a * p.a;
      const c = small(img || p.c, Math.max(8, w));
      for (; x < W; x += W) g.drawImage(c, x, cy - h / 2, w, h);
    };
    const all = (cx, cy, k, a, which) =>
      P.list.forEach((p) => {
        if (which === "c2") {
          if (p.c2) put(p, cx, cy, k, a, p.c2);
        } else put(p, cx, cy, k, a);
      });
    const each = (f) => {
      for (let i = 0; i < n; i++) f((i + 0.5) * step, i);
    };
    const U = P.list.length;
    for (let f = 0; f < N; f++) {
      g.save();
      g.beginPath();
      g.rect(0, f * H, W, H);
      g.clip();
      g.translate(0, f * H);
      g.globalAlpha = 1;
      g.drawImage(bg, 0, 0);
      if (r.speakers) {
        const b = (q) => 16.5 + 4.5 * Math.pow(0.5 + 0.5 * Math.cos((f / 8 + q) * Math.PI * 2), 2);
        speaker(g, 46, b(0));
        speaker(g, 208, b(0.5));
      }
      const y = H / 2;
      // the text with its second color over it, from 0 to 1
      const colored = (x, m) => {
        P.list.forEach((p) => put(p, x, y, 1, p.logo ? 1 - 0.55 * m : 1));
        all(x, y, 1, m, "c2");
      };
      if (A === "still") each((x) => all(x, y, 1, 1));
      else if (A === "pop" || A === "popflash" || A === "poppulse") {
        // blank, then a word more each time, then all of them until the end
        const then = A === "pop" ? 0 : 16,
          gap = Math.min(6, ((then || 24) - 2) / Math.max(1, U));
        const upTo = Math.floor((f - 2) / gap),
          u = then && f >= then ? (f - then) / (N - then) : 0;
        if (A === "popflash" && f >= then && (u * 2 * spd) % 1 < 0.5) {
          // off for a moment
        } else if (A === "poppulse" && u) each((x) => colored(x, 0.5 - 0.5 * Math.cos(u * Math.PI * 2 * spd)));
        else each((x) => P.list.forEach((p, i) => i <= upTo && put(p, x, y, 1, 1)));
      } else if (A === "single") {
        const at = (f * U) / N,
          p = P.list[Math.floor(at)];
        if (Math.floor(((f + 1) * U) / N) === Math.floor(at)) each((x) => put(p, x, y, 1, 1)); // blank before the next
      } else if (A === "swap") each((x) => colored(x, Math.floor((f * 4 * spd) / N) % 2));
      else if (A === "scrollL" || A === "scrollR") {
        const d = (f / N) * step * spd * (A === "scrollL" ? -1 : 1);
        each((x) => all(x + d, y, 1, 1));
      } else if (A === "scrollU" || A === "scrollD") {
        const v = Math.max(H + 8, P.h * sy * 1.2),
          d = (((f / N) * v * spd) % v) * (A === "scrollU" ? -1 : 1);
        each((x) => {
          for (let i = -2; i <= 2; i++) {
            const yy = y + d + i * v;
            if (yy > -v && yy < H + v) all(x, yy, 1, 1);
          }
        });
      } else if (A === "flash") {
        const per = N / (2 * spd);
        if (f % per < per * 0.6) each((x) => all(x, y, 1, 1));
      } else if (A === "pulse") {
        const m = 0.5 - 0.5 * Math.cos((f / N) * Math.PI * 2 * spd);
        each((x) => colored(x, m));
      } else if (A === "wave")
        each((x) =>
          P.list.forEach((p, i) => put(p, x, y + 3 * Math.sin(((f / N) * spd - (U > 1 ? i / U : 0)) * Math.PI * 2), 1, 1)),
        );
      else if (A === "zoom")
        each((x, i) => {
          const u = (f - 1 - (i * 9) / Math.max(1, n - 1)) / 21;
          if (u <= 0 || u >= 1) return;
          const k = 2.3 * Math.pow(0.3 / 2.3, Math.pow(u, 0.75));
          all(x, y, k, Math.min(clamp(u / 0.55) ** 1.5, clamp((1 - u) / 0.18)));
        });
      else if (A === "whip") {
        const pos = [140, 185, 235],
          tail = [18, 50, 85],
          s = 1 / n;
        let d,
          b = 0;
        if (f < 3) {
          d = pos[f] - W;
          b = [46, 46, 34][f];
        } else if (f < 29) d = (f - 3) * 0.4;
        else {
          d = tail[f - 29];
          b = [12, 34, 38][f - 29];
        }
        each((x) => {
          if (!b) all(x + d * s, y, 1, 1);
          else for (let i = 0; i < 9; i++) all(x + (d + (i / 8 - 0.5) * b) * s, y, 1, 0.2);
        });
      } else if (A === "drop" || A === "build" || A === "type") {
        const gap = Math.min(A === "type" ? 2 : 6, 16 / Math.max(1, U)),
          out3 = f > 28 ? (f - 28) * 11 : 0;
        each((x) =>
          P.list.forEach((p, i) => {
            const u = (f - 1 - i * gap) / (A === "type" ? 1 : A === "drop" ? 4 : 5);
            if (u <= 0) return;
            if (A === "drop") put(p, x, y + (1 - ease(u)) * 32 * (i % 2 ? -1 : 1) + out3, 1, 1);
            else put(p, x, y + out3, 1, clamp(u));
          }),
        );
      } else if (A === "giant") {
        const h = P.h * sy,
          u = (f - 1) / (N - 2);
        if (u > 0 && u < 1) each((x) => all(x, H + h / 2 - (H + h) * u, 1, 1));
      }
      g.restore();
    }
    return out;
  }
  /* DXT1, PS3 raster: 256x1024, 11 mip levels */
  const to565 = (r, g, b) =>
    (clamp(Math.round((r * 31) / 255), 0, 31) << 11) |
    (clamp(Math.round((g * 63) / 255), 0, 63) << 5) |
    clamp(Math.round((b * 31) / 255), 0, 31);
  const un = (c, o) => {
    const r = c >> 11,
      g = (c >> 5) & 63,
      b = c & 31;
    o[0] = (r << 3) | (r >> 2);
    o[1] = (g << 2) | (g >> 4);
    o[2] = (b << 3) | (b >> 2);
  };
  const B = new Float64Array(48),
    PA = [
      [0, 0, 0],
      [0, 0, 0],
      [0, 0, 0],
      [0, 0, 0],
    ];
  function tryEnds(c0, c1, best) {
    if (c0 < c1) {
      const t = c0;
      c0 = c1;
      c1 = t;
    }
    un(c0, PA[0]);
    un(c1, PA[1]);
    for (let i = 0; i < 3; i++) {
      PA[2][i] = (2 * PA[0][i] + PA[1][i]) / 3;
      PA[3][i] = (PA[0][i] + 2 * PA[1][i]) / 3;
    }
    let err = 0,
      bits = 0;
    const m = c0 === c1 ? 1 : 4;
    for (let p = 0; p < 16; p++) {
      let bi = 0,
        be = 1e9;
      for (let k = 0; k < m; k++) {
        const a = B[p * 3] - PA[k][0],
          b = B[p * 3 + 1] - PA[k][1],
          c = B[p * 3 + 2] - PA[k][2],
          e = a * a + b * b + c * c;
        if (e < be) {
          be = e;
          bi = k;
        }
      }
      err += be;
      bits |= bi << (2 * p);
    }
    if (err < best.err) {
      best.err = err;
      best.c0 = c0;
      best.c1 = c1;
      best.bits = bits >>> 0;
      return true;
    }
    return false;
  }
  function block(best) {
    let m = [0, 0, 0];
    for (let p = 0; p < 16; p++) for (let i = 0; i < 3; i++) m[i] += B[p * 3 + i] / 16;
    let c = [0, 0, 0, 0, 0, 0];
    for (let p = 0; p < 16; p++) {
      const a = B[p * 3] - m[0],
        b = B[p * 3 + 1] - m[1],
        d = B[p * 3 + 2] - m[2];
      c[0] += a * a;
      c[1] += a * b;
      c[2] += a * d;
      c[3] += b * b;
      c[4] += b * d;
      c[5] += d * d;
    }
    best.err = 1e12;
    tryEnds(to565(...m), to565(...m), best);
    if (c[0] + c[3] + c[5] > 1) {
      let v = [c[0] + c[1] + c[2] + 0.01, c[1] + c[3] + c[4] + 0.02, c[2] + c[4] + c[5] + 0.01];
      for (let i = 0; i < 8; i++) {
        const w = [
            c[0] * v[0] + c[1] * v[1] + c[2] * v[2],
            c[1] * v[0] + c[3] * v[1] + c[4] * v[2],
            c[2] * v[0] + c[4] * v[1] + c[5] * v[2],
          ],
          l = Math.hypot(...w);
        if (l < 1e-9) break;
        v = w.map((z) => z / l);
      }
      const l = Math.hypot(...v) || 1;
      v = v.map((z) => z / l);
      let lo = 1e9,
        hi = -1e9;
      for (let p = 0; p < 16; p++) {
        const d = (B[p * 3] - m[0]) * v[0] + (B[p * 3 + 1] - m[1]) * v[1] + (B[p * 3 + 2] - m[2]) * v[2];
        if (d < lo) lo = d;
        if (d > hi) hi = d;
      }
      const at = (d) => to565(m[0] + v[0] * d, m[1] + v[1] * d, m[2] + v[2] * d),
        s = (hi - lo) / 16;
      tryEnds(at(hi), at(lo), best);
      tryEnds(at(hi - s), at(lo + s), best);
      for (let it = 0; it < 3; it++) {
        // least squares for the end colors
        let aa = 0,
          ab = 0,
          bb = 0,
          ax = [0, 0, 0],
          bx = [0, 0, 0];
        for (let p = 0; p < 16; p++) {
          const w = [1, 0, 2 / 3, 1 / 3][(best.bits >>> (2 * p)) & 3],
            u = 1 - w;
          aa += w * w;
          ab += w * u;
          bb += u * u;
          for (let i = 0; i < 3; i++) {
            ax[i] += w * B[p * 3 + i];
            bx[i] += u * B[p * 3 + i];
          }
        }
        const D = aa * bb - ab * ab;
        if (Math.abs(D) < 1e-6) break;
        if (
          !tryEnds(
            to565(...ax.map((q, i) => (q * bb - bx[i] * ab) / D)),
            to565(...ax.map((q, i) => (bx[i] * aa - q * ab) / D)),
            best,
          )
        )
          break;
      }
    }
  }
  function dxt1(px, w, h, dv, o) {
    const best = {};
    for (let y = 0; y < h; y += 4)
      for (let x = 0; x < w; x += 4) {
        for (let j = 0; j < 4; j++)
          for (let i = 0; i < 4; i++) {
            const s = (Math.min(y + j, h - 1) * w + Math.min(x + i, w - 1)) * 3,
              d = (j * 4 + i) * 3;
            B[d] = px[s];
            B[d + 1] = px[s + 1];
            B[d + 2] = px[s + 2];
          }
        block(best);
        dv.setUint16(o, best.c0, true);
        dv.setUint16(o + 2, best.c1, true);
        dv.setUint32(o + 4, best.bits, true);
        o += 8;
      }
    return o;
  }
  /** The DXT1 bytes of a drawn ring and of all its smaller copies, largest first. */
  function pack(cv) {
    const f = new Uint8Array(PACKED),
      dv = new DataView(f.buffer);
    const d = cv.getContext("2d").getImageData(0, 0, W, H * N).data;
    let w = W,
      h = H * N,
      px = new Float32Array(w * h * 3),
      o = 0;
    for (let i = 0; i < w * h; i++) {
      px[i * 3] = d[i * 4];
      px[i * 3 + 1] = d[i * 4 + 1];
      px[i * 3 + 2] = d[i * 4 + 2];
    }
    for (;;) {
      o = dxt1(px, w, h, dv, o);
      if (w === 1 && h === 1) break;
      const W2 = Math.max(1, w >> 1),
        H2 = Math.max(1, h >> 1),
        q = new Float32Array(W2 * H2 * 3);
      for (let y = 0; y < H2; y++)
        for (let x = 0; x < W2; x++)
          for (let i = 0; i < 3; i++) {
            const x0 = Math.min(2 * x, w - 1),
              x1 = Math.min(2 * x + 1, w - 1),
              y0 = Math.min(2 * y, h - 1),
              y1 = Math.min(2 * y + 1, h - 1);
            q[(y * W2 + x) * 3 + i] =
              (px[(y0 * w + x0) * 3 + i] + px[(y0 * w + x1) * 3 + i] + px[(y1 * w + x0) * 3 + i] + px[(y1 * w + x1) * 3 + i]) / 4;
          }
      px = q;
      w = W2;
      h = H2;
    }
    return f;
  }
  return { W, H, N, ANIMS, TWO_COLORS, OLD_BOARD, second: pick, BACKS, SHOWS, FONTS, STOCK, originalRings, trim, render, pack };
})();
