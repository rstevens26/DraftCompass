"use strict";

const bootstrap = JSON.parse(document.querySelector("#draft-data").textContent);
let session = bootstrap.session;
const element = (selector) => document.querySelector(selector);
const text = (selector, value) => { element(selector).textContent = value; };
const team = element("#ranking-team");
const position = element("#ranking-position");
const board = element(".player-board");
const list = element(".table-wrap");
const tableHeader = element(".rankings-table thead th");
const rows = element("#player-rows");
const other = element("#other-player");
const footer = element(".board-footer");
const query = element("#entry-query");
const matches = element("#entry-matches");
const searchTeam = element("#entry-team");
const searchPosition = element("#entry-position");
const undo = element("#undo-pick");
const cancelCorrection = element("#cancel-correction");
const otherEntry = element("#other-entry");
const review = element("#confirm-pick");
const dialog = element("#pick-dialog");
const record = element("#record-pick");
const transport = window.chrome?.webview;
const pending = new Map();
let requestId = 0;
let liveView = bootstrap.view;
let ready = false;
let busy = false;
let acknowledged = false;
let activeRow = null;
let writeRequest = null;
let queuedFilter = false;
let queuedRow = null;
let entryContext = null;
let searchGeneration = 0;
let activeMatch = -1;
let searchOpen = false;

function rpc(method, ...args) {
  return new Promise((resolve, reject) => {
    const id = ++requestId;
    // A native dialog can remain open while the user picks folders. Do not
    // abandon an in-flight restore and let the catalog diverge from the app.
    const picking = ["choose_pack", "choose_workspace", "backup", "restore", "caller", "check_mock"].includes(method);
    const timer = picking ? null : window.setTimeout(() => {
      pending.delete(id);
      reject(new Error("DraftCompass did not respond."));
    }, 15000);
    pending.set(id, {resolve, reject, timer});
    transport.postMessage([method, args, id]);
  });
}

async function action(method, ...args) {
  const response = await rpc(method, session, ...args);
  if (!response.ok) {
    const error = new Error(response.message);
    error.code = response.code;
    throw error;
  }
  return response.value;
}

function afterPaint() {
  return new Promise((resolve) => window.requestAnimationFrame(() => window.requestAnimationFrame(resolve)));
}

function filters() {
  return {team: team.value === "all" ? null : team.value.toUpperCase(),
    position: position.value === "all" ? null : position.value.toUpperCase()};
}

function selected() {
  return liveView.board.selection?.player ?? null;
}

function reflectConfirm() {
  if (!liveView) return;
  const pick = liveView.board.on_clock;
  const pendingBoard = busy || !ready || !acknowledged;
  const active = filters();
  const shown = liveView.board.filters;
  rows.setAttribute("aria-busy", String(pendingBoard));
  review.disabled = pendingBoard || active.team !== shown.team ||
    active.position !== shown.position || !pickedOnCurrentBoard();
  const correction = liveView.board.correction_target;
  review.textContent = correction ? `Review correction · pick ${correction.overall_pick}` :
    selected() && pick ? `Confirm ${selected().name} · pick ${pick.overall_pick}` : "Confirm pick";
  undo.disabled = pendingBoard || !liveView.board.pick_history.length;
  otherEntry.disabled = query.disabled = pendingBoard || (!pick && !correction);
  searchTeam.disabled = searchPosition.disabled = query.disabled;
  cancelCorrection.disabled = pendingBoard;
  element("#clear-filters").disabled = pendingBoard;
  for (const button of element("#history-list").querySelectorAll("button")) button.disabled = pendingBoard;
}

function pickedOnCurrentBoard() {
  return Boolean(selected() && (liveView.board.correction_target || (liveView.board.on_clock && liveView.board.on_clock_remaining > 0)));
}

function setActive(row, focus = false) {
  if (activeRow) activeRow.tabIndex = -1;
  activeRow = row;
  if (!row) return;
  row.tabIndex = 0;
  if (!focus) return;
  row.focus({preventScroll: true});
  const bounds = row.getBoundingClientRect();
  const top = tableHeader.getBoundingClientRect().bottom;
  const bottom = list.getBoundingClientRect().bottom;
  if (bounds.top < top) list.scrollTop += bounds.top - top;
  if (bounds.bottom > bottom) list.scrollTop += bounds.bottom - bottom;
}

