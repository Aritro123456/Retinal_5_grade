import csv
import hashlib
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from torch.utils.data import Dataset


def crop_retina(image):
    image = ImageOps.exif_transpose(image).convert("RGB")
    pixels = np.asarray(image)
    ys, xs = np.where(pixels.max(axis=2) > 10)
    if len(xs):
        image = image.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    return image


def preprocess(image, size):
    """Crop dark exterior borders, preserve aspect ratio, normalize RGB."""
    image = crop_retina(image)
    image = ImageOps.pad(image, (size, size), method=Image.Resampling.BICUBIC)
    tensor = torch.from_numpy(np.asarray(image).copy()).permute(2, 0, 1).float() / 255
    return (tensor - torch.tensor([.485, .456, .406])[:, None, None]) / torch.tensor([.229, .224, .225])[:, None, None]


def preprocess_views(image, config):
    """Global view plus local crops extracted BEFORE original resolution is resized."""
    image = crop_retina(image)
    grid, overlap = config["local_grid"], config["local_overlap"]
    if grid < 1 or not 0 <= overlap < 1:
        raise ValueError("Invalid local patch configuration")
    width, height = image.size
    views = [preprocess(image, config["image_size"])]
    for y in range(grid):
        for x in range(grid):
            box = (max(0, int((x - overlap / 2) * width / grid)),
                   max(0, int((y - overlap / 2) * height / grid)),
                   min(width, int((x + 1 + overlap / 2) * width / grid)),
                   min(height, int((y + 1 + overlap / 2) * height / grid)))
            views.append(preprocess(image.crop(box), config["image_size"]))
    return torch.stack(views)


def read_manifest(path, labels):
    """Validate supplied splits; image-level grouping must be explicitly declared."""
    path = Path(path)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"image_path", "patient_id", "dataset", "split", *labels}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Manifest must contain metadata and all 14 exact label names")
        rows = list(reader)
    if not rows:
        raise ValueError("Manifest is empty")
    patients, hashes = {}, {}
    for row in rows:
        split = row["split"]
        if split not in {"train", "val", "test"} or not row["dataset"]:
            raise ValueError("Every row needs dataset and train/val/test split")
        if row["patient_id"]:
            patient = (row["dataset"], row["patient_id"])
            if patient in patients and patients[patient] != split:
                raise ValueError("Patient leakage across splits")
            patients[patient] = split
        elif row.get("grouping_scope") != "image":
            raise ValueError("Patient ID missing; explicitly enable image-level grouping during preparation")
        image_path = (path.parent / row["image_path"]).resolve()
        digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
        if digest in hashes:
            raise ValueError("Duplicate image bytes in manifest; deduplicate before training")
        hashes[digest] = split
        values = [row[label].strip() for label in labels]
        if any(value not in {"0", "1", "", "?"} for value in values):
            raise ValueError("Labels must be 0, 1, blank or ?")
        row["path"] = image_path
        row["target"] = [float(value) if value in {"0", "1"} else -1.0 for value in values]
    return rows


class RetinaDataset(Dataset):
    def __init__(self, rows, split, size, augment=False, local_config=None):
        self.rows = [row for row in rows if row["split"] == split]
        self.size, self.augment = size, augment
        self.local_config = local_config
        if not self.rows:
            raise ValueError(f"No images in {split} split")

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        with Image.open(row["path"]) as image:
            image = image.convert("RGB")
            if self.augment and torch.rand(()) < .5:
                image = ImageOps.mirror(image)
            tensor = preprocess_views(image, self.local_config) if self.local_config else preprocess(image, self.size)
        return tensor, torch.tensor(row["target"])
