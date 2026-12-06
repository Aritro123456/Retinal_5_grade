"""Five-grade diabetic retinopathy inference for the APTOS ResNet50 checkpoint."""
import hashlib
import os
import threading
from pathlib import Path


class AptosGrader:
    def __init__(self):
        self.model = None
        self.version = None
        self.transform = None
        self.lock = threading.Lock()

    def load(self):
        path = os.getenv("APTOS_DR_CHECKPOINT")
        if not path:
            return

        import torch
        from torch import nn
        from torchvision import transforms
        from torchvision.models import resnet50

        model = resnet50(weights=None)
        model.fc = nn.Sequential(
            nn.Linear(2048, 1024), nn.ReLU(), nn.BatchNorm1d(1024), nn.Dropout(0.5),
            nn.Linear(1024, 512), nn.ReLU(), nn.BatchNorm1d(512), nn.Dropout(0.3),
            nn.Linear(512, 5),
        )
        checkpoint = Path(path)
        with checkpoint.open("rb") as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
            stream.seek(0)
            model.load_state_dict(torch.load(stream, map_location="cpu", weights_only=True), strict=True)
        model.eval()
        self.transform = transforms.Compose([
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ])
        self.version = "ResNet50-APTOS-DR-sha256:" + digest.hexdigest()
        self.model = model

    def predict(self, image):
        import torch

        tensor = self.transform(image).unsqueeze(0)
        with self.lock, torch.inference_mode():
            logits = self.model(tensor)
        if logits.shape != (1, 5) or not torch.isfinite(logits).all():
            raise ValueError("Invalid diabetic retinopathy grading output")
        return {"grade": int(logits.argmax(dim=1).item())}
