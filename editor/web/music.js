"use strict";
// The Music section: the songs of the menus and arenas. Loaded before app.js, which has the helpers used here.
// A new song is opened, trimmed and made louder or quieter here in the window. The editor then converts it.

/** What the editor knows of the songs, or null to get it again. */
let songs = null;
/** The sound file that is being prepared, and the song it's for. */
let draft = null;
/** How loud songs in the game are, by their ID. */
let loudness = new Map();

const RATE = 44100; // of every song in the game
const FADE = 0.02; // seconds, where a song is cut
const KINDS_OF_SONGS = ["Menu Music", "Intro Music", "Team Goal Music", "Shared Goal Music", "Away Goal Music", "General Arena Music",
  "Organ", "Anthems", "NHL 94 Mode Music", "Other"];

function forgetSongs() {
  songs = null;
  draft = null;
  loudness = new Map();
}

function songItem(one) {
  const shown = one.waiting || one;
  const title = shown.title || (one.changed || one.waiting ? "Unknown song" : one.original) || `Song ${one.id + 1}`;
  return { ...one, name: shown.artist ? `${title} - ${shown.artist}` : title, length: shown.seconds,
    key: fold([title, shown.artist, one.original, one.plays, one.sound].join(" ")) };
}

/** Takes the editor's answer, and keeps the same song on screen. */
function takeSongs(answer) {
  songs = { ...answer, items: answer.songs.map(songItem) };
  songs.rows = songs.items.map((item) => ({ key: String(item.id), item }));
  if (answer.unsaved) setUnsaved(answer.unsaved);
  const view = views.music;
  if (!view) return;
  view.row = songs.rows.find((r) => r.key === view.row?.key) || null;
  applyFilters("music");
}

const loadSongs = async () => takeSongs(await api("/api/songs").catch((error) => ({ songs: [], problem: error.message })));

/** 65.5 as 1:05.5 */
function clock(time) {
  const tenths = Math.round(Math.max(0, time) * 10);
  const rest = (tenths % 600) / 10;
  return `${Math.floor(tenths / 600)}:${rest < 10 ? "0" : ""}${rest}`;
}

/** Seconds from 1:05.5 or 65.5, or NaN. */
function fromClock(text) {
  return /^\s*(\d+:)?\d+(\.\d+)?\s*$/.test(text) ? text.split(":").reduce((sum, part) => sum * 60 + Number(part), 0) : NaN;
}

const MUSIC_SECTION = {
  label: "Music", one: "song", rows: () => songs?.rows || [], total: () => songs?.items.length || 0, sort: 1,
  ready: () => songs, load: loadSongs,
  columns: [
    { label: "Song", value: (r) => r.item.name, node: (r) => el("span", { class: r.item.waiting ? "song-waiting" : null,
      title: r.item.waiting ? `${r.item.name} (not saved yet)` : r.item.name }, r.item.name) },
    { label: "Plays", width: "136px", value: (r) => KINDS_OF_SONGS.indexOf(r.item.kind) * 1000 + r.item.id, text: (r) => r.item.kind },
    { label: "Length", width: "68px", right: true, value: (r) => r.item.length, text: (r) => r.item.length === null ? "" : clock(Math.round(r.item.length)) },
  ],
  filters: () => [
    { name: "kind", all: "All music", options: KINDS_OF_SONGS.filter((kind) => songs?.items.some((one) => one.kind === kind)).map((kind) => [kind, kind]) },
    { name: "state", all: "Any song", options: [["changed", "Replaced"], ["waiting", "Not saved yet"]] },
  ],
  matches: (r, v) => (!v.kind || r.item.kind === v.kind)
    && (!v.state || (v.state === "waiting" ? r.item.waiting : r.item.changed || (r.item.waiting && !r.item.waiting.restored))),
  tabs: { Song: songPage },
  empty: () => el("div", { class: "page" }, el("p", {}, songs?.problem || "Nothing matches.")),
};

// ── Sound in the window ────────────────────────────────────────────────────

