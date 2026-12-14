# Writing Lab: shared plan for coding agents

Read this with `README.md` and `docs/STATUS.md`. Plan agreed or proposed as of 13 December 2026; status updated the same day.

## Goal

An invite-only beta on a real website by **1 January 2027**, for international students writing in English. Not open to the public and not paid yet.

## Founder decisions

- All three tools ship: **AI detector, similarity check, humanizer**. Do not drop or hide one.
- **Free only.** No paid server, API or service. Keep pay-as-you-go disabled everywhere.
- **Detector: open-weight models only** (14 December). No ChatGPT, Claude or Gemini output in training or testing. The detector page must say its results on those models are unknown.
- **Detector: student English for false alarms** (14 December): PERSUADE 2.0 essays (CC BY 4.0; 1,330 by English learners, 1,330 not) are sealed in the test set now, and writing from our own students will be collected with explicit, separate consent (at least 300 documents). Evaluation only, never training. See `docs/DETECTOR-PLAN.md`.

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
| Detector quality | Caught 2 of 39 AI texts | Improve and test on fresh data | Open |
| Similarity | Exact matches of 12+ words only | Near-match and quote handling | Done (merge d844e95) |
| Humanizer | Can change meaning unnoticed | Clear warnings | Done (PR #1) |
| Hosting | Loopback only | HTTPS server, secure cookies, allowed hosts | Kit done and tested in a local Ubuntu 24.04 system (`deploy/linux/`); needs the server and a host name |
| Safety | Parser and URL fetcher not isolated, no parser memory limit | Fix before outside uploads | Done (PR #3); low-privilege service account still needed on the host |
| Privacy | No privacy notice | Write it; review provider terms | Draft done (PR #2, #4); founder decisions in `docs/PILOT-PRIVACY.md` |
| Recovery and capacity | Untested | Test off-host recovery and load | Off-server copy and restore drill pass locally. Load test (`scripts/load_test.py`, `docs/CAPACITY.md`): 1–20 students at once on 2 CPUs, 0 failures; jobs run one at a time, so 20 at once wait about 8 min (one revision ≈ 12 s on quiet CPUs). Done: account limit set by `WRITINGLAB_MAX_ACCOUNTS` (default 3: founder must raise it), extractions and analyses run before revisions, one revision at a time per student, optional daily limit (`WRITINGLAB_DAILY_REVISIONS`, off), waiting jobs show "N jobs ahead of yours (about M minutes)". Still to do: re-run on the real server |

## Dates

- 13-19 December: detector data and retraining, similarity improvements
- 20-26 December: hosting, security, humanizer warnings
- 27-31 December: student testing, fixes, privacy notice (checklist, invitation, tasks and feedback form: `docs/BETA-TESTING-WEEK.md`)

Hosting choice (proposed): Oracle Cloud Always Free Arm server (2 OCPU, 12 GB, untested with this app). The founder creates the account. Backup: founder's PC with a Cloudflare quick tunnel.

## Next (agreed with the founder on 13 December)

Codex is back from about 05:53 on 13 December. Before the detector, finish the remaining Humanizer and similarity work, then start the detector together using `docs/DETECTOR-PLAN.md`.

1. Codex: review the latest merges into `eval/pilot-fixtures` (hosting kit, Humanizer sentence-opener fix, detector plan) and report problems before building on them.
2. Similarity (Claude Code): done on 13 December; moved clauses and every 2nd word changed added on 14 December (branch `claude/similarity-reorder-15babf`, not merged). Hand-written moved clauses 25% → 75%, every 2nd word changed 0% → 76%, 0 false matches on every negative set. Still missed: synonym-heavy paraphrase, moved clauses that are also heavily reworded, short passages with every 2nd word changed. See `README.md`.
3. Humanizer (Codex): 3 of 30 safe paraphrases still raise warnings. Study the causes on new examples, not by tuning against `tests/fixtures/preservation_seeded.jsonl`.
4. Detector: follow the split in `docs/DETECTOR-PLAN.md`. Founder decisions listed there come first.
   Claude Code (13 December): human data, licence manifest, de-duplication, splits, sealed test and `scripts/eval_detector.py` are done. Codex next: confirm the held-out generator family (`phi` proposed), then the generation runner writing the row format in `docs/DETECTOR-PLAN.md`.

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
