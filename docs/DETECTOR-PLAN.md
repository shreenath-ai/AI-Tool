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
| Human, student English (now) | **PERSUADE 2.0** essays (founder decision, 14 December, relayed by the main detector session): all 1,330 essays by English-language learners plus 1,330 by non-learners | CC BY 4.0 (repository README and the paper's Zenodo record; the earlier note that it was non-commercial was wrong) | Evaluation only, sealed in the test set. US school students in grades 6-12, not university students, so it is a first check, not a measure of our users. |
| Human, non-native student English (later) | Writing collected from our students with explicit, separate consent (founder decision, 14 December, given in the data session) | Consent form | See "Collecting student writing" below. The closest measure of false alarms on our actual users. |

### PERSUADE 2.0 for evaluation (14 December)

`scripts\detector_data.py seal-persuade D:\Codex\WritingLab\datasets\persuade\raw\persuade_2.0_train.csv` read the training-set CSV (15,594 essays; 797 with unknown learner status left out) and sealed 2,660 essays into `test/human-persuade.jsonl` (SHA-256 `331f957ac542ce5cd9aed83e606e1d8d183b435d39a8625811194a35d62a29bf`): every learner essay (1,330 essays, 2,682 passages, median 332 words) and 1,330 non-learner essays chosen by a hash (3,068 passages, median 381 words), same prompts and grades. Each row keeps `ell` (`yes`/`no`), grade, task, prompt, licence and the citation CC BY needs. Licence evidence, file hash and counts are in `datasets/persuade/MANIFEST.json`. The final report shows learner and non-learner false alarms side by side (`persuade_by_ell`, `gate.persuade_learner_vs_non_learner_documents`). If learners are clearly flagged more often, the detector does not ship. Never used for training or choosing the threshold.

### Collecting student writing (founder decision, 14 December)

- **Separate from the app.** Students opt in on a separate consent form. Normal uploads are never used, and the app never asks for consent to reuse them.
- **Evaluation only.** This text measures false alarms. It is never used for training or for choosing a threshold, so it stays a fresh test.
- **Only writing done without AI help**, and written before the student used any AI tool on it. The form asks the student to confirm this. Text the student is unsure about is left out.
- **The form says:** what the text is used for, who can see it, how long it is kept, that it can be withdrawn at any time before the final report, and that names and other personal details are removed before use.
- **How much.** At least 300 documents: with 0 false alarms the 95% upper bound is then just under 1%. More documents allow a fair comparison with native academic text.
- Store it outside the repository, like `datasets/`, with a consent record per document and no names.
- The detector does not ship until this measurement exists (see the gate below).
- Draft consent form and collection steps: [`docs/STUDENT-WRITING-CONSENT.md`](STUDENT-WRITING-CONSENT.md). Founder fills in operator, contact, countries, dates and age before use.

Proprietary chat models (ChatGPT, Claude, Gemini) are what students mostly use. Their free tiers have terms that may restrict this use. **Founder decision (14 December): open-weight models only.** No proprietary chat-model output is generated or used. So results on ChatGPT, Claude and Gemini text are unknown, and the detector page must say so in plain words next to the "experimental" label.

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

### Human data built and test sealed (13 December)

3,184 human items, 937,953 words, all dated before 30 Nov 2022 (pool SHA-256 `ad427ddf…d604`).

| Source | Items | Licence | Areas |
|---|---|---|---|
| arXiv abstracts | 2,525 | CC0 1.0 | cs 749, physics 569, math 387, q-bio 237, stat 203, eess 192, econ 94, q-fin 94 |
| PMC articles (2-6 paragraphs each, 256-1,100 words) | 659 | CC BY 4.0: 440, 3.0: 120, 2.0: 67, 2.5: 8, version not stated: 4; CC0: 20 | biomed |

Dropped before sampling: 7,321 arXiv abstracts with LaTeX (so maths and physics are under-represented), 3,006 too short. 12 cross-listed arXiv papers counted once; no exact or near duplicates were found among the kept items. One PMC article was missing from the NCBI bucket.

| Split | Groups (documents) | Eligible passages | Why |
|---|---|---|---|
| Train | 1,922 (1,497 arXiv, 425 PMC) | 3,369 | random |
| Validation | 399 (315 arXiv, 84 PMC) | 686 | random |
| Test, sealed | 863 (713 arXiv, 150 PMC) | 1,382 | 412 random, 357 dated 2022, 94 econ |

Sealed files (protocol `detector-v2-test-1`): `test/human.jsonl` SHA-256 `d371f7671e7f2e2e6976a528a3d069d05bb6da0a52cd6d094b97dfcf8676c48a`, `test/requests.jsonl` `901f1b3f1fe7bc44d364f52f5a67669ffc7b6c16fce9a6262bce725ca8405751`. No AI rows yet.

What this means for the gate: with 0 false alarms the 95% upper bound is about 0.22% per passage and 0.35% per document, so a 1% gate is reachable with a few false alarms. Validation has only 686 human passages, so a 1% threshold rests on about 7 passages; that is a coarse choice.

If Codex picks a different held-out family than `phi`, do it before any generation: delete the unopened `test/` folder and `splits.json`, change `SPLIT_CONFIG`, and run `split` again. The human split does not change.

### First pilot model: validation results only (14 December, about 02:45)

Codex's `scripts/train_detector_v2.py` (branch `codex/detector-generation`, commit 64c122b), run by Claude Code into `models/detector-v2-pilot-1` (gitignored). TF-IDF + logistic regression, trained on 111 arXiv topics that have Qwen pairs (111 human, 110 written-from-title, 107 polished; 335 passages). PMC and human-only training groups were not used. Threshold chosen on validation only: **0.577**. The sealed test was not opened.

| Validation (399 human documents, 212 Qwen documents) | Result |
|---|---|
| False alarms, human passages | 3 of 686 (0.44%; 95% upper bound 1.13%) |
| False alarms, human documents | 3 of 399 (0.75%; 95% upper bound 1.93%): 2 arXiv, 1 PMC |
| Caught: Qwen text written from the title | 109 of 109 documents |
| Caught: human text "polished" by Qwen | 7 of 103 documents (95% range 3-14%) |
| Passage AUROC | 0.87 |

**Pilot B** (`scripts/train_detector_v2_all_human.py`, Claude Code, `models/detector-v2-pilot-2`): same features, but trained on every human training document (1,497 arXiv + 425 PMC) as well as the 217 Qwen documents, with both classes weighted equally. Validation threshold **0.439**. Same false alarms (3 of 686 passages, 3 of 399 documents), polished text caught **20 of 103** (was 7), written-from-title 109 of 109, passage AUROC **0.95** (was 0.87). Pilot B is the better candidate; neither model has been run on the sealed test.

What it means: written-from-title text is easy here, probably partly because it differs from real abstracts in ways that will not hold for other generators. Polished human text, which is the realistic case for students, is almost never caught. The upper bound is above 1%, so this model would not pass the gate even before the held-out Phi test. Next: more training data (all human training documents, PMC paragraphs, more polished examples, a second open-weight family for training), then train a new model folder and choose its threshold on validation again.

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