/** A .wav, .mp3 or anything else the browser plays, as two channels at the game's rate. */
async function openSound(data) {
  const context = new OfflineAudioContext(2, 1, RATE);
  let sound;
  try {
    sound = await context.decodeAudioData(data);
  } catch {
    throw new Error("That file can't be opened as sound. Try a WAV, MP3, M4A or FLAC.");
  }
  if (sound.numberOfChannels > 2) { // surround sound, mixed down
    const mix = new OfflineAudioContext(2, sound.length, RATE);
    const source = mix.createBufferSource();
    source.buffer = sound;
    source.connect(mix.destination);
    source.start();
    sound = await mix.startRendering();
  }
  return [sound.getChannelData(0), sound.getChannelData(sound.numberOfChannels - 1)];
}

/** The average and highest level of a sound, in dB below the loudest possible. */
function measure(channels, from = 0, to = channels[0].length) {
  let sum = 0, peak = 0;
  for (const samples of channels) {
    for (let i = from; i < to; i++) {
      sum += samples[i] * samples[i];
      peak = Math.max(peak, Math.abs(samples[i]));
    }
  }
  const db = (x) => 20 * Math.log10(Math.max(x, 1e-6));
  return { average: db(Math.sqrt(sum / Math.max(1, 2 * (to - from)))), peak: db(peak) };
}

/** The draft as a 16-bit .wav, trimmed and with its volume. */
function draftWav({ channels, start, end, gain }) {
  const total = channels[0].length;
  const [from, to] = [Math.round(start * RATE), Math.min(total, Math.round(end * RATE))];
  const size = Math.max(0, to - from) * 4;
  const out = new DataView(new ArrayBuffer(44 + size));
  const text = (at, letters) => [...letters].forEach((c, i) => out.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); out.setUint32(4, 36 + size, true); text(8, "WAVEfmt ");
  out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, 2, true); out.setUint32(24, RATE, true);
  out.setUint32(28, RATE * 4, true); out.setUint16(32, 4, true); out.setUint16(34, 16, true); text(36, "data"); out.setUint32(40, size, true);
  const samples = new Int16Array(out.buffer, 44);
  const [factor, fade] = [10 ** (gain / 20), FADE * RATE];
  for (let i = from, at = 0; i < to; i++) {
    // Without these short fades, a cut can be heard as a click.
    const edge = Math.min(from > 0 ? (i - from) / fade : 1, to < total ? (to - i) / fade : 1, 1);
    for (const channel of channels) samples[at++] = Math.max(-1, Math.min(1, channel[i] * factor * edge)) * 32767;
  }
  return out.buffer;
}

/** A song from the game as a .wav. */
async function gameSound(path) {
  const response = await fetch(path, { headers: { "X-Editor-Token": token } });
  if (!response.ok) throw new Error((await response.json()).error);
  return response.arrayBuffer();
}

/** A player that lets go of the sound it had when it gets another. */
function soundPlayer() {
  const audio = el("audio", { controls: true });
  let url = null;
  audio.set = (wav) => {
    if (url) URL.revokeObjectURL(url);
    url = wav && URL.createObjectURL(new Blob([wav], { type: "audio/wav" }));
    if (url) audio.src = url;
    else audio.removeAttribute("src");
  };
  return audio;
}

// ── A song's page ──────────────────────────────────────────────────────────

function changeSongs(path, body, done) {
  return inTurn(async () => {
    try {
      const answer = await api(path, body);
      showProblem(null);
      draft = null;
      takeSongs(answer);
      if (done) note(done);
    } catch (error) {
      showProblem(error);
    }
  });
}

function songPage(song) {
  const times = song.slots.length > 1 ? `The game has it ${song.slots.length} times, for different moments in the menus. They change together.` : "";
  return el("div", { class: "page song" },
    el("h3", {}, song.name),
    el("dl", { class: "form one" }, [
      ["Plays", [song.kind, song.plays !== song.kind && song.plays].filter(Boolean).join(": ")],
      ["Original song", song.original || "Not known"],
      song.sound && ["Sound ID", song.sound],
    ].filter(Boolean).map(([label, value]) => [el("dt", {}, label), el("dd", {}, value)])),
    times && el("p", { class: "quiet" }, times), song.note && el("p", { class: "quiet" }, song.note),
    song.waiting && el("p", { class: "hint warn" }, song.waiting.restored ? "The original song goes back into your mod when you save."
      : "This song goes into your mod when you save."),
    listenTo(song), songs.mod ? replaceSong(song) : el("p", { class: "hint warn" }, "Choose your mod folder under Game files… to change songs."));
}

