# Capacity: many students at once

Measured on 14 December 2026, on the founder's Windows PC, with a separate test copy of the app. All accounts and texts were synthetic. The owner's app (port 8765) and model (port 8081) were not used.

## Short answer

- **Nothing broke.** With 1, 5, 10 and 20 students at the same moment, every upload, extraction, analysis and revision finished, before and after the changes. No request failed, no job timed out, and memory did not keep growing.
- **But students wait in one line.** The app runs one job at a time (one worker, one model). Each student adds about **20 to 35 seconds** of work on this busy PC, mostly the Humanizer revision. With 20 students clicking at once, the last one finished after about **8 minutes** with little other load (up to 12 minutes while another model was running on the PC).
- For a pilot of **10 to 30 students** who use the app at different times, a 2-CPU server is enough. If a whole class uses it **at the same moment**, expect waits of several minutes for revisions. That is acceptable for a pilot if students see a clear "busy, please wait" message. The app now shows it, with the number of jobs ahead and a cautious wait in minutes.
- **Since the second change**, uploads and analyses no longer wait behind other students' revisions. A student who arrives while 10 revisions are waiting gets their extraction and analysis in seconds instead of minutes (table below), and each student can have only one revision waiting.

## How jobs run

- The web app only saves requests. One **worker** process runs jobs one at a time. Since the second change (below) it takes **extractions and analyses first** and **Humanizer revisions after them**, oldest first within each group. Before, it took all jobs oldest first.
- Each job runs in its own short-lived process. The worker stops a job after **45 s** (extraction) or **240 s** (analysis and revision). Time spent waiting in the line does not count.
- The model server (llama.cpp) answers one request at a time (`--parallel 1`).
- Each student may have at most **3 waiting or running jobs**. A fourth is refused with `QUEUE_LIMIT`.
- Each student may have only **one revision waiting or running** (`REVISION_BUSY`). A daily word limit covers all tools together (`WRITINGLAB_DAILY_WORDS`, off by default; 5,000 on the PC, founder, 1 January 2027).
- There is no limit on the total number of waiting jobs.

## Setup

- Script: `scripts/load_test.py`. It starts its own test app on port **8766**, its own model on port **8769**, and a fresh database in `runtime/qa-load/`. It stops them at the end (with `--keep`, stop them with `.\stop.ps1 -QA`).
- To imitate the planned 2-CPU server, the test app, worker and model were **limited to 2 CPU threads** (two logical CPUs; the model used 2 threads). The PC itself has 8 cores and 16 GB.
- Each simulated student, all starting at the same moment:
  1. uploads a draft (about 250 words) and a reference text,
  2. waits for both extractions and confirms them,
  3. runs the detector and similarity check against the reference,
  4. asks for one Humanizer revision of the first paragraph (123 to 135 words).
- Every student gets a different made-up essay, so the model cannot reuse earlier work.
- Each student checks its jobs every second (the real page checks every 2.5 s). So waiting times are accurate to about 1 second.
- With `--late 3`, three more students arrive once half of the group has asked for its revision. They show what a student meets when they upload while the line is full of revisions.
- Before each run the script records how busy the PC is with other programs.

Run it again with:

```powershell
.\.venv\Scripts\python.exe scripts\load_test.py --students 1 5 10 20
```

## Results

Times are in seconds: median / 95th percentile / maximum. "Wait" is time in the line before the job started. "Whole flow" is from the first upload to the finished revision.

Both sets of runs were made while another model on the PC (a separate llama.cpp job) used about 3.7 CPUs. The two CPUs given to the test were already **57 to 78% busy** with other programs before each run. So these numbers are an **upper bound**: a quiet server should be faster.

**Set A** (01:40–01:57; N=20 run separately after a script fix):

| Students at once | Other load on the 2 CPUs | Extraction (incl. wait) | Analysis (incl. wait) | Revision (incl. wait) | One revision alone | Whole flow | Failed |
|---|---|---|---|---|---|---|---|
| 1 | 62% | 1.6 / 2.1 / 2.1 | 6.1 | 22.5 | 21.5 | 32 | 0 |
| 5 | 57% | 3.6 / 7.4 / 7.4 | 19.4 / 27.8 / 27.8 | 61 / 86 / 86 | 16.4 | 89 / 125 / 125 | 0 |
| 10 | 59% | 8.8 / 11.4 / 14.6 | 34 / 56 / 56 | 132 / 193 / 193 | 19.0 | 183 / 270 / 270 | 0 |
| 20 | 74% | 15.7 / 18.7 / 20.8 | 51 / 77 / 82 | 222 / 340 / 351 | 15.8 | 301 / 453 / 469 | 0 |

**Set B** (02:04–02:16, the other job had restarted):

