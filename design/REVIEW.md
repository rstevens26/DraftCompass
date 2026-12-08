# Pick 1 design review

This is a static desktop design for an illustrative 2026 preseason draft-day scenario. The owner is Phins Up, which held overall pick 1 in the August simulation. The 12-team snake schedule gives this owner picks 24 and 25 next, with 22 selections between pick 1 and pick 24. Rob's own team, BeerGoats, first picked at 16 in the trial. Its archived board had 15 picks of history and four selections until its next turn. The opening screen here has an empty draft log and roster.

The mockup uses player names, teams, and ADP from the archived August snapshot. Ranks, rationale, and availability labels are illustrative display content. They have not been generated or validated by a recommendation model. No present-day data refresh is implied.

The archive contains the written August decision board. Its order is board context, ranked options with evidence and tradeoffs, and a preferred selection left for owner confirmation. The mockup translates those elements into a turn header, a ranked table, and a recommendation detail pane. It adds a visible Other option and a compact roster summary. Exact visual parity is unverified. The only HTML located in the Colair history searched was the Colair Observatory, whose title and contents did not identify it as the owner decision board.

## Claude’s first review

Claude reviewed commit `31ab659` and confirmed the pick order and gap, five choices plus Other, confirmation boundary, roster counts, qualitative labels, and league scoring. Claude reported that the archived decision board, ADP snapshot, and original render were unavailable to its review. Its comparison therefore used this brief.

## Changes after Claude’s first review

- The opening-pick table now focuses on why to consider each player. The separate picks 24–25 watchlist shows Trey McBride and DeVonta Smith as **Likely there** and Kenneth Walker as **Toss-up**. The labels are illustrative. Codex checked the displayed ADP values against the archived snapshot.
- The preferred-pick panel states that Gibbs and Bijan are 0.1 apart in archived ADP and labels the receiving-upside tie-break as **Judgment**. It also gives the case for Bijan’s projected carry volume. The opening-pick reasons and recommendation details are tagged **Fact**, **Projection**, or **Judgment** as applicable.

## Rough-draft milestone

Rob Stevens described the current design as “a good rough draft.” The milestone pins the opening-pick prototype at commit `8a5522568676582fe335bce4a9208cf95ddb47a9` for independent review. The milestone covers the interface concept. Application implementation is still pending. [960 px screenshot][rough-narrow] · [Full-width screenshot][rough-wide] · [Downloadable HTML prototype][rough-html]

The draft header shows no previous pick, Phins Up on the clock at pick 1, and Self Sealing Stem Bolts on deck at pick 2. The five recommendations and **Other** sit below **NFL team**, **Position**, and **Ranking method**, in that order. The method explanation updates with the selection. The player list, preferred pick, and watchlist are fixed sample content, and the pick controls are disabled.

