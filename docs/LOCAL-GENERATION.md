# Local detector v2 experiment

The December pilot reserves **Phi** entirely for the held-out family. The Qwen batches in test measure changes across topics and dates for a seen generator. They cannot answer the unseen-generator question. Never use final evaluation to monitor this run.

## Generation

The first CPU run takes 110 groups from each split in a fixed SHA-256 order, restricted to short arXiv abstracts (80–180 words). The existing two-row train smoke run may add one group. This limited panel does not represent long documents or student writing. Keep the two variants separate in reports. Edited examples have mixed provenance.

Use the project's llama-server on loopback port 18082 with the pinned Qwen GGUF, a dedicated API key under runtime/overnight/codex-llama.key and prompt logging disabled. Do not share the interactive server. For example, from a worktree with the Python environment active:

    python scripts/generate_detector.py --lab D:\Codex\WritingLab --data D:\Codex\WritingLab\datasets\detector-v2 --split train --groups 110 --workers 4

Repeat with validation and then test. Use no more workers than local server slots. Model requests use only title and target length for write, and source text and length for polish. All rows carry model revision, weights, runtime, request digest, source ID and hash, generation settings and output digest. The academic source licence labels come from the upstream data pipeline and require independent verification before release. Student uploads are ineligible.

## Recovery

Re-run an interrupted command with the same range. Existing validated rows are skipped. Inspect .rejected reason files for unusable candidates. Correct configuration or model failures before continuing. Overlapping sealed test batches are refused. For additional batches choose a disjoint offset. Never add training data after test generation without revisiting cross-split duplicate checks.

Only the verified test requests may be used for generation. The runner stages test rows separately and invokes the project's seal-ai command, which checks for overlap with train and validation and writes a single immutable batch. No training script may read test data. The founder controls any future final evaluation.

## Validation-only baseline

    python scripts/train_detector_v2.py --data D:\Codex\WritingLab\datasets\detector-v2 --model D:\Codex\WritingLab\models\detector-v2-pilot --validate

Use a fresh destination outside the deployed detector folder. The trainer reads only train and validation through load_split. It pairs each generated example with the source by group and hash, checks for overlap and gives each topic equal weight per class. Validation retains all human records, including subjects and lengths outside the generation panel. Check per-source metrics for that distribution shift.

The validation step calls scripts/eval_detector.py with --split validation --choose-threshold, saves the threshold to manifest.json, then repeats the same selection to check reproducibility with the updated artifact fingerprint. It does not read or score the sealed test. Validation performance is a development result. No score enables flags or a public release.

## Held-out Phi batch

Use the same 110 test requests and generation settings as the Qwen batch. The CPU quantization is bartowski/Phi-3.5-mini-instruct-GGUF, revision 6d70da17e749a471ccb62ade694486011a75cda3, file Phi-3.5-mini-instruct-Q4_K_M.gguf. The runner checks the actual llama.cpp model path and file digest. Load only on the dedicated port 18082, keeping the interactive services untouched.

    python scripts/generate_detector.py --lab D:\Codex\WritingLab --data D:\Codex\WritingLab\datasets\detector-v2 --split test --family phi --groups 110 --workers 2

Phi is forbidden in train and validation. Test generation consumes only the verified request list. The seal-ai operation is separate from opening the test for scoring. Do not select thresholds on this batch or inspect its predictions.
