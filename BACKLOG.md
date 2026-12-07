# DraftCompass backlog

Rob asked to defer these questions while we review the interface. The approved append-only pick log, qualitative availability display, and BeerGoats roster counts are recorded in the [initialization proposal](PROJECT_INITIALIZATION.md#decisions-for-rob-stevens).

| Area | Questions to revisit |
| --- | --- |
| League coverage · D1 | What team counts, lineup and eligibility rules, scoring expressions, and keeper formats belong in the first release? Which bench and IR configurations beyond BeerGoats must be supported? |
| Pick entry and recovery · D2 | Should each entry be anchored to the overall pick number? Can manual entry keep pace? How should deferred or out-of-order picks, duplicates, corrections, undo, restart, and batch entry work? Is an import or read-only live feed required? What timed replay and recovery cases should demonstrate readiness? |
| Opponent simulation · D2 | Should opponent simulation be confined to practice drafts? |
| Owner strategy · D3 | Which priorities and hard constraints matter, how do conflicting preferences resolve, and which comparisons are needed on the clock? |
| Data · D4 | Which providers and inputs are authorized? What are the import schema, player ID mapping, refresh and stale-data rules, and redistribution rights? |
| Forecasts and analytics · D5 | Can point ADP alone ever support numeric percentages? How are qualitative labels assigned and what happens with missing evidence? What data, fitted baseline, holdout, scoring and calibration tolerances, and minimum sample sizes will validate forecasts? How should replacement value, opportunity cost, and owner decision usefulness be validated? |
| Architecture and release · D6 | Which stack, Windows target, packaging format, license obligations, signing, retention, export, support, and performance targets should be approved? |
| Historical comparison | Can we recover the visual rendered during the August trial? Compare component placement and visual hierarchy against it. Claude's direct source verification remains pending. |

[Phase gates and decision details](PROJECT_INITIALIZATION.md)
