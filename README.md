# Submitoo

Submitoo was called Writing Lab until 1 January 2027. The code keeps the old internal name on purpose: the `writinglab` package, `WRITINGLAB_*` settings, `writinglab-*` services, data folders and database file.

A local-first writing-analysis prototype: an owned trained detector, evidence-backed exact similarity, a separate local humanizer and a local grammar checker.

**Current state: local research build, not a launch-ready public service.** No Turnitin integration or bypass claim. No hosting account, paid API, or GPU is required to run the local build.

## Open the app

From PowerShell in this folder:

```powershell
.\start.ps1
```

Open http://127.0.0.1:8765/sign-in and create the owner account. There is no default owner password. To stop the project's recorded services:

```powershell
.\stop.ps1
```

The app and model listen on loopback only. Do not expose them publicly or bind to `0.0.0.0` as a shortcut to deployment. The model endpoint is authenticated with a generated local key; the browser never receives that key.

## Workflows

1. Upload TXT, DOCX, or text-based PDF (10 MB / 5,000 extracted words).
2. Review extraction, omissions and reading order; confirm English-language prose. Language is user-declared, not automatically verified.
3. Analyse with our trained research model and/or exact similarity. Upload and confirm references first, or supply public HTML/plain-text URLs.
4. Open Grammar to check grammar and spelling with LanguageTool running on this machine. Accept the suggestions you agree with, tick the review box and save them as a new version; nothing changes before that. See [docs/GRAMMAR.md](docs/GRAMMAR.md).
5. Open Humanizer, select a passage and generate a local candidate. Review the diff and individual item changes, then explicitly save a new immutable version.
6. View Activity for durable job states, cancellation and reproducibility exports. Document versions export as TXT.

The local model is Qwen2.5-1.5B-Instruct, Q4_K_M GGUF, run with CPU llama.cpp. We build the workflow, not its foundation model. Downloaded artifacts and numerical detector weights stay under `models/` and are excluded from Git.

## Detector limitations and release gate

The first classifier is trained from scratch using TF-IDF word/character features and logistic regression. It is not a wrapper around a commercial detector. Models export numerical weights and vocabulary, with hashes and split manifests, not executable pickle files.

The initial bounded RAID experiment failed to demonstrate sufficient recall at the selected conservative threshold. The held-out test is already used and must not be tuned against. See [the implementation status](docs/STATUS.md) and `models/detector/evaluation.json` for actual results. The UI shows experimental passage scores only; no categorical flags or document AI percentage.

The downloaded research sample's dataset card lists MIT, but upstream human-text commercial rights have not been independently cleared. This artifact is **local research only**. User uploads are never used for training by default. A fresh, permissioned and representative validation programme is required before public launch.

## What similarity measures

Two numbers, always reported together:

- **Exact coverage** `= 100 × unique words in exact runs / all eligible words`. Exact runs are at least 12 words long. This is the original measure and counts every word, including quotations and reference lists.
- **Match coverage** `= 100 × unique words in exact runs or close rewording, outside cited quotations and the reference list / all eligible words`.

Close rewording chains short shared word pairs (each containing at least one content word) that sit close together in both texts. It allows up to every third word changed, neighbouring words swapped every few words, small insertions and deletions, and simple word forms (study/studies, show/showed). A passage needs at least 12 identical words and 60% identical words overall.

Two more cases need more evidence, so that texts on the same topic are not matched by chance:

- **Moved clauses or sentences.** Copied pieces of at least 4 identical words (3 of them content words) are joined, in any order, when they sit close together in the document (at most 8 other words between them) and all come from one short stretch of the source (at most twice as long as the joined passage). A piece that does not fit is skipped, so it does not split the passage. Together the pieces need at least **16** identical words (4 more than a normal passage), 6 content words and 60% identical words. The extra 4 words are there because a stock phrase ("In this paper, we propose a novel") next to a shared title term can look like two moved pieces; the strongest such chance group we found had 13 identical words. Changed words between and inside the pieces count against the 60% rule, which is what keeps independent texts apart: even with that rule lowered to 40% for joined pieces, no negative pair below matched. These matches are marked `reordered`.
- **Every second word changed.** Such a copy shares no neighbouring word pairs, so it is chained from pairs one word apart. A passage found this way may have only 45% identical words, but needs twice the evidence: at least **24** identical words and 12 content words. Short passages (under about 50 words) with every second word changed are therefore still missed.

It does **not** find synonym-heavy paraphrase, translation, or moved pieces shorter than 4 identical words. Moved clauses with every 3rd or 4th word also changed are found only partly (about 30%), and some such passages not at all.

Quotations in double quotation marks count as cited when an author–year, page or numeric citation is in the same sentence, directly after the quotation or before it (for example "Patel et al. (2021) reported that"). Cited quotations are left out of match coverage; uncited quotations still count and are flagged. A citation without quotation marks does not excuse copied wording. Text after a "References", "Bibliography" or "Works Cited" heading in the later 70% of the document is left out of match coverage. Every exclusion is reported in words, never hidden. Block quotations without quotation marks are not recognised.

