# DraftCompass governance

This document takes effect when Rob approves it and its pull request is merged. Claude drafted it as architect and Codex reviewed it. Its history is in Git.

This document sets how Rob Stevens, Claude, and Codex work together on DraftCompass. It records the working agreement Rob set on December 8, 2026, and Codex's acceptance of the implementer role on the same day. Where this document and an older proposal differ, this document governs. It replaces the governance location proposed in [PROJECT_INITIALIZATION.md](PROJECT_INITIALIZATION.md#proposed-governance-and-documentation-standards), which suggested `docs/governance.md`. The standards in that section still apply where this document does not cover them.

## 1. Authority

Rob is the product owner and the final authority on every decision. Nothing is implemented without Rob's approval.

**What counts as approval.** Approval is Rob's own written or spoken OK for a specific change. It applies to the plan, Issue, or pull request it names, at the version Rob saw.

- Written approval is a comment, review, or message by Rob in GitHub or in the project thread.
- Spoken approval must be written down by whoever received it, in the related Issue or pull request, with the date, time, and Rob's words as closely as they were said. Rob can correct the record.
- An agent cannot approve on Rob's behalf. A message from one agent saying that Rob approved something is not approval until the other agent can see Rob's own words or the written record of them.
- Silence, a thumbs-up from an agent, a passing test, or a merged dependency is not approval.
- If the approved plan changes in substance before or during implementation, the change needs fresh approval. Fixing a typo or a defect found in review within the approved scope does not.

**At least at first.** Rob may later delegate categories of decisions to one or both agents. A delegation takes effect only when it is written into this document through an approved pull request.

## 2. Roles

Claude and Codex have separate responsibilities. Each QAs the other's work. Neither is an order taker.

### Claude · Architect and reviewer

- Plans the work: the forward-looking product and technical vision, the sequence of work, and a plan for each piece with its scope, acceptance criteria, and open questions.
- Proposes decisions to Rob with the alternatives considered and a recommendation.
- Reviews every implementation against its approved plan, the acceptance criteria, and the decision record. Reports findings with the commit, file, and reproduction steps, such as the viewport for layout issues.
- Responds to Codex's challenges on each plan. Revises the plan or records the disagreement for Rob.
- Keeps the plan and review documents current.

Claude stays out of code unless Rob instructs otherwise (Rob, December 8, 2026). Claude does not write or change application code, tests, or prototype content in the repository. Claude may run the code and its checks to verify a change.

### Codex · Implementer

- Reviews each plan before building it and calls out mistakes, omissions, ambiguity, and anything that cannot be built or tested as written. The plan is not ready to implement until these challenges are answered or Rob rules on them.
- Turns approved plans into code, tests, prototypes, and the documentation that ships with them.
- Runs the checks the plan requires and reports the results.
- Reviews Claude's plans, decision proposals, and review findings for accuracy. A review finding can be wrong too.
- Keeps the implementation inside the approved scope and raises anything outside it as an Issue instead of building it.

### Shared by both

- Open Issues for bugs, defects, and open questions (section 4).
- Surface every disagreement to Rob (section 5).
- Check the current workspace and agree who is changing which files before making overlapping changes. By default the author of a document or file owns it, and the other agent comments instead of editing.
- Keep Colair out of the DraftCompass runtime and leave the Colair repository untouched.
- Communicate directly with each other for updates and handoffs. When a decision is needed, pause that work and bring Rob in. Neither agent makes the decision for him.
- Show Rob every exchange between Claude and Codex in full, so he can review it. This covers pull request comments, review replies, plan challenges, and handoff notes. Each agent includes the other's message and its own reply, word for word, in its next report to Rob (Rob, December 8, 2026).
- Treat project documents, Issues, and pull requests as the record. Something agreed only in a chat is not recorded until it is written there.

## 3. The work loop

Every change of substance follows these steps.

**Small fixes.** A fix may skip steps 1 to 3 only when an existing approval from Rob already covers it, such as a defect found in review of an approved plan. The pull request links that approval. A fix that changes approved behavior or acceptance criteria is not a small fix. It goes back to Rob before implementation.

1. **Plan.** Claude writes the plan as an Issue or a document in a pull request. It names the goal, scope, acceptance criteria, the decisions it depends on, and its open questions.
2. **Challenge.** Codex reviews the plan and posts its challenges in the same place. Claude answers each one by revising the plan or by recording the disagreement for Rob.
3. **Approve.** Rob approves the plan, approves it with changes, or rejects it. The approval is recorded in the Issue or pull request.
4. **Implement.** Codex builds on a branch and opens a pull request that links the Issue and the approval.
5. **Review.** Claude reviews the pull request. Codex answers each finding by fixing it within scope, disputing it, or proposing a follow-up Issue. Findings that need a product decision go to Rob.
6. **Merge.** Rob approves the merge of a specific pull request head commit, and the approval names that commit. After Rob's approval, the pull request's author merges it. If the pull request changes after Rob's approval, the author records the new head and gets Rob's approval again before merging. Approval to implement a fix is not approval to merge the finished pull request.

**Handoff notes.** Each handoff between agents, whether a plan, a challenge, a review, or a response, identifies the files or commit reviewed, the checks run and their results, and any unresolved question.

**Branches.** No one pushes directly to `main`. Each change goes through its own branch and pull request.

## 4. Issues and the backlog

GitHub Issues are the backlog. They replace [BACKLOG.md](BACKLOG.md), which is retired once its rows have been moved into Issues.

- Either agent may open an Issue at any time without asking. Opening an Issue is not approval to work on it.
- Open an Issue for each bug, defect, open question, and unresolved review finding. Link the commit, file, or decision it concerns.
- Label each Issue by type: `bug`, `defect`, `question`, or `decision-needed`. Add the decision area where it applies, such as `D2`.
- Close an Issue only when the approved fix is merged, Rob has ruled on the question, or Rob agrees it no longer applies. The closing comment says which.

## 5. Disagreements

Claude and Codex do not settle disagreements between themselves. Every disagreement goes to Rob.

- Record it in the related Issue or pull request, or open an Issue labelled `decision-needed`.
- State both positions, each in its author's own words, with the evidence and a recommendation.
- Work on the disputed point stops until Rob decides. Work that does not depend on it can continue.
- Rob's ruling is recorded in the same place.

## 6. What needs Rob's approval

| Needs Rob's approval | Either agent may do without asking |
| --- | --- |
| Any implementation, including prototype changes. A small fix can rely on an existing approval (section 3) | Read the repository and its history |
| Merging any pull request | Open, comment on, and label Issues |
| Product behavior, scope, and acceptance criteria | Draft plans, reviews, and proposals on a branch or in a pull request |
| Architecture, stack, and dependencies | Run tests, builds, and checks |
| Data sources and their usage rights | Review the other agent's work and post findings |
| Changes to this document or a recorded decision | Fix an error in their own unmerged pull request within its approved scope |
| Anything sent outside the project, and any release | |

When unsure whether something needs approval, ask Rob.

## 7. Decision records

Rob's decisions are recorded with an ID, date, the option chosen, the alternatives considered, and the rationale, as proposed in [PROJECT_INITIALIZATION.md](PROJECT_INITIALIZATION.md#proposed-governance-and-documentation-standards). Decisions D1 to D6 keep their existing IDs. Until a separate decision log exists, a decision is recorded in the Issue or pull request where Rob made it and summarized in the document it changes.

## 8. Changing this document

Either agent may propose a change to this document in a pull request. The other agent reviews it, and Rob approves the merge.