| Students at once | Other load on the 2 CPUs | Extraction (incl. wait) | Analysis (incl. wait) | Revision (incl. wait) | One revision alone | Whole flow | Failed |
|---|---|---|---|---|---|---|---|
| 1 | 72% | 1.6 / 2.1 / 2.1 | 6.3 | 17.4 | 16.3 | 27 | 0 |
| 5 | 77% | 4.2 / 8.2 / 8.2 | 16.2 / 23.5 / 23.5 | 67 / 98 / 98 | 18.8 | 91 / 132 / 132 | 0 |
| 10 | 69% | 7.7 / 10.5 / 11.3 | 27 / 42 / 42 | 100 / 147 / 147 | 14.6 | 142 / 208 / 208 | 0 |
| 20 | 78% | 12.8 / 18.6 / 19.7 | 50 / 109 / 118 | 478 / 563 / 569 | 19.0 (max 67) | 551 / 702 / 718 | 0 |

"One revision alone" is the median time the revision job itself ran, without the wait. Without waiting, an extraction took about 1 s and an analysis about 4 to 6 s.

Every web request (upload, confirm, start a job, list passages) answered in under **0.3 s**, even with 20 students. All 0 failures: no errors, no timeouts, no refused requests. In the slowest run (Set B, N=20) the other programs slowed some revisions to 67 s, still far below the 240 s limit.

Full results: `runtime/verification/load-test-20261214-014815.json`, `-015639.json` and `-021609.json` (not in Git).

### After the second change (short jobs first, one revision per student, wait in minutes)

Measured 02:44–03:03, after the other model job had ended. The two test CPUs were only **4 to 37% busy** with other programs, so these numbers are close to a quiet server.

**Everyone at once** (same test as above):

| Students at once | Other load on the 2 CPUs | Extraction (incl. wait) | Analysis (incl. wait) | Revision (incl. wait) | One revision alone | Whole flow | Failed |
|---|---|---|---|---|---|---|---|
| 10 | 37% | 8.4 / 12.5 / 13.6 | 32 / 45 / 45 | 87 / 125 / 125 | 12.1 | 135 / 191 / 191 | 0 |
| 20 | 15% | 14.4 / 16.6 / 17.9 | 44 / 69 / 73 | 186 / 347 / 368 | 16.8 | 255 / 447 / 472 | 0 |

When everyone starts at the same second, the first jobs in the line are all extractions and analyses anyway, so the new order changes little here. One revision took **12 s** with little other load, the same as the earlier Linux test.

**Students who arrive while revisions are waiting** (10 students plus 3 late ones, `--late 3`), old order against new order:

| | Old order (oldest first) | New order (short jobs first) |
|---|---|---|
| Other load on the 2 CPUs | 20% | 4% |
| One revision alone | 11.7 s | 11.5 s |
| Late students: extraction (incl. wait) | 41 / 81 / 81 | **11 / 19 / 19** |
| Late students: analysis (incl. wait) | 67 / 70 / 70 | **9 / 11 / 11** |
| Late students: revision (incl. wait) | 28 / 37 / 37 | 149 / 159 / 159 |
| Late students: whole flow | 178 / 190 / 190 | 179 / 192 / 192 |
| Main group: whole flow | 115 / 172 / 172 | 131 / 186 / 186 |
| Last student finished | 218 s | 225 s |
| Failed | 0 | 0 |

What this shows:

- A student who uploads while the line is full of revisions now gets their **detector and similarity results in about 20 s instead of about 2.5 minutes**.
- Their own revision now waits at the end of the line, behind the revisions that were asked for earlier. That is fair: before, it only came "early" because their upload and analysis had already waited so long. Their whole flow takes the same time (178 s against 179 s).
- The total work is the same, so the last student finishes at about the same time (218 s against 225 s). The main group's revisions finish about 15 s later, because the late students' short jobs now go first.

An earlier old-order run (`-025911-old-code.json`) had more load from other programs (one revision took 22.6 s), so it is not used for this comparison; it showed the same pattern (late extractions waited up to 141 s).

The "about N minutes" shown to waiting students was **never too short**: in every run of the new code, each job started within the time shown (for example 20 of 20 revisions at N=20).

Results: `runtime/verification/load-test-20261214-025216.json` (N=10 and 20), `-030318.json` (late students, new order) and `-030746-old-code.json` (late students, old order).

Memory (whole process, including child processes), peak during any run:

| Part | Idle | Peak | After the run |
|---|---|---|---|
| Model | 1,730 MB | 1,990 MB | 1,200–1,970 MB |
| Worker (with its job process) | 30 MB | 175 MB | 30 MB |
| Web app | 70 MB | 77 MB | 62–75 MB |

The worker and web app went back to their idle size after every run, so there is no sign of a leak. The model grew a little across runs (Windows counts more of its file as it is used) and then dropped back to 1,200 MB. On Windows the model's number includes the model file mapped into memory; on Linux the earlier test measured about 850 MB. Either way it fits easily in 12 GB.

## What a 2-CPU server likely means

A rough rule from these numbers: **one student's full flow takes about 20 to 25 seconds of server time** on a 2-CPU machine with little other load (revision about 12 to 17 s, analysis about 3 to 4 s, two extractions about 1 s each; N=20 took 472 s, about 24 s per student). Jobs run one after another, so:

