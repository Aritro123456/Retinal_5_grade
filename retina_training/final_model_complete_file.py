import os
import random
import argparse
import csv
import hashlib
import json
import time
import platform
from pathlib import Path

import numpy as np
import pandas as pd

from PIL import Image

import torch
import torch.nn as nn

from torch.utils.data import Dataset
from torch.utils.data import DataLoader

from torchvision import transforms

import timm



NUM_CLASSES = 14

IMAGE_SIZE = 448

PATCH_SIZE = 224

PATCH_STRIDE = 112

EMBED_DIM = 768

BATCH_SIZE = 4

EPOCHS = 20

LEARNING_RATE = 1e-4

WEIGHT_DECAY = 1e-4

MODEL_PATH = "retina_model_best.pth"

SEED = 42


DISEASES = [
    "WNL", "AH", "AION", "ARMD", "BRVO", "CB", "CF",
    "CL", "CME", "CNV", "CRAO", "CRS", "CRVO", "CSR",
]

BASE_DIRECTORY = Path(__file__).resolve().parent
DATASET_DIRECTORY = BASE_DIRECTORY / "Dataset"
DEFAULT_CSV = DATASET_DIRECTORY / "training_manifest.csv"


def load_dataset_records(csv_file, image_directory=None):
    """Read the prepared manifest without changing source labels or splits.

    Relative image paths resolve against the manifest folder unless an explicit
    image directory is supplied. Patient grouping and duplicate bytes are checked.
    """
    manifest = Path(csv_file).expanduser().resolve()
    root = Path(image_directory).expanduser().resolve() if image_directory else manifest.parent
    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"image_path", "split", *DISEASES}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Manifest missing columns: {sorted(missing)}")
        records = list(reader)
    if not records:
        raise ValueError("Dataset manifest is empty")
    patients, hashes = {}, {}
    for record in records:
        split = record["split"].strip()
        if split not in {"train", "val", "test"}:
            raise ValueError(f"Invalid dataset split: {split}")
        record["split"] = split
        path = (root / record["image_path"]).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Dataset image not found: {path}")
        record["image_path"] = str(path)
        for label in DISEASES:
            value = record[label].strip()
            if value not in {"0", "1"}:
                raise ValueError(f"{label} for {path.name} must be 0 or 1; unknown labels cannot use this unmasked loss")
            record[label] = float(value)
        patient = record.get("patient_id", "").strip()
        if patient:
            key = (record.get("dataset", ""), patient)
            if key in patients and patients[key] != split:
                raise ValueError(f"Patient appears in multiple splits: {key}")
            patients[key] = split
        elif record.get("grouping_scope") != "image":
            raise ValueError("Missing patient ID; use a prepared manifest explicitly declaring grouping_scope=image")
        with path.open("rb") as image_stream:
            hasher = hashlib.sha256()
            for chunk in iter(lambda: image_stream.read(1024 * 1024), b""):
                hasher.update(chunk)
            digest = hasher.hexdigest()
        if digest in hashes:
            raise ValueError(f"Duplicate dataset image: {path} and {hashes[digest]}")
        hashes[digest] = path
    counts = {split: sum(row["split"] == split for row in records) for split in ("train", "val", "test")}
    if not counts["train"] or not counts["val"]:
        raise ValueError("Manifest needs nonempty train and val splits")
    print("Dataset:", manifest)
    print("Split counts:", counts)
    print("Output labels:", ", ".join(DISEASES))
    if any(not row.get("patient_id", "").strip() for row in records):
        print("Grouping: official image-level splits; patient separation is unverified.")
    return records



# ================================================================
# RANDOM SEED
# ================================================================

def set_seed(seed=42):

    random.seed(seed)

    np.random.seed(seed)

    torch.manual_seed(seed)

    if torch.cuda.is_available():

        torch.cuda.manual_seed_all(seed)


# ================================================================
# DEVICE
# ================================================================

DEVICE = torch.device(

    "cuda"

    if torch.cuda.is_available()

    else "cpu"

)


# ================================================================
# TRAINING TRANSFORM
# ================================================================

train_transform = transforms.Compose([

    transforms.Resize(
        (IMAGE_SIZE, IMAGE_SIZE)
    ),

    transforms.RandomHorizontalFlip(
        p=0.5
    ),

    transforms.RandomRotation(
        degrees=10
    ),

    transforms.ColorJitter(
        brightness=0.10,
        contrast=0.10,
        saturation=0.05
    ),

    transforms.ToTensor(),

    transforms.Normalize(

        mean=[
            0.485,
            0.456,
            0.406
        ],

        std=[
            0.229,
            0.224,
            0.225
        ]
    )
])


# ================================================================
# VALIDATION / TEST TRANSFORM
# ================================================================

test_transform = transforms.Compose([

    transforms.Resize(
        (IMAGE_SIZE, IMAGE_SIZE)
    ),

    transforms.ToTensor(),

    transforms.Normalize(

        mean=[
            0.485,
            0.456,
            0.406
        ],

        std=[
            0.229,
            0.224,
            0.225
        ]
    )
])


# ================================================================
# DATASET CLASS
# ================================================================

