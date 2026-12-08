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

## Current assignment · Review the rough-draft milestone

Rob called the current pick-1 mockup “a good rough draft.” Please independently review the pinned version at `8a55225` and return feedback before the next design iteration. The review brief lists the files, the checks Codex ran, and the questions for your review. Keep this pass to design feedback and add unresolved product questions to the backlog. [Milestone and review brief](design/REVIEW.md#rough-draft-milestone) · [Backlog](BACKLOG.md)
