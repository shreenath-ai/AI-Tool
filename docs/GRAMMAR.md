# Grammar checker

Added for the invite-only beta after the founder's decision of 18 December 2026 ("grammar checker ships before the beta"). Measured on 22 December 2026 on the founder's Windows PC.

## Short answer

- **What it is.** LanguageTool 6.6, an open-source checker (LGPL-2.1), running as a separate process on our own server. Student text goes only to `127.0.0.1:8082`. The app refuses any other address, ignores proxy settings, and the server copy cannot open outside connections. No public LanguageTool service, no paid API.
- **What students see.** A Grammar tab: possible problems underlined in the text, one card per problem with a short explanation and suggested fixes. A fix is applied only when the student accepts it, ticks "I checked each accepted fix in its sentence" and saves. That makes a new version; the checked version never changes.
- **How good it is.** On new sentences with one typical student error each, it caught **23 of 30** and offered the right fix for **22 of 30**. It marked **0 of 20** correct sentences. On published academic text it shows about **10 marks per 1,000 words**, most of them unknown scientific words in the spelling check.
- **Speed and memory.** 5,000 words in about 2 seconds. About 400–650 MB of memory. It fits the Oracle server easily.

## How it is used in the app

- `writinglab/grammar.py` calls LanguageTool, converts its offsets (Java counts UTF-16 units, the app counts characters), and builds the list of issues. Table cells and the reference list are not checked.
- A grammar check is a queued job (`kind='grammar'`) like extraction and analysis. It counts as a short job, so it runs before Humanizer revisions. Each student can have one grammar check waiting or running, and the limit of three active jobs still applies.
- Saving (`POST /api/grammar/{job}/accept`) checks that every chosen fix is one of the listed suggestions, that the words are still there and that two fixes do not overlap. The new version must be confirmed like any other upload.
- The student chooses British (default), American, Canadian or Australian spelling. The language is not guessed.

## Rules switched off, and why

| Rule | Why | How chosen |
|---|---|---|
| `EN_QUOTES` | Asks for curly quotation marks; straight quotes are fine | In advance |
| `DASH_RULE` | Asks for en or em dashes instead of hyphens; a typesetting choice | In advance |
| `WHITESPACE_RULE` | Repeated spaces usually come from PDF or Word extraction | In advance |
| `ENGLISH_WORD_REPEAT_BEGINNING_RULE` | Sentences that start with the same word are normal in methods and results | In advance |
| `EN_UNPAIRED_BRACKETS` | Breaks on citations, numbered lists and text split across lines | In advance |
| `UPPERCASE_SENTENCE_START` | Misreads lines that start with a symbol, variable or gene name | In advance (see "Known gaps") |
| `COMMA_PARENTHESIS_WHITESPACE` | Flags spacing in citations, units and formulas such as (p < 0.05) | In advance (see "Known gaps") |
| `HYPHEN_TO_EN` | Asks for an en dash in ranges such as 5-6 | Dev check |
| `OXFORD_SPELLING_Z_NOT_S` | Asks for "-ize" in British English, but "-ise" is standard British | Dev check |
| `EN_GB_/EN_US_/EN_NZ_SIMPLE_REPLACE` | Swaps American and British words ("quantum eraser" to "rubber") | Dev check |
| Categories `PLAIN_ENGLISH`, `CREATIVE_WRITING`, `WIKIPEDIA` | Everyday-word, fiction and Wikipedia advice | Off by default in LanguageTool; kept off |

LanguageTool 6.6 has no "casual style" category. Its academic-tone category (`TON_ACADEMIC`) stays on.

**Spelling marks on technical words.** Spelling marks are hidden for abbreviations (GPx, mRNA), words with digits or capitals inside, capitalised names in mid-sentence or citations, and words the student uses three or more times. On the dev half this removed about 1,100 marks without losing any catch in the error set. The hidden marks were not checked one by one, so a real typo can be hidden, for example a misspelling the student repeats three times or a misspelt name. Repeated spelling marks also get an "Ignore all" button.

The student sees the full list, with reasons, under Activity & exports.

## How it was measured

`scripts/eval_grammar.py`, with LanguageTool running locally. Every set has a dev half (used to choose the settings above) and a held-out half (measured once at the end with the final settings).

1. **Real errors.** `tests/fixtures/grammar_errors.jsonl`: 60 sentences written for this project with one typical student error each (agreement, articles, confused words, verb forms, plurals, prepositions, spelling, punctuation), plus 40 correct academic sentences, including British spellings, citations, statistics and Indian place names.
2. **False alarms.** 300 published texts from the detector's **training** split: 150 arXiv abstracts (CC0) and 150 PubMed Central paragraphs (CC BY and similar). Evaluation only; nothing is trained. The detector's sealed test set and the PERSUADE essays were not opened. Published text is proofread, so most marks there are false alarms, but not all: a random sample of 40 spelling and 40 other marks in each half was judged by hand.

