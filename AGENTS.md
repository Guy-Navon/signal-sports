# Repository delivery workflow

The owner's standing preference is one branch and one pull request per feature.
Every request that changes the repository follows the skill
[`signal-delivery`](.claude/skills/signal-delivery/SKILL.md) by default: a GitHub issue first,
a new branch, a PR, a fresh critical code review posted on the PR by someone other than the
author (a fresh agent or session, or the owner), a merge only on green CI for
the reviewed head SHA, and a written record on the issue and/or in `docs/`.
Keep implementation and delivery together; a working local demo is not repository
delivery or production deployment.

- Fetch origin before starting and base new work on current `origin/main`, unless
  the feature explicitly depends on an existing PR. Preserve unrelated local work.
- Use a descriptive topic branch. Keep independent features in separate commits,
  branches and PRs. For dependent work, target the preceding feature branch and
  link the dependency and merge order in each PR.
- Implement the product behavior and its demo equivalent where relevant. Document
  differences caused by static data, settings, provider support or read-only mode.
- Run checks appropriate to the changed behavior and document their actual results.
  Distinguish local checks from GitHub CI and report pending or failed checks.
- Commit only intended source, tests and documentation; never publish local
  settings, credentials, databases or generated snapshots/builds.
- Push the branch and open or update its PR as part of feature delivery. Include
  the problem, resulting behavior, relevant validation, limitations and dependencies.
  Do not leave completed requested features only in a local working tree.
- Report the branch and PR link, plus whether it is open, merged and deployed.
  Do not describe opening a PR as updating main or a live website. Follow the
  user's merge/deployment instructions; these are distinct delivery steps.
- When a dependency lands, retarget the next PR to current main and verify that
  its diff and checks still represent only its intended change.

## Releasing to production (since 2026-12-15)

Production is the hosted VPS. **Demo first, then production** (owner rule, enforced by the
deploy script): after the merge, publish the images (`publish-images.yml` on `main`), then
`ssh deploy@<host> stage <sha>` puts the release on the public demo only (GET-only staging).
Tell the owner it is on the demo and wait for the owner's OK; only then `ssh deploy@<host> deploy <sha>`
(refused unless staged). Never deploy without the owner having seen it on the demo; `unstage`
abandons a release. Changes under `deploy/` also need the host's scripts refreshed (re-run
`bootstrap.sh` from `/root/signal-src` after `git pull`). Details:
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) §10, §18.

Results/demo delivery history and the initial feature stack are documented in
[docs/archive/FEATURE_DELIVERY_2026-11-16.md](docs/archive/FEATURE_DELIVERY_2026-11-16.md).
