import argparse
import json

import torch
from PIL import Image

from .data import preprocess_views
from .model import RetinaClassifier


def load_model(path, device="cpu"):
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if checkpoint.get("stage") != "classifier" or checkpoint.get("preprocessing") != "rgb-dark-border-crop-pad-imagenet-v1":
        raise ValueError("Unsupported retinal classification checkpoint")
    labels = checkpoint["labels"]
    if len(labels) != 14 or len(set(labels)) != 14:
        raise ValueError("Invalid checkpoint labels")
    model = RetinaClassifier(checkpoint["config"]).to(device)
    model.load_state_dict(checkpoint["model"], strict=True)
    model.eval()
    return model, checkpoint


@torch.inference_mode()
def predict_image(model, checkpoint, image):
    device = next(model.parameters()).device
    tensor = preprocess_views(image, checkpoint["config"]).unsqueeze(0).to(device)
    scores = model(tensor).sigmoid()[0].cpu()
    if not torch.isfinite(scores).all():
        raise ValueError("Invalid prediction output")
    best = int(scores.argmax())
    return {"disease": checkpoint["labels"][best], "scoreType": "uncalibrated-sigmoid",
            "scores": [{"label": label, "score": float(score)} for label, score in zip(checkpoint["labels"], scores)]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    model, checkpoint = load_model(args.checkpoint)
    with Image.open(args.image) as image:
        result = predict_image(model, checkpoint, image)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
