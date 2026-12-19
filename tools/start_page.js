const startPage = element("#draft-start");
const desktopMain = element("#desktop-main");
const homeButton = element("#return-to-drafts");
const startDrafts = element("#start-drafts");
const startLeague = element("#start-league");
const startPack = element("#start-pack-id");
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
  homeButton.disabled = startBusy;
}

function renderStartChoices(result) {
  catalog = result;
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

function openDraft(mode, id, pack, kind) {
  if (!catalog) return;
  runStartAction(async () => {
    const result = await startAction("start", bootstrap.startup, catalog.catalog_id, mode, id, pack, kind);
    session = result.session;
    liveView = result.view;
    startPage.hidden = true;
    desktopMain.hidden = false;
    homeButton.hidden = false;
    initializeBoard();
    await update(acknowledgeCurrent);
    query.focus();
  });
}

if (bootstrap.startup) {
  desktopMain.hidden = true;
  startPage.hidden = false;
  syncStartControls();
  for (const [button, method] of [["#start-workspace", "choose_workspace"], ["#start-pack", "choose_pack"]]) {
    element(button).addEventListener("click", () => runStartAction(async () => {
      const result = await startAction(method, bootstrap.startup);
      if (result) renderStartChoices(result);
    }));
  }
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
