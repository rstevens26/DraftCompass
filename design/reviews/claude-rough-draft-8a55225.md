# Rough-draft milestone: Claude review

- **Reviewed:** `design/pick-01.html` at `8a5522568676582fe335bce4a9208cf95ddb47a9`, with `design/REVIEW.md`, `BACKLOG.md`, and `CLAUDE.md` at `a3cdd09`. Compared against my first review of `31ab659` (R1–R7).
- **Checks run:** Rendered the pinned HTML in Playwright Chromium at 960 × 600, 1440 × 960, 1366 × 768, 1280 × 680, 820 × 600, 768 × 780, 640 × 700, and 390 × 844. Measured the position of Confirm, the first table row, Other, and the watchlist at each size. Tabbed through the page at 960 × 600. Set NFL team = Bears, Position = Tight end, Method = VONA and checked what changed. Computed WCAG contrast for the text and tag colors. Rechecked the snake math.
- **Not seen:** The August decision board, ADP snapshot, and any original render (Colair is outside this session's access). I did not verify the ADP values, and nothing below is a comparison with the August visual. Every point about August rests on the written brief.
- **Verdict:** A good rough draft, and much improved. R2, R3, and R4 from the first review are addressed. Two issues would impede a live draft: the half-screen layout on common Windows display scaling (L1), and filters that visibly contradict the board (L2). Both are cheap to fix in the next iteration.

## Status of the first review's items

| Item | Status at `8a55225` |
| --- | --- |
| R1 Preferred pick and Confirm above the fold at side-by-side width | **Met at 960 × 600 by 6 px** (Confirm bottom at y 594). Fails at 820 × 600 (bottom y 616) and at 768 wide, see L1. Only one of the five options is visible at 960 × 600. |
| R2 Concrete cost of waiting | **Addressed.** The constant Likely gone column is gone, and a picks 24–25 watchlist exists. It is below the fold at 960 × 600 and 1366 × 768, and it is not yet tied to the pick-1 choice (C4). |
| R3 Why #1 over #2 | **Addressed.** "Why Gibbs over Bijan?" states the 0.1 ADP gap as a fact and the tie-break as judgment, and gives the Bijan case. The rows still give only upside, with no tradeoff (C5). |
| R4 Fact / projection / judgment tags | **Addressed.** Colors pass contrast (6.9–8.1:1). Density is now the issue (C6). |
| R5 Lineup slots | Not addressed. The roster still shows five position counts, with no FLEX, superflex, or K. |
| R6 Whose team this is | Not addressed. Nothing says Phins Up is you. |
| R7 Row selection drives the detail pane | Not addressed. Expected for a static mockup. |

## Brief questions

1. **Last pick, on the clock, on deck, next turn:** All four are findable within a couple of seconds. The weakest is "when do I pick again". It is 13 px text in a stat row under the team name, while it is the number an owner checks most when they are not on the clock. The snake math is right (24 and 25, 22 picks between).
2. **Dropdowns:** Visual and Tab order match (team, position, method). The method explanation updates and is announced (`aria-live`). It is **not** clear that the board stays fixed: see L2.
3. **Preferred pick and Confirm at 960 × 600:** Findable, and Confirm is the only solid green button. The solid green PICK 01 badge competes with it for first look. Contrast is fine everywhere I measured (body subtle text 6.3:1). Select borders are 1.95:1 against white, under the 3:1 recommended for control boundaries.
4. **Tie-break, labels, watchlist:** The tie-break reads clearly and honestly. The watchlist answers "what's left later" but not "what do I give up by taking Gibbs instead of a WR now". See C4.

## Issues that would impede a live draft

**L1. Half-screen on Windows display scaling drops Confirm off screen (commit `8a55225`, viewports 768 × 780 and 820 × 600).** Windows defaults many 1920 × 1080 laptops to 125% scaling, so half the screen is about 768 CSS px wide. Below 800 px the layout goes to one column, and Confirm sits at y 1432 in a 780 px tall window. At 820 × 600 the layout is still two columns but Confirm's bottom edge is at y 616. The 960 × 600 pass relies on a 6 px margin, created by the method panel's spacer height.

**L2. Filters contradict the board (commit `8a55225`, 960 × 600, Team = Bears, Position = Tight end).** The table keeps showing Gibbs (RB, DET) at #1 and the preferred pick does not change. "Preview only · fixed sample rankings" is 12 px grey text, so in a usability test this will read as a bug. In the shipped app, it also raises an open question: does a filter or method change ever change the preferred pick? (Backlog.)

## Concrete changes for the next iteration

- **C1. Make the narrow layout recommendation-first.** Under about 1020 px, put a compact preferred-pick strip (player, one-line reason, Confirm, Other) directly below the turn header, then the table. Drop the method-panel spacer used to align the preferred pick with row 1, which spends about 200 px at 960 wide on a mostly empty box.
- **C2. Move the method explanation behind the selector.** Show "Ranked by ADP" as the table subtitle with an info toggle or tooltip for the explanation. That frees the right column for the recommendation and keeps rows 2–3 above the fold at 960 × 600.
- **C3. Make the filters honest in the mockup.** Either filter the five sample rows (a team or position with no match shows "No sample players match"), or disable the team and position selects with the note beside them. Consider collapsing team and position into one "Filter" control: they are rarely used at pick 1 and take a full row above the table.
- **C4. Pair the watchlist with the choice.** Sort it by ADP (Walker 22.3 is listed last). Add one line per option: "Take Gibbs now → likely WR/TE at 24–25 (Smith, McBride)" versus "Take Nacua now → RB at 24–25 is a toss-up (Walker)". That is the VONA idea the method list already explains, in plain words. Walker at ADP 22.3 for pick 24 leans gone; recheck the Toss-up label when labels are generated.
- **C5. Give each row one tradeoff.** For example, Bijan: "less receiving work than Gibbs"; Chase: "touchdown-dependent". This matches how the brief says the August board presented options.
- **C6. Quiet the tags.** Every row and watchlist entry now carries one or two pills. Keep the tags in the detail pane, and in the table either drop the ADP "Fact" pill (ADP is always a market fact) or use a small leading letter (F/P/J) with a legend.
- **C7. Show the tie-break arithmetic as a fact.** "Under league scoring one catch = two carries" (0.5 vs 0.25) is a league-rule fact, and it is the real reason a receiving back gets the edge. It turns most of the judgment line into something checkable.
- **C8. Mark the owner and their next turn.** "Phins Up (you)", and give "Your next pick: 24 (22 picks away)" the same weight as the on-deck team. Use a non-green pick badge, or keep green only when it is your turn, so green means "act now".
- **C9. Trim the method list to what v1 can back with data.** Auction values do not apply to a snake draft, and simulation-based ranking depends on the open D6 question. Ten methods with one fixed board overstates what the app will do.
- **C10. Carry over R5 and R6** when the roster panel is next touched.

Minor: at 390 × 844 the table scrolls sideways (row is 472 px wide); phones are not the target, so this is low priority. Position choices have no K or FLEX, which depends on the lineup-slot backlog question.

## Product questions added to the backlog

1. Does changing the ranking method or a filter ever change the preferred pick, or does the recommendation have its own fixed model?
2. Which ranking methods are in scope for v1, given the data each needs (D4) and that auction values do not apply to snake drafts?
3. What window sizes must the side-by-side layout support, including Windows 125% and 150% scaling (about 768 and 640 CSS px at half of a 1920 screen)?
4. Should K and FLEX appear as position filters, and what are the 12 starter slots? (Carried from the first review.)
5. Should the first screens show BeerGoats at pick 16 instead of Phins Up at pick 1, so traded picks and a non-trivial gap are exercised? (Carried from the first review.)

## Follow-up: verification at `e7a881d`

- **Checked:** `design/pick-01.html` at `e7a881d` in Playwright Chromium at 1440×960, 1366×768, 1280×680, 1100×600, 1020×600, 960×600, 901×600, 900×600, 820×600, 801×600, 800×600, 768×780 and 768×600 (scale 1.25), 640×700 (scale 1.5), and 390×844. Filter combinations: Bears+TE, Falcons+RB, All+WR, Lions+All, All+All. Tab order at 768×780.
- **L1 fixed.** At 800 px and below, the preferred-pick strip sits under the turn header. Confirm's bottom edge is at y 322 at 768×780 and 768×600, y 392 at 640×700, and y 401 at 820×600. At 1440, 1366, and 1280 nothing changed.
- **L2 fixed.** Filters apply together. Bears+TE shows "No sample players match", Falcons+RB shows only Bijan at rank 2, and All+All restores all five rows and the preferred pick.

New findings (none block the next iteration):

- **N1. A filter that excludes Gibbs removes the preferred pick and Confirm** (`e7a881d`, any width; for example Position = Wide receiver at 960×600). **Decision (Rob, December 7, 2026, 10:48 PM EST): filters should change the recommendation.** So the fix is that the preferred pick, its detail pane, and Confirm switch to the best player that matches the filters (for example Puka Nacua for Wide receiver) instead of disappearing. Only the no-match state shows no preferred pick. In this static mockup that needs sample detail text for each player who can become the preferred pick. Whether the ranking method also changes the recommendation is still open.
- **N2. The 901–1100 px range still clears by 6 px** (Confirm bottom y 594 at 600 tall). The 801–900 rule that moves the recommendation first could extend to about 1100 px, where the first row alignment matters less than the button.
- **N3. Tab order differs from visual order at 800 px and below.** The strip is visually first but follows the three selects in the DOM. That is harmless while Confirm is disabled, but it matters once Confirm is enabled.
- **N4. At 768×600 no player row is visible** (the table header ends at the fold). This is acceptable if the strip carries the decision, which argues for adding a one-line reason to the strip.
- Minor: "Wide receiver" is clipped to "Wide receive" in the Position select at 960 wide.

## Follow-up: N1 verification at `1890050`

- **Checked:** `design/pick-01.html` at `1890050` in Playwright Chromium at 1440×960, 1100×600, 960×600, 820×600, 768×600 (scale 1.25), and 640×700 (scale 1.5). Filters: All+All, All+WR, All+RB, Falcons, Bengals, Seahawks+WR, Lions+WR, Bears+TE, and back to All+All. Ranking method changed to VORP with WR selected. Console and page errors were captured: none.
- **N1 fixed.** The highlighted row, preferred pick, context line, detail pane, and Confirm label move together to the first matching player: Nacua (All+WR), Robinson (Falcons), Chase (Bengals), Smith-Njigba (Seahawks+WR), and Gibbs (All+RB). Lions+WR and Bears+TE show the empty state with no preferred pick. All+All restores Gibbs. The WR scoring line (1 per catch, 0.25 per target) matches the league rules recorded in the first review. Changing the method leaves the pick unchanged, as intended while that question is open.
- **Confirm stays on screen** for every combination: bottom edge y 594 at 960×600 and 1100×600, y 401–423 at 820×600, y 322 at 768×600, and y 392–461 at 640×700.

Minor, non-blocking:

- Only Gibbs gets a versus-the-next-option comparison with an ADP **Fact**. For the other players the first reason is **Judgment** only. "Why Nacua over Chase?" (3.1 vs 3.9 ADP) would keep the pattern from R3.
- The empty state is not announced. `aria-live` sits on the player name, which does not change when the recommendation hides. Adding `role="status"` to the empty-state message would fix this.
- N2 (6 px margin at 901–1100 px), N3 (Tab order at 800 px and below), and N4 (no player row at 768×600) are unchanged and remain open.

## Follow-up: comparison and empty-state verification at `2302678`

- **Checked:** `design/pick-01.html` at `2302678` in Playwright Chromium at 1440×960, 1366×768, 960×600, 820×600, 768×600 (scale 1.25), 640×700 (scale 1.5), and 390×844, across 12 filter combinations (All, RB, WR, QB, Lions, Falcons, Rams, Bengals, Seahawks, Bears+TE, Lions+WR, back to All). The accessibility tree was read with Playwright `ariaSnapshot`. No console or page errors.
- **Comparisons fixed.** Two or more matches give "Why X over Y?" with an ADP **Fact**: Gibbs over Bijan (0.1), Nacua over Chase (0.8). A single match gives "Why [full name]?" and names the reference as outside the filters, for example "Chase 3.9 and Smith-Njigba 5.4 are 1.5 ADP apart. Smith-Njigba is outside these filters." All five gaps are computed correctly.
- **Empty state fixed.** `#no-sample-matches` is a persistent `role="status"` region that is empty when players match. In the no-match case the accessibility tree shows `status: No sample players match. Try a different team or position.` Screen-reader speech is not tested.
- **Confirm stays on screen** whenever a player matches: y 557 at 1440 and 1366, y 594 at 960×600, y 401–423 at 820×600, y 322 at 768×600, y 392–461 at 640×700, and y 506 at 390×844.

Minor: moving from one no-match combination straight to another (Bears+TE, then Lions+WR) leaves the status text unchanged, so it will not be announced again. This is acceptable for a mockup.

Still open: N2, N3, N4, and whether the ranking method changes the preferred pick.

## Follow-up: unified board at `f7c0047`

- **Checked:** `design/pick-01.html` at `f7c0047` in Playwright Chromium at 1440×960, 1366×768, 960×600, 820×600, 768×600 (scale 1.25), 640×700 (scale 1.5), and 390×844. Filters (All+WR, Falcons, Bears+TE, All+All), Tab order at 960×600, and the list of buttons on the page. No console or page errors. Compared the result against D3 and the Phase 3 criterion in `PROJECT_INITIALIZATION.md`.
- **Works as described.** The highlight follows the first matching row (Nacua, Robinson, none with the status message, Gibbs). Tab order is team, position, method. The first player row is visible at 768×600 (bottom y 588), so N4 is met. N2 and N3 no longer apply. Two rows show at 960×600 and all five at 1366×768. The table still scrolls sideways at 390 px (97 px), which is low priority.

Gaps against the brief:

- **G1. No way to pick a listed player (blocking for the pick flow).** The only button on the page is the disabled **Other player…**. D3 requires "five eligible ranked players and an **Other** chooser … Require explicit confirmation", and Phase 3 requires that "viewing or comparing choices never records a pick". The layout now offers Other but no path to confirm any of the five ranked players. Suggested fix within the single layout: selecting a row (click or Enter) fills a confirm bar in the board footer beside Other, for example "Selected: Jahmyr Gibbs · Confirm pick 1", with "Nothing is recorded until you confirm". Rows need to be focusable for this. **Decision (Rob, December 7, 2026, 11:19 PM EST): select a row, then confirm in the footer.**
- **G2. The recommendation is shown by color alone.** The mint row has no text saying it is the preferred pick. A "Preferred" tag (or "Top match" under filters) would fix the meaning and the WCAG 1.4.1 issue.
- **G3. The decision depth from R3, R4, and C4 is gone.** The Gibbs–Bijan ADP comparison, the scoring fit, workload risk, and cost-of-waiting lines left with the panel. Only the one-line "Why consider" remains. A selected-row detail (inline expansion, or in the confirm bar) could bring back the "Why X over Y?" fact and judgment lines without a side panel.
- Minor: the watchlist rows no longer carry Fact/Projection tags. A footnote ("Illustrative availability · Archived market ADP") replaces them. That is acceptable if tags stay where the reasoning is.