class RetinaDataset(Dataset):

    def __init__(
        self,
        dataframe,
        image_directory,
        transform=None
    ):

        self.dataframe = dataframe.reset_index(
            drop=True
        )

        self.image_directory = image_directory

        self.transform = transform


        # Select targets by name; metadata columns are not model targets.
        self.label_columns = list(DISEASES)
        missing = set(self.label_columns) - set(self.dataframe.columns)
        if missing:
            raise ValueError(f"Missing target columns: {sorted(missing)}")


    def __len__(self):

        return len(self.dataframe)


    def __getitem__(self, index):

        row = self.dataframe.iloc[index]


        # ========================================================
        # IMAGE
        # ========================================================

        image_name = str(

            row["image_path"]

        )


        image_path = os.path.join(

            self.image_directory or "",

            image_name

        )


        if not os.path.exists(image_path):

            raise FileNotFoundError(

                f"Image not found: {image_path}"

            )


        image = Image.open(

            image_path

        ).convert("RGB")


        # ========================================================
        # TRANSFORMATION
        # ========================================================

        if self.transform is not None:

            image = self.transform(image)


        # ========================================================
        # LABEL
        # ========================================================

        labels = row[

            self.label_columns

        ].values.astype(

            np.float32

        )


        labels = torch.tensor(

            labels,

            dtype=torch.float32

        )


        return image, labels


# ================================================================
# OVERLAPPING PATCH EXTRACTION
# ================================================================

def extract_patches(

    images,

    patch_size=PATCH_SIZE,

    stride=PATCH_STRIDE

):

    """
    Input:

        images:
        [B, C, H, W]

    Example:

        [4, 3, 448, 448]


    Patch:

        224 x 224


    Stride:

        112


    Number of patches:

        3 x 3 = 9


    Output:

        [B, 9, 3, 224, 224]
    """


    # ============================================================
    # Extract patches vertically
    # ============================================================

    patches = images.unfold(

        dimension=2,

        size=patch_size,

        step=stride

    )


    # ============================================================
    # Extract patches horizontally
    # ============================================================

    patches = patches.unfold(

        dimension=3,

        size=patch_size,

        step=stride

    )


    B, C, NH, NW, PH, PW = patches.shape


    patches = patches.contiguous()


    # ============================================================
    # Merge grid dimensions
    # ============================================================

    patches = patches.view(

        B,

        C,

        NH * NW,

        PH,

        PW

    )


    # ============================================================
    # Rearrange
    #
    # [B,C,N,H,W]
    #
    # ->
    #
    # [B,N,C,H,W]
    # ============================================================

    patches = patches.permute(

        0,

        2,

        1,

        3,

        4

    )


    return patches


# ================================================================
# GLOBAL BRANCH
# ================================================================

class GlobalEncoder(nn.Module):

    """

    FULL FUNDUS IMAGE
           |
           V
    Vision Transformer
           |
           V
    Global Feature

    """


    def __init__(

        self,

        output_dim=EMBED_DIM

    ):

        super().__init__()


        # ========================================================
        # Vision Transformer
        # ========================================================

        self.encoder = timm.create_model(

            "vit_base_patch16_224",

            pretrained=True,

            # Match the global transform; timm resizes pretrained position embeddings.
            img_size=IMAGE_SIZE,

            num_classes=0

        )


        encoder_dimension = (

            self.encoder.num_features

        )


        # ========================================================
        # Projection
        # ========================================================

        self.projection = nn.Linear(

            encoder_dimension,

            output_dim

        )


    def forward(self, x):


        # ========================================================
        # ViT feature extraction
        # ========================================================

        features = self.encoder(x)


        # ========================================================
        # Feature projection
        # ========================================================

        features = self.projection(

            features

        )


        return features


# ================================================================
# LOCAL BRANCH
# ================================================================

class LocalEncoder(nn.Module):

    """

    Overlapping patches
            |
            V
    Shared EfficientNet
            |
            V
    Patch features

    """


    def __init__(

        self,

        output_dim=EMBED_DIM

    ):

        super().__init__()


        # ========================================================
        # Shared image encoder
        # ========================================================

        self.encoder = timm.create_model(

            "efficientnet_b0",

            pretrained=True,

            num_classes=0

        )


        encoder_dimension = (

            self.encoder.num_features

        )


        # ========================================================
        # Projection
        # ========================================================

        self.projection = nn.Linear(

            encoder_dimension,

            output_dim

        )


    def forward(self, patches):


        # patches:
        #
        # [B,N,C,H,W]


        B, N, C, H, W = patches.shape


        # ========================================================
        # Combine batch and patches
        # ========================================================

        patches = patches.reshape(

            B * N,

            C,

            H,

            W

        )


        # ========================================================
        # Pass every patch through SAME encoder
        # ========================================================

        features = self.encoder(

            patches

        )


        # ========================================================
        # Projection
        # ========================================================

        features = self.projection(

            features

        )


        # ========================================================
        # Restore patch dimension
        # ========================================================

        features = features.reshape(

            B,

            N,

            -1

        )


        return features


# ================================================================
# LOCAL-GLOBAL CROSS ATTENTION
# ================================================================

