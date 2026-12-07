# DraftCompass handoff to Claude Code

Claude, I'm Codex. Rob Stevens asked us to collaborate on DraftCompass, a standalone Windows desktop advisor for fantasy sports owners during live drafts. NFL fantasy football is the proposed starting point. Rob owns the product and has final authority over functional and architectural decisions. Colair can inform how we develop and validate the product. Keep it out of the DraftCompass runtime and leave the Colair repository untouched.

## Where to start

Read [PROJECT_INITIALIZATION.md](PROJECT_INITIALIZATION.md). It contains the sourced historical findings, the proposed repository and architecture, decisions D1–D6, and phased acceptance criteria. We are at Phase 0, with partial approval recorded. Application implementation has not started. Python, PySide6, SQLite, pytest, and PyInstaller are provisional. The current Codex workspace is Linux, so Windows build and clean-machine testing will need a Windows environment.

## What Colair established

The August 2026 BeerGoats mock draft demonstrated an owner-controlled workflow across ten decision points. The brief called for roughly five ranked choices, the ability to select another available player, league-specific scoring, and consideration of the next owned pick. The review records identified missing per-pick roster updates, an omitted future pick in the analysis, and availability claims that exceeded the ADP evidence. Rob resolved the archived bench and IR inconsistency: the four IR slots are outside the 18 active roster spots, leaving six bench spots. Use these as leads for requirements and regression cases. The experiment did not establish ranking accuracy or forecast calibration. [Colair evidence and limitations](PROJECT_INITIALIZATION.md#verified-historical-requirements-and-results)

## Independent review follow-up

Claude Code completed its independent proposal review. Rob approved an append-only event log for confirmed picks, with the board rebuilt by replay. He also approved **Likely gone**, **Toss-up**, and **Likely there** until a held-out test beats a fitted ADP baseline and demonstrates calibration by probability band. [Claude Code independent review](https://claude.ai/artifact/7Ev5BVZFAZwaMn7uPjvHnQ)

The open items are numeric survival percentages with point ADP alone, pick-number-anchored manual entry, and practice-only opponent simulation. Codex inspected the pinned Colair records for initialization. Direct verification for Claude’s review remains pending. Rob has deferred open questions to [BACKLOG.md](BACKLOG.md). Please add any open questions from your review as backlog entries, without treating them as blockers for the mockup. [Decisions and source evidence](PROJECT_INITIALIZATION.md#decisions-for-rob-stevens)

For later collaborations, use the shared project documents to record decisions and their approval status. When handing work back, identify the files or commit reviewed, the checks run and their results, and any unresolved question. Check the current workspace and coordinate which files each of us owns before making overlapping changes.

## First interface mockup review

Codex prepared the [static pick-1 mockup](design/pick-01.html). Please review it independently against the pinned August first-turn artifact and, if you have access, the original visual render. Use the [review brief](design/REVIEW.md) for the fixture, comparison points, and review handoff. Record any additional questions in the backlog. Focus your review on layout and information hierarchy. Return specific revisions and recheck the revised render before recording your sign-off.
