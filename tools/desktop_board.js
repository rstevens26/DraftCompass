"use strict";

const bootstrap = JSON.parse(document.querySelector("#draft-data").textContent);
const session = bootstrap.session;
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

function rpc(method, ...args) {
  return new Promise((resolve, reject) => {
    const id = ++requestId;
    const timer = window.setTimeout(() => {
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
  const pick = liveView.board.on_clock;
  const active = filters();
  const shown = liveView.board.filters;
  review.disabled = !ready || busy || !acknowledged || active.team !== shown.team ||
    active.position !== shown.position || !pickedOnCurrentBoard();
  review.textContent = selected() && pick ? `Confirm ${selected().name} · pick ${pick.overall_pick}` : "Confirm pick";
}

function pickedOnCurrentBoard() {
  return Boolean(liveView.board.on_clock && liveView.board.on_clock_remaining > 0 && selected());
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
  text(".rankings-toolbar h2 + p", "Ranked by ADP · Availability based on point ADP");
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
  other.hidden = data.status === "draft_complete";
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
  element(".selection-detail").hidden = !player;
  if (!player) return;
  const stats = data.selected_stats;
  const totals = player.league_points;
  const points = totals.points === null ? "Points unavailable" : `${totals.points} league points`;
  const coverage = totals.coverage === "no_games" ? "no games" : totals.coverage;
  text("#stats-player", player.name);
  text("#stats-context", `${totals.season} regular season · ${points} (${coverage})`);
  const comparison = data.selection.comparison;
  const label = document.createElement("dt");
  const value = document.createElement("dd");
  label.textContent = "ADP comparison";
  value.textContent = comparison.text;
  element("#pick-details").replaceChildren(label, value);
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

function paint(next, focusUid) {
  liveView = next;
  acknowledged = false;
  const data = next.board;
  renderHeader(data);
  renderRows(data, focusUid);
  renderStats(data);
  text("#selected-player", selected() ? `Selected: ${selected().name}` : "Select a player");
  reflectConfirm();
}

async function acknowledgeCurrent() {
  await afterPaint();
  await action("acknowledge", liveView.display_id);
  acknowledged = true;
}

async function draw(selectedUid, focusUid) {
  const next = await action("board", filters(), selectedUid ?? null);
  paint(next, focusUid);
  await acknowledgeCurrent();
}

async function update(operation) {
  if (busy || !ready) return;
  busy = true;
  reflectConfirm();
  text("#confirm-hint", "");
  try {
    await operation();
  } catch (error) {
    if (error.code === "stale") {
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
    if (queuedFilter) {
      queuedFilter = false;
      update(() => draw(selected()?.player_uid, null));
    }
  }
}

rows.addEventListener("focusin", (event) => {
  const row = event.target.closest(".player-row");
  if (row) setActive(row);
});
rows.addEventListener("click", (event) => {
  const row = event.target.closest(".player-row");
  if (row) update(() => draw(row.dataset.uid, row.dataset.uid));
});
rows.addEventListener("keydown", (event) => {
  const row = event.target.closest(".player-row");
  if (!row) return;
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    update(() => draw(row.dataset.uid, row.dataset.uid));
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
  update(async () => { await draw(null, null); activeRow?.focus(); });
});

review.addEventListener("click", () => {
  if (review.disabled) return;
  const {on_clock: pick, after_seq: sequence} = liveView.board;
  const player = selected();
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (value) => value.toString(16).padStart(2, "0")).join("");
  writeRequest = [liveView.display_id, id, sequence, pick.overall_pick, pick.team_id, player.player_uid];
  const prompt = `Record ${player.name} at pick ${pick.overall_pick} for ${pick.team_name}`;
  text("#pick-dialog-detail", `${prompt}?`);
  record.textContent = prompt;
  record.disabled = false;
  dialog.showModal();
});
element("#cancel-record").addEventListener("click", () => dialog.close());
record.addEventListener("click", (event) => {
  if (!event.isTrusted || record.disabled || !writeRequest) return;
  const request = writeRequest;
  writeRequest = null;
  record.disabled = true;
  dialog.close();
  update(async () => {
    try {
      await action("confirm", ...request);
    } catch (error) {
      if (error.code) throw error;
      await action("confirm", ...request);
    }
    await draw(null, null);
    activeRow?.focus();
  });
});

function sizeList() {
  const boardTop = board.getBoundingClientRect().top + window.scrollY;
  const available = window.innerHeight - boardTop - footer.offsetHeight - 6;
  board.style.setProperty("--list-height", `${Math.max(140, Math.min(365, available))}px`);
}
const sizing = new ResizeObserver(sizeList);
for (const target of [element(".rankings-header"), element(".turn"), footer]) sizing.observe(target);
window.addEventListener("resize", sizeList);
for (const option of Array.from(position.options)) {
  if (option.value !== "all" && !liveView.board.eligible_positions.includes(option.value.toUpperCase())) option.remove();
}
paint(liveView, null);
sizeList();
transport?.addEventListener("message", ({data}) => {
  if (data.ready && !ready) {
    ready = true;
    update(acknowledgeCurrent);
    return;
  }
  const request = pending.get(data.id);
  if (!request) return;
  window.clearTimeout(request.timer);
  pending.delete(data.id);
  request.resolve(data.response);
});
