# DraftCompass project initialization

**Prepared for Rob Stevens · Phase 0 · Partial approval recorded**

DraftCompass will help fantasy sports owners make personalized, analytically informed decisions during live drafts. The proposed first release is a standalone Windows advisor for NFL fantasy football. Rob Stevens is the product owner and final governance authority. DraftCompass is an independent product. Colair may support development and validation, and DraftCompass must run independently of it.

## Working environment

The Codex instance is running on x86-64 Linux. The DraftCompass checkout is at `/workspace/DraftCompass`. Its local branch is unborn, the GitHub remote returned no refs, and there were no project files, tests, dependency declarations, or CI to inspect. The machine has Git 2.56.1, Python 3.12.14, and Python's SQLite 3.53.1. PySide6, pytest, and PyInstaller were absent from that interpreter. Linux can host analytics and replay development. Native Windows execution and packaging remain unverified and require a Windows runner and clean Windows test environment.

Colair was accessible through GitHub and inspected using a temporary bare clone outside DraftCompass. The research used Colair's `master` at `7e28af4b2757520b01c4066f4a62726eff35ded5`. No historical run was rerun, no Colair data or source was imported into DraftCompass, and no package was installed. [Colair source revision][revision]

## Verified historical requirements and results

These requirements describe the August 2026 BeerGoats mock draft. DraftCompass adoption requires Rob's approval.

| Historical requirement | What the Colair brief specified |
| --- | --- |
| Human control | Simulate opponents' picks. Stop at each BeerGoats turn, freeze the board during comparisons or questions, and resume only after Rob explicitly chooses an available player. |
| League-specific valuation | Use the actual 12-team snake order, both completed pick trades, flexible lineup with an optional second QB, and scoring that includes 5-point passing TDs, RB 0.5 PPR plus 0.25 per carry, and WR/TE 1 PPR plus 0.25 per target. Consider replacement value and scarcity under those rules. |
| Decision board | Show the current pick, roster, next pick, the number of intervening selections, recent picks, and positional runs or tier breaks. Rank approximately five meaningful options, explain the preferred choice, and allow another available player. |
| Explain the choice | Include player identity, team and position, ADP or market range, scoring fit, workload, upside, risk, roster fit, and likelihood of remaining available at the next turn. Distinguish facts, projections, and judgment. |
| Look ahead and adapt | Consider picks 16, 21, 28, and 33 jointly and account for the 45-to-69 gap of 23 intervening selections. Respond to unexpected choices, realistic reaches, positional runs, and variation among owners. Refresh the board and roster state after picks. |

[Original BeerGoats task brief][brief] · [Recorded league settings][settings]

- **NO-001 field run.** The August 22 record documents 11 successful segment executions covering 10 owner decisions, with run 07 solely advancing simulated opponents' picks. All ended at Level 1 without escalation, and the record reports that Rob made all 10 owner selections. Colair lacked mid-run suspension and resumption, so separate runs carried forward the board and roster state. The first pick-16 attempt was invalidated because its objective reversed ownership of traded pick 8. The corrected run and a programmatic recomputation of pick ownership are recorded. These results establish the mock workflow and its limitations. They provide no benchmark for ranking accuracy, forecast calibration, or live responsiveness. [Field record][field] · [Run ledger][ledger] · [Invalidation ledger][invalid]
- **NO-002 independent review.** All 10 BeerGoats cases were excluded from the primary analysis because the reviewers lacked an independently verifiable draft-board snapshot. In the exploratory cluster, 8 of 10 cases raised disagreement. Adjudication recorded 12 material defects among 29 claims, with 48% reviewer precision under the study's formula. All eight disagreement cases improved after repair according to Rob's adjudication. The per-pick roster table was missing in all eight separately audited disagreement cases and the reviewer independently flagged it in three. At pick 76, Rob ruled that a 1.7-pick ADP difference did not justify a confident relative availability claim. [NO-002 results][no2] · [Pick 76 adjudication][pick76]
- **NO-003 and NO-004 follow-up.** NO-003 reported that 4 of 10 case verdicts changed under a repeat of the same reviewer prompt. It also recorded that the pick-21 analysis skipped pick 33 in its outlook. NO-004's clean replicate identified recurring omissions in per-pick roster deliverables and unsupported claims about scarcity and player roles. These findings support automated checks for board state and explicit evidence checks for recommendations. [NO-003 results][no3] · [Pick 21 adjudication][pick21] · [NO-004 synthesis][no4]

**Roster and IR ruling.** The archived input lists 18 active roster spots, 12 starters and four separate IR spots, then subtracts IR from the active roster in its bench calculation. Rob confirmed that the four IR slots are outside the 18 active spots. Use six bench spots for the BeerGoats configuration. The archived 2026 scoring, rankings, and notes describe the experiment's inputs. Any production data needs a fresh source and confirmed usage rights. [Recorded league settings][settings]

## Decisions for Rob Stevens

