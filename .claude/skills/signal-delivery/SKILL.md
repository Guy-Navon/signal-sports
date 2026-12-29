---
name: signal-delivery
description: Default workflow for EVERY Signal Sports request that changes the repository (code, tests, docs, config, CI, skills, scripts); NOT for pure questions/read-only investigations and NOT for deploying. Flow - GitHub issue first, new branch off origin/main, PR, a fresh critical code review posted on the PR by a reviewer that did not write the code, merge to main only on green CI for the reviewed head SHA, and everything documented on the issue and/or in docs/. Triggers on any "fix", "add", "change", "implement", "update", "build" request, or "do it the usual way". Orchestrates the gate owners (signal-pr-finish, signal-pr-open, signal-pr-merge, signal-doc-truth); does not replace them.
---

# Deliver a Signal Sports request: issue → branch → PR → fresh CR → green CI → merge → documented

Guy's standing rule (2026-12-21, #687): **every request** that changes the repository goes
through this flow without him having to ask. Each request gets a GitHub issue, gets its own
branch, merges into `main` only when CI is green **and** a fresh, critical code review has
passed, and leaves a written record. This skill fixes the *sequence*. The gate owners in
[README.md](../README.md) still decide each step's bar.

## 0. Classify the request

| Request | Flow |
|---|---|
| Changes repo files (code, tests, docs, config, CI, skills, scripts) | Full flow, §1–§8 |
| Several unrelated changes in one message | One issue + one branch + one PR **each** (branch/PR rule from AGENTS.md; one issue each is this skill's rule) |
| Question, explanation, read-only investigation | No branch. If it finds a bug or leads to work: open an issue with the findings (§1) |
| Live operation (deploy, stage, host secret, running a reviewed correction script) | No branch for the act itself. Record it as a comment on the related issue: what ran, when (UTC), evidence, backup taken. A *new or changed* script (e.g. a DB correction) is a repo change: full flow first, then run it |
| Real owner decision blocks the work | Open the issue with the `product-decision` label and ask Guy one narrow question; don't guess |

Small does not mean exempt. A one-line docs fix still gets an issue, a branch, a review and
green CI. Scale the *depth* of each step to the risk, never skip a step.

## 1. Issue first

- Search before creating: `gh issue list --search "<keywords>" --state all`. Reuse an open issue
  that already covers the request (comment that work is starting); don't duplicate.
- Otherwise: `gh issue create` with
  - **Request**: Guy's ask in his words (quote Hebrew as-is), the date, and the user-visible outcome.
  - **Plan**: files/areas to change, tests to add, gates to run, docs to update.
  - **Out of scope** and **open questions** (real owner decisions only; speculative trade-offs
    become their own ticket, not a question to Guy).
  - Labels from `gh label list` (e.g. `bug`, `enhancement`, `frontend`, `feed-quality`,
    `infrastructure`, `documentation`); milestone if an open one fits.
- Issue text is written for a future reader with no conversation history: English, concrete,
  with links to files.

## 2. Branch

```bash
git fetch origin
git switch --no-track -c <type>/<issue#>-<slug> origin/main   # type: feat|fix|chore|docs|refactor|test
# first push: git push -u origin <type>/<issue#>-<slug>   (upstream = the branch, never main)
```

Never commit on `main`. Preserve unrelated local work; if the tree is dirty with someone
else's changes, use a worktree. Dependent work branches off the preceding PR's branch and says so.

## 3. Implement

Route through CLAUDE.md "Where to look first" and load the area skill. Behavior changes go
tests first (`test-driven-development`); classification/relevance changes also run the
real-data gates (`signal-real-data-qa`). Then `signal-pr-finish` decides the checks;
run them for real (`powershell -File scripts\check.ps1` at minimum for code changes).

## 4. Document (part of the change, not after it)

Every change leaves a record in **at least one** of these, and usually both:

- **docs/**: if behavior, a contract, a runtime procedure, a config flag or a skill changed,
  update the authoritative doc in the same PR (`signal-doc-truth`; index `docs/README.md`,
  state `docs/CURRENT_PROJECT_STATE.md`). Code wins over docs; fix the doc.
- **The issue**: decisions made, why, alternatives rejected, evidence (numbers, before/after,
  screenshots), and follow-ups (each one a linked issue, not a loose sentence).

If no doc needs to change, say why in the PR body ("no contract affected: …").

## 5. Open the PR

Use `signal-pr-open` (scope, self-review, honest evidence). The PR body carries `Closes #<n>`,
what changed and why, the **actual** check results (passed / failed / skipped, per
`verification-before-completion`), the docs touched, and limitations. Commits, PR bodies,
reviews and issue comments carry **no Claude/AI attribution** of any kind: no `Co-Authored-By`,
no "Generated with", no mention of Claude (owner rule, #690).

## 6. Fresh, critical code review (mandatory, every PR)

The implementer's self-review does **not** count. The review must come from a fresh context
that did not write the code:

**Size the review first (tokens matter, owner rule #692):**

| Change | Rounds | Reviewer |
|---|---|---|
| **Default**: docs, config, skills, a focused fix or small feature | **One round.** Fixes for its findings merge on green CI without another round | `model: "sonnet"`; brief = diff + issue + direct callers only, no full skill files |
| **Long feature / high risk**: multi-area, new subsystem, classification/relevance/feed decisions, auth, pipeline, ~300+ lines | Loop (§6.3) until `NO MATERIAL FINDINGS` | default model, full mandate below |

1. Spawn **one reviewer agent** (`general-purpose`, cold context, not a fork). Give it only:
   repo, PR number, issue number, the head SHA, and this mandate: *"Review PR #N adversarially
   per `.claude/skills/signal-pr-merge/SKILL.md` §3–§5 and the matching domain skills
   (`signal-pipeline-review`, `differential-review`, `web-design-guidelines`, … per the diff;
   default-size reviews read only the sections they need). Keep the review body short.
   Read the full diff, the linked issue and the callers of changed code. Check correctness,
   regressions, product principles in CLAUDE.md (push rules, abstention, profiles not
   hardcoded, Hebrew UI), tests that would actually fail on a bug, and whether docs match the
   code. Post exactly one review on the PR with `gh pr review N --comment --body-file …`
   (GitHub rejects approve/request-changes on your own PR). Start the body with
   `Reviewed SHA: <sha>`, list what you checked, then numbered findings (file:line, failure
   scenario, severity: **material** = a `signal-pr-merge` §4 blocker, or an in-scope improvement
   you judge must land before merge; **nit** = optional or a non-blocking follow-up), and end with one line:
   `VERDICT: NO MATERIAL FINDINGS` or `VERDICT: CHANGES NEEDED`. State that you are a fresh
   reviewer that did not write the change. Do not edit code."*
2. Weigh each finding with `receiving-code-review`: verify against the code, fix the real ones
   on the branch, answer the rejected ones on the PR with the reason.
3. **Default size:** push the fixes and reply on the PR mapping each material finding to its
   fix commit; no second round. **Long feature:** any push after a review → a **new** round from
   a fresh reviewer on the new head SHA, until `NO MATERIAL FINDINGS` on the SHA that will merge.
4. **The implementer cannot overrule the reviewer.** If a material finding is rejected without
   a fix, Guy decides (long features may instead get a fresh reviewer with the rebuttal in its
   brief, whose verdict stands). Never merge while the latest review of the head SHA
   says `CHANGES NEEDED`.
5. Security-sensitive diffs (auth, CSRF, secrets, deploy, CI permissions) also get
   `differential-review` at the depth it prescribes.

Without a subagent tool (e.g. Codex reading AGENTS.md), the fresh review is a separate
session/tool given the same brief, or Guy's own review. The rule is the same: the author's
self-review never counts.

A review that finds nothing on a substantial diff is suspect; the reviewer must still list
what it checked.

## 7. Merge only on green CI for the reviewed SHA

`main` requires `backend` and `frontend`. The image checks and the review are not enforced, so
`gh pr merge --auto` could merge before them. Never use it.

```bash
gh pr checks <n> --watch                       # all checks finished and passing (~4 min)
gh pr view <n> --json headRefOid,mergeable,mergeStateStatus
gh pr merge <n> --squash --delete-branch --match-head-commit <reviewed-sha>
git switch main && git pull --ff-only
```

Before merging, the conditions are: the **latest** fresh review says `NO MATERIAL FINDINGS` on
the current head SHA, **or** (default size only) every commit after the reviewed SHA fixes a
finding of that review and each material finding is answered on the PR with its fix; no
material finding is open without a §6.4 resolution (re-rolling reviewers until one says yes is
not a resolution); every **expected** check is green on it (pending or an
expected-but-missing check ≠ green; a path-filtered workflow that doesn't apply, e.g.
`images.yml` on a docs-only diff, is fine, per `signal-pr-merge` §6), the PR is mergeable,
and `Closes #n` is correct. A red check gets `systematic-debugging`, never a rerun-until-green
or a weakened test. Follow `signal-pr-merge` §6–§10.

Owner rule (2026-11-06): a PR that passes all of the above merges without asking Guy, unless
he said "wait" or "don't merge" for this work; his instruction wins (`signal-pr-merge` §1).
Changes to product behavior that he must judge (feed/push decisions, before/after diffs)
still go to him first.

## 8. Close the loop on the issue

After the merge, comment on the issue (it auto-closes via `Closes #n`):

- what shipped (PR link, merge commit), review rounds and their verdicts, check results;
- docs updated (paths) or why none;
- anything **not** done: deploy status (merged ≠ deployed; release = demo first, then prod
  after Guy's OK, AGENTS.md), follow-up issues opened, open questions.

Then report the same to Guy in Hebrew, briefly: issue, PR, merged commit, deployed or not,
and what's left.

## Never

- Commit or push straight to `main`, merge with `--auto`, merge a red or pending PR, or merge a
  SHA that fails the §7 review condition.
- Spend tokens for show: no extra review rounds on a default-size change, no re-reading files
  already in context, no long PR bodies or issue comments.
- Let the implementer's self-review stand in for the fresh review.
- Leave a decision, a live operation or a follow-up only in chat. If it isn't on an issue or in
  `docs/`, it didn't happen.
- Deploy as part of this flow; that is a separate, owner-gated step.
