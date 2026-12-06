"""Create a reviewable mapped CSV from the locally extracted RFMiD annotations."""
import argparse
import csv
import json
import zipfile
from pathlib import Path


def map_row(row, mapping):
    result = {}
    for label, columns in mapping.items():
        if columns is None:
            result[label] = "?"
            continue
        values = [row.get(column, "").strip() for column in columns]
        if any(value not in {"0", "1"} for value in values):
            raise ValueError(f"Invalid or missing annotation for {label}")
        result[label] = "1" if "1" in values else "0"
    return result


def extract_archives(root):
    """Extract the supplied flat split archives without overwriting existing files."""
    base = root / "7505822/RFMiD2_0"
    for name in ["Validation_set", "Test_set"]:
        target = (base / name).resolve()
        with zipfile.ZipFile(base / (name + ".zip")) as archive:
            for entry in archive.infolist():
                destination = (target / entry.filename).resolve()
                if not destination.is_relative_to(target):
                    raise ValueError("Unsafe archive path")
                if entry.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                    continue
                if destination.exists():
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as source, destination.open("xb") as output:
                    while chunk := source.read(1024 * 1024):
                        output.write(chunk)


def build(root, output):
    base = Path(__file__).resolve().parent
    labels = json.loads((base / "labels.json").read_text())
    mapping = json.loads((base / "rfmid_mapping.json").read_text())
    if set(mapping) != set(labels):
        raise ValueError("Mapping keys must match configured labels")
    records, missing_images, unmatched, sources = [], [], {}, []
    splits = [("train", "Training_set", "Training"),
              ("val", "Validation_set", "Validation"),
              ("test", "Test_set", "Testing")]
    for split, folder_name, csv_name in splits:
        folder = root / "7505822/RFMiD2_0" / folder_name
        source = folder / f"RFMiD_2_{csv_name}_labels.csv"
        sources.append(str(source))
        with source.open(encoding="utf-8-sig", errors="replace", newline="") as stream:
            rows = list(csv.DictReader(stream))
        matched = set()
        for row in rows:
            path = folder / f"{row['ID']}.jpg"
            if not path.is_file():
                missing_images.append({"split": split, "image_id": row["ID"], "expected_path": str(path)})
                continue
            matched.add(row["ID"])
            records.append({"image_path": path.relative_to(root).as_posix(),
                            "image_id": row["ID"], "patient_id": "", "dataset": "RFMiD",
                            "split": split, **map_row(row, mapping)})
        unmatched[split] = sorted({path.stem for path in folder.glob("*.jpg")} - matched)
    unsupported = [label for label in labels if mapping[label] is None]
    report = {"sources": sources, "mapped_csv": str(output), "images": len(records),
              "splits": {split: sum(row["split"] == split for row in records) for split in ["train", "val", "test"]},
              "supported_labels": [label for label in labels if mapping[label] is not None],
              "unsupported_labels": unsupported,
              "positive_counts": {label: sum(row[label] == "1" for row in records) for label in labels},
              "train_positive_counts": {label: sum(row["split"] == "train" and row[label] == "1" for row in records) for label in labels},
              "training_ready": False, "missing_images": missing_images,
              "unmatched_image_ids": unmatched,
              "blockers": ["Patient IDs are absent from the source; supply verified patient/group IDs."],
              "notes": ["Targets retain source meanings and the order in labels.json.",
                        "No training started; do not replace unknown labels with zero."]}
    if unsupported:
        report["blockers"].append("Unsupported labels: " + ", ".join(unsupported))
    no_positive = [label for label in labels if report["train_positive_counts"][label] == 0]
    if no_positive:
        report["blockers"].append("No positive examples for: " + ", ".join(no_positive))
    report_path = output.with_suffix(".report.json")
    if output.exists() or report_path.exists():
        raise ValueError("Output exists; choose a new --output filename")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["image_path", "image_id", "patient_id", "dataset", "split", *labels])
        writer.writeheader()
        writer.writerows(records)
    with report_path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output")
    parser.add_argument("--extract", action="store_true", help="Extract supplied test/validation archives without overwriting")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / "Dataset"
    if args.extract:
        extract_archives(root)
    output = Path(args.output).resolve() if args.output else root / "mapped_labels_all_splits.csv"
    print(json.dumps(build(root, output), indent=2))


if __name__ == "__main__":
    main()
