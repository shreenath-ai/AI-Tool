# Implementation status

Prepared 7 December 2026, with an update for 14 December below. All three capabilities exist in the local research build. This is not a statement that all public-launch gates have passed. The current plan and launch-blocker table are in `AGENTS.md`.

## Update, 31 December 2026

- **Student test from the founder's PC:** a guarded start script and guide (`deploy/windows/`). Tested locally with made-up data; no public link has been opened.
- **Audit fixes:** backups now depend on the age of the last one, not on 24 hours without a restart; clean-up runs at start and a failure no longer stops the worker; a failed backup leaves no copy; a cancelled job can no longer block its owner; the owner can delete accounts and reset passwords (`python -m writinglab.maintenance`); the API description pages are off; the detector check is visible but switched off when no detector is installed.
- **Humanizer warnings:** 16 of 21 harmful edits caught (was 14) and 4 of 21 safe edits wrongly warned (was 6) on the sealed fresh set, measured once. On the 42 development pairs used for tuning: 42 of 42 and 0 of 42 (before: 8 and 13).
- **Grammar:** two more rules on (capital at sentence start, spaces around commas and brackets), after a check on fresh text.
- **Known limits:** login attempts are limited per network address, not per account; a student who deletes a document also resets its share of the daily revision count.

## Update, 22 December 2026

- **Grammar checker (new, founder decision 18 December):** LanguageTool 6.6 runs on our own server, and student text goes nowhere else. Students see suggestions in a Grammar tab; a fix is applied only after they accept it, tick the review box and save a new version. On new student-style sentences it caught 23 of 30 errors and marked 0 of 20 correct sentences. On published academic text it shows about 10 marks per 1,000 words, mostly unknown scientific words in the spelling check. 5,000 words take about 2 seconds and the checker uses about 400–650 MB. Details: `docs/GRAMMAR.md`.
- **Checks:** 295 automated tests pass, along with the Humanizer, similarity and offline browser checks.

## Update, 14 December 2026

- **Similarity:** near matches and quotes are handled, and moved clauses that are also reworded are now found more often (hand-written held-out copies 71% → 91%), with 0 false matches on every negative set.
- **Humanizer:** clear warnings when a rewrite may change meaning. On the seeded set, 0 of 30 safe edits are flagged. Codex has a fresh, unseen set of safe and harmful edits; it is kept off this public repository.
- **Safety:** the parser and URL fetcher run in a separate limited process. A low-privilege service account is still needed on the real host.
- **Capacity:** load-tested with 1–20 students at once on 2 CPUs with 0 failures. Revisions run one at a time, and waiting students see their place in the queue. The account limit (`WRITINGLAB_MAX_ACCOUNTS`, default 3) and an optional daily revision limit are settings.
- **Hosting:** the deployment kit (`deploy/linux/`) is tested on a local Ubuntu 24.04 system. The founder chose Oracle Cloud Always Free (London region); setup steps are in `docs/ORACLE-SETUP.md`. The server and host name do not exist yet.
- **Privacy and consent:** drafts are written. The founder lives in Germany, so GDPR applies to the operator; the consent form and privacy notice need a GDPR check before any student writing is collected.
- **Detector:** work continues on its own branch and is not part of this update. It remains experimental and is not ready.
- **Checks:** 271 automated tests pass, along with the Humanizer, similarity and offline browser checks.

## Implemented

- FastAPI backend, separate persistent worker, SQLite WAL, bounded job queue, cancellation and stale-job recovery.
- Owner setup, Argon2 password hashing, expiring sessions and single-use invitations capped at three users.
- Same-origin and CSRF checks, user ownership on document/version/job/export routes, login rate limiting and trusted hosts.
- TXT, DOCX and text-PDF extraction with code-point locations, confirmation gate and unsupported-content warnings.
- DOCX ZIP/expansion limits and disabled XML entities; extraction runs in a disposable child process with a timeout.
- Deterministic exact similarity, verified source excerpts, hash/location evidence and deduplicated coverage.
- Optional search adapter with explicit excerpt approval and a conservative application-side quota.
- Our fitted TF-IDF/logistic classifier with numerical artifact export, integrity hashes and held-out-generator experiment.
- Local quantised rewriting, item comparison, visible diff, review gate, immutable accepted versions.
- Evidence JSON and TXT exports; cascading deletion, retention purge, online SQLite backup and tombstone-aware restore.
- UI for Analyse, Humanizer, Activity and model/method limitations.

