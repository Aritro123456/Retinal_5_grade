import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import average_precision_score, precision_recall_fscore_support, roc_auc_score
from torch.utils.data import DataLoader

from .data import RetinaDataset, read_manifest
from .predict import load_model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output)
    if output.exists():
        raise ValueError("Report already exists; choose a new path")
    model, checkpoint = load_model(args.checkpoint)
    labels = checkpoint["labels"]
    dataset = RetinaDataset(read_manifest(args.manifest, labels), "test", checkpoint["config"]["image_size"], local_config=checkpoint["config"])
    truth, predictions = [], []
    elapsed = 0.
    with torch.inference_mode():
        for images, targets in DataLoader(dataset, batch_size=1):
            start = time.perf_counter()
            predictions.append(model(images).sigmoid().numpy())
            elapsed += time.perf_counter() - start
            truth.append(targets.numpy())
    truth, scores = np.concatenate(truth), np.concatenate(predictions)
    report = {"threshold": .5, "per_label": {}, "images": len(dataset),
              "test_patient_ids_available": all(row["patient_id"] for row in dataset.rows),
              "training_patient_separation_verified": checkpoint.get("patient_separation_verified", False),
              "model_seconds_per_image": elapsed / len(dataset)}
    f1_values = []
    for i, label in enumerate(labels):
        valid = truth[:, i] >= 0
        actual, score = truth[valid, i], scores[valid, i]
        if not len(actual):
            report["per_label"][label] = {"known_samples": 0}
            continue
        predicted = score >= .5
        precision, recall, f1, _ = precision_recall_fscore_support(actual, predicted, average="binary", zero_division=0)
        negatives = actual == 0
        both = len(np.unique(actual)) == 2
        report["per_label"][label] = {
            "known_samples": int(valid.sum()), "precision": float(precision),
            "recall": float(recall), "f1": float(f1),
            "specificity": float((~predicted[negatives]).mean()) if negatives.any() else None,
            "pr_auc": float(average_precision_score(actual, score)) if both else None,
            "roc_auc": float(roc_auc_score(actual, score)) if both else None}
        f1_values.append(float(f1))
    valid = truth >= 0
    report["macro_f1"] = float(np.mean(f1_values)) if f1_values else None
    report["micro_f1"] = float(precision_recall_fscore_support(truth[valid], (scores >= .5)[valid], average="binary", zero_division=0)[2]) if valid.any() else None
    # Only fully annotated rows can fairly assess highest-label selection.
    complete = valid.all(1) & (truth == 1).any(1)
    report["top1_evaluable_images"] = int(complete.sum())
    report["top1_hit_rate"] = float((truth[complete, :][np.arange(complete.sum()), scores[complete].argmax(1)] == 1).mean()) if complete.any() else None
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