function rosterSlots(owner, positions) {
  element(".slots").replaceChildren(...positions.map((code) => {
    const pair = document.createElement("div");
    const label = document.createElement("dt");
    const value = document.createElement("dd");
    label.textContent = code;
    value.textContent = owner.players.filter((player) => player.position === code).length;
    pair.append(label, value);
    return pair;
  }));
}

function renderHeader(data) {
  const pick = data.on_clock;
  const onDeck = data.on_deck;
  const last = data.last_pick;
  text(".header-meta", `${data.league_name} · ${data.league_season} NFL draft`);
  text("#pick-number", pick?.overall_pick ?? "—");
  text("#turn-state", !pick ? "Draft complete" : data.owner_is_on_clock ? "You're on the clock" : "On the clock");
  text(".on-clock h1", pick?.team_name ?? "All picks recorded");
  text(".on-clock .muted", pick ? `Round ${pick.round} · ${data.team_count}-team snake` : "");
  text("#last-pick", last ? `${last.name} · Pick ${last.overall_pick}` : "No pick yet");
  text(".turn-next h2", onDeck?.team_name ?? "—");
  text(".turn-next .muted", onDeck ? `Pick ${onDeck.overall_pick}` : "");
  text(".turn-stats dt", "Your next pick");
  text("#next-owned-picks", data.next_owned_pick ?? "—");
  text("#picks-before-turn", data.picks_before_turn ?? "—");
  text("#drafted-count", data.pick_count);
  text(".rankings-toolbar h2 + p", "Ranked by average draft position (ADP)");
  const owner = data.owner_roster;
  text("#roster-total", `${owner.players.length} of ${owner.active_slots} active`);
  rosterSlots(owner, data.eligible_positions);
  text(".roster > p small", `${data.starter_total} starters · ${owner.active_slots - data.starter_total} bench · ${data.ir_slots} separate IR spots`);
  text("#draft-activity", last ? `Last selected: ${last.name}` : "No picks have been recorded.");
}

function makeRow(player, recommendedRank) {
  const row = document.createElement("tr");
  if (!player) {
    row.className = "empty-slot";
    row.setAttribute("aria-hidden", "true");
    row.insertCell().textContent = "—";
    row.insertCell().textContent = "No more matching players";
    row.insertCell();
    row.insertCell();
    return row;
  }
  row.className = "player-row";
  row.dataset.uid = player.player_uid;
  row.tabIndex = -1;
  if (selected()?.player_uid === player.player_uid) row.setAttribute("aria-current", "true");
  const rank = row.insertCell();
  rank.className = "rank";
  rank.textContent = player.adp_rank;
  const cell = row.insertCell();
  const name = document.createElement("span");
  name.className = "player";
  name.textContent = player.name;
  cell.append(name, `${player.position} · ${player.nfl_team ?? "Team unknown"}`);
  if (recommendedRank >= 0) {
    const flag = document.createElement("span");
    flag.className = "preferred-tag";
    flag.textContent = recommendedRank === 0 ? "Preferred" : "Recommended";
    if (recommendedRank === 0) row.classList.add("lead");
    cell.append(flag);
  }
  row.insertCell().textContent = player.adp;
  row.insertCell().textContent = player.availability_label ?? "—";
  return row;
}

function renderRows(data, focusUid) {
  const recommended = data.ranked.map((item) => item.player_uid);
  const replacements = data.display_slots.map((player) => makeRow(player, recommended.indexOf(player?.player_uid)));
  rows.replaceChildren(...replacements, other);
  other.hidden = data.status === "draft_complete" && !data.correction_target;
  const options = replacements.filter((row) => row.classList.contains("player-row"));
  const target = options.find((row) => row.dataset.uid === focusUid);
  setActive(target ?? options[0] ?? (other.hidden ? null : other), Boolean(focusUid && (target || options.length)));
  text("#result-count", data.player_matches > options.length ? `Top ${options.length} of ${data.player_matches}` :
    `${data.player_matches} ${data.player_matches === 1 ? "player" : "players"}`);
  text("#no-sample-matches", data.status === "draft_complete" ? "Draft complete." :
    data.player_matches ? "" : "No players match these filters.");
  element("#clear-filters").hidden = Boolean(data.player_matches || !Object.values(data.filters).some(Boolean));
}

