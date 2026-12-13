# How AI detectors and humanizers work
Writing Lab research review  /  12 December 2026

**26 tools across 24 brands.** This review covers 12 detectors and 14 humanizers. Grammarly and QuillBot appear in both groups. Each linked name opens the vendor source. The first paragraph describes the vendor’s documentation. The review question or recommendation below it is our analysis.

**Evidence limits.** This is a desk review. No customer documents were uploaded, no paid accounts were opened and no cross-vendor performance test was run. API references describe observable fields. Product and plan pages offer weaker evidence about internals. No advertised bypass or accuracy figure is treated as a measured result.

## What matters for our product
**Detector design.** Start by asking what the number counts. GPTZero separates class and confidence. Turnitin estimates a share of qualifying prose. Sapling exposes several levels of output. Originality.ai changed the meaning of its score with a model release. A shared percentage column would erase these differences.

**Editing design.** The most useful controls tell the writer what will change. Wordtune offers a specific editing task, Grammarly accepts a voice sample and StealthWriter lets the writer inspect alternatives. Start with a light edit and one-sentence approval. Add custom voice only after consent and deletion work reliably.

**Where the evidence stops.** A vendor can expose a sentence highlight without disclosing how the model arrived there. A selectable mode could change the prompt, decoding settings, model or several steps. A label alone cannot distinguish those implementations.

## A practical detector example
Imagine a 200-word report with 150 eligible prose words. One of five eligible sentences is flagged and contains 45 words. The flagged sentence share is 1/5 = 20%. The share of eligible words is 45/150 = 30%. Across all words it is 45/200 = 22.5%. None of these numbers supplies a confidence estimate. These are illustrative calculations, independent of any vendor.

**A reference pipeline.** Extract text and preserve offsets. Identify eligible prose. Split into passages. Convert each passage into features. Apply trained parameters. Map scores back to the text. If a threshold is validated for that unit, count each flagged word once. Store excluded words, threshold version and the original model output. With no scored words, return “not assessable.”

