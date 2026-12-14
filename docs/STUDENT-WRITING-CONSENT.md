# Collecting student writing to test the AI detector

Status on 14 December 2026: draft by Claude Code, for the founder. Not reviewed by a lawyer. Fill in every `[…]` before using it.

Why: the detector must not wrongly flag non-native students' own writing. We can only check that with real student writing, given with consent (founder decision, 14 December). See `docs/DETECTOR-PLAN.md`.

The writing is used **only to test** the detector: never to train it, never to choose its settings.

---

## Part A: consent form (copy into the form)

Plain English on purpose: many readers are not native speakers.

> **Help us test a writing tool: share one piece of your own writing**
>
> **Who we are.** Writing Lab is a free writing tool for international students, run by [FOUNDER NAME], Germany. Contact: [CONTACT EMAIL].
>
> **What we are asking.** We are testing an experimental AI detector. We want to check that it does **not** wrongly say a student's own writing was made by AI. For this we need real writing by students who write in English as a second language.
>
> **What we will do with your text**
> - Run our detector on it and count how often the detector is wrong.
> - Report only totals, for example "2 of 300 essays were wrongly flagged". We never publish your text or anything that identifies you.
>
> **What we will NOT do**
> - We will not use your text to train any AI model, and we will not let anyone else do so.
> - We will not show your text or results to your university, teachers or anyone outside the Writing Lab team ([NUMBER] people).
> - We will not tell you or anyone else a score for your text. The test is about the detector, not about you.
> - We will not sell or publish your text.
>
> **What we keep and for how long.** Your text, with names and personal details removed, plus your answers below. We keep it until 28 February 2027, then delete it. Your email address is kept separately, only so you can withdraw, and is deleted on the same date.
>
> **You can say no or change your mind.** Taking part is voluntary and has no effect on your use of Writing Lab. You can withdraw your text at any time until 28 February 2027 by emailing [CONTACT EMAIL] with your reference code. We will delete it. All texts are deleted on that date.
>
> **Who can take part.** You must be 18 or older, and English must not be your first language.
>
> **Which text to send.** One piece of academic writing (an essay, report or assignment), at least 300 words, that:
> - you wrote yourself, alone;
> - you wrote **without** AI chatbots (such as ChatGPT, Gemini or Claude), AI paraphrasing tools or translation tools;
> - does not include other people's personal information.
>
> Please remove your name, student number and your university's name before sending, if you can. We will check again.
>
> **Questions** (* required)
> 1. * I am 18 or older. ☐ Yes
> 2. * English is not my first language. ☐ Yes
> 3. * I wrote this text myself. ☐ Yes
> 4. * Which tools did you use while writing it? (choose all)
>    ☐ None ☐ Spell check only ☐ Grammar checker (e.g. Grammarly, LanguageTool) ☐ Translation tool ☐ AI chatbot or AI rewriting tool ☐ Not sure
> 5. When did you write it? ☐ Before December 2022 ☐ 2023 or later ☐ Not sure
> 6. Subject area: ________ (optional) Level: ☐ Undergraduate ☐ Master's ☐ PhD ☐ Other
> 7. * ☐ I agree that Writing Lab may use this text, as described above, only to test its AI detector. I can withdraw until 28 February 2027.
>
> After you send it, we will give you a reference code. Keep it if you might want to withdraw.

Form version: `consent-v1` (change the version whenever the wording changes; every record stores the version its writer saw).

---

## Part B: collection steps (for the founder)

Free tools only. Keep this outside the Writing Lab app: normal app uploads are never used for this.

1. **Before starting.** Fill in the `[…]` fields and the decisions in Part C. Have the form reviewed for your countries (see `docs/PILOT-PRIVACY.md`).
2. **Form.** Use a free form tool that accepts a file or a long text box (for example a Google Form under the project account). Turn on "collect email" only if the tool can store it separately from the text; otherwise ask for the email in a separate question and split it off when you download.
3. **Who to ask.** Pilot students and their contacts, invited personally. Aim for at least 300 accepted texts, from many first languages and subjects. Do not offer money; it attracts made-up or AI text.
4. **Reference code.** Give each submission a random code, for example `SW-7K3Q9P`. Send it to the student.
5. **Check each submission** (about 2 minutes each):
   - Required answers are "Yes"; agreement is ticked.
   - Leave out the text if the tools answer includes "Translation tool", "AI chatbot or AI rewriting tool" or "Not sure".
   - Keep "Grammar checker" texts, but mark them: they are reported as their own group, because some grammar checkers now rewrite with AI.
   - At least 300 words, English, academic writing (not a CV or a letter).
   - Remove names, student numbers, emails, phone numbers, university names and any other person's details. Replace them with `[NAME]`, `[UNIVERSITY]` and so on.
