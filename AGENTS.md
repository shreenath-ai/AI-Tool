# Writing Lab: shared plan for coding agents

Read this with `README.md` and `docs/STATUS.md`. Plan agreed or proposed as of 13 December 2026.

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

| Area | Problem | Needed |
|---|---|---|
| Detector data | Rights to human training text are not cleared (local research only) | Retrain on permitted text |
| Detector quality | Caught 2 of 39 AI texts | Improve and test on fresh data |
| Similarity | Exact matches of 12+ words only | Near-match and quote handling |
| Humanizer | Can change meaning unnoticed | Clear warnings |
| Hosting | Loopback only | HTTPS server, secure cookies, allowed hosts |
| Safety | Parser and URL fetcher not isolated, no parser memory limit | Fix before outside uploads |
| Privacy | No privacy notice | Write it; review provider terms |
| Recovery and capacity | Untested | Test off-host recovery and load |

## Dates

- 13-19 December: detector data and retraining, similarity improvements
- 20-26 December: hosting, security, humanizer warnings
- 27-31 December: student testing, fixes, privacy notice

Hosting choice (proposed): Oracle Cloud Always Free Arm server (2 OCPU, 12 GB, untested with this app). The founder creates the account. Backup: founder's PC with a Cloudflare quick tunnel.

## Who does what (proposed)

| Claude Code | Codex |
|---|---|
| Security fixes | Humanizer warnings |
| Near-match and quote-aware similarity | Page design and wording (`static/`) |
| Hosting setup | Privacy notice draft |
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
