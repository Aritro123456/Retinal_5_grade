"""Connect mapped annotations to Dataset images without inventing disease labels."""
import argparse
import csv
import json
import hashlib
import os
from pathlib import Path

from .data import read_manifest


def prepare(mapped_csv, root, output, labels, folders, allow_image_groups=False, deduplicate=False):
    with Path(mapped_csv).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"dataset", "patient_id", "split", *labels}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Mapped CSV needs dataset, patient_id, split and all 14 exact label columns. Raw RFMiD abbreviations are not a mapped CSV.")
        rows = list(reader)
    if not rows:
        raise ValueError("Mapped CSV is empty")
    records = []
    for row in rows:
        if row.get("image_path", "").strip():
            path = Path(row["image_path"])
            path = path if path.is_absolute() else root / path
        else:
            folder = folders.get(row["dataset"], {}).get(row["split"])
            if not folder:
                raise ValueError("Unknown dataset/split; supply image_path relative to Dataset")
            name = row.get("image_name", "").strip()
            if not name:
                identifier = row.get("ID", "").strip()
                if not identifier:
                    raise ValueError("Each row needs image_path, image_name or ID")
                name = f"IDRiD_{int(identifier):03d}.jpg" if row["dataset"] == "IDRiD" else f"{identifier}.jpg"
            path = root / folder / name
        path = path.resolve()
        if not path.is_file():
            raise ValueError(f"Image not found: {path}. Extract its archive into the configured folder first.")
        records.append({"image_path": os.path.relpath(path, output.parent),
                        "grouping_scope": "patient" if row["patient_id"] else "image" if allow_image_groups else "patient",
                        **{key: row[key] for key in ["patient_id", "dataset", "split", *labels]}})
    excluded = []
    if deduplicate:
        unique = {}
        priority = {"train": 0, "val": 1, "test": 2}
        for record in records:
            digest = hashlib.sha256((output.parent / record["image_path"]).read_bytes()).hexdigest()
            if digest in unique:
                previous = unique[digest]
                if any(previous[label] != record[label] for label in labels):
                    raise ValueError("Duplicate image has conflicting labels; resolve annotations first")
                if priority.get(record["split"], -1) > priority.get(previous["split"], -1):
                    excluded.append(previous["image_path"])
                    unique[digest] = record
                else:
                    excluded.append(record["image_path"])
            else:
                unique[digest] = record
        records = list(unique.values())
    # Validate before publishing; never overwrite an existing training manifest.
    if output.exists():
        raise ValueError("Training manifest already exists; choose a new --output path")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".pending")
    created = False
    try:
        with temporary.open("x", encoding="utf-8", newline="") as stream:
            created = True
            writer = csv.DictWriter(stream, fieldnames=["image_path", "patient_id", "dataset", "split", "grouping_scope", *labels])
            writer.writeheader()
            writer.writerows(records)
        checked = read_manifest(temporary, labels)
        temporary.rename(output)
    finally:
        if created and temporary.exists():
            temporary.unlink()
    return {"manifest": str(output), "images": len(checked),
            "patient_separation_verified": all(row["patient_id"] for row in checked),
            "duplicate_rows_excluded": excluded,
            "splits": {split: sum(row["split"] == split for row in checked) for split in ["train", "val", "test"]},
            "train_positive_counts": {label: sum(row["split"] == "train" and row["target"][i] == 1 for row in checked) for i, label in enumerate(labels)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapped-csv")
    parser.add_argument("--output")
    parser.add_argument("--inspect", action="store_true", help="Inventory only; do not prepare or train")
    parser.add_argument("--allow-image-groups", action="store_true", help="Keep supplied splits without requiring patient IDs; patient separation stays unverified")
    parser.add_argument("--deduplicate", action="store_true", help="Exclude exact duplicate rows; keep test before val before train, reject conflicting labels")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    config = json.loads((base / "dataset_sources.json").read_text())
    root = (base / config["dataset_root"]).resolve()
    if args.inspect:
        files = list(root.rglob("*"))
        print(json.dumps({"dataset_root": str(root), "extracted_images": sum(path.suffix.lower() in {".jpg", ".jpeg", ".png"} for path in files),
                          "csv_files": [str(path.relative_to(root)) for path in files if path.suffix.lower() == ".csv"],
                          "archives": [str(path.relative_to(root)) for path in files if path.suffix.lower() == ".zip"]}, indent=2))
        return
    mapped = Path(args.mapped_csv).resolve() if args.mapped_csv else root / config["mapped_csv"]
    if not mapped.is_file():
        parser.error(f"Mapped labels CSV not found: {mapped}. Supply --mapped-csv PATH; raw source CSVs are not automatically relabelled.")
    output = Path(args.output).resolve() if args.output else root / config["manifest"]
    labels = json.loads((base / "labels.json").read_text())
    print(json.dumps(prepare(mapped, root, output, labels, config["image_folders"], args.allow_image_groups, args.deduplicate), indent=2))


if __name__ == "__main__":
    main()
