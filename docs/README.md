# Signal Sports documentation

The single index of `docs/`. Start with **[CURRENT_PROJECT_STATE.md](CURRENT_PROJECT_STATE.md)**
(what is true now, verified 2026-11-17), then the contract for the subsystem you will touch.
Working rules for AI sessions are in [../CLAUDE.md](../CLAUDE.md); the branch-and-PR workflow is in
[../AGENTS.md](../AGENTS.md); the latest code audit is [../AUDIT_REPORT.md](../AUDIT_REPORT.md).

When a doc disagrees with the code, the code wins and the doc gets fixed (skill
`signal-doc-truth`). Each subsystem has exactly one authoritative contract below.

## Active docs

### Orientation
| Doc | Authoritative for |
|---|---|
| [CURRENT_PROJECT_STATE.md](CURRENT_PROJECT_STATE.md) | Runtime state, production config, open work, milestone history |
| [PRODUCT_UNDERSTANDING.md](PRODUCT_UNDERSTANDING.md) | Product vision and what makes it different (written June 2026; status notes updated) |

### Pipeline: what an article is
| Doc | Authoritative for |
|---|---|
| [RSS_INGESTION.md](RSS_INGESTION.md) | Sources, adapters, one ingestion pass, run records |
| [RSS_QUALITY_GUARDRAILS.md](RSS_QUALITY_GUARDRAILS.md) | Numbered changelog of source filters and deterministic classification rules |
| [LLM_CLASSIFICATION.md](LLM_CLASSIFICATION.md) | LLM providers, gating, merge guardrails, run metrics |
| [ARTICLE_FACTS.md](ARTICLE_FACTS.md) | Facts stage: competitions, entity ids, sport/entity consistency, trace |
| [TAXONOMY.md](TAXONOMY.md) | Entity and competition registry, aliases, roster maintenance |
| [CLUSTERING.md](CLUSTERING.md) | Story clustering contract |
| [TITLE_TRANSLATION.md](TITLE_TRANSLATION.md) | Translation of English titles (built, disabled; post-MVP) |

### Relevance: what a user sees
| Doc | Authoritative for |
|---|---|
| [RELEVANCE_CONTRACT.md](RELEVANCE_CONTRACT.md) | Pipeline map, decision levels, push discipline, invariants, quality gate |
| [RELEVANCE_VISIBILITY_CONTRACT.md](RELEVANCE_VISIBILITY_CONTRACT.md) | Competition-aware visibility tiers, reach, feed ceiling |
| [PREFERENCE_MODEL_V2.md](PREFERENCE_MODEL_V2.md) | ProfileV2 and the affinity scorer; profile change log |
| [INTERESTS.md](INTERESTS.md) | Explicit interest selection (first acquisition layer) |
| [CALIBRATION_V2.md](CALIBRATION_V2.md) | Synthetic-headline calibration (second layer) |
| [ANALYTICS.md](ANALYTICS.md) | Owner analytics: what is measured about readers, how, and the owner dashboard |
| [FEEDBACK_LEARNING.md](FEEDBACK_LEARNING.md) | Learning from feed feedback (third layer) |
| [FEED_FRESHNESS.md](FEED_FRESHNESS.md) | 36-hour window, timestamp policy, retention and rated-row protection |

### Runtime, delivery, results
| Doc | Authoritative for |
|---|---|
| [SCHEDULER.md](SCHEDULER.md) | Worker, cycle lease, scheduling |
| [NOTIFICATIONS.md](NOTIFICATIONS.md) | Telegram push pilot (currently off) |
| [RESULTS.md](RESULTS.md) | Personalized results, providers, per-game detail, provider health |
| [READER_API.md](READER_API.md) | The read-only API for one external client (off by default) |
| [USER_PLATFORM.md](USER_PLATFORM.md) | Accounts, sessions, auth, authorization, security model |

### Frontend
| Doc | Authoritative for |
|---|---|
| [FRONTEND_DESIGN_SYSTEM.md](FRONTEND_DESIGN_SYSTEM.md) | Engineering/accessibility rules (Part A) and the Signal UI visual contract (Part B) |
| [design/2026-11-13-feed-direction/](design/2026-11-13-feed-direction/README.md) | The approved reference mock and its build script |

### Deployment and access
| Doc | Authoritative for |
|---|---|
| [DEPLOYMENT.md](DEPLOYMENT.md) | The hosted stack, **live since 2026-12-15**: images, Compose, deploy/rollback, backups, host setup, cutover, public demo (§17), the live host map (§18) |
| [MOBILE_REMOTE_ACCESS.md](MOBILE_REMOTE_ACCESS.md) | Tailscale Serve: phone access to the live host (since 2026-12-15) and to a local dev stack |
| [HOSTING_PLAN.md](HOSTING_PLAN.md) | The pre-decision **proposal** (v3.1, 2026-10-13); decided in #267 and carried out 2026-12-15. What runs: [DEPLOYMENT.md](DEPLOYMENT.md) |

### Evidence and fixtures (read by code — do not move)
| Path | What |
|---|---|
| [qa/](qa/) | Owner ratings, census/N05 samples and baselines, dated QA reports. Key reports: [N05_FEED_GROUND_TRUTH](qa/N05_FEED_GROUND_TRUTH.md), [CENSUS_2026-10](qa/CENSUS_2026-10.md), [CENSUS_3_2026-11](qa/CENSUS_3_2026-11.md), [LLM_BAKEOFF_2026-10-25](qa/LLM_BAKEOFF_2026-10-25.md) |
| [fixtures/profile_parity.json](fixtures/profile_parity.json) | Legacy profile parity pin, read by drift tests on both sides |
| [assets/readme/](assets/readme/) | Screenshots used by the root README |

## Archived docs

Historical material that no longer describes the system: [archive/README.md](archive/README.md).

| Doc | Note |
|---|---|
| [archive/CURRENT_PROJECT_STATE_2026-11-16.md](archive/CURRENT_PROJECT_STATE_2026-11-16.md) | Previous long-form state doc |
| [archive/FEATURE_DELIVERY_2026-11-16.md](archive/FEATURE_DELIVERY_2026-11-16.md) | Results/demo PR split record |
| [archive/frontend-concepts/orbit/](archive/frontend-concepts/orbit/README.md) | Orbit UI screenshots (superseded) |
| [audits/2026-09-05.md](audits/2026-09-05.md) | September 2026 repository audit (kept in place; generated by `scripts/generate_audit_report.py`) |