function renderStats(data) {
  const player = selected();
  element("#stats-prompt").hidden = Boolean(player);
  element("#stats-content").hidden = !player;
  if (!player) return;
  const stats = data.selected_stats;
  const totals = player.league_points;
  const points = totals.points === null ? "Points unavailable" : `${totals.points} league points`;
  const coverage = totals.coverage === "no_games" ? "no games" : totals.coverage;
  text("#stats-player", player.name);
  text("#stats-context", `${totals.season} regular season · ${points} (${coverage})`);
  const matched = stats?.state === "matched";
  element("#stats-table").hidden = !matched;
  element("#stats-message").hidden = matched;
  if (!matched) {
    text("#stats-message", "No regular-season game stats in the pinned pack.");
    element("#stats-rows").replaceChildren();
    return;
  }
  const teams = stats.teams.length !== 1 || stats.teams[0] !== player.nfl_team ? ` · with ${stats.teams.join(" / ")}` : "";
  text("#stats-context", `${totals.season} regular season · ${stats.games} games${teams} · ${points} (${coverage})`);
  text("#stats-latest", `Wk ${stats.week} · ${stats.opponent}`);
  element("#stats-rows").replaceChildren(...stats.metrics.map(([label, game, season]) => {
    const row = document.createElement("tr");
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = label;
    row.append(heading);
    row.insertCell().textContent = game.toLocaleString("en-US");
    row.insertCell().textContent = season.toLocaleString("en-US");
    return row;
  }));
}

function analysisLine(title, value, evidence) {
  const line = document.createElement("div");
  const label = document.createElement("dt");
  const detail = document.createElement("dd");
  label.textContent = title;
  if (evidence) {
    const tag = document.createElement("span");
    tag.className = `evidence ${evidence}`;
    tag.textContent = evidence[0].toUpperCase() + evidence.slice(1);
    detail.append(tag);
  }
  detail.append(value);
  line.append(label, detail);
  return line;
}

function renderAnalysis(data) {
  const player = selected();
  element(".selection-detail").hidden = !player;
  if (!player) {
    element("#pick-details").replaceChildren();
    return;
  }
  const comparison = data.selection.comparison;
  const details = [analysisLine("ADP comparison", comparison.text, comparison.evidence_type)];
  if (player.availability_evidence) {
    details.push(analysisLine("Cost of waiting", `${player.availability_label} at pick ${data.next_owned_pick} based on point ADP.`,
      player.availability_evidence.evidence_type));
  }
  const points = player.league_points;
  if (points.points !== null) {
    details.push(analysisLine("League scoring", `${points.points} points in ${points.season} (${points.coverage} coverage).`, "fact"));
  }
  element("#pick-details").replaceChildren(...details);
}

function renderWatchlist(data) {
  const list = element("#watchlist");
  element(".lookahead").hidden = data.next_owned_pick === null;
  text("#lookahead", data.next_owned_pick === null ? "" : `Who may be there at pick ${data.next_owned_pick}`);
  element("#watchlist-empty").hidden = Boolean(data.watchlist.length);
  list.replaceChildren(...data.watchlist.map((player) => {
    const item = document.createElement("li");
    const name = document.createElement("strong");
    const context = document.createElement("span");
    const outlook = document.createElement("span");
    name.textContent = player.name;
    outlook.className = `availability ${player.availability_label === "Toss-up" ? "toss" : "there"}`;
    outlook.textContent = player.availability_label;
    context.append(`${player.position} · ADP ${player.adp} · `, outlook);
    item.append(name, context);
    return item;
  }));
}

