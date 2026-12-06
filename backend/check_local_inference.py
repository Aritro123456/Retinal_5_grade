"""Run against the local API with a permitted JPEG/PNG; no images are saved."""
import hashlib
import json
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

image = Path(sys.argv[1])
data = image.read_bytes()
base = sys.argv[2].rstrip("/") if len(sys.argv) > 2 else "http://127.0.0.1:8000"
with urlopen(base + "/retizero/health", timeout=15) as response:
    health = json.load(response)
assert health["model_ready"], "RetiZero is not loaded"
started = time.monotonic()
request = Request(base + "/predict/image", data=data, headers={"Content-Type": "image/png" if image.suffix.lower() == ".png" else "image/jpeg"})
with urlopen(request, timeout=120) as response:
    result = json.load(response)
assert result["imageSha256"] == hashlib.sha256(data).hexdigest()
assert result["model"] == health["model_version"]
assert len(result["scores"]) == 14
assert abs(sum(item["score"] for item in result["scores"]) - 1) < 0.0001
assert result["scoreType"] == "uncalibrated-softmax"
print(json.dumps({"passed": True, "seconds": round(time.monotonic() - started, 2), "model": result["model"], "candidate_count": len(result["scores"])}))
