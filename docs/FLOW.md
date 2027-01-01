# The step-by-step flow (1 January 2027)

One document moves through: read, similarity checker, humanizer, grammar checker, AI detector (off), download. Screens: the design the founder approved on 1 January 2027 (`docs/APP-FLOW.md` and `docs/ux/` on branch `claude/compassionate-clarke-22a709`).

| Part | Where |
|---|---|
| Steps, saving, citations in the text, Word download | `writinglab/flow.py` |
| Reading and changing Word files in place | `writinglab/word.py` |
| Stock phrases and fixed plain replacements | `writinglab/phrases.py` |
| Citations and reference entries | `writinglab/citing.py` |
| Author, year, title and page read from a source | `writinglab/about.py` |
| Screens | `static/index.html`, `static/app.js`, `static/app.css` |
| Tests | `tests/test_flow.py`, `tests/pilot-ui.cjs` |

## Rules it keeps

- Nothing is saved until the student has chosen the changes and ticked "I read these changes in the text". Each step saves one new version.
- The Humanizer points at sentences with a word list, never with the detector. Fixed plain replacements come first, the local model only when they are not enough. A suggestion that changes a number, name, citation, quotation or protected word, or adds a grammar problem, is not shown.
- **The app writes the quotation, citation and reference entry itself** (founder, 2 January 2027: "We should provide a citation"); the student accepts, corrects or rejects it. Details come only from the source itself (first page, file properties, the web page's own tags), from the student's own reference list, or from what the student typed, which always wins. Nothing is looked up elsewhere and nothing is guessed: a missing author means the title is cited, a missing year means "n.d.", a page number is used only when it is printed on the PDF's pages, and the screen names what was not found. Without a title the student is asked for it.
- A Word upload stays the same file: only the changed words are replaced. If a change cannot be placed exactly, nothing is saved.
- Similarity compares only with the sources the student adds. It does not search the web, and the page says so.
- **Daily words** (founder, 1 January 2027: each essay counts once): the first check counts all the document's words; the other steps, repeats and saved versions are free. Two limits added by Claude Code against misuse: a version with more than half new words counts as a new text, and one document can be checked 20 times in 24 hours (not the owner). Failed checks do not count. The older single-tool endpoints, which the screens do not use, still count every check.

## Measured

- Word files: 600 randomly edited versions of 4 real Word files, 600 read back exactly as expected. Table, picture, header, bold, italics and spacing kept. Microsoft Word opens the results.
- Stock phrases: on 1,300 human papers (detector training half; the list was set on 600 others, then four wordings were corrected after reading these results) 0.9% of sentences were marked, 0.4 per 1,000 words; on 600 texts by open models 1.5%. So the list finds few AI sentences, and a mark proves nothing.
- 63 fixed replacements on those papers: 0 new grammar problems by LanguageTool; a few read clumsily.
- A 3,289-word essay: read 2 s, similarity 2 s, humanizer 3 s (2 sentences), grammar 5 s, with nobody else waiting.
- Grammar still misses errors ("Each of these studies were" was not found); see `docs/GRAMMAR.md`.

## Open

- Details from sources, 2 January 2027: nine made-up PDF title pages in different layouts all right or left empty after fixes made on the same nine, so this is not an independent result; 20 public web addresses, of which 13 could be read: no wrong name after the fixes, some without an author or year. Real journal PDFs are not measured yet. Scanned or unusual title pages will often give only part of the details.
- Citation styles are simple: author, year, title, page, link. No journal, publisher or DOI fields.
- Equations, footnotes, text boxes, headers and tables are not checked; the page says so.
- The detector step has no result screen yet; build it when a model passes its gate.