## Results

### Real errors (held-out half, 30 errors and 20 correct sentences)

| | Dev half | Held-out half |
|---|---|---|
| Errors caught | 23 / 30 | **23 / 30** |
| Right fix offered | 22 / 30 | **22 / 30** |
| Correct sentences marked | 0 / 20 | **0 / 20** |

Missed in the held-out half: "Each of the participants **were**", "he **don't** agree", "**a** interesting talk", "**the** second experiment…" (lower-case start), "small **,** but", "new **equipments**", "Yesterday we **have finished**". Missed in the dev half: "results … **shows**", "submitted **there** reports", "**Your** welcome", "was **conduct**", "what **is the answer**", "many **advices**", "Last year the team **publish**". Subject–verb agreement at a distance and uncountable nouns are its weakest areas. In a 149-word test essay in the app it found 6 of 11 planted errors and missed four agreement errors and "this change **effect** students".

### Published academic text (150 documents, about 70,000 words per half)

| | Before changes (dev) | Dev half | Held-out half |
|---|---|---|---|
| Marks per 1,000 words | 27.7 | 10.1 | **10.5** |
| Without British/American spelling differences | | 8.3 | **8.5** |
| Documents with any mark | 137 / 150 | 119 / 150 | **120 / 150** |

The held-out half before the changes showed 31.5 marks per 1,000 words (it was printed once by mistake on the first run; nothing was chosen from it).

Hand judgement of the held-out half:

| Sample of 40 | Real error | Optional style advice | British/American spelling | False alarm |
|---|---|---|---|---|
| Spelling marks (603 of 733 marks) | 0 | – | 9 | **31** (scientific terms) |
| Other marks (130 of 733) | 15 | 12 | – | **13** |

So on published scientific text, roughly **6–7 spelling false alarms and under 1 other false alarm per 1,000 words**. The other false alarms were mostly chemical notation such as "Fe(iii)", LaTeX quotes (` ``like this'' `) and botanical names, which student essays rarely contain. In the dev half the same judgement gave 1 real typo, 10 spelling differences and 29 terms among spelling marks, and 17 real errors, 19 style suggestions and 4 false alarms among other marks.

What this means for students: grammar and punctuation marks are mostly worth reading. Spelling marks in a science essay will often be correct technical words, and the page says so on every spelling card.

## Speed and memory (Windows PC, 8 cores, shared with other work)

| | Result |
|---|---|
| Start-up | listening after 1.7 s |
| First check after start-up | 2.6 s |
| 265 / 1,000 / 2,500 / 5,000 words | 0.2 / 0.3 / 0.9 / 1.8 s |
| Two 5,000-word checks at the same time | 1.8 and 1.9 s |
| Memory (Java heap limit 1 GB) | 205 MB idle, 385 MB after first check, 626–642 MB after 600 documents |

LanguageTool's log records only text length, language and timing, never the text. Never start it with `--verbose`: that writes up to 500 characters of text to the log on errors.

## Running it

- **This PC:** `.\.venv\Scripts\python.exe scripts\setup_models.py grammar` downloads LanguageTool 6.6 (252 MB, checked against the pinned SHA-256) and a Java 21 runtime (49 MB, checked against Eclipse Temurin's SHA-256) into `models\languagetool` (536 MB unpacked). `start.ps1` then starts it on 127.0.0.1:8082 and `stop.ps1` stops it.
- **Server:** `deploy/linux/install.sh` installs `openjdk-21-jre-headless`, runs the same setup step and starts `writinglab-grammar.service` (account `writinglab`, 127.0.0.1 only, outside connections blocked, memory limit 1.5 GB). `check.sh` checks that it answers and listens only on 127.0.0.1.
- Measure again with `scripts\eval_grammar.py --human <detector-v2 train/human.jsonl>`. It prints the dev half; `--split test` prints the held-out half. A new change to the rules needs a new held-out set.

## Known gaps

- **Two rules switched off in advance hide real student errors.** `UPPERCASE_SENTENCE_START` and `COMMA_PARENTHESIS_WHITESPACE` were switched off before any measurement; the held-out set shows they miss "the second experiment…" and "small , but". Turning them back on would add 2 catches in the error set; its effect on false alarms is unmeasured. Decide with a fresh set, not the held-out one.
- **No student writing in the false-alarm test.** Published text is a stand-in. Our own students' writing (with consent, `docs/STUDENT-WRITING-CONSENT.md`) is the right measure.
- **The error set is small (60) and written by us.** Treat the 23 of 30 as a rough figure, not a guarantee.
- **LanguageTool 6.6 is the last zip release** (March 2025). Later versions are daily snapshots; updating means pinning a new file and measuring again.
- **Not measured on the Oracle Arm server yet.** Re-run the timing there (`scripts/load_test.py` does not include grammar checks yet).