All extracted word tokens are eligible, including tables and headings. Overlap across sources counts once. No eligible words or no available sources means not assessable. A successfully checked source with no match produces zero observed coverage. DOCX table blocks are excluded from prose tools; PDF tables cannot be classified automatically, so table-heavy PDFs must not be used for prose detection/revision in this build.

Offline measurements (`scripts/eval_similarity.py`, 14 December 2026). Synthetic random-word copies with every 5th to 40th word replaced reach about 100% match coverage. Eight short written passages (about 100 words each, `tests/fixtures/similarity_reorder.jsonl`, each copied whole and then edited) give this mean match coverage (lowest passage in brackets):

| Edit | near-match-v2 | near-match-v3 | Now (near-match-v4) |
|---|---|---|---|
| Unedited copy | 100% | 100% | 100% |
| Every 3rd word changed | 91% (78%) | 94% (78%) | 94% (78%) |
| Every 2nd word changed | 0% | 76% (48%) | 76% (48%) |
| Neighbouring words swapped every 4 words | 76% (49%) | 76% (49%) | 76% (49%) |
| Sentence order reversed | 100% | 100% | 100% |
| Clauses moved, written by hand | 25% (12%) | 75% (45%) | 84% (55%) |
| Clauses moved + every 4th word changed | 10% (0%) | 16% (0%) | 32% (0%) |
| Clauses moved + every 3rd word changed | 4% (0%) | 18% (0%) | 28% (0%) |
| Sentence order reversed + every 3rd word changed | 70% (55%) | 94% (70%) | 96% (83%) |

Twelve more hand-written passages (`tests/fixtures/similarity_moved_reworded.jsonl`, about 90 words each) imitate a student who moves clauses and swaps some words for synonyms. Six ("dev") were studied while changing the method; six ("held-out") were scored only before and after:

| Moved and reworded by hand | near-match-v3 | Now (near-match-v4) |
|---|---|---|
| Dev (6 passages) | 66% (43%) | 83% (60%) |
| Held-out (6 passages) | 71% (67%) | 91% (70%) |

False matches between independently written texts stay at 0 on every set: 8 committed same-topic pairs, 8 new committed same-topic pairs (`similarity_independent_2.jsonl`, also checked against all 8 written sources: 64 pairs), 12 more independently written texts each checked against all 12 moved-and-reworded sources (144 pairs), and, when the gitignored research sample is present, 555 same-title human/model pairs, 300 different-title pairs and 30 long documents (about 2,700 words, 10 same-title texts joined in the same order). These are small, mostly synthetic samples, not a validated accuracy figure.

This is neither plagiarism adjudication nor Turnitin's formula. Source discovery is sampled, not comprehensive. Failed retrievals remain visible. Source snapshots in results contain matching excerpts and text hashes, not a permanent archive of entire web pages.

## Optional web search

Without a key, uploaded references and supplied URLs work. Automatic discovery remains explicitly unavailable; there is no fabricated fallback.

To configure your own free search account, set `TAVILY_API_KEY` in the launching environment without committing it. Keep pay-as-you-go disabled in the provider account. The application reserves at most 900 Basic Search calls per local calendar month, with no automatic retries or paid extraction. This app-side cap does not cover uses of the same key outside the app.

Review the exact outgoing excerpts and provide per-document consent. The beta does not automatically anonymise them. Provider retention/processing terms must be reviewed before sensitive documents are enabled. URLs are fetched with public-IP validation, address pinning, redirect revalidation, bounded time and response size. Paywalled, blocked, compressed or unsupported sources may not be retrievable.

## Finding papers for citations

The similarity checker looks for real research papers for sentences without a source and writes the citation and reference entry. It needs the local rewriting model and one small extra model (91 MB, checked against pinned SHA-256 hashes):

```powershell
.\.venv\Scripts\python.exe scripts\setup_models.py sources
```

Only key words go to OpenAlex, Europe PMC and Crossref. How it works, its limits and measurements: [docs/FLOW.md](docs/FLOW.md). `WRITINGLAB_FIND_SOURCES=0` switches it off.

## Installation on another machine

