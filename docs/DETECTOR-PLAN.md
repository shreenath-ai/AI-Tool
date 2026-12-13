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

## How the data, splits and sealed test work (built 13 December)

Code: `writinglab/detector_data.py` (licences, de-duplication, splits, sealing), `writinglab/detector_metrics.py`, `scripts/detector_data.py`, `scripts/eval_detector.py`. Tests: `tests/test_detector_data.py`.

Data lives in `D:\Codex\WritingLab\datasets\detector-v2` (gitignored; pass `--data` from a worktree). Never commit it.

```powershell
.\.venv\Scripts\python.exe scripts\detector_data.py fetch-arxiv --data D:\Codex\WritingLab\datasets\detector-v2
.\.venv\Scripts\python.exe scripts\detector_data.py fetch-pmc   --data D:\Codex\WritingLab\datasets\detector-v2
.\.venv\Scripts\python.exe scripts\detector_data.py build       --data D:\Codex\WritingLab\datasets\detector-v2
.\.venv\Scripts\python.exe scripts\detector_data.py split       --data D:\Codex\WritingLab\datasets\detector-v2
```

**Sources.** arXiv abstracts through OAI-PMH (first page of a 7-day window per subject set and year, 50 kept per window). The OAI datestamp, first version and last version must all be before 30 Nov 2022, so no abstract was edited after ChatGPT came out. PMC articles are found with Europe PMC search and downloaded from the NCBI PMC Open Access bucket; both Europe PMC and NCBI must say CC BY or CC0, and the article XML must not name a NonCommercial, NoDerivatives or ShareAlike licence. CC BY-SA and CC BY-ND are left out on purpose: the "polish" variant makes a derivative. From each article: 2-6 paragraphs from the introduction, background, discussion or conclusion, citation markers removed. Each item keeps its source ID, URL, licence, licence evidence, date and (PMC) citation in `pool/human.jsonl`; totals are in `pool/MANIFEST.json`.

**Filters and de-duplication.** English-prose check, no LaTeX or markup, no withdrawn notices, length limits. Exact duplicates (same words after normalising) and near duplicates (5-word shingle Jaccard ≥ 0.5, MinHash) are removed, first kept.

**Split rules** (`SPLIT_CONFIG`, protocol `detector-v2-test-1`). By group (one arXiv paper or PMC article), in this order:
1. subject area `econ` → test (held-out subject);
2. first dated on or after 1 Jan 2022 → test (held-out time);
3. otherwise a hash of the group: 15% test, 15% validation, 70% train.

Test rows that duplicate a train or validation text are dropped at sealing.

**Held-out generator family: `phi`** (proposed: Phi-3.5-mini-instruct, MIT licence). Codex: please confirm or change it before generating anything. Generate `phi` only for test groups; any `phi` row for a train or validation group is ignored.

**Files for the generation runner (Codex).** Read `train/requests.jsonl`, `validation/requests.jsonl` and `test/requests.jsonl` (group, human_id, title, text, area). Reading test requests to generate is allowed; training or tuning on them is not. Write one JSON object per line:

```json
{"id": "arxiv:2101.00001:qwen2.5-1.5b:write", "group": "arxiv:2101.00001", "family": "qwen", "model": "Qwen2.5-1.5B-Instruct-Q4_K_M", "model_licence": "Apache-2.0", "variant": "write", "text": "..."}
```

`variant` is `write` (from the title) or `polish` (rewrite of the human text). Put train and validation rows in `generated/train/*.jsonl` and `generated/validation/*.jsonl`. Seal test rows once per batch with `scripts\detector_data.py seal-ai FILE LABEL`; they cannot be changed or added after the test is opened.

**Training code** reads data only through `detector_data.load_split(root, "train" | "validation")`. It refuses `test`.

**Evaluation.** Choose the threshold on validation only:

```powershell
.\.venv\Scripts\python.exe scripts\eval_detector.py --data D:\Codex\WritingLab\datasets\detector-v2 --model models\detector-v2 --scorer writinglab.detector:Detector --split validation --choose-threshold
```

It picks the lowest threshold where observed false alarms are ≤ 1% both per passage and per document. Write it into the model's `manifest.json` as `passage_threshold`. The final run is `--split test --final`: it checks every sealed file's SHA-256, records the model fingerprint and threshold in `test/OPENED.json`, and refuses any other model or threshold afterwards. A document counts as a false alarm when any of its passages is flagged, because that is what a student would see. The report gives each rate with its 95% Clopper-Pearson upper bound, false alarms by source, subject and split reason, and recall by generator family and variant.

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