function renderHistory(data) {
  const scope = data.correction_target;
  text("#entry-context", scope ? `Correcting pick ${scope.overall_pick} · ${scope.name} · ${scope.team_name}` : "");
  cancelCorrection.hidden = !scope;
  element("#history-list").replaceChildren(...Array.from(data.pick_history).reverse().map((pick) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "control";
    button.dataset.target = pick.seq;
    button.textContent = `Correct pick ${pick.overall_pick}`;
    item.append(`Pick ${pick.overall_pick} · ${pick.name} · ${pick.team_name}`, button);
    return item;
  }));
}

function paint(next, focusUid) {
  liveView = next;
  acknowledged = false;
  const data = next.board;
  renderHeader(data);
  renderRows(data, focusUid);
  renderStats(data);
  renderAnalysis(data);
  renderWatchlist(data);
  renderHistory(data);
  text("#selected-player", selected() ? `Selected: ${selected().name}` : "Select a player");
  reflectConfirm();
}

function logTiming(sample, stage) {
  const {start, id, kind, seq, display, paint, retries} = sample;
  const readyMs = stage === "ready" ? Math.round(performance.now() - sample.tick) : null;
  // Logging failure must never retry a committed pick.
  action("timing", {start, id, kind, seq, display, paint, retries, stage, ready: readyMs})
    .catch(() => console.warn("Timing log unavailable."));
}

function timingSample(kind, id, seq) {
  return {kind, id, seq, start: Date.now(), tick: performance.now(),
    display: liveView.display_id, paint: null, retries: 0};
}

function initialBoard() {
  const sample = timingSample("open", session, liveView.board.after_seq);
  return update(() => acknowledgeCurrent(sample), sample);
}

async function acknowledgeCurrent(sample) {
  const view = liveView;
  await afterPaint();
  if (view !== liveView || (sample && view.board.after_seq !== sample.seq)) {
    throw new Error("Updated board does not match the draft.");
  }
  if (sample) {
    sample.display = view.display_id;
    sample.paint = Math.round(performance.now() - sample.tick);
  }
  await action("acknowledge", view.display_id);
  acknowledged = true;
}

function focusUnchanged(previous) {
  return [previous, document.body].includes(document.activeElement);
}

async function draw(selectedUid, focusUid, sample) {
  const previous = document.activeElement;
  const next = await action("board", filters(), selectedUid ?? null, entryContext);
  paint(next, focusUnchanged(previous) ? focusUid : null);
  await acknowledgeCurrent(sample);
}

async function update(operation, sample = null) {
  let outcome = "failed";
  if (busy || !ready || !liveView) return;
  busy = true;
  reflectConfirm();
  text("#confirm-hint", "Updating the draft board…");
  try {
    await operation();
    outcome = "ready";
    text("#confirm-hint", "");
  } catch (error) {
    if (error.message === "DraftCompass did not respond.") outcome = "timeout";
    if (error.code === "stale") {
      entryContext = null;
      hideMatches();
      try {
        await draw(null, null);
      } catch {
        acknowledged = false;
      }
    }
    text("#confirm-hint", error.message);
  } finally {
    busy = false;
    reflectConfirm();
    if (sample) logTiming(sample, outcome);
    if (queuedFilter) {
      queuedFilter = false;
      update(() => draw(selected()?.player_uid, null));
    } else if (queuedRow) {
      const uid = queuedRow;
      queuedRow = null;
      if (Array.from(rows.querySelectorAll(".player-row")).some((row) => row.dataset.uid === uid)) {
        update(() => draw(uid, uid));
      }
    }
  }
}

function chooseRow(row) {
  if (busy) queuedRow = row.dataset.uid;
  else update(() => draw(row.dataset.uid, row.dataset.uid));
}

rows.addEventListener("focusin", (event) => {
  const row = event.target.closest(".player-row");
  if (row) setActive(row);
});
rows.addEventListener("click", (event) => {
  const row = event.target.closest(".player-row");
  if (row) chooseRow(row);
});
rows.addEventListener("keydown", (event) => {
  const row = event.target.closest(".player-row");
  if (!row) return;
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    chooseRow(row);
    return;
  }
  const choices = [...rows.querySelectorAll(".player-row")];
  const index = choices.indexOf(row);
  const target = {ArrowUp: choices[index - 1] ?? row, ArrowDown: choices[index + 1] ?? row,
    Home: choices[0], End: choices.at(-1)}[event.key];
  if (target) {
    event.preventDefault();
    setActive(target, true);
  }
});
for (const control of [team, position]) {
  control.addEventListener("change", () => {
    if (busy) queuedFilter = true;
    else update(() => draw(selected()?.player_uid, null));
  });
}
element("#clear-filters").addEventListener("click", () => {
  team.value = position.value = "all";
  update(async () => {
    const previous = document.activeElement;
    await draw(null, null);
    if (focusUnchanged(previous)) activeRow?.focus();
  });
});

