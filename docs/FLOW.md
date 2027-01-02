# The step-by-step flow (1 January 2027)

One document moves through: read, similarity checker, humanizer, grammar checker, AI detector (off), download. Screens: the design the founder approved on 1 January 2027 (`docs/APP-FLOW.md` and `docs/ux/` on branch `claude/compassionate-clarke-22a709`).

| Part | Where |
|---|---|
| Steps, saving, citations in the text, Word download | `writinglab/flow.py` |
| Reading and changing Word files in place | `writinglab/word.py` |
| Stock phrases and fixed plain replacements | `writinglab/phrases.py` |
| Citations and reference entries | `writinglab/citing.py` |
| Author, year, title and page read from a source | `writinglab/about.py` |
| Finding papers for sentences without a source | `writinglab/finding.py`, `writinglab/meaning.py` |
| Screens | `static/index.html`, `static/app.js`, `static/app.css` |
| Tests | `tests/test_flow.py`, `tests/test_finding.py`, `tests/pilot-ui.cjs` |

## Rules it keeps

- Nothing is saved until the student has chosen the changes and ticked "I read these changes in the text". Each step saves one new version.
- The Humanizer points at sentences with a word list, never with the detector. Fixed plain replacements come first, the local model only when they are not enough. A suggestion that changes a number, name, citation, quotation or protected word, or adds a grammar problem, is not shown.
- **The app writes the quotation, citation and reference entry itself** (founder, 2 January 2027: "We should provide a citation"); the student accepts, corrects or rejects it. Details come only from the source itself (first page, file properties, the web page's own tags), from the student's own reference list, or from what the student typed, which always wins. For these sources nothing is looked up elsewhere, and nothing is guessed: a missing author means the title is cited, a missing year means "n.d.", a page number is used only when it is printed on the PDF's pages, and the screen names what was not found. Without a title the student is asked for it.
- A Word upload stays the same file: only the changed words are replaced. If a change cannot be placed exactly, nothing is saved.
- Matching words are compared only with the sources the student adds, and with a found paper's summary when it shares eight words in a row with the text. There is no general web search.
- **The similarity checker also finds the sources itself** (founder, 2 January 2027: "the citations will be going from our sides"). See the next section.
- **Daily words** (founder, 1 January 2027: each essay counts once): the first check counts all the document's words; the other steps, repeats and saved versions are free. Two limits added by Claude Code against misuse: a version with more than half new words counts as a new text, and one document can be checked 20 times in 24 hours (not the owner). Failed checks do not count. The older single-tool endpoints, which the screens do not use, still count every check.

## Finding papers

The student adds nothing. The checker reads the whole document and offers a finished citation and reference entry for sentences that need one. The student presses "Use this", ticks "I read these changes in the text" and saves.

1. **Choose sentences** (`wanted`): claims in the student's own prose without a citation. Left out: headings, tables, the reference list, quotations, questions, "I/we/this essay" sentences, and sentences that lean on the one before ("This means..."). At most 16 per document, the clearest first.
2. **Ask three free databases**: OpenAlex, Europe PMC, Crossref. Only up to ten key words of a sentence are sent, never the sentence, the document, numbers, protected words or the student's name. The student can switch the search off before the check.
3. **Compare on our computer**: a small open model (all-MiniLM-L6-v2, Apache-2.0) finds the closest sentence in each summary. Rules refuse aims, open questions, rejected ideas, "influences" without a direction, a missing "not", and other numbers. Then the local Qwen model must say that the finding supports the claim.
4. **Take the details from the publisher's record** at Crossref (author, year, title, journal, volume, pages, DOI). No record, no author, a preprint or a retracted paper means no suggestion. Nothing comes from a language model's memory.
5. **Say what is missing**: clear claims for which no paper was good enough are listed by name.

Limits: OpenAlex allows about 100 free searches a day for the whole app without a key (we stop at 90, which is 6 to 10 documents), then the other two databases carry on alone. A free key in `WRITINGLAB_OPENALEX_KEY` should allow about ten times more (not tested). `WRITINGLAB_FIND_SOURCES=0` switches the search off. Install the small model with `scripts/setup_models.py sources`; without it the checker works as before. These checks wait in the queue behind short ones, like Humanizer revisions.

## Measured

- Finding papers, 2 January 2027: on ten new sentences, tried once after all limits were set, 8 were looked up and 6 got a paper. We judged the 10 papers offered from their summaries only: 8 fit, 2 were weak (one about a single region, one about a related but different effect). None of the three false sentences got a paper. A 280-word essay with 10 claims took 72 s on the founder's PC and got 5 papers. Small samples, judged by Claude Code, not by a subject expert. A popular but disputed idea (teaching to "learning styles") does get a paper, because such papers exist.

- Word files: 600 randomly edited versions of 4 real Word files, 600 read back exactly as expected. Table, picture, header, bold, italics and spacing kept. Microsoft Word opens the results.
- Stock phrases: on 1,300 human papers (detector training half; the list was set on 600 others, then four wordings were corrected after reading these results) 0.9% of sentences were marked, 0.4 per 1,000 words; on 600 texts by open models 1.5%. So the list finds few AI sentences, and a mark proves nothing.
- 63 fixed replacements on those papers: 0 new grammar problems by LanguageTool; a few read clumsily.
- A 3,289-word essay: read 2 s, similarity 2 s, humanizer 3 s (2 sentences), grammar 5 s, with nobody else waiting.
- Grammar still misses errors ("Each of these studies were" was not found); see `docs/GRAMMAR.md`.

## Open

- Details from sources, 2 January 2027: nine made-up PDF title pages in different layouts all right or left empty after fixes made on the same nine, so this is not an independent result; 20 public web addresses, of which 13 could be read: no wrong name after the fixes, some without an author or year. Real journal PDFs are not measured yet. Scanned or unusual title pages will often give only part of the details.
- Citation styles are simple. Found papers get journal, volume, pages and DOI; for the student's own sources it is author, year, title, page and link only.
- Found papers are judged by their summary only. The screen tells the student to open and read the paper.
- Books, laws, news and reports are rarely found; the databases hold mostly research papers. Claims from history, law and literature will often get nothing.
- Equations, footnotes, text boxes, headers and tables are not checked; the page says so.
- The detector step has no result screen yet; build it when a model passes its gate.
