import csv
import json
from pathlib import Path

import pytest
from PIL import Image

from retina_training.prepare_dataset import prepare


LABELS = json.loads(Path("retina_training/labels.json").read_text())


def source(tmp_path, columns=True):
    Image.new("RGB", (32, 32), (50, 60, 70)).save(tmp_path / "1.jpg")
    csv_path = tmp_path / "mapped.csv"
    fields = ["image_path", "patient_id", "dataset", "split", *(LABELS if columns else [])]
    with csv_path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerow({"image_path": "1.jpg", "patient_id": "p1", "dataset": "RFMiD", "split": "train",
                         **({label: "?" for label in LABELS} if columns else {})})
    return csv_path


def test_preparation_resolves_dataset_paths(tmp_path):
    output = tmp_path / "manifest.csv"
    result = prepare(source(tmp_path), tmp_path, output, LABELS, {})
    assert result["images"] == 1
    assert result["splits"]["train"] == 1
    assert output.is_file()
    with pytest.raises(ValueError, match="already exists"):
        prepare(tmp_path / "mapped.csv", tmp_path, output, LABELS, {})


def test_raw_csv_is_not_silently_mapped(tmp_path):
    with pytest.raises(ValueError, match="14 exact"):
        prepare(source(tmp_path, False), tmp_path, tmp_path / "manifest.csv", LABELS, {})


def test_existing_pending_file_is_preserved(tmp_path):
    pending = tmp_path / "manifest.csv.pending"
    pending.write_text("existing user file")
    with pytest.raises(FileExistsError):
        prepare(source(tmp_path), tmp_path, tmp_path / "manifest.csv", LABELS, {})
    assert pending.read_text() == "existing user file"


def test_patient_ids_optional_only_when_explicit(tmp_path):
    mapped = source(tmp_path)
    text = mapped.read_text().replace(",p1,", ",,")
    mapped.write_text(text)
    output = tmp_path / "manifest.csv"
    with pytest.raises(ValueError, match="Patient ID missing"):
        prepare(mapped, tmp_path, output, LABELS, {})
    result = prepare(mapped, tmp_path, output, LABELS, {}, allow_image_groups=True)
    assert result["patient_separation_verified"] is False
    with output.open() as stream:
        row = next(csv.DictReader(stream))
    assert row["patient_id"] == ""
    assert row["grouping_scope"] == "image"


def test_deduplicate_keeps_test_and_rejects_conflicts(tmp_path):
    mapped = source(tmp_path)
    with mapped.open() as stream:
        row = next(csv.DictReader(stream))
    with mapped.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerows([row, {**row, "split": "test"}])
    output = tmp_path / "manifest.csv"
    result = prepare(mapped, tmp_path, output, LABELS, {}, deduplicate=True)
    assert result["splits"]["test"] == 1
    assert result["splits"]["train"] == 0
    assert len(result["duplicate_rows_excluded"]) == 1
    with mapped.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerows([row, {**row, "split": "test", LABELS[0]: "1"}])
    with pytest.raises(ValueError, match="conflicting"):
        prepare(mapped, tmp_path, tmp_path / "other.csv", LABELS, {}, deduplicate=True)
