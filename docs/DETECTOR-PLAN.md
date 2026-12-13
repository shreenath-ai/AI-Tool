# Detector retraining plan

Status on 13 December 2026: proposed by Claude Code for joint work with Codex. Founder approval is needed for the items marked **Founder**.

## Why

The current detector found 2 of 39 AI-written test documents, and the rights to its human training text are not cleared. It stays on the development PC. The deployed site shows "Not trained yet" until a new detector passes the gate below.

## Rules (from AGENTS.md)

- Train only on text we are allowed to use, and record the licence and source of every item.
- Never use student uploads.
- The old test set is used up: never report, tune or select against it again.
- Fix the test protocol before looking at any test result. Open the test set once, for the final report.
- Show passage scores labelled "experimental"; no verdicts and no document AI percentage.

## Data

| Part | Source | Licence | Notes |
|---|---|---|---|
| Human, academic | arXiv abstracts submitted **before 30 Nov 2022** (before ChatGPT) | CC0 (arXiv metadata) | Official bulk metadata. Keep the arXiv ID for each item. |
| Human, longer academic prose | PubMed Central Open Access, commercial-use packages only (`comm_use`): CC0, CC BY, CC BY-SA, CC BY-ND | Per article | Keep each article's licence and citation; keep only paragraphs from articles published before 30 Nov 2022. |
| AI, same topics | Abstracts and paragraphs written by open-weight models from the **title** of each human item (and a "polish this text" variant) | Model licence (Qwen: Apache-2.0) | Paired by topic, so the model can't just learn subjects. Generated locally, for free. |
| Human, non-native student English | No clearly permitted corpus found yet (PERSUADE and ELLIPSE appear to be non-commercial) | — | **Founder:** accept a non-commercial corpus for evaluation only, or collect writing with explicit, separate consent. Needed to measure false alarms on our actual users. |

Proprietary chat models (ChatGPT, Claude, Gemini) are what students mostly use. Their free tiers have terms that may restrict this use. **Founder:** decide whether to include any, after reading their terms. Without them, results on those models are unknown, and the site must say so.

## Splits (decided before training)

- Group by source item (one arXiv paper or PMC article): all its human and AI texts go to the same split.
- Split by subject area and time, so the test set has subjects the model never saw.
- One open-weight generator family is held out entirely for the test set.
- The test set is written once to `datasets/detector-v2/test/` with a SHA-256 manifest and is not opened until the final evaluation. A later change to the model means a new test set.

## Gate before the detector goes on the site

Measured on the sealed test set, per passage and per document:

- False alarms on human text: at most **1%**, threshold chosen on validation only. Report the 95% upper bound, not just the point estimate.
- Separate false-alarm rate for non-native student English, once permitted data exists. If it is clearly higher than for native academic text, the detector does not ship.
- Recall on the held-out generator and on "polished" human text reported honestly, whatever it is.

Even if the gate passes, the site keeps passage scores only and the "experimental" label.

## Suggested split of work

| Claude Code | Codex |
|---|---|
| Data download, licence manifest, deduplication | Generation prompts and the local generation runner |
| Splits, sealed test set and evaluation script | Model features and training (baseline: current TF-IDF + logistic regression; then a small fine-tuned encoder if CPU allows) |
| Final one-time evaluation and report | Results page wording |
