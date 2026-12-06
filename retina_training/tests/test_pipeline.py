import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest
import torch
from PIL import Image

from retina_training.data import preprocess, read_manifest
from retina_training.model import MaskedAutoencoder, RetinaClassifier, masked_loss
from retina_training.predict import load_model, predict_image


CONFIG = dict(image_size=32, patch_size=8, dim=24, depth=1, heads=4,
              local_grid=2, local_overlap=.15, mask_ratio=.75)
LABELS = json.loads(Path("retina_training/labels.json").read_text())


def test_model_forward_and_backward():
    torch.set_num_threads(1)
    image = torch.randn(2, 3, 32, 32)
    mae = MaskedAutoencoder(CONFIG)
    loss = mae(image)
    loss.backward()
    assert torch.isfinite(loss)
    classifier = RetinaClassifier(CONFIG)
    classifier.encoder.load_state_dict(mae.encoder.state_dict())
    logits = classifier(image)
    assert logits.shape == (2, 14)
    targets = torch.zeros_like(logits)
    targets[:, 0] = 1
    targets[:, 1] = -1
    loss = masked_loss(logits, targets)
    loss.backward()
    assert classifier.attention.in_proj_weight.grad is not None
    assert classifier.encoder.patch.weight.grad is not None


def test_unknown_labels_do_not_contribute():
    logits = torch.tensor([[1., 2.]], requires_grad=True)
    masked_loss(logits, torch.tensor([[1., -1.]])).backward()
    assert logits.grad[0, 1] == 0
    assert masked_loss(logits, torch.full_like(logits, -1.)).item() == 0


def test_preprocessing_and_checkpoint(tmp_path):
    image = Image.new("RGB", (60, 40), (120, 40, 20))
    assert preprocess(image, 32).shape == (3, 32, 32)
    model = RetinaClassifier(CONFIG)
    path = tmp_path / "model.pt"
    torch.save(dict(stage="classifier", config=CONFIG, labels=LABELS,
                    model=model.state_dict(), preprocessing="rgb-dark-border-crop-pad-imagenet-v1"), path)
    loaded, checkpoint = load_model(path)
    result = predict_image(loaded, checkpoint, image)
    assert result["disease"] in LABELS
    assert len(result["scores"]) == 14
    assert all(0 <= item["score"] <= 1 for item in result["scores"])


def manifest(tmp_path, same_patient=False, duplicate=False, bad=False):
    for i in range(2):
        Image.new("RGB", (32, 32), (10 + (0 if duplicate else i), 20, 30)).save(tmp_path / f"{i}.png")
    path = tmp_path / "manifest.csv"
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["image_path", "patient_id", "dataset", "split", *LABELS])
        writer.writeheader()
        for i, split in enumerate(["train", "val"]):
            writer.writerow({"image_path": f"{i}.png", "patient_id": "same" if same_patient else str(i),
                             "dataset": "test", "split": split, **{label: ("bad" if bad else "?") for label in LABELS}})
    return path


def test_manifest_unknowns(tmp_path):
    rows = read_manifest(manifest(tmp_path), LABELS)
    assert rows[0]["target"] == [-1.] * 14


@pytest.mark.parametrize("kwargs", [{"same_patient": True}, {"duplicate": True}, {"bad": True}])
def test_manifest_rejects_leakage_and_bad_labels(tmp_path, kwargs):
    with pytest.raises(ValueError):
        read_manifest(manifest(tmp_path, **kwargs), LABELS)


def test_training_and_evaluation_cli(tmp_path):
    config = tmp_path / "config.json"
    config.write_text(json.dumps(CONFIG))
    path = tmp_path / "manifest.csv"
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["image_path", "patient_id", "dataset", "split", *LABELS])
        writer.writeheader()
        for i, split in enumerate(["train", "train", "val", "val", "test", "test"]):
            Image.new("RGB", (40, 32), (50 + i * 10, 70, 90)).save(tmp_path / f"{i}.png")
            writer.writerow({"image_path": f"{i}.png", "patient_id": str(i), "dataset": "synthetic",
                             "split": split, **{label: i % 2 for label in LABELS}})
    mae, classifier, report = (tmp_path / name for name in ["mae.pt", "classifier.pt", "report.json"])
    for stage, output, extra in [("mae", mae, []), ("classifier", classifier, ["--encoder", str(mae)])]:
        subprocess.run([sys.executable, "-m", "retina_training.train", stage,
                        "--manifest", str(path), "--config", str(config), "--output", str(output),
                        "--epochs", "1", "--batch-size", "2", *extra], check=True, timeout=120)
    subprocess.run([sys.executable, "-m", "retina_training.evaluate", "--manifest", str(path),
                    "--checkpoint", str(classifier), "--output", str(report)], check=True, timeout=120)
    result = json.loads(report.read_text())
    assert len(result["per_label"]) == 14
    assert result["images"] == 2