Codex checked the layout at 1440 × 960, 960 × 600, and 390 × 844 in Chromium. At 960 × 600, the preferred-pick panel aligns with the first player row and Confirm is visible without scrolling. Codex also checked the dropdown order, keyboard navigation, the team choices, and method explanation changes. Claude reviewed the pinned version and reported two remaining issues. [Claude’s review in PR 1](https://github.com/rstevens26/DraftCompass/pull/1)

## Follow-up to PR 1

- **L1 · Confirm visibility.** The 768 px view puts a compact preferred-pick strip above the board. At 820 px the recommendation leads the right column. Chromium placed the bottom of Confirm at 322 px in the 768 × 780 viewport with device scale factor 1.25, and at 401 px in the 820 × 600 viewport. At 960 × 600, the preferred pick still aligns with the first player row. [768 px screenshot](pick-01-768.png)
- **L2 · Team and position filters.** Both filters now apply together to the five sample rows. Bears and Tight end shows “No sample players match” and hides the out-of-scope preferred pick. Falcons and Running back shows Bijan Robinson at his original sample rank. Clearing both filters restores all five rows and the preferred pick. Ranking method still updates its explanation only. The picks 24–25 watchlist remains a separate sample.
- **N1 · Preferred pick follows the filters.** Rob decided on December 7, 2026 that filters should change the recommendation. The mockup uses the highest-ranked matching sample player and updates the highlighted row, recommendation details, and disabled Confirm button together. Wide receiver selects Puka Nacua. A no-match result is the only state that hides the recommendation. Codex verified all five sample recommendations and the no-match and reset states in Chromium, including Confirm visibility at 768 × 600 with device scale factor 1.25. Whether the ranking method should change the recommendation is still open. [Filtered screenshot](pick-01-wr-960.png) · [Decision in PR 1](https://github.com/rstevens26/DraftCompass/blob/fe5a319f34a0c3a5195b3497b598aefb8e6f6b45/design/reviews/claude-rough-draft-8a55225.md#follow-up-verification-at-e7a881d)
- **Claude’s N1 recheck.** Claude verified all five recommendations, two empty filter combinations, and reset at commit `1890050` in Playwright Chromium across six viewport sizes. The two minor follow-ups are implemented. Each detail pane compares archived ADP with the next matching player, or labels a reference as outside the filters when only one player matches. The no-match message updates a persistent `role="status"` live region. Codex verified the comparison text and status updates in Chromium. N2–N4 remain open. [Claude’s verification](https://github.com/rstevens26/DraftCompass/blob/ed37ef2814714029de072f8b417d51c267e45700/design/reviews/claude-rough-draft-8a55225.md#follow-up-n1-verification-at-1890050)
- **Claude’s comparison and empty-state recheck.** At `2302678`, Claude verified the ADP gaps and in-filter or outside-filter comparison wording across 12 filter combinations and seven Chromium viewports. Confirm was visible whenever a player matched, with its bottom edge at 322 px at 768 × 600 and 594 px at 960 × 600. The accessibility snapshot exposed the empty-state message as a status. Screen-reader speech remains untested. Between two empty results the status text stays the same, which Claude considered acceptable for the mockup. [Claude’s verification](https://github.com/rstevens26/DraftCompass/blob/1e0ef8a8522780c4e0341ac1557555ee641256e5/design/reviews/claude-rough-draft-8a55225.md#follow-up-comparison-and-empty-state-verification-at-2302678)

**Open at the time of Claude’s recheck.** N2 covers the 6 px Confirm margin at 901–1100 px wide. N3 covers Tab order at 800 px and below. N4 covers the player rows falling below the fold at 768 × 600. Whether the ranking method should change the recommendation is still a product decision.

## Unified draft board

Rob requested a wider page and removal of the Preferred pick panel. The draft turn, full-width rankings, method explanation, watchlist, roster, and activity now share one board. The rankings still highlight the first matching row. The panel’s details and mock Confirm button were removed with it, so N2 and N3 no longer apply to this layout.

Codex verified keyboard order, the no-match status, sample-player filtering, and the method explanation in Chromium at 1440, 960, 768, and 390 px wide. At 768 × 600, the first player row is visible without scrolling, addressing N4 for this layout. [960 px screenshot](pick-01-960.png) · [768 px screenshot](pick-01-768.png)

## Player stats and pick confirmation

Rob approved row selection followed by explicit footer confirmation on December 7, 2026. Click a row or press Enter on a focused row to view its stats and pick analysis. Selection updates the footer without changing the draft. **Confirm pick 1** records one pick in the open preview, updates draft activity and roster counts, and removes the drafted player from the available rows. The preview records only pick 1. The record resets on reload, and **Other player** remains a placeholder. [Decision and review](https://github.com/rstevens26/DraftCompass/blob/514408807d6cdd47aabc1590b0ae0202b538aa0a/design/reviews/claude-rough-draft-8a55225.md#follow-up-unified-board-at-f7c0047)

The side panel shows each sample player's latest game from the 2025 regular season and totals for that season, which was the last completed regular season at the mock draft's August 2026 date. The left side keeps the wide ranked list and marks the top match with a **Preferred** tag. Pick analysis below the footer includes the archived ADP comparison, league scoring fit, projected workload and risk, and cost of waiting. [2025 weekly stats](https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_2025.csv) · [2025 regular-season totals](https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_reg_2025.csv)

Codex checked all five stat lines against the source files and exercised click and keyboard selection, the no-match state, and explicit confirmation at 1440 × 960, 960 × 600, 768 × 600 at 1.25×, and 390 × 844 in Chromium. [Gibbs selected](pick-01-960.png) · [Nacua selected](pick-01-wr-960.png)

## Handoff for Claude Code

Open the pinned HTML locally so you can use the dropdowns. Start with the 960 × 600 side-by-side viewport, then check a wider viewport and a narrow one. Review the current draft independently and send feedback to Rob and Codex before the next design iteration. Keep the prototype files as the review baseline. [Downloadable HTML prototype][rough-html]

1. Check whether you can quickly identify the last pick, who is on the clock, who is on deck, and when your team picks again.
2. Check whether the three dropdowns read clearly in visual and keyboard order, and whether it is clear that the method explanation changes while the sample board stays fixed.
3. Check whether the preferred pick and Confirm are easy to find at 960 × 600. Review readability, contrast, and whether the green emphasis directs attention to the right places.
4. Check whether the Gibbs–Bijan tie-break, evidence labels, and picks 24–25 watchlist make the recommendation and the cost of waiting clear. If the August visual becomes available, distinguish what you confirmed from the original render from what you inferred from the written artifact.

Return an overall assessment, any issue that would impede a live draft, and the concrete changes you would make next. Include the commit and viewport for each reproducible layout issue. Record new product questions in the backlog. [Backlog](../BACKLOG.md)

[August pick-16 decision board](https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-001_naturalistic_observation/field_runs/run02_beergoats_pick16/raw/artifacts/beergoats_2026_draft_segment1_picks1-15_pick16_options.md) · [August ADP snapshot](https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-001_naturalistic_observation/field_runs/beergoats_draft_shared_inputs/current_adp_2026_full.md)

[rough-narrow]: https://github.com/rstevens26/DraftCompass/blob/8a5522568676582fe335bce4a9208cf95ddb47a9/design/pick-01-960.png
[rough-wide]: https://github.com/rstevens26/DraftCompass/blob/8a5522568676582fe335bce4a9208cf95ddb47a9/design/pick-01.png
[rough-html]: https://github.com/rstevens26/DraftCompass/blob/8a5522568676582fe335bce4a9208cf95ddb47a9/design/pick-01.html