function listenTo(song) {
  if (!songs.player) {
    return songs.canDownload ? el("div", { class: "row-buttons" },
      el("button", { type: "button", onclick: (e) => {
        e.target.disabled = true;
        e.target.textContent = "Downloading…";
        changeSongs("/api/songs/player", {}).then(() => { if (e.target.isConnected) showDetail(); });
      } }, "Download vgmstream to listen"), el("span", { class: "quiet" }, "A free program of about 5 MB that plays the game's songs."))
      : el("p", { class: "quiet" }, "Install vgmstream-cli to listen to the game's songs.");
  }
  const audio = soundPlayer();
  audio.hidden = true;
  const play = (label, path) => el("button", { type: "button", onclick: async (e) => {
    e.target.disabled = true;
    try {
      audio.set(await gameSound(path));
      if (!audio.isConnected) return;
      audio.hidden = false;
      showProblem(null);
      await audio.play().catch(() => {}); // the person can press play
    } catch (error) {
      showProblem(error);
    } finally {
      e.target.disabled = false;
    }
  } }, label);
  const other = song.changed || song.waiting;
  return [el("div", { class: "row-buttons" }, play("Play", `/api/song/${song.id}`),
    other && songs.original && play("Play the original", `/api/song/${song.id}/original`)), audio];
}

function replaceSong(song) {
  const input = el("input", { type: "file", hidden: true, accept: "audio/*,.sps", onchange: () => input.files[0] && openDraft(song, input.files[0]) });
  const mine = draft?.song === song.id ? draft : null;
  const node = el("fieldset", { class: "replace", ondragover: (e) => { e.preventDefault(); node.classList.add("over"); },
    ondragleave: () => node.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); node.classList.remove("over"); if (e.dataTransfer.files[0]) openDraft(song, e.dataTransfer.files[0]); } },
  el("legend", {}, "Replace it"), input,
  el("div", { class: "row-buttons" },
    el("button", { type: "button", onclick: () => input.click() }, mine ? "Choose another file…" : "Choose a song…"),
    song.waiting && el("button", { type: "button", onclick: () => changeSongs("/api/songs/undo", { slots: song.slots }) }, "Undo this change"),
    (song.waiting ? !song.waiting.restored && song.changed : song.changed) && el("button", { type: "button", disabled: !songs.original,
      title: songs.original ? null : "Choose the original game's folder under Game files first",
      onclick: () => changeSongs("/api/songs/restore", { slots: song.slots }) }, "Put the original back")),
  mine ? draftForm(song, mine) : el("p", { class: "quiet" }, songs.canConvert ? "Or drop a file here: WAV, MP3, M4A, FLAC, or an .sps that is converted already."
    : "Songs can only be converted on Windows. An .sps that is converted already works here."));
  return node;
}

/** Opens a sound file for a song. "Heroes - David Bowie.mp3" fills in the title and artist. */
async function openDraft(song, file) {
  note(`Opening ${file.name}…`);
  try {
    const name = file.name.replace(/\.[^.]*$/, "").replace(/_converted(\.sps)?$/i, "");
    const [title, ...artist] = name.split(" - ");
    const made = { song: song.id, file: file.name, title: title.trim(), artist: artist.join(" - ").trim() };
    const data = await file.arrayBuffer();
    if (data.byteLength > 4 && new DataView(data).getUint32(0) === 0x4800000C) made.sps = data;
    else if (!songs.canConvert) throw new Error("Songs can only be converted on Windows. Choose an .sps that is converted already.");
    else {
      made.channels = await openSound(data);
      Object.assign(made, { start: 0, end: made.channels[0].length / RATE, gain: 0 });
      made.full = made.end;
    }
    draft = made;
    showProblem(null);
    if (current === "music") showDetail();
  } catch (error) {
    showProblem(error);
  }
  if (current === "music") showStatus();
}