function description(player) {
  const club = player.nfl_team ?? "Team unknown";
  const date = player.team_history ? ` · ${player.team_history.text}` : "";
  return `${player.name} · ${player.position} · ${club}${date}${player.adp_rank === null ? " · No ADP" : ""}`;
}

function hideMatches() {
  searchGeneration += 1;
  searchOpen = false;
  matches.hidden = true;
  query.setAttribute("aria-expanded", "false");
  query.removeAttribute("aria-activedescendant");
  text("#entry-result", "");
}

function setMatch(index) {
  const options = Array.from(matches.children);
  if (!options.length) return;
  activeMatch = Math.max(0, Math.min(index, options.length - 1));
  options.forEach((item, i) => item.setAttribute("aria-selected", String(i === activeMatch)));
  const item = options[activeMatch];
  query.setAttribute("aria-activedescendant", item.id);
  item.scrollIntoView({block: "nearest"});
}

async function refreshSearch() {
  if (!ready || busy || !liveView) return;
  searchOpen = true;
  const generation = ++searchGeneration;
  const display = liveView.display_id;
  const facets = {team: searchTeam.value === "all" ? null : searchTeam.value === "unknown" ? "unknown" : searchTeam.value.toUpperCase(),
    position: searchPosition.value === "all" ? null : searchPosition.value.toUpperCase()};
  try {
    const result = await action("search", display, query.value, facets, entryContext?.target_seq ?? null);
    if (generation !== searchGeneration || display !== liveView.display_id || !searchOpen) return;
    matches.replaceChildren(...result.matches.map((player, index) => {
      const item = document.createElement("li");
      item.id = `entry-match-${index}`;
      item.setAttribute("role", "option");
      item.dataset.uid = player.player_uid;
      item.textContent = description(player);
      return item;
    }));
    text("#entry-result", result.total ? `Showing ${result.matches.length} of ${result.total} matching players.` : "No available players match.");
    matches.hidden = !result.matches.length;
    query.setAttribute("aria-expanded", String(!matches.hidden));
    setMatch(0);
  } catch (error) {
    if (generation === searchGeneration) text("#entry-result", error.message);
  }
}

function selectEntry(item) {
  if (!item || busy || matches.hidden) return;
  hideMatches();
  entryContext ??= {target_seq: null};
  update(async () => {
    const previous = document.activeElement;
    await draw(item.dataset.uid, null);
    window.requestAnimationFrame(() => { if (focusUnchanged(previous)) review.focus(); });
  });
}

query.addEventListener("input", refreshSearch);
element(".pick-entry").addEventListener("focusout", (event) => {
  if (!event.currentTarget.contains(event.relatedTarget)) hideMatches();
});
searchTeam.addEventListener("change", refreshSearch);
searchPosition.addEventListener("change", refreshSearch);
query.addEventListener("keydown", (event) => {
  if (event.key === "Escape") hideMatches();
  if (event.key === "Enter" && !matches.hidden) {
    event.preventDefault();
    selectEntry(matches.children[activeMatch]);
  }
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    if (matches.hidden) refreshSearch();
    else setMatch(activeMatch + (event.key === "ArrowDown" ? 1 : -1));
  }
});
matches.addEventListener("mousedown", (event) => {
  if (event.target.closest("[role=option]")) event.preventDefault();
});
matches.addEventListener("click", (event) => selectEntry(event.target.closest("[role=option]")));
otherEntry.addEventListener("click", () => { query.focus(); refreshSearch(); });
element("#history-list").addEventListener("click", (event) => {
  const target = event.target.closest("button[data-target]");
  if (!target) return;
  update(async () => {
    entryContext = {target_seq: Number(target.dataset.target)};
    await draw(null, null);
    window.requestAnimationFrame(() => { query.focus(); refreshSearch(); });
  });
});
cancelCorrection.addEventListener("click", () => update(async () => {
  entryContext = null;
  hideMatches();
  await draw(null, null);
  query.focus();
}));