## Actual initial detector experiment

Bounded RAID samples: 755 usable rows collected; 532 used after grouped partition/generator filtering. Non-random sample, two populated domains, older generators. Upstream commercial rights not cleared.

- Train: 324 parent documents; validation: 129; test: 79.
- Held-out AI generator: cohere, never used in training or validation.
- Validation-selected threshold: 0.5658807931852105.
- Test: TN 40, FP 0, FN 37, TP 2.
- Recall: 5.13%; observed FPR: 0%; AUROC: 0.8897.
- With zero FP among only 40 human documents, one-sided 95% upper FPR bound is about 7.22%.

**This model is not validated for public launch.** The nonzero ranking signal does not repair the failed operating-point performance. Preserve this failure; do not lower the threshold against the test set. Categorical flags and document AI percentages remain disabled.

## Initial rewriting evidence

A short synthetic passage was successfully rewritten locally in approximately 5–7 seconds. This is a smoke result, not a 500-word p95 measurement or semantic-preservation guarantee. More probe evidence is written to `runtime/verification/rewriter-probes.json` when the benchmark completes. Independent human review is still required.

## Verification completed on this machine

- Real HTTP/worker smoke passed: upload, extraction confirmation, numerical detector inference on scored prose, 100% exact coverage against a supplied synthetic reference, local model generation, review rejection, explicit acceptance into a new version, original immutability and JSON export.
- Ten short synthetic generation probes took approximately 4.2–6.1 seconds; a 374-word probe took 41.68 seconds.
- One synthetic 500-word stress request took 39.6 seconds and reported 25 preservation-item changes. This is timing evidence only; it is not an accepted revision or evidence that the preservation-quality gate passes. No p95/SLA is established from a single request.
- Observed model process working set was approximately 1.81 GiB after these requests; whole-host peak/load and concurrent-user capacity still need evaluation.
- Browser review covered sign-in, extraction preview, activity, model disclosures and visible revision comparison. A polling issue that unnecessarily rebuilt controls was corrected. Version selection was added to the document preview.
- Tests cover isolation, score denominators, verified overlaps, Unicode locations, DOCX/XXE/compression limits, scanned and text PDF behaviour, origin/CSRF checks, SSRF address checks, recovery, idempotency, deletion and restore.
- Source fetch supports public HTML/plain text only. A real retrieval from example.com and a verified exact-match self-check passed. This does not measure source-discovery recall. Optional search has not been live-tested because no user search key is configured.

Final local automated result: **61 passed**, with one dependency deprecation warning about Starlette's HTTPX test-client integration. JavaScript syntax, Python compilation and installed dependency consistency checks passed. The test suite is not a substitute for the open launch gates below. The project is connected to https://github.com/shreenath-ai/AI-Tool on `main`. GitHub CI is configured; consult the repository's Actions page for current remote results.

## Open launch gates

1. Detector data rights, shortcut/near-duplicate audit, modern-generator coverage and fresh representative evaluation.
2. Rewriting quality review over at least the agreed fixture set; long-request latency and RAM measurement; concurrent/queued behaviour.
3. Parser and fetcher run in a separate limited process (memory, CPU, wall clock, no database, environment or child processes; network blocked for parsing). Still needed: a dedicated low-privilege service account on the host; a kernel-level sandbox is not in place.
4. Real search credentials, provider processing terms and source-discovery recall measurements. No paid key is configured.
5. Live hosting and a host name, off-host encrypted backup and operational ownership. The deployment kit (`deploy/linux/`) covers HTTPS, secure cookies, allowed hosts and a low-privilege service account; it is tested in a local Ubuntu 24.04 system, not yet on the real server.
6. Privacy/retention notices reviewed for the actual startup operator and deployment environment.

No Turnitin access, integration, university licence, commercial hosting account, paid generation service, or guaranteed external-detector outcome is assumed.