function draftForm(song, mine) {
  const field = (key, label) => {
    const input = el("input", { type: "text", maxlength: 80, "aria-label": label, oninput: () => { mine[key] = input.value; } });
    input.value = mine[key];
    return [el("span", {}, label), input];
  };
  const put = el("button", { type: "button", class: "main", onclick: () => putIn(song, mine, put) }, "Use this song");
  const names = el("p", { class: "quiet" }, song.menu ? "The game's menus show the title and artist." : "The game doesn't show these. They're for the list here.");
  const buttons = el("div", { class: "row-buttons" }, put, el("button", { type: "button", onclick: () => { draft = null; showDetail(); } }, "Cancel"));
  if (mine.sps) return [el("p", {}, `${mine.file} is converted already, so it goes in as it is.`), el("div", { class: "form one" }, field("title", "Title"), field("artist", "Artist")), names, buttons];

  const audio = soundPlayer();
  const about = el("span", { class: "quiet" });
  const volume = el("input", { type: "range", min: -12, max: 12, step: 0.5, "aria-label": "Volume", oninput: () => { mine.gain = volume.valueAsNumber; show(); }, onchange: () => listen() });
  const timeBox = (key, label) => el("input", { type: "text", "aria-label": label, onchange: (e) => setTime(key, fromClock(e.target.value)) });
  const [start, end] = [timeBox("start", "Start"), timeBox("end", "End")];
  const setTime = (key, time) => {
    const other = key === "start" ? time < mine.end - 1 : time > mine.start + 1;
    if (time >= 0 && other) mine[key] = Math.min(time, mine.full);
    show();
    listen();
  };
  const here = (key) => el("button", { type: "button", onclick: () => setTime(key, mine.start + audio.currentTime) }, "Use the player's place");
  const show = () => {
    [start.value, end.value, volume.value] = [clock(mine.start), clock(mine.end), mine.gain];
    about.textContent = mine.gain ? `${mine.gain > 0 ? "+" : ""}${mine.gain} dB` : "As it is";
  };
  const listen = () => audio.set(draftWav(mine));
  const matched = el("span", { class: "quiet" });
  const match = el("button", { type: "button", disabled: !songs.player, title: songs.player ? null : "This needs vgmstream", onclick: async () => {
    match.disabled = true;
    try {
      if (!loudness.has(song.id)) loudness.set(song.id, measure(await openSound(await gameSound(`/api/song/${song.id}${songs.original ? "/original" : ""}`))).average);
      const now = measure(mine.channels, Math.round(mine.start * RATE), Math.round(mine.end * RATE));
      const wanted = loudness.get(song.id) - now.average;
      // No more than 3 dB over the top, as that starts to sound bad.
      mine.gain = Math.round(Math.max(-12, Math.min(12, wanted, 3 - now.peak)) * 2) / 2;
      matched.textContent = Math.abs(wanted) < 1 ? "It's about as loud already."
        : `It's ${Math.round(Math.abs(wanted))} dB ${wanted > 0 ? "quieter" : "louder"} than the ${songs.original ? "original" : "song there now"}.`;
      show();
      listen();
      showProblem(null);
    } catch (error) {
      showProblem(error);
    }
    match.disabled = false;
  } }, songs.original ? "Match the original's volume" : "Match the volume of the song there now");
  show();
  listen();
  return [el("p", {}, mine.file), audio,
    el("div", { class: "form one" }, field("title", "Title"), field("artist", "Artist"),
      el("span", {}, "Start"), el("div", { class: "unit time" }, start, here("start")),
      el("span", {}, "End"), el("div", { class: "unit time" }, end, here("end")),
      el("span", {}, "Volume"), el("div", { class: "unit volume" }, volume, about)),
    el("div", { class: "row-buttons" }, match, matched), names, buttons];
}

/** Converts the draft and puts it in. It's in the mod after the next save. */
function putIn(song, mine, button) {
  button.disabled = true;
  button.textContent = mine.sps ? "Putting it in…" : "Converting…";
  return inTurn(async () => {
    try {
      const about = new URLSearchParams({ slots: song.slots.join(), title: mine.title.trim(), artist: mine.artist.trim() });
      const response = await fetch(`/api/song?${about}`, { method: "POST", headers: { "X-Editor-Token": token }, body: mine.sps || draftWav(mine) })
        .catch(() => { throw new Error("The editor has stopped. Start it again."); });
      const answer = await response.json();
      if (!response.ok) throw new Error(answer.error);
      if (draft === mine) draft = null;
      showProblem(null);
      takeSongs(answer);
      note("The song is ready. Save to write it to your mod.");
    } catch (error) {
      showProblem(error);
      button.disabled = false;
      button.textContent = "Use this song";
    }
  });
}
