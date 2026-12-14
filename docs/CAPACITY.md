# Capacity: many students at once

Measured on 14 December 2026, on the founder's Windows PC, with a separate test copy of the app. All accounts and texts were synthetic. The owner's app (port 8765) and model (port 8081) were not used.

## Short answer

- **Nothing broke.** With 1, 5, 10 and 20 students at the same moment, every upload, extraction, analysis and revision finished. No request failed, no job timed out, and memory did not keep growing.
- **But students wait in one line.** The app runs one job at a time (one worker, one model). Each student adds about **20 to 35 seconds** of work on this busy PC, mostly the Humanizer revision. With 20 students clicking at once on this busy PC, the last one finished after about **8 to 12 minutes**; on a quiet 2-CPU server it should be about 6 minutes.
- For a pilot of **10 to 30 students** who use the app at different times, a 2-CPU server is enough. If a whole class uses it **at the same moment**, expect waits of several minutes. That is acceptable for a pilot if students see a clear "busy, please wait" message. This change adds that message.

## How jobs run

- The web app only saves requests. One **worker** process takes waiting jobs **oldest first** and runs them one at a time.
- Each job runs in its own short-lived process. The worker stops a job after **45 s** (extraction) or **240 s** (analysis and revision). Time spent waiting in the line does not count.
- The model server (llama.cpp) answers one request at a time (`--parallel 1`).
- Each student may have at most **3 waiting or running jobs**. A fourth is refused with `QUEUE_LIMIT`.
- There is no limit on the total number of waiting jobs, and no limit on revisions per day.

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

Memory (whole process, including child processes), peak during any run:

| Part | Idle | Peak | After the run |
|---|---|---|---|
| Model | 1,730 MB | 1,990 MB | 1,200–1,970 MB |
| Worker (with its job process) | 30 MB | 175 MB | 30 MB |
| Web app | 70 MB | 77 MB | 62–75 MB |

The worker and web app went back to their idle size after every run, so there is no sign of a leak. The model grew a little across runs (Windows counts more of its file as it is used) and then dropped back to 1,200 MB. On Windows the model's number includes the model file mapped into memory; on Linux the earlier test measured about 850 MB. Either way it fits easily in 12 GB.

## What a 2-CPU server likely means

A rough rule from these numbers: **one student's full flow takes about 20 seconds of server time** on a quiet 2-CPU machine (revision about 12 to 16 s, analysis about 4 s, two extractions about 1 s each). Jobs run one after another, so:

| Students who click at the same moment | Last one finishes after about |
|---|---|
| 1 | 20 s |
| 10 | 3 to 4 minutes |
| 20 | 6 to 7 minutes |
| 30 | 10 minutes |

- Most students in a pilot will **not** click at the same moment. Spread over a day, 30 students doing several revisions each is well within capacity (the server can do roughly **150 to 200 full flows per hour**).
- The risk is a **class session** where everyone clicks together. Then the last students wait up to about 10 minutes, and an upload's extraction (normally 1 second) waits behind everyone's revisions.
- The Oracle Arm CPU is untested with this app. It may be slower or faster than this PC. Run `scripts/load_test.py` on the server once it exists.

## Problems found and what was changed

1. **Only 3 accounts were allowed** (owner plus two). This would have stopped a 10–30 student pilot. Fixed: the limit can now be set with `WRITINGLAB_MAX_ACCOUNTS` (default still 3). The server setup file has a commented line ready: set `WRITINGLAB_MAX_ACCOUNTS=31` for 30 students and the owner. **Founder decision:** how many accounts.
2. **No "busy, please wait" message.** A waiting job only said "Waiting for worker". Fixed: a waiting job now says, for example, "Waiting: the server is busy, 4 jobs ahead of yours" (or "Starting soon"), and the API returns `jobs_ahead`. The page already shows this text in Activity. It shows only a count, nothing about other students' jobs. Tests: `tests/test_capacity.py`.

## Recommendations (not done)

1. **Run short jobs first.** Extraction and analysis take seconds, but with 20 students they waited up to 20 s and 110 s behind revisions. Let the worker pick extraction and analysis jobs before revisions, or run a second worker that never takes revisions. Small change in `writinglab/worker.py`; the "jobs ahead" count must follow the same order.
2. **One revision at a time per student**, and perhaps a daily limit (for example 20 revisions per student per day). Today one student can queue 3 revisions and push everyone else back by about a minute.
3. **Tell students the expected wait in minutes**, using about 15 s per revision ahead of them.
4. **Plan class sessions**: if the founder runs a workshop, ask students to start in small groups, or warn them that the first revision can take several minutes.
5. **Re-run this test on the real server** (`--cpus` and `--models` options) before inviting students, and once more with 30 students.
6. Analysis takes about 4 to 6 s even for a short text, mostly starting a new Python process and loading the detector. Fine for now; worth checking if analysis waits become a problem.

## Limits of this test

- Windows PC with 2 logical CPUs reserved for the app, not the Oracle Arm server.
- Other programs were running. Another model was generating text during both sets (about 3.7 CPUs busy), and Windows does not keep other programs off the two reserved CPUs. All numbers are an upper bound. A re-run on a quiet machine was planned for later in the night, but the other job restarted; the real server test (recommendation 5) replaces it.
- Synthetic texts only, all about the same length. Longer passages (up to 500 words) take longer to revise.
- Web search was not used.
