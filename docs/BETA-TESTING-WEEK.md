# Student testing week (27-31 December) and launch check

Draft by Claude Code, 14 December 2026, for the founder. Fill in `[…]`. Plain English on purpose.

Goal of the week: find what confuses or breaks for real international students before the invite-only beta on 1 January 2027. It is not a marketing launch.

## 1. Before inviting anyone (by 26 December)

All must be "yes". If one is "no", fix it or move the week.

| Check | How to check | Yes? |
|---|---|---|
| Site runs on the server with HTTPS and the real host name | Open `https://[HOST]` from a phone on mobile data | ☐ |
| Secure cookies and allowed hosts set | `deploy/linux/check.sh` passes | ☐ |
| Account limit raised for the week | `WRITINGLAB_MAX_ACCOUNTS=[N]` in `/etc/writinglab/writinglab.env` (default is 3, owner included), within `docs/CAPACITY.md` | ☐ |
| App runs under its own low-privilege account | `systemctl show writinglab-web -p User` is not root | ☐ |
| Privacy notice is live and names you and a contact | Open `/static/privacy.html` | ☐ |
| Off-server backup and restore tested on the server | Run the restore drill once on the real host | ☐ |
| Detector shows "Not trained yet" (unless the new detector passed its gate) | Analyse a test file | ☐ |
| Optional web search is off | No `TAVILY_API_KEY` in the env file | ☐ |
| Invite → sign up → upload → analyse → Humanizer → accept → export works end to end | Do it yourself with a fresh account | ☐ |
| You can delete a student's account and documents on request | Try it on a test account | ☐ |

## 2. Who to invite

- [N] students (start with 5-10, add more on day 2 if the server copes). Mix of first languages, subjects, and undergraduate and master's students.
- Only people you can contact directly. 18 or older.
- Ask separately, and only if they want, whether they will also give writing for the detector test (`docs/STUDENT-WRITING-CONSENT.md`). It is a different form with its own consent. Never mix it with app uploads.

## 3. Invitation message (copy and edit)

> Hi [NAME],
>
> I'm building **Submitoo**, a free writing tool for international students. It checks your draft for copied wording (similarity checker), suggests grammar fixes (grammar checker), suggests clearer rewording that you review before keeping (Humanizer), and will have an experimental AI-writing detector (still being trained, so it is switched off for now).
>
> Could you try it between 27 and 31 December and tell me what is confusing or broken? It takes about 30 minutes.
>
> - Link: https://[HOST]
> - Your personal invite code: [CODE] (works once, valid for 24 hours; ask me for a new one if it expires)
> - Please use your own draft or one of our sample texts. Do not upload anything with other people's personal details.
> - Your documents are deleted automatically after 7 days. We never use them to train AI. Privacy notice: https://[HOST]/static/privacy.html
>
> Important: the detector is an experiment. It does not prove who wrote a text, and Submitoo is not Turnitin and is not connected to it.
>
> Thank you! Feedback form: [FORM LINK]
> [YOUR NAME]

## 4. Tasks for testers (put these in the form or the message)

1. Sign up with your invite code. Was anything unclear?
2. Upload a draft (Word, PDF or text). Check the preview: is your text complete and in the right order?
3. Run the similarity check against a source you used (upload it or paste its web link). Do the matches make sense?
4. Run the AI detector, if it is switched on. Read the explanation. Did you understand that it is experimental and shows passage scores, not a verdict?
5. Open Grammar checker and check your draft. Then open Humanizer on one paragraph. Look at every change and the warnings. Accept only changes you agree with, then save.
6. Download your new version. Then delete the document.

## 5. Feedback form questions

1. Which tasks did you finish? (1-6, tick)
2. Where did you get stuck or confused? (free text, with the task number)
3. Did anything look wrong: wrong matches, missing text, a change that altered your meaning? (free text; please don't paste personal details)
4. Humanizer: did any suggested change alter your meaning? ☐ No ☐ Yes, and the warning caught it ☐ Yes, and there was no warning
5. Did you understand what the AI detector score means? ☐ Yes ☐ Partly ☐ No (and what did you think it meant?)
6. How easy was the site to use? 1 (very hard) – 5 (very easy)
7. Device and browser: ☐ Phone ☐ Laptop, browser: ____
8. Would you use it for your next assignment? ☐ Yes ☐ Maybe ☐ No. Why?
9. Anything else?

Question 4 "Yes, and there was no warning" and question 5 "No" are the most important answers: they point to harm, not just inconvenience.

## 6. Every day of the week

- Morning: `deploy/linux/check.sh`; check that last night's off-server backup copy exists; look at errors in `journalctl -u writinglab-web -u writinglab-worker --since yesterday`.
- Read new feedback. Put each problem in one list with: date, task number, what happened, severity (below).
- Answer testers within a day, even if only "thanks, noted".
- Fix severity 1 problems the same day; batch the rest.

| Severity | Meaning | Example | Before 1 January? |
|---|---|---|---|
| 1 | Harm or data risk | Wrong person sees a document; Humanizer changes meaning with no warning; detector shown as a verdict | Must fix |
| 2 | Task cannot be finished | Upload fails for a normal Word file; export broken | Must fix, or remove that path |
| 3 | Confusing but possible | Unclear wording, slow page | Fix if time allows |
| 4 | Nice to have | New feature ideas | Later |

## 7. Go / no-go on 30 or 31 December

Go only if all are true:

- No open severity 1 or 2 problems.
- No tester saw another person's document or data.
- Most testers (at least 4 of 5) finished tasks 1-6.
- No tester thought the detector proved who wrote a text, or the wording was changed after such a report.
- The server stayed up and the nightly backup worked every day.
- Privacy notice and invite flow are final.

If "no-go": keep the site invite-only for the current testers, fix, and set a new date. Do not open it to more people to "test in production".

## 8. Things never to say

- Never "Turnitin-proof", "bypass Turnitin", "undetectable", or "matches Turnitin's score".
- Never call a detector result a verdict or give a document an "AI percentage".
- Never promise that a document will pass any checker.
