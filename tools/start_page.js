const startPage = element("#draft-start");
const desktopMain = element("#desktop-main");
const homeButton = element("#return-to-drafts");
const startDrafts = element("#start-drafts");
const startLeague = element("#start-league");
const startPack = element("#start-pack-id");
const sampleSection = element("#start-sample");
const resumeSample = element("#resume-sample");
const newSample = element("#new-sample");
const sampleDialog = element("#sample-dialog");
let catalog = null;
let startBusy = false;

function syncStartControls() {
  for (const control of startPage.querySelectorAll("button, select")) {
    control.disabled = startBusy;
  }
  for (const button of startDrafts.querySelectorAll("button")) {
    button.disabled = startBusy || !catalog.packs.includes(button.dataset.pack);
  }
  element("#start-new").disabled = startBusy || !catalog?.leagues.length || !catalog?.packs.length;
  element("#start-backup").disabled = startBusy || !catalog?.workspace_ready;
  element("#start-restore").disabled = startBusy || !catalog;
  homeButton.disabled = startBusy;
}

function renderStartChoices(result) {
  catalog = result;
  sampleSection.hidden = !result.sample_available;
  resumeSample.classList.toggle("primary", !result.workspace_ready);
  resumeSample.textContent = result.sample_started ? "Resume sample practice" : "Start sample practice";
  newSample.hidden = !result.sample_started;
  startLeague.replaceChildren(new Option("Select a league", ""), ...result.leagues.map(
    ({league_name, season, version_id}) => new Option(`${league_name} · ${season} · ${version_id}`, version_id)));
  startPack.replaceChildren(new Option("Select a pack", ""), ...result.packs.map((id) => new Option(id, id)));
  startDrafts.replaceChildren(...result.drafts.map((draft) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.className = "control";
    button.type = "button";
    button.dataset.pack = draft.pack_id;
    button.textContent = `Resume ${draft.draft_id}`;
    button.addEventListener("click", () => openDraft("resume", draft.draft_id, draft.pack_id, null));
    const missing = result.packs.includes(draft.pack_id) ? "" : ` · Choose pinned pack ${draft.pack_id}`;
    item.append(`${draft.league_name} · ${draft.season} · ${draft.kind}${missing}`, button);
    if (draft.kind === "practice") {
      for (const method of ["caller", "check_mock"]) {
        const actionButton = document.createElement("button");
        actionButton.className = "control";
        actionButton.type = "button";
        actionButton.dataset.pack = draft.pack_id;
        actionButton.textContent = method === "caller" ? "Create caller…" : "Check log…";
        actionButton.addEventListener("click", event => {
          if (!event.isTrusted) return;
          const settings = method === "caller" ?
            [Number(element("#caller-mock").value), element("#caller-seed").valueAsNumber] : [];
          runStartAction(async () => {
            text("#start-status", await startAction(method, bootstrap.startup, catalog.catalog_id,
              draft.draft_id, ...settings));
          });
        });
        item.append(actionButton);
      }
    }
    return item;
  }));
  const guidance = !result.workspace_ready ? "Open a workspace created by a league import." :
    !result.drafts.length ? "No saved drafts in this workspace." : "";
  text("#start-status", guidance);
  syncStartControls();
}

async function startAction(method, ...args) {
  const response = await rpc(method, ...args);
  if (!response.ok) throw new Error(response.message);
  return response.value;
}

async function runStartAction(operation) {
  if (startBusy || !ready) return;
  startBusy = true;
  syncStartControls();
  try {
    await operation();
  } catch (error) {
    text(startPage.hidden ? "#confirm-hint" : "#start-status", error.message);
  } finally {
    startBusy = false;
    syncStartControls();
  }
}

function showDraftStart() {
  desktopMain.hidden = true;
  homeButton.hidden = true;
  startPage.hidden = false;
  element("#start-title").focus();
  runStartAction(async () => renderStartChoices(await startAction("drafts", bootstrap.startup)));
}

async function openBoard(result) {
  session = result.session;
  liveView = result.view;
  startPage.hidden = true;
  desktopMain.hidden = false;
  initializeBoard();
  await initialBoard();
  homeButton.hidden = false;
  query.focus();
}

function openDraft(mode, id, pack, kind) {
  if (catalog) runStartAction(async () => openBoard(
    await startAction("start", bootstrap.startup, catalog.catalog_id, mode, id, pack, kind)));
}

function openSample(mode) {
  if (catalog) runStartAction(async () => openBoard(
    await startAction("start_sample", bootstrap.startup, catalog.catalog_id, mode)));
}

if (bootstrap.startup) {
  desktopMain.hidden = true;
  startPage.hidden = false;
  syncStartControls();
  resumeSample.addEventListener("click", (event) => { if (event.isTrusted) openSample("resume"); });
  newSample.addEventListener("click", (event) => { if (event.isTrusted) sampleDialog.showModal(); });
  element("#cancel-new-sample").addEventListener("click", () => sampleDialog.close());
  element("#confirm-new-sample").addEventListener("click", (event) => {
    if (!event.isTrusted || !sampleDialog.open) return;
    sampleDialog.close();
    openSample("new");
  });
  for (const [button, method] of [["#start-workspace", "choose_workspace"], ["#start-pack", "choose_pack"]]) {
    element(button).addEventListener("click", () => runStartAction(async () => {
      const result = await startAction(method, bootstrap.startup);
      if (result) renderStartChoices(result);
    }));
  }
  for (const method of ["backup", "restore"]) {
    element("#start-" + method).addEventListener("click", (event) => {
      if (!event.isTrusted) return;
      runStartAction(async () => {
        text("#start-status", "Checking files and replaying drafts…");
        const result = await startAction(method, bootstrap.startup, catalog.catalog_id);
        if (result?.catalog) renderStartChoices(result.catalog);
        const label = result?.catalog ? "Restored and opened" : "Backup verified";
        text("#start-status", result ? label + " · " + result.folder + " " + result.notice : "Canceled.");
      });
    });
  }
  element("#caller-mock").addEventListener("change", event => {
    element("#caller-seed").value = event.target.value === "1" ? "42" : "73";
  });
  element("#start-refresh").addEventListener("click", showDraftStart);
  element("#new-draft").addEventListener("submit", (event) => {
    event.preventDefault();
    if (!event.isTrusted) return;
    openDraft("new", startLeague.value, startPack.value, element("#start-kind").value);
  });
  homeButton.addEventListener("click", () => {
    if (busy || !liveView) return;
    runStartAction(async () => {
      hideMatches();
      const result = await startAction("home", session);
      session = liveView = null;
      desktopMain.hidden = true;
      startPage.hidden = false;
      homeButton.hidden = true;
      text(".header-meta", "");
      renderStartChoices(result);
      element("#start-title").focus();
    });
  });
}