function openAction(method, pick, player, prompt) {
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (value) => value.toString(16).padStart(2, "0")).join("");
  const args = [liveView.display_id, id, liveView.board.after_seq, pick.overall_pick, pick.team_id];
  if (player) args.push(player.player_uid);
  if (method !== "confirm") args.push(pick.seq);
  writeRequest = [method, ...args];
  text("#pick-dialog-detail", `${prompt}?`);
  record.textContent = prompt;
  record.disabled = false;
  dialog.showModal();
}

review.addEventListener("click", () => {
  if (review.disabled) return;
  const player = selected();
  const target = liveView.board.correction_target;
  if (target) {
    openAction("correct", target, player, `Correct pick ${target.overall_pick} for ${target.team_name} from ${target.name} to ${player.name}`);
  } else {
    const pick = liveView.board.on_clock;
    openAction("confirm", pick, player, `Record ${player.name} at pick ${pick.overall_pick} for ${pick.team_name}`);
  }
});
undo.addEventListener("click", () => {
  if (undo.disabled) return;
  const pick = liveView.board.pick_history.at(-1);
  openAction("undo", pick, null, `Undo pick ${pick.overall_pick} (${pick.name}, ${pick.team_name})`);
});
element("#cancel-record").addEventListener("click", () => dialog.close());
record.addEventListener("click", (event) => {
  if (!event.isTrusted || record.disabled || !writeRequest) return;
  const request = writeRequest;
  const sample = timingSample(request[0], request[2], request[3] + 1);
  logTiming(sample, "click");
  writeRequest = null;
  record.disabled = true;
  dialog.close();
  const previous = document.activeElement;
  update(async () => {
    let result;
    try {
      result = await action(...request);
    } catch (error) {
      if (error.code) throw error;
      sample.retries++;
      result = await action(...request);
    }
    if (result.seq !== sample.seq) throw new Error("Unexpected draft sequence.");
    entryContext = null;
    hideMatches();
    query.value = "";
    await draw(null, null, sample);
    if (focusUnchanged(previous)) activeRow?.focus();
  }, sample);
});

function sizeList() {
  const boardTop = board.getBoundingClientRect().top + window.scrollY;
  const available = window.innerHeight - boardTop - footer.offsetHeight - 6;
  board.style.setProperty("--list-height", `${Math.max(140, Math.min(365, available))}px`);
}
const sizing = new ResizeObserver(sizeList);
for (const target of [element(".rankings-header"), element(".turn"), footer]) sizing.observe(target);
window.addEventListener("resize", sizeList);
const originalPositions = Array.from(position.options, (option) => option.cloneNode(true));

function initializeBoard() {
  team.value = "all";
  position.replaceChildren(...originalPositions.filter((option) => option.value === "all" ||
    liveView.board.eligible_positions.includes(option.value.toUpperCase())).map((option) => option.cloneNode(true)));
  searchTeam.replaceChildren(...Array.from(team.options, (option) => option.cloneNode(true)), new Option("Team unknown", "unknown"));
  searchPosition.replaceChildren(...Array.from(position.options, (option) => option.cloneNode(true)));
  searchTeam.value = searchPosition.value = "all";
  entryContext = writeRequest = queuedRow = null;
  queuedFilter = false;
  query.value = "";
  hideMatches();
  paint(liveView, null);
  sizeList();
}
if (liveView) initializeBoard();
transport?.addEventListener("message", ({data}) => {
  if (data.ready && !ready) {
    ready = true;
    if (liveView) initialBoard();
    else if (bootstrap.startup) showDraftStart();
    return;
  }
  const request = pending.get(data.id);
  if (!request) return;
  window.clearTimeout(request.timer);
  pending.delete(data.id);
  request.resolve(data.response);
});