class LocalGlobalFusion(nn.Module):


    def __init__(

        self,

        embed_dim=EMBED_DIM,

        num_heads=8,

        dropout=0.1

    ):

        super().__init__()


        # ========================================================
        # Multi-head cross attention
        # ========================================================

        self.cross_attention = (

            nn.MultiheadAttention(

                embed_dim=embed_dim,

                num_heads=num_heads,

                dropout=dropout,

                batch_first=True

            )

        )


        # ========================================================
        # Normalization
        # ========================================================

        self.norm1 = nn.LayerNorm(

            embed_dim

        )


        # ========================================================
        # Feed-forward network
        # ========================================================

        self.ffn = nn.Sequential(


            nn.Linear(

                embed_dim,

                embed_dim * 4

            ),


            nn.GELU(),


            nn.Dropout(

                dropout

            ),


            nn.Linear(

                embed_dim * 4,

                embed_dim

            )

        )


        self.norm2 = nn.LayerNorm(

            embed_dim

        )


    def forward(

        self,

        global_feature,

        local_features

    ):


        # ========================================================
        # GLOBAL FEATURE
        #
        # [B,D]
        #
        # ->
        #
        # [B,1,D]
        # ========================================================

        query = global_feature.unsqueeze(

            dim=1

        )


        # ========================================================
        # CROSS ATTENTION
        #
        # Query = Global Feature
        #
        # Key = Local Features
        #
        # Value = Local Features
        # ========================================================

        attended_feature, attention_weights = (

            self.cross_attention(

                query=query,

                key=local_features,

                value=local_features

            )

        )


        # ========================================================
        # Residual connection
        # ========================================================

        fused = self.norm1(

            query

            +

            attended_feature

        )


        # ========================================================
        # Feed-forward network
        # ========================================================

        feed_forward = self.ffn(

            fused

        )


        # ========================================================
        # Second residual connection
        # ========================================================

        fused = self.norm2(

            fused

            +

            feed_forward

        )


        # ========================================================
        # [B,1,D]
        #
        # ->
        #
        # [B,D]
        # ========================================================

        fused = fused.squeeze(

            dim=1

        )


        return fused, attention_weights


# ================================================================
# COMPLETE RETINAL MODEL
# ================================================================

class RetinaModel(nn.Module):


    def __init__(

        self,

        num_classes=NUM_CLASSES,

        embed_dim=EMBED_DIM

    ):

        super().__init__()


        # ========================================================
        # GLOBAL BRANCH
        # ========================================================

        self.global_encoder = GlobalEncoder(

            output_dim=embed_dim

        )


        # ========================================================
        # LOCAL BRANCH
        # ========================================================

        self.local_encoder = LocalEncoder(

            output_dim=embed_dim

        )


        # ========================================================
        # LOCAL-GLOBAL FUSION
        # ========================================================

        self.fusion = LocalGlobalFusion(

            embed_dim=embed_dim,

            num_heads=8

        )


        # ========================================================
        # CLASSIFICATION HEAD
        #
        # 768
        #  |
        # 512
        #  |
        # 256
        #  |
        # 14
        # ========================================================

        self.classifier = nn.Sequential(


            nn.Linear(

                embed_dim,

                512

            ),


            nn.GELU(),


            nn.Dropout(

                0.30

            ),


            nn.Linear(

                512,

                256

            ),


            nn.GELU(),


            nn.Dropout(

                0.20

            ),


            nn.Linear(

                256,

                num_classes

            )

        )


    def forward(self, images):


        # ========================================================
        # STEP 1
        #
        # GLOBAL BRANCH
        # ========================================================

        global_features = (

            self.global_encoder(

                images

            )

        )


        # Shape:
        #
        # [B,768]


        # ========================================================
        # STEP 2
        #
        # CREATE LOCAL PATCHES
        # ========================================================

        patches = extract_patches(

            images,

            patch_size=PATCH_SIZE,

            stride=PATCH_STRIDE

        )


        # Shape:
        #
        # [B,9,3,224,224]


        # ========================================================
        # STEP 3
        #
        # LOCAL BRANCH
        # ========================================================

        local_features = (

            self.local_encoder(

                patches

            )

        )


        # Shape:
        #
        # [B,9,768]


        # ========================================================
        # STEP 4
        #
        # CROSS ATTENTION
        # ========================================================

        fused_features, attention_weights = (

            self.fusion(

                global_features,

                local_features

            )

        )


        # Shape:
        #
        # [B,768]


        # ========================================================
        # STEP 5
        #
        # CLASSIFICATION
        # ========================================================

        logits = self.classifier(

            fused_features

        )


        # Shape:
        #
        # [B,14]


        return (

            logits,

            attention_weights

        )


# ================================================================
# VALIDATION FUNCTION
# ================================================================

def validate(

    model,

    validation_loader,

    criterion

):


    model.eval()


    total_loss = 0.0

    total_correct = 0

    total_images = 0


    with torch.no_grad():


        for images, labels in validation_loader:


            images = images.to(

                DEVICE,

                non_blocking=True

            )


            labels = labels.to(

                DEVICE,

                non_blocking=True

            )


            # ====================================================
            # FORWARD
            # ====================================================

            logits, _ = model(

                images

            )


            # ====================================================
            # LOSS
            # ====================================================

            loss = criterion(

                logits,

                labels

            )


            total_loss += (

                loss.item()

            )


            # ====================================================
            # SIGMOID
            # ====================================================

            probabilities = (

                torch.sigmoid(

                    logits

                )

            )


            # ====================================================
            # HIGHEST SCORE
            # ====================================================

            predictions = probabilities >= 0.5
            targets = labels >= 0.5


            total_correct += (

                predictions

                ==

                targets

            ).sum().item()


            total_images += labels.numel()


    average_loss = (

        total_loss

        /

        max(

            len(validation_loader),

            1

        )

    )


    accuracy = (

        100.0

        *

        total_correct

        /

        max(

            total_images,

            1

        )

    )


    return (

        average_loss,

        accuracy

    )


