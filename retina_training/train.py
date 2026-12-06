"""python -m retina_training.train mae|classifier --manifest ... --output ..."""
import argparse
import json
import random
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from .data import RetinaDataset, read_manifest
from .model import MaskedAutoencoder, RetinaClassifier, masked_loss


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["mae", "classifier"])
    parser.add_argument("--manifest", default=str(Path(__file__).resolve().parents[1] / "Dataset" / "training_manifest.csv"))
    parser.add_argument("--config", default=str(Path(__file__).with_name("config.json")))
    parser.add_argument("--labels", default=str(Path(__file__).with_name("labels.json")))
    parser.add_argument("--output", required=True)
    parser.add_argument("--encoder", help="MAE checkpoint used to initialize classifier")
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1 or args.lr <= 0:
        parser.error("epochs, batch-size and lr must be positive")
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    config = json.loads(Path(args.config).read_text())
    labels = json.loads(Path(args.labels).read_text())
    if len(labels) != 14 or len(set(labels)) != 14:
        raise ValueError("Exactly 14 unique labels required")
    if not Path(args.manifest).is_file():
        parser.error(f"Training manifest not found: {args.manifest}. Run prepare-dataset.cmd with your mapped labels CSV first.")
    rows = read_manifest(args.manifest, labels)
    patient_separation_verified = all(row["patient_id"] for row in rows)
    if not patient_separation_verified:
        print("Using supplied image-level splits. Patient-level separation is unverified.", flush=True)
    local_config = config if args.stage == "classifier" else None
    train_set = RetinaDataset(rows, "train", config["image_size"], augment=True, local_config=local_config)
    val_set = RetinaDataset(rows, "val", config["image_size"], local_config=local_config)
    model = MaskedAutoencoder(config) if args.stage == "mae" else RetinaClassifier(config)
    if args.encoder:
        checkpoint = torch.load(args.encoder, map_location="cpu", weights_only=True)
        if checkpoint["stage"] != "mae" or checkpoint["config"] != config:
            raise ValueError("Encoder checkpoint must be MAE with matching configuration")
        model.encoder.load_state_dict(checkpoint["encoder"])
    model.to(args.device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=.05)
    targets = torch.tensor([row["target"] for row in train_set.rows])
    positive = (targets == 1).sum(0)
    negative = (targets == 0).sum(0)
    if args.stage == "classifier" and ((positive == 0) | (negative == 0)).any():
        missing = [labels[i] for i in range(14) if positive[i] == 0 or negative[i] == 0]
        raise ValueError(f"Training requires known positive and negative examples for: {missing}")
    weight = (negative / positive.clamp(min=1)).float().clamp(.1, 20).to(args.device)
    loaders = {
        "train": DataLoader(train_set, batch_size=args.batch_size, shuffle=True),
        "val": DataLoader(val_set, batch_size=args.batch_size),
    }
    output = Path(args.output)
    if output.exists():
        raise ValueError("Output already exists; use a new checkpoint path")
    output.parent.mkdir(parents=True, exist_ok=True)
    best = float("inf")
    history = []
    for epoch in range(args.epochs):
        losses = {}
        for split, loader in loaders.items():
            model.train(split == "train")
            total, count = 0., 0
            for images, targets in loader:
                images, targets = images.to(args.device), targets.to(args.device)
                if args.stage == "classifier" and not (targets >= 0).any():
                    continue
                with torch.set_grad_enabled(split == "train"):
                    loss = model(images) if args.stage == "mae" else masked_loss(model(images), targets, weight)
                    if not torch.isfinite(loss):
                        raise ValueError("Non-finite training loss")
                    if split == "train":
                        optimizer.zero_grad()
                        loss.backward()
                        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
                        optimizer.step()
                total += loss.item() * len(images)
                count += len(images)
            if not count:
                raise ValueError(f"No usable samples in {split}")
            losses[split] = total / count
        history.append({"epoch": epoch + 1, **losses})
        print(json.dumps(history[-1]), flush=True)
        if losses["val"] < best:
            best = losses["val"]
            torch.save({"stage": args.stage, "config": config, "labels": labels,
                        "model": model.state_dict(), "encoder": model.encoder.state_dict(),
                        "epoch": epoch + 1, "validation_loss": best, "seed": args.seed,
                        "patient_separation_verified": patient_separation_verified,
                        "preprocessing": "rgb-dark-border-crop-pad-imagenet-v1"}, output)
    output.with_suffix(".history.json").write_text(json.dumps(history, indent=2))


if __name__ == "__main__":
    main()
