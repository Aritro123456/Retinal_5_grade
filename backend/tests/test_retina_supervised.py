import io
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.retina_supervised import SupervisedRetina, router


def test_separate_endpoint_and_privacy(caplog):
    app = FastAPI()
    app.include_router(router)
    app.state.retina_supervised = SupervisedRetina()
    stream = io.BytesIO()
    Image.new("RGB", (32, 32)).save(stream, format="PNG")
    with TestClient(app) as client:
        assert client.get("/retina/health").json()["model_ready"] is False
        assert client.post("/predict/retina", content=stream.getvalue(), headers={"content-type": "image/png"}).status_code == 503
        assert client.post("/predict/retina", content=b"bad", headers={"content-type": "image/png"}).status_code == 422
        assert client.post("/predict/retina", content=b"bad", headers={"content-type": "text/plain"}).status_code == 415
        app.state.retina_supervised = SimpleNamespace(model=True, version="test", predict=lambda image: {"disease": "Normal"})
        result = client.post("/predict/retina", content=stream.getvalue(), headers={"content-type": "image/png"})
        assert result.json() == {"disease": "Normal", "model_version": "test"}
        def broken(image):
            raise ValueError("PRIVATE_IMAGE_DETAILS")
        app.state.retina_supervised.predict = broken
        result = client.post("/predict/retina", content=stream.getvalue(), headers={"content-type": "image/png"})
        assert result.status_code == 500
        assert "PRIVATE_IMAGE_DETAILS" not in result.text + caplog.text
