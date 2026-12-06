# Separate 14-label retinal classifier

## Active targets (updated)

The separate training model now uses the exact source columns in order:
`WNL, AH, AION, ARMD, BRVO, CB, CF, CL, CME, CNV, CRAO, CRS, CRVO, CSR`.
These are not renamed versions of the previous dashboard disease list. The
existing RetiZero service is unchanged. New checkpoints store this target order.
The active mapped CSV is `Dataset/mapped_labels_all_splits.csv`, not the old
`mapped_labels.csv`. Its report lists
coverage and unresolved metadata. It combines the provided training, validation
and test image/annotation pairs without moving rows between their splits.
Patient IDs may be omitted for this local workflow by running
`prepare-dataset.cmd --allow-image-groups --deduplicate`. This preserves the official image-level
splits; it does not establish patient-level separation. Exact duplicate images
are still rejected. The manifest, training message, checkpoint and evaluation
report record this limitation. Do not report the resulting metrics as verified
patient-independent performance.
Rebuild to a NEW filename with `python -m retina_training.map_rfmid --extract --output PATH`.

This is a new supervised image-only model, not a renamed RetiZero checkpoint.
The current website model remains unchanged. No trained weights or achieved
accuracy are supplied. Defaults define a small scratch-initialized ViT, not
RETFound ViT-L. Increase dimensions/depth only after profiling your GPU.

## Environment (Windows Command Prompt, repository root)

Use a separate Python 3.10+ environment; do not upgrade the existing RetiZero environment.

```bat
py -3.12 -m venv retina_training\.venv
retina_training\.venv\Scripts\python -m pip install -r retina_training\requirements.txt
```

Install the appropriate CUDA PyTorch build separately if using an NVIDIA GPU.
The default 448-pixel pipeline is compute-intensive; CPU is suitable for tiny
smoke tests, not a practical full training run.

## CSV manifest

The generated `Dataset/mapped_labels_all_splits.csv` maps matching RFMiD images
using `rfmid_mapping.json`. Its companion `mapped_labels_all_splits.report.json`
records missing images, unmatched IDs, missing annotations and coverage. Missing
image/annotation pairs are excluded, not guessed. This is a reviewable partial mapping,
not a training-ready dataset: patient IDs are deliberately blank because
the source does not provide them. Train/validation/test annotations are included.
Supply verified grouping metadata before preparation.
The source DR/ODC/MYA labels are not silently converted to finer diagnoses.
Rebuild to a new filename with `python -m retina_training.map_rfmid --output PATH`.

### Your local Dataset folder

`dataset_sources.json` connects this checkout's `Dataset` directory automatically.
Training defaults to `Dataset/training_manifest.csv`. No training starts on setup.
All RFMiD split folders are extracted and configured. IDRiD is not included in
this 14-source-column manifest.

Complete `Dataset/mapped_labels_all_splits.csv`, or pass another mapped CSV path.
It needs the 14 exact label columns, `dataset`, real `patient_id`, and `split`.
Use `image_path` relative to Dataset, or `image_name`/`ID` with configured dataset
names `RFMiD` or `IDRiD`. Other datasets can use explicit image paths. Preserve
official test splits, and allocate validation patients from training when needed.
The adapter does not substitute image IDs for patient IDs or invent label mappings.

From repository root in Command Prompt:

```bat
retina_training\prepare-dataset.cmd --inspect
retina_training\prepare-dataset.cmd --allow-image-groups --deduplicate
retina_training\train-mae.cmd
retina_training\train-classifier.cmd
```

Preparation validates all image paths, annotations and duplicate/patient leakage
before publishing the manifest. Missing mapping is reported clearly. Existing
manifests/checkpoints are not overwritten. You can add `--epochs 1` or other
training arguments to either training launcher. Run MAE first, then classifier.