Python 3.13 and a CPU with sufficient RAM are required. The current development environment reuses existing system NumPy/SciPy/scikit-learn installations through a virtual environment. For a clean machine, install the pinned requirements into an ordinary isolated environment:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\setup_models.py
```

The model setup script downloads only official CPU binaries and model files, verifies publisher hashes when available, and records the model revision and hashes. Files are stored under the project on D:, not under a C: model cache.

Research-only dataset and detector setup:

```powershell
.\.venv\Scripts\python.exe scripts\collect_research_data.py
.\.venv\Scripts\python.exe scripts\train_detector.py
```

Do not rerun training to select better results on an already-used test set. Preserve prior reports and designate a fresh test protocol for a new experiment.

## Grammar check

LanguageTool 6.6 (LGPL-2.1) runs as a separate local process on 127.0.0.1:8082, never the public LanguageTool service. Install it once (252 MB plus a 49 MB Java runtime, both checked against pinned SHA-256 hashes, into `models\languagetool`):

```powershell
.\.venv\Scripts\python.exe scripts\setup_models.py grammar
```

`start.ps1` then starts it with the app, and `stop.ps1` stops it. The app refuses a checker address that is not this machine (`WRITINGLAB_GRAMMAR_URL`, default `http://127.0.0.1:8082`). On 22 December it caught 23 of 30 new student-style errors and marked 0 of 20 correct sentences; on published academic text it shows about 10 marks per 1,000 words, mostly unknown scientific words. Which rules are switched off and why, and the full measurements, are in [docs/GRAMMAR.md](docs/GRAMMAR.md). Measure again with `scripts\eval_grammar.py` (needs the checker running).

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node --check static\app.js
.\.venv\Scripts\python.exe scripts\benchmark_rewriter.py
.\.venv\Scripts\python.exe scripts\smoke_live.py
.\.venv\Scripts\python.exe scripts\load_test.py --students 1 5 10 20
```

Unit/integration tests use temporary databases and explicit model doubles only where stated. `smoke_live.py` exercises the real model and durable worker through HTTP, using a separate synthetic QA account/database on port 8766. It does not create an account in the owner's port-8765 app. QA credentials are disposable, hardcoded test fixtures and must never be reused for a real deployment. It leaves its QA services running for browser inspection; their PIDs are in `runtime/qa/services.json`. `load_test.py` starts its own QA app, worker and model (ports 8766 and 8769), simulates many students at once and stops them again; results are in [docs/CAPACITY.md](docs/CAPACITY.md).

Stop only the synthetic QA services with `.\stop.ps1 -QA`. This leaves the owner's app running.

## Retention and recovery

While the worker runs, expired documents are purged hourly after seven days from document creation, including all versions and associated jobs/results. Deletion keeps a minimal document-ID tombstone in a separate ledger so a restore cannot reintroduce deleted documents. Original binaries, extraction files, query configurations and exports in stored jobs are removed together. User-downloaded exports are outside the app's control.

```powershell
.\.venv\Scripts\python.exe -m writinglab.maintenance purge
.\.venv\Scripts\python.exe -m writinglab.maintenance backup
```

The worker makes a backup when the newest one is a day old, checked at start and hourly; snapshots older than two days are removed at the next backup. The same tool lists accounts (`accounts`), deletes one (`delete-account --name X`) or all students (`delete-students --confirm`), and resets a password (`reset-password --name X`). Backups are local only, unencrypted, and are not protection against disk failure. Restore is operator-only: stop all project services first, then use `maintenance restore --snapshot <complete snapshot directory>`. It invalidates sessions, reapplies the current deletion ledger, and marks interrupted jobs failed. Never delete the current deletion ledger when restoring.

## Parsing and fetching isolation

Uploaded files are parsed, and web sources are downloaded and read, in a separate short-lived process (`writinglab/isolation.py`). That process receives only its input. It has no database, data directory, inherited environment variables (so no search key) or child processes, and its working directory is empty. Before reading any input it limits itself:

| Work | Memory | CPU time | Wall clock | Network |
|---|---|---|---|---|
| File parsing | 768 MB | 35 s | 40 s | blocked |
| Fetching one source | 256 MB | 20 s | 25 s | allowed |

Limits use rlimits on Linux and a job object on Windows. All source fetches in one analysis share a 150-second budget. A PDF page with more than 4 MB of drawing commands is rejected, and PDF extraction stops once it passes the word limit. Tests cover each limit; the full test suite passes on Windows and on Linux (WSL Ubuntu, Python 3.14).

This is not a kernel sandbox: a flaw in Python or a parser library could still reach whatever the operating-system account can reach. On the hosted server, run the app under its own low-privilege account.

## Deployment

For a small invited test from a Windows PC, see [`deploy/windows/`](deploy/windows/README.md).

[`deploy/linux/`](deploy/linux/README.md) installs the app on an Ubuntu server: HTTPS through Caddy, secure cookies, an exact allowed-host list, and each service under its own low-privilege `writinglab` account with systemd restrictions. The app refuses to start when it may serve a public host name without secure cookies. Owner setup stays local-only (use an SSH tunnel).

Accounts are limited to three (owner included) unless `WRITINGLAB_MAX_ACCOUNTS` is set (a whole number from 1 to 500); set it for the public version. Sign-up is open while there is room; `WRITINGLAB_SIGNUPS_PER_DAY` (default 3) limits new accounts per network address in any 24 hours. `WRITINGLAB_DAILY_WORDS` (off by default; 5,000 on the PC) limits the words each person except the owner can check in any 24 hours, all tools together. Student accounts with no sign-in for `WRITINGLAB_INACTIVE_DAYS` (default 365) are deleted. Each student can have one Humanizer revision waiting or running at a time. The worker runs extractions and analyses before revisions.

Still needed before a private remote beta: a server and host name, the load test re-run on that server (local results: [docs/CAPACITY.md](docs/CAPACITY.md)), processor terms and privacy notices reviewed, off-host recovery tested, the detector validated on cleared data, and independent revision quality review. No cash hosting or provider commitment has been made. Founder labour is excluded from all cash estimates.
