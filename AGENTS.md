# Writing Lab: shared plan for coding agents

Read this with `README.md` and `docs/STATUS.md`. Plan agreed or proposed as of 13 December 2026; status updated the same day.

## Goal

An invite-only beta on a real website by **1 January 2027**, for international students writing in English. Not open to the public and not paid yet.

## Founder decisions

- All three tools ship: **AI detector, similarity check, humanizer**. Do not drop or hide one.
- **Free only.** No paid server, API or service. Keep pay-as-you-go disabled everywhere.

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
| Detector data | Rights to human training text are not cleared (local research only) | Retrain on permitted text | Open: needs permitted data |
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
- 27-31 December: student testing, fixes, privacy notice

Hosting choice (proposed): Oracle Cloud Always Free Arm server (2 OCPU, 12 GB, untested with this app). The founder creates the account. Backup: founder's PC with a Cloudflare quick tunnel.

## Next (agreed with the founder on 13 December)

Codex is back from about 05:53 on 13 December. Before the detector, finish the remaining Humanizer and similarity work, then start the detector together using `docs/DETECTOR-PLAN.md`.

1. Codex: review the latest merges into `eval/pilot-fixtures` (hosting kit, Humanizer sentence-opener fix, detector plan) and report problems before building on them.
2. Similarity (Claude Code): done on 13 December. Every 3rd word changed is now found (97%) and neighbouring-word swaps (88%), with 0 false matches. Still missed: every 2nd word changed, reordered clauses, synonym-heavy paraphrase.
3. Humanizer (Codex): 3 of 30 safe paraphrases still raise warnings. Study the causes on new examples, not by tuning against `tests/fixtures/preservation_seeded.jsonl`.
4. Detector: follow the split in `docs/DETECTOR-PLAN.md`. Founder decisions listed there come first.

## Who does what

From 13 December, Claude Code also covers Codex's areas while Codex is out of usage limits (founder's decision). When Codex returns, it should start from the latest `eval/pilot-fixtures`.

| Claude Code | Codex (paused) |
|---|---|
| Security fixes | Humanizer warnings (done) |
| Near-match and quote-aware similarity | Page design and wording (`static/`) |
| Hosting setup | Privacy notice draft (done) |
| Detector retraining, once permitted data exists | |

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