**Our implementation.** Writing Lab uses TF-IDF word and character features with logistic regression. Its held-out document test caught only 2 of 39 generated documents. It missed 37. Zero false alarms among 40 human documents leaves substantial uncertainty. Keep passage flags disabled. The independent [RAID benchmark](https://aclanthology.org/2024.acl-long.674/) also reports generalization problems across unfamiliar models and domains.

## A practical humanizer example
**Original policy.** “We may issue a refund within 14 days if the package is unopened.”

**Fluent but wrong.** “We will refund unopened items in two weeks.” The promise is now stronger and the timing has changed. A number-only check would also struggle with the change in units.

**Candidate for review.** “If the package is unopened, we may issue a refund within 14 days.” The condition, discretion and time window remain explicit. These examples were written for this guide, not collected from vendors.

**A reference pipeline.** Select the passage, editing goal and protected phrases. Generate a candidate. Compare exact protected text, entities, numbers, obligations, quotations and citations. Show the original alongside the diff. Reject changes to protected text and ask the writer to check meaning before creating a new version.

**Observed locally.** In our earlier support memo test, the model changed “every delayed order” to “each delayed order.” No preservation warning appeared because the policy was unquoted and only “48 orders” was protected. A verbatim policy needs the entire sentence protected. Similarity identified 15 matching words out of 64 against the supplied policy, a separate question from authorship or clarity.

## AI detectors

### 1. [GPTZero](https://support.gptzero.me/articles/4965048546-How-do-I-interpret-a-GPTZero-result) (Guide)

Predicts human, mixed or AI for the document and separately describes how confident the model is.

**Writing Lab review** — Mixed and uncertain answer different questions. Store them in separate fields.

### 2. [Turnitin](https://guides.turnitin.com/hc/en-us/articles/22774058814093-Using-the-AI-Writing-Report) (Guide)

Estimates the share of qualifying long-form prose flagged by its model. It distinguishes likely generated text from generated text later paraphrased by AI. Low positive results below 20% can display *%.

**Writing Lab review** — Keep the symbol and leave the numeric value empty. Never convert it to zero.

### 3. [Originality.ai 5.0 / Max](https://originality.ai/blog/introducing-originality-5-0-and-max) (Release)

Replaced its earlier confidence interpretation with shares of likely AI, original and mixed writing.

**Writing Lab review** — A historical 70 and a new 70 can mean different things. Save the model generation and metric definition.

### 4. [Pangram 4](https://www.pangram.com/blog/pangram-4-technical) (Technical)

Locates segments and distinguishes mixed authorship from AI assistance. The technical overview discusses edits where individual tokens cannot be attributed reliably.

**Writing Lab review** — Test a human draft edited throughout separately from a document with one generated section.

### 5. [Copyleaks](https://docs.copyleaks.com/reference/actions/writer-detector/check/) (API)

Accepts a scan identifier and text, then returns classifications by section. Different sections can receive different labels.

**Writing Lab review** — Retain section boundaries. Check that the selected highlight points back to the original text after extraction.

### 6. [Sapling](https://sapling.ai/docs/api/detector/) (API)

Returns a document score, a text fraction and optional sentence offsets, token scores or a heatmap. These are separate outputs.

**Writing Lab review** — Compare a single flagged sentence with the whole result. Do not equate an average of local scores with the document score.

### 7. [Winston AI](https://help.gowinston.ai/understanding-winston-ai/how-do-we-interpret-the-results-from-an-ai-text-scan) (Guide)

Starts with a Human Score. Its prediction map draws attention to individual sentences that influenced the result.

**Writing Lab review** — The scale runs in a human-oriented direction. Keep its original label rather than subtracting it from 100.

### 8. [Grammarly Detector](https://support.grammarly.com/hc/en-us/articles/28936304999949-AI-Detector-user-guide) (Guide)

Examines short sections for language, syntax and complexity patterns. Reports an estimated share and lets the writer review flagged passages and citations.

**Writing Lab review** — A citation can document attribution. It cannot establish how the passage was written.

### 9. [QuillBot Detector](https://quillbot.com/ai-content-detector) (Product)

Describes predictability, repetition and structural consistency as signals. Its categories include human writing refined by AI.

**Writing Lab review** — Keep the original draft and editing history for evaluation. Feature names alone cannot reproduce its model.

### 10. [Scribbr](https://help.scribbr.com/hc/en-us/articles/39232894253719-How-does-the-AI-Detector-work) (Guide)

Reports a document score and categories that distinguish generation from subsequent AI refinement.

**Writing Lab review** — Use separately labelled original and edited examples. Similar category names across services do not establish independent evidence.

### 11. [GPTKit](https://gptkit.ai/) (Product)

Describes a combination of six detection techniques and a human versus generated classification. The cited page does not specify how votes are weighted.

**Writing Lab review** — Before adding a second classifier, test whether it catches different mistakes on the same held-out documents.

### 12. [ZeroGPT](https://www.zerogpt.com/) (Product)

Combines a percentage gauge with sentence highlighting. The page does not supply enough detail to reconstruct the aggregation.

**Writing Lab review** — Test short and long sentences together. Counting sentences and counting words produce different percentages.

## Humanizers

### 13. [Undetectable AI](https://help.undetectable.ai/en/article/humanization-api-v2-p28b2n/) (API)

Accepts a readability level, writing purpose and model choice. A report and a cover letter can use different generation settings.

**Writing Lab review** — Save the requested audience and model with each candidate. Compare factual consistency across settings.

### 14. [Grammarly Humanizer](https://support.grammarly.com/hc/en-us/articles/38552339652109-Humanizer-user-guide) (Guide)

Lets a writer create a named voice from a writing sample of at least 200 words and use it as a style reference.

**Writing Lab review** — Treat voice samples as private user data. Check for copied personal details in unrelated drafts.

### 15. [QuillBot Humanizer](https://quillbot.com/ai-humanizer) (Product)

Offers a basic pass and an Advanced option for deeper rewriting. The public page describes the editing depth without disclosing the training method.

**Writing Lab review** — Compare how many claims change at each depth. Prefer a light edit when terminology is fixed.

### 16. [Wordtune Rewrite](https://wordtune.com/rewrite) (Product)

Offers explicit operations including formal, casual, shorten and expand for selected text.

**Writing Lab review** — Use intent-based controls. When shortening a support email, verify that the deadline survives.

### 17. [StealthWriter](https://stealthwriter.ai/) (Product)

Shows sentence alternatives and offers scans before and after revision.

**Writing Lab review** — A reviewer can keep one clearer sentence. Check surrounding pronouns after a local replacement.

### 18. [Walter Writes](https://support.walterwrites.ai/en-us/article/getting-started-with-the-walter-writes-ai-humanizer-fjrqa1/) (Guide)

Lets the writer control how extensively the passage changes and recommends splitting longer inputs.

**Writing Lab review** — After splitting a report, verify that abbreviations and names remain consistent across sections.

### 19. [Ahrefs AI Text Humanizer](https://ahrefs.com/writing-tools/ai-humanizer) (Product)

Describes a language model that generates revised text from the input using learned grammar and vocabulary patterns.

**Writing Lab review** — Compare the meaning of complete sentences. A fluent replacement can still change who made a decision.

### 20. [Surfer](https://docs.surferseo.com/en/articles/9396434-surfer-s-humanizer-and-ai-detector) (Guide)

Provides a paste-and-rewrite workflow for editors alongside detection, with an emphasis on preserving search-related content.

**Writing Lab review** — Check exact product names, headings and key phrases after editing a landing page.

### 21. [Humbot](https://humbot.ai/hub/humanize-ai/how-to-turn-ai-into-human-text) (Guide)

Describes pasting a draft, selecting a mode and restructuring sentences to change flow.

**Writing Lab review** — Check whether rearranging clauses changes the order of events or the conditions of a refund.

### 22. [Rephrasy](https://www.rephrasy.ai/blog/introducing-superstealth-and-retiring-v3) (Release)

Documents model selection and replacement of a legacy version. Describes changes to sentence rhythm, structure and phrasing.

**Writing Lab review** — Preserve the accepted text as well as model metadata. A retired model may make regeneration impossible.

### 23. [Humanize AI Pro](https://www.humanizeai.pro/about) (Product)

Describes synonym changes and sentence restructuring. The page does not establish whether either step uses fixed rules.

**Writing Lab review** — Test obligation words such as must and may. Treat a change in obligation as a substantive edit.

### 24. [BypassGPT](https://www.bypassgpt.ai/pricing) (Plan)

Lists Creative and Enhanced modes and input limits. The plan page establishes option names but gives no reproducible explanation of their internal differences.

**Writing Lab review** — Treat the modes as opaque. Compare actual outputs before recommending either for a writing task.

### 25. [TextGo AI](https://www.textgo.ai/) (Product)

Offers detection and rewriting in one service with English as its stated focus and additional language support.

**Writing Lab review** — Measure revision quality in each language independently. Do not assume the detector and rewriter support identical inputs.

### 26. [Humanizer.org](https://humanizer.org/about) (Product)

Describes multilingual editing aimed at reducing overly formal tone. Its overview does not specify a model or per-language evaluation.

**Writing Lab review** — Review a translated product announcement with a fluent reader. Verify names, quantities and the level of formality.

## What to build and measure next
**Priority 1 — Detector reliability.** Keep the current test set closed. Collect permissioned text with documented origin. Group by parent, author and prompt, remove near duplicates, and reserve unseen generators and human sources. Choose thresholds on validation data. Report false positives and misses separately by domain, length and language background. Count independent documents when reporting uncertainty.

**Priority 2 — Revision quality.** Offer concise, formal and light-edit options. Let writers lock a sentence before generation. Test a missing negation, swapped names, changed units, a moved citation and a reversed condition. A preserved word count cannot catch a swapped relationship. Require side-by-side review.

**Priority 3 — Evidence.** Keep source overlap separate from model output. Record document version, source snapshot, model identifier, eligibility rule, timestamp and the vendor’s original label. Keep missing, suppressed, failed and numeric zero distinct. Do not select rewrites by a detector score.

## Proposed hands-on comparison
**Detector pilot.** Use 12 permissioned base texts across support, news and technical writing. Prepare matched human, generated, human-edited AI and AI-edited human versions. Record the known editing history for all 48 samples. Randomize order and log declined or too-short inputs. This pilot checks behavior and usability. It cannot certify accuracy.

**Humanizer pilot.** Give each tool the same 12 passages with marked factual constraints. Save the first output and settings. Have two reviewers independently rate fidelity, clarity and voice without seeing the brand. Count changed facts, added claims, omitted citations, refusals and time to an acceptable draft. Resolve disagreements and report both reviewers’ original ratings.

**Decision for review.** Prioritize reliable editing controls and transparent source evidence. Keep the detector visible as experimental until fresh validation supports stronger claims. No external provider integration or spending is required to review this document.