Use metadata columns `image_path,patient_id,dataset,split`, followed by the 14
exact column names in `labels.json`. Image paths resolve relative to the CSV.
`split` must be `train`, `val`, or `test`. Keep both eyes and all visits of a
patient in one split. IDs must consistently identify patients within each dataset.
Deduplicate images across all datasets before splitting. Loader checks exact byte
duplicates; visually identical recompressed images require separate review.

Disease values: `1` present, `0` confirmed absent, blank or `?` unknown.
Unknown annotations are masked out of classification loss and evaluation.
Use your existing mapping to create these columns; this code does not invent
NPDR/PDR labels from generic DR annotations. Each training label needs known
positive and negative examples. Normal is an explicit annotation, not an
automatic inference from missing disease labels.

For example, metadata for one row is `images/001.jpg,p001,RFMiD,train`.
Append one value for each label in `labels.json`, in the same order as the header.

## Training

```bat
retina_training\.venv\Scripts\python -m retina_training.train mae --manifest path\manifest.csv --output retina_training\checkpoints\mae.pt --epochs 100
retina_training\.venv\Scripts\python -m retina_training.train classifier --manifest path\manifest.csv --encoder retina_training\checkpoints\mae.pt --output retina_training\checkpoints\classifier.pt --epochs 30
```

MAE uses training images only, randomly hides patch tokens, reconstructs masked
patch pixels, and selects a checkpoint using validation reconstruction loss.
The classifier copies only its encoder. Global full-image features and overlapping
local crops use that shared encoder. Cross-attention uses global queries and local
keys/values; residual fusion feeds an MLP producing 14 logits. Weighted masked
BCEWithLogitsLoss trains against the CSV. Training-set positive weights are
bounded to reduce imbalance; adjust experimentally. Checkpoints are selected by
validation loss; the test set is never used during training. Output paths must be
new to protect existing checkpoints. Seeds are recorded, but GPU determinism is
not guaranteed. Both stages start without downloaded pretrained weights.

Local crops are extracted from the original cropped retinal image before resizing,
preserving more local detail than cropping an already downsized global image.
Each local crop is resized to the encoder input size. This is fixed-grid sampling,
not a learned lesion detector.

## Evaluation and prediction

```bat
retina_training\.venv\Scripts\python -m retina_training.evaluate --manifest path\manifest.csv --checkpoint retina_training\checkpoints\classifier.pt --output retina_training\checkpoints\test-report.json
retina_training\.venv\Scripts\python -m retina_training.predict --checkpoint retina_training\checkpoints\classifier.pt --image path\fundus.jpg
retina_training\.venv\Scripts\python -m pytest retina_training\tests -q
```

Report includes per-label precision/recall/F1/specificity, average precision
(PR-AUC), ROC-AUC where defined, macro/micro F1, and model-only CPU latency.
The fixed 0.5 threshold is a baseline, not clinically validated. Top-1 hit rate
uses fully annotated images with at least one positive label. Sigmoid scores
are independent and uncalibrated; they need not sum to one. The UI can display
the maximum label, but low scores or multiple conditions require clinical review.

## Separate backend integration

New routes: `GET /retina/health`, `POST /predict/retina` (raw JPEG/PNG bytes).
The prediction route returns only `disease` and `model_version`. Without a trained
checkpoint it returns 503. Existing `/predict/image` and the dashboard are left
unchanged; switch the frontend only after evaluating the new checkpoint.

Run the API in the separate modern environment from repository root:

```bat
retina_training\.venv\Scripts\python -m pip install -r backend\requirements.txt
set RETINA_CLASSIFIER_CHECKPOINT=C:\absolute\path\classifier.pt
retina_training\.venv\Scripts\python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Only load trusted checkpoints. Configure Nginx authentication for the new route
as for other protected `/api/*` routes. No image bytes are persisted or logged
by this adapter. Deploy with one model process initially to avoid duplicating
large weights in memory. Existing RetiZero may not run in the new environment;
keep its legacy service separate if both are required.