6. **Store** under `D:\Codex\WritingLab\datasets\student-eval\` (gitignored, never committed, never in the app's data folder):
   - `texts.jsonl`: one JSON object per line, no names or emails:
     `{"code": "SW-7K3Q9P", "text": "...", "tools": ["spell"], "written": "2023_or_later", "subject": "business", "level": "masters", "form_version": "consent-v1", "received": "2026-12-28", "checked_by": "founder"}`.
     `tools` uses `none`, `spell`, `grammar`, `translation`, `ai`, `not_sure` (question 4). `written` uses `before_2022-12`, `2023_or_later`, `not_sure` (question 5).
   - `consent.jsonl`: `code`, `form_version`, `agreed_at`, `status` (`active` or `withdrawn`).
   - Emails go in a separate file, `contacts.csv` (`code`, `email`), kept only for withdrawals. Better: keep it off this PC, in the form tool or an encrypted file.
7. **Withdrawal.** When a student asks: delete their text, set `status` to `withdrawn`, and reply within [N] days. If the test set has already been sealed, record the withdrawal; the final evaluation must skip withdrawn codes.
8. **Seal once collection ends**, before the final evaluation:
   `.\.venv\Scripts\python.exe scripts\detector_data.py seal-students D:\Codex\WritingLab\datasets\student-eval batch1 --data D:\Codex\WritingLab\datasets\detector-v2`
   This keeps only texts with active consent, at least 300 words, and no translation, AI or "not sure" tools; writes them once into the sealed test set with a SHA-256 hash; and lists what was left out and why. Nobody looks at detector scores on these texts before the final evaluation. That evaluation skips any text whose consent was withdrawn later (give it `--students D:\Codex\WritingLab\datasets\student-eval`).
9. **Delete** texts, consent records and contacts on 28 February 2027 (Part A), including backups.

---

## Part C: founder decisions

Decided on 14 December 2026:

- Run by the founder, who lives in Germany (GDPR applies to the operator), with a new project email (to create; fill in [CONTACT EMAIL] and [FOUNDER NAME]). Team size [NUMBER] still to fill in.
- Students mainly studying abroad (UK/EU, USA/Canada/Australia), some in India. Server in London. Because the operator is in the EU, GDPR applies: have the form checked before collecting.
- 18 or older only.
- Delete everything on 28 February 2027, the final report date; students can withdraw until then.
- Do not ask first language or English level (removed from the form). Fairness by first language can then only be checked on the PERSUADE essays, not on our own students.

The original questions:

1. Operator name and country, contact email, team size: the form must name them.
2. Countries the students live in: this decides which privacy law applies and whether a lawyer should check the form. Consent is the lawful basis assumed here.
3. Minimum age: the draft says 18+, to avoid needing parents' consent. Changing it needs a different process.
4. Keep-until date and the withdrawal deadline (the final report date).
5. Whether to ask for students' first language and English level. These are optional in the draft. They let us check whether the detector is unfair to some groups, but they are personal data, so keep them optional.

## What the final report shows for student texts

`scripts/eval_detector.py --split test --final` reports student false alarms next to academic text (`gate.student_vs_academic_documents`), and also split by tools used (none, spell check, grammar checker) and by when the text was written. The plan's rule applies: if the student rate is clearly higher, the detector does not ship.

## Honest limits

- We cannot prove a student wrote without AI; we rely on their answer. Texts written before December 2022 are the most reliable, so they are reported separately.
- Volunteers are not a random sample of students. The result is evidence, not a guarantee.
- 300 texts with 0 wrong flags only shows the rate is probably below 1%. It cannot show it is zero.
