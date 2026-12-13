const data = JSON.parse(document.querySelector("#draft-data").textContent);
const players = data.players;
const playersByRank = new Map(players.map((player) => [player.rank, player]));

function fillDraftHeader() {
  const show = (selector, text) => { document.querySelector(selector).textContent = text; };
  show(".header-meta", `${data.leagueName} · ${data.season} NFL draft`);
  show("#last-pick", data.lastPick ?? "No pick yet");
  show("#pick-number", data.pick?.number ?? "—");
  show("#turn-state", data.pick ? "On the clock" : "Draft complete");
  show(".on-clock h1", data.pick?.owner ?? "All picks recorded");
  show(".on-clock .muted", data.pick ? `Round ${data.pick.round} · ${data.teamCount}-team snake` : "");
  show("#next-owned-picks", data.nextOwned.join(", ") || "—");
  show("#picks-before-turn", data.picksBefore ?? "—");
  show("#drafted-count", data.draftedCount);
  show(".turn-next h2", data.onDeck?.owner ?? "—");
  show(".turn-next .muted", data.onDeck ? `Pick ${data.onDeck.number}` : "");
  show(".rankings-toolbar h2 + p", data.adpLabel);
  show("#roster-total", `${data.rosterSize} of ${data.activeSlots} active`);
  const slots = document.querySelector(".slots");
  slots.replaceChildren(...Object.entries(data.positions).map(([position, count]) => {
    const item = document.createElement("div");
    const label = document.createElement("dt");
    const value = document.createElement("dd");
    label.textContent = position;
    value.textContent = count;
    item.append(label, value);
    return item;
  }));
  show(".roster > p small", `${data.starters} starters · ${data.activeSlots - data.starters} bench · ${data.irSlots} separate IR spots`);
  show("#draft-activity", data.lastPick ? `Last selected: ${data.lastPick}` : "No picks have been recorded.");
}
