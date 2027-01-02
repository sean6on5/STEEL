"use strict";

// Projects: a name for the roster, mod folder and career stats file that belong together.

const PROJECT_FILES = {
  roster: ["Roster", "The mod's roster .db"],
  mod: ["Mod folder", "None"],
  career: ["Career stats", "The mod's nhlng.db, if it has one"],
};

/** The projects, to open or change one, and a button for a new one. `leave` runs before something else is shown. */
function projectList(leave = () => {}) {
  const act = (work) => () => { leave(); work(); };
  return el("div", { class: "projects" },
    state.projects.length ? null : el("p", {}, "Working on more than one mod? Save each one's roster and mod folder as a project, and open them together from here."),
    state.projects.map((p) => {
      const open = p.id === state.project;
      return el("div", { class: `project${open ? " open" : ""}` },
        el("div", {},
          el("button", { type: "button", class: "link", disabled: open, onclick: act(() => openRoster(null, false, p.id)) }, p.name),
          el("p", { class: "quiet", title: p.roster }, open ? "Open now. " : "", p.file, " · ", p.mod || "No mod folder"),
          p.away.length ? el("p", { class: "warn" }, `Can't find its ${new Intl.ListFormat("en").format(p.away)}.`) : null),
        el("button", { type: "button", "aria-label": `Edit ${p.name}`, onclick: act(() => editProject(p)) }, "Edit…"));
    }),
    el("button", { type: "button", onclick: act(() => editProject()) }, state.file && !state.project ? "Save this as a project…" : "New project…"));
}

/** What a new project starts with: what is open, or for the first one what was open last. */
function newProject() {
  const mod = state.folders.find((f) => f.kind === "mod").path || "";
  if (state.file && !state.project) return { name: "", roster: state.file.path, mod, career: state.career };
  if (!state.file && !state.projects.length && state.recent.length) return { name: "", roster: state.recent[0].path, mod, career: state.career };
  return { name: "", roster: "", mod: "", career: "" };
}

async function editProject(project = null) {
  await queue;
  try {
    state = await api("/api/state"); // other files can have been chosen since
  } catch (error) {
    return showProblem(error);
  }
  if (project && !(project = state.projects.find((p) => p.id === project.id))) return;
  const values = project || newProject();
  const inputs = {};
  const wrong = el("p", { class: "warn", role: "alert", hidden: true });
  const refuse = (error) => { wrong.textContent = error?.message || ""; wrong.hidden = !error; };
  const field = (key, label, placeholder, ...more) => {
    inputs[key] = el("input", { type: "text", id: `project-${key}`, spellcheck: "false", placeholder });
    inputs[key].value = values[key];
    return el("div", { class: "folder" }, el("label", { for: `project-${key}` }, label), inputs[key], ...more);
  };
  const choose = async (part) => {
    try {
      const { path } = await api(`/api/project/choose/${part}`, { now: inputs[part].value });
      if (path) inputs[part].value = path;
      refuse(null);
    } catch (error) {
      refuse(error);
    }
  };
  const body = el("div", { class: "folders" },
    field("name", "Name", "Such as Legacy Classic Mod"),
    Object.entries(PROJECT_FILES).map(([part, [label, hint]]) => field(part, label, hint,
      el("button", { type: "button", onclick: () => choose(part) }, "Choose…"))),
    wrong);

  // The dialog closes only once the server has taken it, so a mistake can be put right.
  let done = null;
  const button = el("button", { type: "button" });
  const send = async () => {
    button.disabled = true;
    try {
      await queue;
      done = await api("/api/project", { id: project?.id, ...Object.fromEntries(Object.entries(inputs).map(([key, input]) => [key, input.value])) });
      button.closest("dialog").close();
    } catch (error) {
      refuse(error);
    }
    button.disabled = false;
  };
  const answer = await dialog(project ? `Edit ${project.name}` : "New project", body, [
    { label: project ? "Save" : "Save and open", main: true, node: button, give: () => { send(); } },
    ...(project ? [{ label: "Remove…", give: () => "remove" }] : []),
  ], { wide: true });
  if (answer === "remove") return removeProject(project);
  if (!done) return;
  state = done;
  setUnsaved(state.unsaved);
  // Files that are open already stay as they are. Changing another project doesn't open it.
  if (done.reopen && (!project || project.id === state.project)) {
    if (!state.file) await loadRoster(); // shows the project even if it can't be opened
    return openRoster(null, false, done.saved);
  }
  if (!state.file) return loadRoster();
  showFile();
  if (settingsOpen()) await openSettings(); // the formula can be this project's now
  note(`Saved the project ${state.projects.find((p) => p.id === done.saved).name}.`);
}

async function removeProject(project) {
  const sure = await dialog(`Remove ${project.name}?`, el("p", {}, "It's only taken off the list. The roster, mod folder and career stats file stay where they are. If it has its own FHM import formula, that is lost."),
    [{ label: "Remove", main: true, give: () => true }]);
  if (!sure) return;
  try {
    state = await api(`/api/project/${project.id}/remove`, {});
    if (!state.file) return await loadRoster();
    showFile();
    if (settingsOpen()) await openSettings();
  } catch (error) {
    showProblem(error);
  }
}
