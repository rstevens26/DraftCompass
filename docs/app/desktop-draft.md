# Desktop draft controller

DraftCompass opens on the Drafts page on Windows 11 x64. The page starts with the default local workspace and its installed packs. Use **Open workspace** to select a workspace from an existing CLI league import or **Choose data pack** to select a built local pack. Use **Refresh** after adding a configuration or pack through the CLI.

Use **Start sample practice** to try a fictional draft offline. The sample remains available in Drafts after you open your own workspace. **Resume sample practice** reopens your latest sample. **Start a new sample practice** asks for confirmation before creating a separate draft and preserves the earlier picks. Sample files live in `sample-practice` inside the DraftCompass local data directory.

If damaged sample files prevent it from opening, close DraftCompass and rename the `sample-practice` folder to keep a backup. The next **Start sample practice** creates a new folder.

The fictional practice league runs a 12-team, 18-round snake. Each team has 18 active roster spots, with one QB, two RB, two WR, one TE, two RB/WR/TE flex spots and one DST in the starting lineup. Sample scoring awards 0.04 points per passing yard, 0.1 per rushing or receiving yard, one per reception and one per defensive sack. The pack includes 220 ranked fictional players and one unranked prospect accessible through **Other player…**.

To resume, choose a saved draft after its pinned pack is available. To start a draft, choose an imported league configuration, a data pack, and Practice or Live. The **Start draft** button creates the draft. Use **Drafts** on the board to return to the chooser. The board always uses the active draft's immutable configuration and exact pinned pack.

The direct CLI entry still opens the exact workspace, draft ID and pinned pack passed at launch. The read-only Phase U pilot is accessible through `--smoke`, or `--pilot` with an explicit saved draft.

```powershell
.\DraftCompass.exe --workspace 'C:\DraftCompass-local\workspace.sqlite' --draft 'your-draft-id' --pack 'C:\DraftCompass-local\datapack.sqlite'
```

The board shows all available ranked players when both filters are clear and five slots when a filter is active. It keeps the snapshot rank and marks the five recommendations where available. Select a player to see their stats and the pick analysis next to the confirmation controls. The watchlist shows up to five available ranked players with a Toss-up or Likely there outlook for your next owned pick, ordered by ADP. It disappears when you have no later pick. Only the final Record pick button submits an anchored draft event. The next board replays the saved journal.

The pick-entry search uses the on-clock team's available pool. Its search facets are independent of the ranked list filters. **Other player…** reaches the same search, including unranked players and players whose team is unknown. Use **Undo last pick** or **Correct** in pick history to review the exact event and confirm a correction. The journal remains append-only. A restarted app replays the same draft.

The local WebView2 host uses named JSON messages for board read, searching, display acknowledgment, confirmation, undo, and correction. This keeps the locked local document and its existing script policy while avoiding pywebview's evaluation-based callback path. Python owns the active draft session and the canonical payload associated with each display ID. Phase C checks pick number, owner, event sequence and retry identity. An OS lock prevents concurrent desktop instances from sharing a workspace.

The browser suite runs a balanced 216-pick synthetic draft through the real controller and SQLite. It checks each pick against independent replay, including search, Other, Undo, Correct, and a restart. Packaging verifies both shells headlessly. Native Windows interaction, final layout and Narrator still depend on the staged desktop checks in Issue #48 and Phase F.