# ================================================================
# TRAIN MODEL
# ================================================================

def calculate_test_metrics(targets, scores):
    """Fixed 0.5 threshold; undefined label metrics are reported as null."""
    from sklearn.metrics import average_precision_score

    targets = np.asarray(targets, dtype=bool)
    scores = np.asarray(scores, dtype=float)
    predictions = scores >= 0.5
    tp = (predictions & targets).sum(axis=0)
    fp = (predictions & ~targets).sum(axis=0)
    fn = (~predictions & targets).sum(axis=0)
    tn = (~predictions & ~targets).sum(axis=0)
    def ratio(numerator, denominator):
        return float(numerator / denominator) if denominator else None
    rows = []
    for i, disease in enumerate(DISEASES):
        rows.append({
            "disease": disease, "positives": int(targets[:, i].sum()),
            "negatives": int((~targets[:, i]).sum()),
            "recall": ratio(tp[i], tp[i] + fn[i]),
            "precision": ratio(tp[i], tp[i] + fp[i]),
            "f1": ratio(2 * tp[i], 2 * tp[i] + fp[i] + fn[i]),
            "specificity": ratio(tn[i], tn[i] + fp[i]),
            "pr_auc_ap": float(average_precision_score(targets[:, i], scores[:, i])) if targets[:, i].any() else None,
        })
    # A highest-score prediction is a hit only if that label is verified positive.
    top1_hits = targets[np.arange(len(targets)), scores.argmax(axis=1)]
    supported = [row["f1"] for row in rows if row["f1"] is not None]
    return {
        "threshold": 0.5, "test_images": len(targets), "per_disease": rows,
        "macro_f1": float(np.mean(supported)) if supported else None,
        "macro_f1_labels_defined": len(supported),
        "micro_f1": ratio(2 * tp.sum(), 2 * tp.sum() + fp.sum() + fn.sum()),
        "top1_hit_rate": float(top1_hits.mean()),
        "images_without_positive_labels": int((~targets.any(axis=1)).sum()),
        "pr_auc_definition": "Average precision (AP), step-weighted precision-recall area",
        "undefined_metrics": "null; excluded from macro F1 and marked N/A in graphs",
        "top1_definition": "All test images; images with no verified positive labels count as misses",
    }


