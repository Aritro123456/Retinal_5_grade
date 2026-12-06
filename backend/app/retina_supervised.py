"""Optional separate classifier endpoint; existing RetiZero remains unchanged."""
import hashlib
import logging
import os
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .retizero import MAX_BYTES, decode_image

logger = logging.getLogger(__name__)
router = APIRouter()


class SupervisedRetina:
    def __init__(self):
        self.model = self.checkpoint = self.version = None
        self.lock = threading.Lock()

    def load(self):
        path = os.getenv("RETINA_CLASSIFIER_CHECKPOINT")
        if not path:
            return
        # Separate modern torch environment required; never download weights automatically.
        from retina_training.predict import load_model
        model, checkpoint = load_model(path)
        digest = hashlib.sha256()
        with Path(path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        self.version = "Model_Retina-sha256:" + digest.hexdigest()
        self.model, self.checkpoint = model, checkpoint

    def predict(self, image):
        from retina_training.predict import predict_image
        with self.lock:
            return predict_image(self.model, self.checkpoint, image)


@router.get("/retina/health")
def health(request: Request):
    model = request.app.state.retina_supervised
    return {"status": "ok", "model_ready": model.model is not None, "model_version": model.version}


@router.post("/predict/retina")
async def predict(request: Request):
    model = request.app.state.retina_supervised
    result = await predict_from_request(request, model)
    return {"disease": result["disease"], "model_version": model.version}


@router.get("/dr/health")
def dr_health(request: Request):
    model = request.app.state.dr_grader
    return {"status": "ok", "model_ready": model.model is not None, "model_version": model.version}


@router.post("/predict/dr")
async def predict_dr(request: Request):
    model = request.app.state.dr_grader
    result = await predict_from_request(request, model)
    return {**result, "model_version": model.version}


async def predict_from_request(request: Request, model):
    if request.headers.get("content-type", "").split(";")[0].lower() not in {"image/jpeg", "image/png"}:
        raise HTTPException(415, "Send JPEG or PNG bytes")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Image exceeds 10 MB")
        data.extend(chunk)
    try:
        image = await run_in_threadpool(decode_image, bytes(data))
    except ValueError:
        raise HTTPException(422, "Invalid image") from None
    try:
        if model.model is None:
            raise HTTPException(503, "Retinal classifier is not configured")
        return await run_in_threadpool(model.predict, image)
    except HTTPException:
        raise
    except Exception:
        logger.error("Separate retinal prediction failed")
        raise HTTPException(500, "Image prediction failed") from None
    finally:
        image.close()