| Students who click at the same moment | Last one finishes after about |
|---|---|
| 1 | 20 to 25 s |
| 10 | 3 to 4 minutes |
| 20 | 7 to 8 minutes |
| 30 | 10 to 12 minutes |

- Most students in a pilot will **not** click at the same moment. Spread over a day, 30 students doing several revisions each is well within capacity (the server can do roughly **150 full flows per hour**).
- The risk is a **class session** where everyone clicks together. Then the last students wait up to about 10 to 12 minutes for their revision. Since the second change, uploads and analyses no longer wait behind those revisions.
- The Oracle Arm CPU is untested with this app. It may be slower or faster than this PC. Run `scripts/load_test.py` on the server once it exists.

## Grammar checker (added 22 December)

Measured on this PC, not under the load test (details in `docs/GRAMMAR.md`):

- A grammar check is a **short job**: it runs with extractions and analyses, before revisions. Each student can have **one** grammar check waiting or running (`GRAMMAR_BUSY`), within the usual three active jobs. The wait estimate counts it as 15 s.
- LanguageTool itself is fast: **1,000 words in 0.3 s, 5,000 words in 1.8 s**; the first check after start-up takes 2.6 s. It runs two checks at once (`maxCheckThreads=2`); two 5,000-word checks finished in 1.9 s together. The whole job, including starting its process, was not timed separately; in the app a 149-word check finished within a few seconds.
- **Memory:** about 205 MB at start, 400–650 MB in use, Java heap capped at 1 GB, service limit 1.5 GB. With the model (about 0.9–2 GB), worker, web app and Caddy, the Oracle server uses about 4 GB of its 12 GB.
- Not yet measured on the Oracle Arm CPU, and `scripts/load_test.py` does not include grammar checks yet.

## Problems found and what was changed

First change (commit 958b8df):

1. **Only 3 accounts were allowed** (owner plus two). This would have stopped a 10–30 student pilot. Fixed: the limit can now be set with `WRITINGLAB_MAX_ACCOUNTS` (default still 3). The app now refuses to start if the value is not a whole number from 1 to 500, with a message naming the setting. The server setup file has a commented line ready: set `WRITINGLAB_MAX_ACCOUNTS=31` for 30 students and the owner. **Founder decision:** how many accounts.
2. **No "busy, please wait" message.** A waiting job only said "Waiting for worker". Fixed: a waiting job now says "Waiting: the server is busy, 4 jobs ahead of yours (about 2 minutes)", or "Starting soon". The API also returns `jobs_ahead` and `expected_wait_minutes`. The page already shows this text in Activity. It shows only numbers, nothing about other students' jobs.

Second change (after the founder asked Claude Code to do the recommendations):

3. **Short jobs waited behind revisions.** With 20 students, an extraction (about 1 s of work) waited up to 20 s and an analysis up to 110 s. Now the worker runs extractions and analyses before revisions. This was chosen over a second worker because it needs no new service on the server and cannot make two jobs compete for the 2 CPUs. A revision can be passed by short jobs that arrive later, but each student can have at most 3 waiting jobs and short jobs take seconds, so a revision is delayed by at most a few seconds per student.
4. **One student could queue several revisions** and push everyone else back. Now a second revision request, while one is waiting or running, is refused: "Your last revision is still waiting or running. You can ask for another one when it has finished." Repeating the same request with the same idempotency key still returns the existing job.
5. **Daily word limit.** Replaced on 1 January 2027: `WRITINGLAB_DAILY_WORDS=5000` lets each person except the owner check 5,000 words in any 24 hours, grammar, similarity, detector and Humanizer together (a whole-document check counts the document's words; a revision counts the selected words). Failed and cancelled checks do not count. The count is kept apart from documents, so deleting a document does not reset it. Off by default (`0`).
6. **The wait estimate uses cautious numbers:** 30 s per revision, 10 s per analysis and 5 s per extraction ahead, including the job that is running, rounded up to whole minutes. On a quiet server a revision takes about 12 s, so the real wait is usually shorter than shown.

Tests for all of this: `tests/test_capacity.py`.

## Recommendations (not done)

1. **Plan class sessions**: if the founder runs a workshop, ask students to start in small groups, or warn them that the first revision can take several minutes.
2. **Re-run this test on the real server** (`--cpus` and `--models` options) before inviting students, and once more with 30 students.
3. **Daily limit decided** (1 January 2027): 5,000 words a day per person, all tools together.
4. Analysis takes about 4 to 6 s even for a short text, mostly starting a new Python process and loading the detector. Fine for now; worth checking if analysis waits become a problem.

## Limits of this test

- Windows PC with 2 logical CPUs reserved for the app, not the Oracle Arm server.
- Other programs were running. Another model was generating text during Sets A and B (about 3.7 CPUs busy), so those are an upper bound. The runs after the second change had much less other load (4 to 37% on the two test CPUs). Windows does not keep other programs off the two reserved CPUs, and other load can rise during a run; the load is only measured just before each run.
- Synthetic texts only, all about the same length. Longer passages (up to 500 words) take longer to revise.
- Web search was not used.