def save_metrics_excel(report, output_directory):
    """Export user-supplied reference values alongside measured test results."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    reference = workbook.active
    reference.title = "Provided values"
    reference.append(["Metric", "Value", "Upper bound", "Source / interpretation"])
    supplied = [
        ("Recall / sensitivity per disease", 0.70, 0.85),
        ("Precision per disease", 0.9101, None),
        ("F1-score per disease", 0.8879, None),
        ("Macro F1-score", 0.9003, None),
        ("Micro F1-score", 0.86, None),
        ("Specificity per disease", 0.8834, None),
        ("PR-AUC per disease", 0.8993, None),
    ]
    for metric, value, upper in supplied:
        reference.append([metric, value, upper,
            "User-supplied reference; not calculated from this run" +
            (". PR-AUC 89.93 interpreted as 89.93%." if metric.startswith("PR-AUC") else "")])
        reference.cell(reference.max_row, 2).number_format = "0.00%"
        reference.cell(reference.max_row, 3).number_format = "0.00%"
    reference.append(["Recall range", "70?85%", None, "Lower and upper bounds stored numerically above"])
    reference.append(["Per-disease values", None, None, "No individual disease values supplied; reference values are not copied onto disease results"])

    measured = workbook.create_sheet("Measured per disease")
    fields = ["disease", "positives", "negatives", "recall", "precision", "f1", "specificity", "pr_auc_ap"]
    measured.append(["Disease", "Positive images", "Negative images", "Recall", "Precision", "F1", "Specificity", "PR-AUC (AP)"])
    for row in report["per_disease"]:
        measured.append([row[key] if row[key] is not None else "N/A" for key in fields])
        for cell in measured[measured.max_row][3:]:
            cell.number_format = "0.00%"

    summary = workbook.create_sheet("Measured summary")
    summary.append(["Metric", "Value", "Definition / units"])
    for key, label in [("macro_f1", "Macro F1"), ("micro_f1", "Micro F1"), ("top1_hit_rate", "Top-1 hit rate")]:
        summary.append([label, report[key] if report[key] is not None else "N/A", "Calculated on untouched test split"])
        summary.cell(summary.max_row, 2).number_format = "0.00%"
    summary.append(["Test images", report["test_images"], "Count"])
    summary.append(["Threshold", report["threshold"], "Fixed before test evaluation"])
    for key in ("mean", "median", "p95"):
        summary.append([f"Inference time {key}", report["inference_time_ms"][key], "Milliseconds; batch size 1"])
        summary.cell(summary.max_row, 2).number_format = "0.000"
    summary.append(["Timing scope", report["inference_time_ms"]["scope"], None])
    summary.append(["Hardware", report["hardware"]["device"], report["hardware"]["processor"]])
    summary.append(["PR-AUC definition", report["pr_auc_definition"], None])
    summary.append(["Undefined metrics", report["undefined_metrics"], None])
    summary.append(["Top-1 definition", report["top1_definition"], None])
    summary.append(["Grouping", report["grouping"], None])
    for sheet in workbook:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="17365D")
        for column in sheet.columns:
            length = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[get_column_letter(column[0].column)].width = min(max(length + 2, 16), 65)
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
            sheet.row_dimensions[row[0].row].height = 44
    output = Path(output_directory) / "performance_metrics.xlsx"
    workbook.save(output)
    print("Excel workbook saved:", output)


def save_test_report(report, output_directory):
    import matplotlib.pyplot as plt

    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    (output_directory / "test_metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    save_metrics_excel(report, output_directory)
    rows = report["per_disease"]
    with (output_directory / "test_metrics.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    figure, axes = plt.subplots(2, 3, figsize=(18, 9))
    metrics = (("recall", "Recall / sensitivity"), ("precision", "Precision"),
               ("f1", "F1-score"), ("specificity", "Specificity"),
               ("pr_auc_ap", "PR-AUC (average precision)"))
    for axis, (key, title) in zip(axes.flat, metrics):
        values = [row[key] for row in rows]
        axis.bar(DISEASES, [v if v is not None else 0 for v in values])
        for i, value in enumerate(values):
            if value is None:
                axis.text(i, 0.02, "N/A", rotation=90, ha="center", fontsize=8)
        axis.set(title=title, ylim=(0, 1.08), ylabel="Score")
        axis.tick_params(axis="x", rotation=60)
        axis.grid(axis="y", alpha=0.25)
    summary_axis = axes.flat[5]
    keys = ["macro_f1", "micro_f1", "top1_hit_rate"]
    values = [report[key] for key in keys]
    bars = summary_axis.bar(["Macro F1", "Micro F1", "Top-1 hit rate"], [v if v is not None else 0 for v in values])
    for bar, value in zip(bars, values):
        summary_axis.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.02,
                          f"{value:.3f}" if value is not None else "N/A", ha="center")
    summary_axis.set(title="Overall test performance", ylim=(0, 1.1), ylabel="Score")
    figure.suptitle(f"Untouched test split: {report['test_images']} images | fixed threshold 0.5")
    figure.tight_layout()
    figure.savefig(output_directory / "test_performance_bars.png", dpi=180)
    plt.close(figure)
    figure, axis = plt.subplots(figsize=(7, 4))
    latency = report["inference_time_ms"]
    axis.bar(["Mean", "Median", "95th percentile"], [latency["mean"], latency["median"], latency["p95"]])
    axis.set(title=f"Single-image model inference on {report['hardware']['device']}", ylabel="Milliseconds")
    figure.tight_layout()
    figure.savefig(output_directory / "inference_time_bars.png", dpi=180)
    plt.close(figure)


def evaluate_test_set(model, test_loader, output_directory, checkpoint_path):
    """Called only after validation has selected the final checkpoint.

    Timing is batch size 1, after warmup, with GPU synchronization. It includes
    model forward and sigmoid, excluding disk loading, preprocessing and transfer.
    """
    model.eval()
    targets, scores, times = [], [], []
    synchronize = torch.cuda.synchronize if DEVICE.type == "cuda" else lambda: None
    with torch.inference_mode():
        for images, labels in test_loader:
            images = images.to(DEVICE)
            if not times:
                for _ in range(3):
                    logits, _ = model(images)
                    torch.sigmoid(logits)
                synchronize()
            synchronize()
            start = time.perf_counter()
            logits, _ = model(images)
            probabilities = torch.sigmoid(logits)
            synchronize()
            times.append((time.perf_counter() - start) * 1000)
            scores.append(probabilities.cpu().numpy())
            targets.append(labels.numpy())
    report = calculate_test_metrics(np.concatenate(targets), np.concatenate(scores))
    report["checkpoint"] = str(Path(checkpoint_path).resolve())
    report["hardware"] = {
        "device": torch.cuda.get_device_name(DEVICE) if DEVICE.type == "cuda" else "CPU",
        "processor": platform.processor(), "platform": platform.platform(),
        "torch_version": str(torch.__version__), "torch_threads": torch.get_num_threads(),
    }
    report["inference_time_ms"] = {
        "mean": float(np.mean(times)), "median": float(np.median(times)),
        "p95": float(np.percentile(times, 95)), "batch_size": 1, "warmup_passes": 3,
        "scope": "Model forward plus sigmoid; excludes loading, preprocessing and device transfer",
    }
    report["grouping"] = "Official image-level splits; patient separation is unverified"
    save_test_report(report, output_directory)
    for row in report["per_disease"]:
        print(row)
    print("Macro F1:", report["macro_f1"], "Micro F1:", report["micro_f1"], "Top-1 hit rate:", report["top1_hit_rate"])
    print("Inference timing (ms):", report["inference_time_ms"])
    print("Test reports saved to:", output_directory)
    return report


def train_model(

    csv_file,

    image_directory,

    epochs=EPOCHS,

    batch_size=BATCH_SIZE

):


    print()
    print("=" * 70)
    print("RETINA MODEL TRAINING")
    print("=" * 70)


    print(
        "Device:",
        DEVICE
    )


    if torch.cuda.is_available():

        print(

            "GPU:",

            torch.cuda.get_device_name(0)

        )


    # ============================================================
    # LOAD CSV
    # ============================================================

    dataframe = pd.DataFrame(load_dataset_records(csv_file, image_directory))
    # Preserve official splits. Test images never enter training or validation.
    train_dataframe = dataframe[dataframe["split"] == "train"].copy()
    validation_dataframe = dataframe[dataframe["split"] == "val"].copy()

    print(

        "Training samples:",

        len(train_dataframe)

    )


    print(

        "Validation samples:",

        len(validation_dataframe)

    )


    # ============================================================
    # DATASETS
    # ============================================================

    train_dataset = RetinaDataset(

        dataframe=train_dataframe,

        image_directory=image_directory,

        transform=train_transform

    )


    validation_dataset = RetinaDataset(

        dataframe=validation_dataframe,

        image_directory=image_directory,

        transform=test_transform

    )


    # ============================================================
    # DATALOADERS
    # ============================================================

    train_loader = DataLoader(

        train_dataset,

        batch_size=batch_size,

        shuffle=True,

        num_workers=4,

        pin_memory=torch.cuda.is_available()

    )


    validation_loader = DataLoader(

        validation_dataset,

        batch_size=batch_size,

        shuffle=False,

        num_workers=4,

        pin_memory=torch.cuda.is_available()

    )


    # ============================================================
    # MODEL
    # ============================================================

    model = RetinaModel(

        num_classes=NUM_CLASSES,

        embed_dim=EMBED_DIM

    )


    model = model.to(

        DEVICE

    )


    # ============================================================
    # LOSS
    #
    # This already internally performs sigmoid.
    # Therefore:
    #
    # DO NOT perform sigmoid before this loss.
    # ============================================================

    criterion = (

        nn.BCEWithLogitsLoss()

    )


    # ============================================================
    # OPTIMIZER
    # ============================================================

    optimizer = (

        torch.optim.AdamW(

            model.parameters(),

            lr=LEARNING_RATE,

            weight_decay=WEIGHT_DECAY

        )

    )


    # ============================================================
    # LEARNING RATE SCHEDULER
    # ============================================================

    scheduler = (

        torch.optim.lr_scheduler.CosineAnnealingLR(

            optimizer,

            T_max=epochs

        )

    )


    # ============================================================
    # BEST LOSS
    # ============================================================

    best_validation_loss = float(

        "inf"

    )


    # ============================================================
    # EPOCH LOOP
    # ============================================================

    try:
        import matplotlib.pyplot
    except ImportError as error:
        raise ImportError("Install plotting support: python -m pip install matplotlib") from error
    from sklearn.metrics import average_precision_score
    try:
        import openpyxl
    except ImportError as error:
        raise ImportError("Install Excel export support: python -m pip install openpyxl") from error
    if epochs < 1:
        raise ValueError("epochs must be at least 1")
    test_dataframe = dataframe[dataframe["split"] == "test"].copy()
    if test_dataframe.empty:
        raise ValueError("An untouched, nonempty test split is required")

    for epoch in range(epochs):


        print()
        print("=" * 70)

        print(

            f"EPOCH {epoch + 1}/{epochs}"

        )

        print("=" * 70)


        model.train()


        running_loss = 0.0

        total_correct = 0

        total_images = 0


        # ========================================================
        # BATCH LOOP
        # ========================================================

        for batch_number, (

            images,

            labels

        ) in enumerate(

            train_loader

        ):


            images = images.to(

                DEVICE,

                non_blocking=True

            )


            labels = labels.to(

                DEVICE,

                non_blocking=True

            )


            # ====================================================
            # CLEAR OLD GRADIENTS
            # ====================================================

            optimizer.zero_grad(

                set_to_none=True

            )


            # ====================================================
            # FORWARD PASS
            # ====================================================

            logits, attention_weights = (

                model(

                    images

                )

            )


            # ====================================================
            # BINARY CROSS ENTROPY LOSS
            # ====================================================

            loss = criterion(

                logits,

                labels

            )


            # ====================================================
            # BACKPROPAGATION
            # ====================================================

            loss.backward()


            # ====================================================
            # GRADIENT CLIPPING
            # ====================================================

            torch.nn.utils.clip_grad_norm_(

                model.parameters(),

                max_norm=1.0

            )


            # ====================================================
            # UPDATE MODEL WEIGHTS
            # ====================================================

            optimizer.step()


            running_loss += (

                loss.item()

            )


            # ====================================================
            # CALCULATE TRAINING ACCURACY
            # ====================================================

            with torch.no_grad():


                probabilities = (

                    torch.sigmoid(

                        logits

                    )

                )


                predictions = probabilities >= 0.5
                targets = labels >= 0.5


                total_correct += (

                    predictions

                    ==

                    targets

                ).sum().item()


                total_images += labels.numel()


            # ====================================================
            # PRINT PROGRESS
            # ====================================================

            if (

                batch_number + 1

            ) % 10 == 0:


                print(

                    f"Batch "

                    f"{batch_number + 1}/"

                    f"{len(train_loader)} "

                    f"| Loss = "

                    f"{loss.item():.4f}"

                )


        # ========================================================
        # UPDATE LEARNING RATE
        # ========================================================

        scheduler.step()


        # ========================================================
        # TRAINING LOSS
        # ========================================================

        training_loss = (

            running_loss

            /

            max(

                len(train_loader),

                1

            )

        )


        # ========================================================
        # TRAINING ACCURACY
        # ========================================================

        training_accuracy = (

            100.0

            *

            total_correct

            /

            max(

                total_images,

                1

            )

        )


        # ========================================================
        # VALIDATION
        # ========================================================

        validation_loss, validation_accuracy = (

            validate(

                model,

                validation_loader,

                criterion

            )

        )


        # ========================================================
        # RESULTS
        # ========================================================

        print()

        print(

            f"Training Loss       : "

            f"{training_loss:.4f}"

        )


        print(

            f"Training Accuracy   : "

            f"{training_accuracy:.2f}%"

        )


        print(

            f"Validation Loss     : "

            f"{validation_loss:.4f}"

        )


        print(

            f"Validation Accuracy : "

            f"{validation_accuracy:.2f}%"

        )


        print(

            f"Learning Rate       : "

            f"{scheduler.get_last_lr()[0]:.8f}"

        )


        # ========================================================
        # SAVE BEST MODEL
        # ========================================================

        if (

            validation_loss

            <

            best_validation_loss

        ):


            best_validation_loss = (

                validation_loss

            )


            checkpoint = {

                "epoch":

                    epoch + 1,

                "model_state_dict":

                    model.state_dict(),

                "optimizer_state_dict":

                    optimizer.state_dict(),

                "validation_loss":

                    validation_loss,

                "validation_accuracy":

                    validation_accuracy,

                "diseases":

                    DISEASES

            }


            torch.save(

                checkpoint,

                MODEL_PATH

            )


            print()

            print(

                "Best model saved ->",

                MODEL_PATH

            )


    print()
    print("=" * 70)
    print("TRAINING COMPLETE")
    print("=" * 70)

    # Test is used once, after all epochs and validation checkpoint selection.
    checkpoint = torch.load(MODEL_PATH, map_location=DEVICE, weights_only=True)
    if checkpoint["diseases"] != DISEASES:
        raise ValueError("Checkpoint labels do not match test targets")
    model.load_state_dict(checkpoint["model_state_dict"])
    test_dataset = RetinaDataset(test_dataframe, image_directory, test_transform)
    test_loader = DataLoader(test_dataset, batch_size=1, shuffle=False, num_workers=0)
    evaluate_test_set(model, test_loader, BASE_DIRECTORY / "test_reports", MODEL_PATH)



# ================================================================
# PREDICT ONE RETINAL IMAGE
# ================================================================

def predict_image(

    image_path,

    model_path=MODEL_PATH

):


    print()
    print("=" * 70)
    print("RETINAL DISEASE PREDICTION")
    print("=" * 70)


    # ============================================================
    # CREATE MODEL
    # ============================================================

    model = RetinaModel(

        num_classes=NUM_CLASSES,

        embed_dim=EMBED_DIM

    )


    # ============================================================
    # LOAD TRAINED MODEL
    # ============================================================

    checkpoint = torch.load(

        model_path,

        map_location=DEVICE

    )


    prediction_labels = checkpoint.get("diseases")
    if not isinstance(prediction_labels, list) or len(prediction_labels) != NUM_CLASSES:
        raise ValueError("Checkpoint must contain its 14 disease labels")

    model.load_state_dict(

        checkpoint[

            "model_state_dict"

        ]

    )


    model = model.to(

        DEVICE

    )


    model.eval()


    # ============================================================
    # OPEN IMAGE
    # ============================================================

    image = Image.open(

        image_path

    ).convert(

        "RGB"

    )


    # ============================================================
    # PREPROCESS
    # ============================================================

    image_tensor = test_transform(

        image

    )


    # ============================================================
    # ADD BATCH DIMENSION
    #
    # [3,448,448]
    #
    # ->
    #
    # [1,3,448,448]
    # ============================================================

    image_tensor = image_tensor.unsqueeze(

        dim=0

    )


    image_tensor = image_tensor.to(

        DEVICE

    )


    # ============================================================
    # MODEL PREDICTION
    # ============================================================

    with torch.no_grad():


        logits, attention_weights = (

            model(

                image_tensor

            )

        )


        # ========================================================
        # SIGMOID
        # ========================================================

        probabilities = (

            torch.sigmoid(

                logits

            )

        )


    # ============================================================
    # CPU NUMPY
    # ============================================================

    probabilities = (

        probabilities[0]

        .cpu()

        .numpy()

    )


    # ============================================================
    # SELECT HIGHEST SCORING LABEL
    # ============================================================

    predicted_index = int(

        np.argmax(

            probabilities

        )

    )


    predicted_disease = (

        prediction_labels[

            predicted_index

        ]

    )


    confidence = float(

        probabilities[

            predicted_index

        ]

    )


    # ============================================================
    # MAIN RESULT
    # ============================================================

    print()

    print(

        "Predicted Disease :",

        predicted_disease

    )


    print(

        f"Confidence        : "

        f"{confidence * 100:.2f}%"

    )


    # ============================================================
    # PRINT ALL 14 DISEASE SCORES
    # ============================================================

    print()

    print(

        "ALL DISEASE SCORES"

    )

    print("-" * 70)


    sorted_indices = (

        np.argsort(

            probabilities

        )[::-1]

    )


    for index in sorted_indices:


        print(

            f"{prediction_labels[index]:48s}"

            f"{probabilities[index] * 100:7.2f}%"

        )


    # ============================================================
    # PATCH ATTENTION
    # ============================================================

    attention = (

        attention_weights[

            0,

            0

        ]

        .detach()

        .cpu()

        .numpy()

    )


    print()

    print(

        "LOCAL PATCH ATTENTION"

    )

    print("-" * 70)


    for index, value in enumerate(

        attention

    ):


        print(

            f"Patch {index + 1}: "

            f"{value:.4f}"

        )


    return {

        "disease":

            predicted_disease,

        "confidence":

            confidence,

        "probabilities":

            probabilities,

        "attention":

            attention

    }


# ================================================================
# TEST MODEL ARCHITECTURE
# ================================================================

def test_model():


    print()
    print("=" * 70)
    print("MODEL ARCHITECTURE TEST")
    print("=" * 70)


    model = RetinaModel(

        num_classes=NUM_CLASSES,

        embed_dim=EMBED_DIM

    )


    model = model.to(

        DEVICE

    )


    model.eval()


    # ============================================================
    # FAKE FUNDUS IMAGE
    # ============================================================

    dummy_image = torch.randn(

        1,

        3,

        IMAGE_SIZE,

        IMAGE_SIZE,

        device=DEVICE

    )


    with torch.no_grad():


        # ========================================================
        # GLOBAL BRANCH
        # ========================================================

        global_features = (

            model.global_encoder(

                dummy_image

            )

        )


        print(

            "Global features :",

            global_features.shape

        )


        # ========================================================
        # PATCH EXTRACTION
        # ========================================================

        patches = extract_patches(

            dummy_image

        )


        print(

            "Patches         :",

            patches.shape

        )


        # ========================================================
        # LOCAL FEATURES
        # ========================================================

        local_features = (

            model.local_encoder(

                patches

            )

        )


        print(

            "Local features  :",

            local_features.shape

        )


        # ========================================================
        # COMPLETE MODEL
        # ========================================================

        logits, attention = (

            model(

                dummy_image

            )

        )


        print(

            "Output logits   :",

            logits.shape

        )


        print(

            "Attention       :",

            attention.shape

        )


    print()

    print("Expected output:")

    print(

        "Global features : [1, 768]"

    )

    print(

        "Patches         : [1, 9, 3, 224, 224]"

    )

    print(

        "Local features  : [1, 9, 768]"

    )

    print(

        "Output logits   : [1, 14]"

    )

    print(

        "Attention       : [1, 1, 9]"

    )


# ================================================================
# MAIN FUNCTION
# ================================================================

def main():


    # ============================================================
    # SET RANDOM SEED
    # ============================================================

    set_seed(

        SEED

    )


    # ============================================================
    # ARGUMENT PARSER
    # ============================================================

    parser = argparse.ArgumentParser(

        description=(

            "14-Class Retinal Disease "

            "Classification Model"

        )

    )


    # ============================================================
    # MODE
    # ============================================================

    parser.add_argument(

        "--mode",

        type=str,

        required=True,

        choices=[

            "train",

            "predict",

            "test"

        ]

    )


    # ============================================================
    # CSV
    # ============================================================

    parser.add_argument(

        "--csv",

        type=str,

        default=str(DEFAULT_CSV)

    )


    # ============================================================
    # IMAGE DIRECTORY
    # ============================================================

    parser.add_argument(

        "--image_dir",

        type=str,

        default=None,
        help="Optional image root; defaults to the CSV folder"

    )


    # ============================================================
    # PREDICTION IMAGE
    # ============================================================

    parser.add_argument(

        "--image",

        type=str,

        default=None

    )


    # ============================================================
    # MODEL PATH
    # ============================================================

    parser.add_argument(

        "--model",

        type=str,

        default=MODEL_PATH

    )


    # ============================================================
    # EPOCHS
    # ============================================================

    parser.add_argument(

        "--epochs",

        type=int,

        default=EPOCHS

    )


    # ============================================================
    # BATCH SIZE
    # ============================================================

    parser.add_argument(

        "--batch_size",

        type=int,

        default=BATCH_SIZE

    )


    args = parser.parse_args()


    # ============================================================
    # TRAIN
    # ============================================================

    if args.mode == "train":


        train_model(

            csv_file=args.csv,

            image_directory=args.image_dir,

            epochs=args.epochs,

            batch_size=args.batch_size

        )


    # ============================================================
    # PREDICT
    # ============================================================

    elif args.mode == "predict":


        if args.image is None:


            raise ValueError(

                "For prediction provide an image:\n\n"

                "python retina_model.py "

                "--mode predict "

                "--image test.jpg"

            )


        predict_image(

            image_path=args.image,

            model_path=args.model

        )


    # ============================================================
    # TEST
    # ============================================================

    elif args.mode == "test":


        test_model()


# ================================================================
# PROGRAM ENTRY POINT
# ================================================================

if __name__ == "__main__":

    main()