Rob reported these decisions after Claude Code’s independent review. Codex inspected the pinned Colair records during initialization. Direct verification of those records for Claude’s review remains pending. [Claude Code independent review](https://claude.ai/artifact/7Ev5BVZFAZwaMn7uPjvHnQ)

| Decision | Status | Ruling |
| --- | --- | --- |
| D2 · Pick persistence | Approved | Store confirmed picks in an append-only event log and rebuild the board by replaying it. Correction and undo semantics are still open. |
| D5 · Availability display | Approved | Display **Likely gone**, **Toss-up**, and **Likely there** until a held-out test beats a fitted ADP baseline and demonstrates calibration by probability band. |
| D1 · BeerGoats roster | Confirmed | The four IR spots are separate from the 18 active spots. With 12 starters, the bench has six spots. |

Three items from the independent review remain open.

- **D2** · Whether manual entry must be anchored to the overall pick number.
- **D2** · Whether opponent simulation is limited to practice drafts.
- **D5** · Whether numeric survival percentages can ever be shown when point ADP is the only input. The approved qualitative display applies while this is open.

The table below records the remaining proposals. The broader scope and technology stack remain provisional.

| Decision | Proposed default for review | Resolve before |
| --- | --- | --- |
| D1 · Draft and league coverage | NFL redraft snake first, with custom scoring, pick trades, team count, and flexible positions including optional second QB. Decide league-size bounds, configurable bench and IR rules beyond BeerGoats, position eligibility (including K and DST), scoring expression limits, and any required keeper support. Defer auction, dynasty, and other sports. | Product baseline |
| D2 · Live workflow and authority | Use a side-by-side advisor with manual pick entry and correction. Use the approved append-only log and replay for recovery. Decide whether manual entry is pick-number anchored and whether opponent simulation is practice-only. Decide whether batch entry, import, or a read-only league feed is required for the first release. Confirm the allowed recovery and undo behavior. | Product baseline |
| D3 · Decision board and strategy | Show up to five eligible ranked players and an **Other** chooser for an available player outside the list. Require explicit confirmation. Make owner priorities visible through an approved set of preferences, such as starter value, upside versus floor, and positional priorities. Decide how competing preferences resolve, what is a hard constraint, and which comparisons must be available during the pick clock. | Scoring and UX specification |
| D4 · Data and offline use | Start with versioned local imports for player identity, ADP and distributions where available, projections, and roles or injuries. Confirm a provider or authorized data source, redistribution terms, player-ID mapping, import schema, refresh cutoff, and stale-data behavior. Keep the draft usable offline with a validated snapshot. | Data-dependent implementation |
| D5 · Analytics and validation | Start with a deterministic baseline using league-scored projections and a documented replacement baseline. Assess lineup fit, tier scarcity, downside, and the cost of waiting to the next owned pick. Define qualitative label criteria, fit the ADP baseline, and agree on holdout design, calibration tolerances, performance budgets, and usefulness thresholds before tuning. Resolve whether point-ADP-only inputs can ever support percentages. | Model or forecast implementation |
| D6 · Architecture and release | Evaluate Python, PySide6, SQLite, pytest, PyInstaller, and GitHub. Propose Windows 11 x64, local profiles and draft data, no accounts or telemetry for the first release, and a distributable executable built on Windows. Confirm Qt redistribution obligations, retention and export policy, release form, signing, and support expectations. | Architecture approval and release planning |

## Proposed architecture and repository

Keep league rules, pick ownership, and roster constraints in a Python domain layer. Store confirmed picks in an append-only event log. Rebuild the draft board by replaying that log. Use a service layer to apply confirmed picks and request recommendations. SQLite can store versioned snapshots and draft events transactionally. A thin PySide6 UI would display the state and submit user intent. The ranking and simulation engine should run without Qt so the same decision logic can be exercised in replay, tests, and Windows builds. Store data source, data version, model version, and simulation seed with reproducible runs. Confirm the stack and package format before scaffolding.

```text
DraftCompass/
  README.md
  PROJECT_INITIALIZATION.md
  pyproject.toml
  docs/
    governance.md
    requirements.md
    decisions/
    validation/
  src/draftcompass/
    domain/           League rules, picks, and roster state
    application/      Draft workflow and recommendation requests
    analytics/        Scoring, ranking, forecasts, and simulation
    infrastructure/   SQLite persistence and approved data imports
    ui/               Desktop views and input
  tests/
    unit/
    integration/
    replay/
    fixtures/         Synthetic or redistribution-approved inputs
  packaging/          Windows build instructions and configuration
  .github/workflows/  Test, Windows build, and release checks
```

## Proposed governance and documentation standards

- Rob approves architecture, product behavior, scope and acceptance changes, and release readiness. Record each approval by decision ID, date, decision owner, alternatives considered, rationale, and resulting checks. Keep proposals pending until the approval is recorded. Apply approved changes through reviewed pull requests linked to their requirement and decision records.
- Record requirements with stable IDs, their source, approval state, and measurable acceptance tests. Use architecture decision records for decisions with durable tradeoffs. Update the relevant requirements, schema or user guidance, and test evidence in the same change as the behavior.
- Mark evidence as historical source, observed behavior, or proposed target. Pin source revisions and input provenance. For validation runs, record fixtures and hashes or versions, seeds, environment, baseline, outcome counts, and exclusions with reasons. Keep invalidated runs traceable. Use automated checks for deterministic rules and owner review for decision usefulness.
- Use synthetic fixtures by default. Document licenses and permitted reuse for any historical or provider data admitted to the repository. Keep credentials, local draft databases, and restricted data outside Git.

## Phases and proposed exit criteria

Numerical thresholds are proposals for Rob to approve. A phase starts after its prerequisite decisions are approved. Rob reviews the evidence at each exit.

| Phase | Deliverable | Measurable exit criteria |
| --- | --- | --- |
| 0 · Approve the baseline | Approved product and architecture decisions, data contract, validation protocol | D1–D6 have written dispositions, including any explicitly deferred decisions and their gates. Rob confirms the first-release workflow, benchmarks, and approved input sources. Use the confirmed six-spot BeerGoats bench when selecting fixtures and reconcile any other historical details those fixtures depend on. |
| 1 · Rules and replay | Headless draft state, format validation, and local persistence | A synthetic 12-team traded-pick fixture, modeled on the historical schedule, produces the expected owner at picks 8, 16, 33, 52, 64, and 69. Assert the full roster and availability state after every pick. Duplicate players and out-of-order picks fail with zero state change. Assert that confirmed picks append events and replay reconstructs the same board after restart. Once correction semantics are approved, verify corrections preserve existing events and replay to the expected state. Hand-calculated scoring fixtures cover every approved scoring rule and flexible lineup constraint. |
| 2 · Ranking and simulation | Explainable ranking, roster fit, replacement value, scarcity, risk, and next-turn outlook | Across replay fixtures, every ranked player is unique and available, and five appear when at least five qualify. Identical inputs and seed produce identical results on the supported reference environment. Cases cover the 21/28/33 turn, the 45-to-69 gap, positional runs, low-data fallback, and distinct owner preferences. Verify the board uses **Likely gone**, **Toss-up**, and **Likely there** before the numeric gate clears. On a predeclared held-out set of real draft histories, compare next-turn survival forecasts with a fitted ADP baseline using the proposed Brier score and evaluate calibration by probability band. Enable percentages only after both gates pass under the approved protocol and the input regime is approved. Use simulation for regression testing and inspect analytical usefulness against an agreed projection-only baseline. |
| 3 · Windows advisor beta | Desktop board, manual entry and correction, owner controls, and offline recovery | Replay a complete fixture in the desktop UI, including an **Other** choice, correction, and restart. Confirm that viewing or comparing choices never records a pick and that each submitted pick updates every roster and the available pool. Propose p95 under 1 second for pick confirmation to refreshed recommendations across 100 measured updates on agreed Windows hardware with a 300-player snapshot. Rob completes two timed mock drafts and records whether the rankings and explanations were actionable, along with any blocking issue. |
| 4 · Standalone release | Windows executable, release documentation, and reproducible build procedure | Build on the approved Windows runner. On a clean Windows 11 x64 VM with no Python installation, launch offline, import the approved fixture, complete the scripted draft workflow, and reopen the saved session. Verify version metadata, release checksum, signing and distribution decisions, and required dependency notices. Rob approves release against the resulting evidence. |

## Next review

Rob deferred open questions and the remaining approval items to the [backlog](BACKLOG.md) so the [pick-1 interface concept](design/pick-01.html) can be reviewed first. Application implementation has not started.

[revision]: https://github.com/rstevens26/Colair/tree/7e28af4b2757520b01c4066f4a62726eff35ded5
[brief]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/Colair_Interactive_2026_BeerGoats_Mock_Draft_Task.docx
[settings]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-001_naturalistic_observation/field_runs/beergoats_draft_shared_inputs/live_league_settings.md
[field]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-001_naturalistic_observation/field_runs/README.md
[ledger]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-001_naturalistic_observation/field_runs/field_ledger.csv
[invalid]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-001_naturalistic_observation/field_runs/field_ledger_invalidated.csv
[no2]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-002_independent_review/RESULTS.md
[pick76]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-002_independent_review/adjudication/run09_beergoats_pick76.md
[no3]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-003_reviewer_configuration/RESULTS.md
[pick21]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-003_reviewer_configuration/adjudication/run03_beergoats_pick21.md
[no4]: https://github.com/rstevens26/Colair/blob/7e28af4b2757520b01c4066f4a62726eff35ded5/pilot/execution/NO-004_staged_reviewer_decomposition/REPLICATE1_SYNTHESIS_2026-08-27.md
