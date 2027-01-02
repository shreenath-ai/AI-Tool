# Submitoo: shared plan for coding agents

Read this with `README.md` and `docs/STATUS.md`. Plan agreed or proposed as of 13 December 2026; status updated the same day.

## Goal

A free public version for international students writing in English, live from **1 January 2027** (founder, 1 January: "directly live", no student test, no invitation codes). Not paid yet.

## Founder decisions

- **Four tools ship: similarity checker, grammar checker, humanizer, AI detector** (founder, 1 January 2027; use exactly these names on every page). Do not drop or hide one, and add nothing else in this version. The detector still shows "Not trained yet".
- **Free only.** No paid server, API or service. Keep pay-as-you-go disabled everywhere.
- **Detector: open-weight models only** (14 December). No ChatGPT, Claude or Gemini output in training or testing. The detector page must say its results on those models are unknown.
- **Hosting: Oracle Cloud Always Free** (14 December). The founder creates the account (Ampere A1, 2 OCPU, 12 GB, Ubuntu 24.04; steps in `docs/ORACLE-SETUP.md`). Home region: **UK South (London)**, chosen because most students are studying abroad; Frankfurt or Amsterdam if London has no capacity. Host name: decide when the server is ready (free DuckDNS suggested). Vercel checked on 1 January 2027 and not usable for the app: free plan has no always-on programs or saved local database, 4.5 MB uploads and 4 CPU-hours a month. Backup only if Oracle has no capacity: founder's PC with a Cloudflare quick tunnel.
- **Student test starts from the founder's PC** (31 December): use the founder's PC with a free Cloudflare quick tunnel first (`deploy/windows/README.md`). It goes online only after the privacy notice is final and the founder approves.
- **Go directly live, open sign-up** (founder, 1 January 2027): no student test, no invitation codes, no end date. Anyone aged 18 or older can create an account while there is room: 31 accounts (owner + 30), at most 3 new accounts per network address per day (`WRITINGLAB_SIGNUPS_PER_DAY`). Daily limit for everyone but the owner: **5,000 words in any 24 hours, all tools together** (`WRITINGLAB_DAILY_WORDS`; founder chose words over the 20 revisions). Documents are still deleted after 7 days; student accounts nobody signs in to for 12 months are deleted with their documents (`WRITINGLAB_INACTIVE_DAYS`). The privacy page names Submitoo and submitoo.ai@gmail.com only, no personal details (founder's wish); a GDPR check of that is still open.
- **Oracle sign-up is blocked** (1 January 2027): Oracle refused the founder's sign-up from India. The student test runs only from the founder's PC for now. A later server is undecided; it must still be free.
- **Second open model for detector training: yes, Mistral 7B Instruct v0.3** (Apache-2.0, not gated; checked on the official model page 14 December). Train and validation only, like Qwen. Phi-3.5-mini stays test-only. Not chosen: Llama 3.2 (outputs used to train a model require a "Llama" name), Gemma (separate terms).
- **Humanizer warnings** (14 December): improve the checks on a NEW development set, then measure once on the sealed fresh set (`runtime/overnight/humanizer-fresh-dec14-sealed.zip`, never used for tuning). Until then, ship with a stronger on-screen warning and the required "I checked the meaning" tick. Baseline on the fresh set: 14 of 21 harmful edits caught, 6 of 21 safe edits wrongly warned. **Done 31 December** (`writinglab/meaning_cues.py`, preservation-v6): the one sealed measurement gave 16 of 21 harmful edits caught (was 14) and 4 of 21 safe edits wrongly warned (was 6). The sealed set is now used: never tune against it. The on-screen warning and the tick stay.
- **Student writing consent** (14 December): run by the founder, who lives in Germany (so GDPR applies to the operator directly), with a new project email (still to create). Students are mainly Indian and other international students studying abroad (UK/EU, USA/Canada/Australia), some in India, so a GDPR check of the form and privacy notice is needed before collecting. 18 or older only. Do not ask first language or English level. Delete all collected texts on 28 February 2027 (the final report date); students can withdraw until then. Beta accounts: kept until the beta ends, then deleted (end date still to set).
- **Detector: student English for false alarms** (14 December): PERSUADE 2.0 essays (CC BY 4.0; 1,330 by English learners, 1,330 not) are sealed in the test set now, and writing from our own students will be collected with explicit, separate consent (at least 300 documents). Evaluation only, never training. See `docs/DETECTOR-PLAN.md`.
- **Grammar checker ships before the beta** (18 December): added after an outside review rated it P1. LanguageTool (open source, LGPL-2.1) runs on our own server only; student text is never sent to the public LanguageTool service or any paid API. Fixes are applied only after the student accepts them and saves. See `docs/GRAMMAR.md`.

- **Step-by-step flow** (founder, 1 January 2027): the approved screens are built, see `docs/FLOW.md`. Paste, Word or PDF; each step reads the newest saved version; Word files come back as the same file. Each essay counts once towards the 5,000 daily words, for all steps and saved versions (founder, 1 January 2027).
- **Similarity checker writes the citation** (founder, 2 January 2027): it offers the finished quotation, citation and reference entry and puts them into the document when the student accepts, instead of telling the student to do it. Details are read from the source, never invented (`docs/FLOW.md`).
- **Similarity checker finds the sources itself** (founder, 2 January 2027): the student adds no sources; the app reads the whole document, finds real papers in free databases and offers the finished citation; the student presses "Use this". Built on branch `claude/find-citations`. Key words (not sentences) go to OpenAlex, Europe PMC and Crossref, so the privacy page changed (`docs/FLOW.md`, "Finding papers").

## Rules

- Detector scores must never select, rank or tune rewrites.
- Label the detector "experimental". No verdicts, no document AI percentage.
- Never claim to match or bypass Turnitin.
- Humanizer changes are saved only after the user reviews and accepts them.
- User uploads are never used for training.
- The detector's used test set must not be tuned against. Use a fresh test protocol.
- Do not expose the app publicly until the security and privacy items below are done.
- Do not commit secrets, `models/` or `runtime/`.

## Launch blockers

| Area | Problem | Needed | Status |
|---|---|---|---|
| Detector data | Rights to human training text are not cleared (local research only) | Retrain on permitted text | Human data done: 3,184 CC0/CC BY items, splits and sealed test (see `docs/DETECTOR-PLAN.md`); AI text and non-native student text still needed |
| Detector quality | Caught 2 of 39 AI texts | Improve and test on fresh data | **Paused until after the beta** (founder, 22 December; no training or AI-text generation). The beta shows the check switched off with "Not trained yet". Sealed test unopened |
| Similarity | Exact matches of 12+ words only | Near-match and quote handling | Done (merge d844e95) |
| Humanizer | Can change meaning unnoticed | Clear warnings | Done, but about 1 in 4 harmful edits in the fresh set still gets no warning (16 of 21 caught), so students must check the meaning themselves |
| Hosting | Loopback only | HTTPS server, secure cookies, allowed hosts | Kit done and tested in a local Ubuntu 24.04 system (`deploy/linux/`); needs the server and a host name. First student test: founder's PC (`deploy/windows/`), ready and tested locally; the real link is not opened yet |
| Safety | Parser and URL fetcher not isolated, no parser memory limit | Fix before outside uploads | Done (PR #3); low-privilege service account still needed on the host |
| Privacy | No privacy notice | Write it; review provider terms | Rewritten on 1 January for the public version: Submitoo and submitoo.ai@gmail.com (no personal details), legal basis, 12-month account deletion, Cloudflare named. Still open: a GDPR check, including whether a brand name without the operator's name and address is enough in Germany |
| Grammar | No grammar check (founder decision, 18 December) | Local checker, review before save | Done, merged into `main` on 22 December (PR #5, merge 8e359fb): LanguageTool 6.6 on 127.0.0.1:8082, Grammar tab, 23 of 30 new student-style errors caught, 0 of 20 correct sentences marked, about 10 marks per 1,000 words on published text (`docs/GRAMMAR.md`). Needs the server install and a timing run there |
| Recovery and capacity | Untested | Test off-host recovery and load | Off-server copy and restore drill pass locally. Load test (`scripts/load_test.py`, `docs/CAPACITY.md`): 1–20 students at once on 2 CPUs, 0 failures; jobs run one at a time, so 20 at once wait about 8 min (one revision ≈ 12 s on quiet CPUs). Done: account limit set by `WRITINGLAB_MAX_ACCOUNTS` (default 3: founder must raise it), extractions and analyses run before revisions, one revision at a time per student, daily word limit for all tools (`WRITINGLAB_DAILY_WORDS`, 5,000 on the PC), waiting jobs show "N jobs ahead of yours (about M minutes)". Still to do: re-run on the real server |

## Dates

- 13-19 December: detector data and retraining, similarity improvements
- 20-26 December: hosting, security, humanizer warnings
- 27-31 December: student testing, fixes, privacy notice (checklist, invitation, tasks and feedback form: `docs/BETA-TESTING-WEEK.md`)

Hosting choice (decided 14 December): Oracle Cloud Always Free Arm server (2 OCPU, 12 GB, untested with this app). The founder creates the account (`docs/ORACLE-SETUP.md`). Backup: founder's PC with a Cloudflare quick tunnel.

## Next (aligned on 14 December; Claude Code about 70%, Codex about 30%)

Detector: paused until after the beta (22 December). The sealed test stays closed until a model passes the gate on validation and the founder agrees to the one final run.

**Claude Code**

1. Student test from the PC: put the founder's details on the privacy page, then open the link with the founder's approval and check it (`deploy/windows/README.md`).
2. Detector: nothing until after the beta.
3. Similarity: moved clauses that are also reworded. Done on 14 December and merged: hand-written moved and reworded copies 71% → 91% found (held-out), synthetic moved + every 3rd/4th word 16–18% → 28–32%, 0 false matches on every negative set. See `README.md`.
4. Humanizer warnings: done (see "Founder decisions"). Any further work needs a new sealed set.
5. Hosting, once the founder has the Oracle account and a host name: install with `deploy/linux/`, HTTPS, re-run `scripts/load_test.py` there.
6. Grammar checker (merged into `main`, PR #5): install it on the server with `deploy/linux/` and time it there. The two undecided rules were turned on after a check on fresh text (`docs/GRAMMAR.md`).
7. Words students see: detector page and result card to match the final results; privacy notice and consent form once the founder decides (`docs/PILOT-PRIVACY.md`, Part C of `docs/STUDENT-WRITING-CONSENT.md`).

**Codex** (away for a few days from 31 December; Claude Code covers urgent work. Detector tasks 1, 3 and 4 are paused; task 2 is done)

1. After the Phi seal line in the progress file: generate Qwen "polish" texts for train and validation groups that have none (human-only arXiv and PMC groups). Log counts. Never Phi outside test.
2. Humanizer: write a fresh set of safe and harmful edits that nobody has tuned against, and report the warning rates on it (the seeded set is now 110 of 110 caught, 0 of 30 safe flagged).
3. Review Claude Code's detector changes when asked (next: `f791eba` and pilot C).
4. Second model approved (14 December): generate the same train and validation request list with Mistral 7B Instruct v0.3 (Apache-2.0). Never in test.

**Founder:** (submitoo.ai@gmail.com created 2 January 2027) create the owner account on the PC test (http://127.0.0.1:8765); approve opening the public link; a free server to replace Oracle later (undecided); privacy check for UK/EU students (and the German imprint question); sign-off before the one final test run. Decided on 14 December: see "Founder decisions".

## Who does what

**Founder's decision, 14 December: Claude Code does about 70% of the work, Codex about 30%.** Claude Code may edit Codex's former areas (including `static/`) to keep this split.

| Claude Code (~70%) | Codex (~30%) |
|---|---|
| Detector data, splits, sealed test, evaluation (done) | Local AI-text generation runner (done) and generating batches |
| Detector training runs and the validation-only threshold | Sealing generated test batches, including the held-out Phi family |
| Detector page wording ("experimental", results on proprietary models unknown) | Humanizer warnings (done: 1 of 30 safe edits flagged) |
| Similarity, capacity and queue fixes, security, hosting | Reviews of Claude Code's branches when asked |
| Student testing week pack, privacy and consent drafts, reports | |

Proposed extra, not yet confirmed by the founder: a downloadable record of the edits a student accepted.

## Working together

- One branch per agent and one folder per agent (use a git worktree). Never work in the same folder at once.
- Start from `eval/pilot-fixtures` (pushed, not yet merged into `main`); it holds the scenario tests and evaluation scripts.
- Ask the founder before editing a file in the other agent's area, pushing or merging.

## Checks before finishing

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\eval_preservation.py
.\.venv\Scripts\python.exe scripts\eval_similarity.py
node --check static\app.js
```

CI also runs the offline browser test (`node tests/pilot-ui.cjs`, needs Playwright; set `CHROME_PATH` to use an installed Chrome).
