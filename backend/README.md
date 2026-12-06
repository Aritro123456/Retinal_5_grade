# Diabetes Prediction API

Run from this directory:

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -m uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`; interactive documentation is at `/docs`.
Until `models/model.joblib` is supplied, `/health` reports `model_ready: false` and `/predict` returns HTTP 503.

The prediction is informational and is not a medical diagnosis.

## Frontend connection

Open the dashboard's **Diabetes API** tab and check the backend URL. Local development defaults to `http://127.0.0.1:8000`. The form posts eight numeric measurements to `/predict`; this backend cannot process retinal images.

For GitHub Pages, host this Python service separately with HTTPS. Set the repository Actions variable `VITE_API_URL` to its public base URL and rerun the Pages workflow, or enter the URL in the dashboard. Start the hosted service from `backend` with `python -m uvicorn app.main:app --host 0.0.0.0 --port <host-port>`.

`FRONTEND_ORIGINS` accepts comma-separated origins; defaults include `https://aritro123456.github.io` and localhost port 3000. Origins must not include `/Diabetes_Rectanomy/`. `FRONTEND_ORIGIN` remains supported as a fallback.

Supply a trusted model at `models/model.joblib` or set `MODEL_PATH`, install the model's training-compatible runtime dependencies, then restart. The model must accept the eight features in `app/predictor.py` order and return binary labels 0/1; its second probability column must represent class 1. Include required preprocessing in the saved pipeline. Do not load untrusted joblib files.

Run `.venv/Scripts/python.exe -m pytest tests -q` here. A successful prediction is tested using an injected test model only; no trained model is bundled.

## RetiZero image prediction

The workspace now sends JPEG/PNG bytes to `POST /predict/image` (matching Content-Type, maximum 10 MB, 32 pixels per side to 40 megapixels). `GET /retizero/health` reports image-model readiness independently from the numeric model. Images are decoded in memory and are not written to disk or logged. Configure your hosting proxy to disable request-body logging too.

The adapter uses the official `zeroshot.CLIPRModel`, LoRA rank 8, strict checkpoint loading, and upstream preprocessing (224 x 224, ImageNet normalization, RGB). It retains the 14 candidate labels from `Zeroshot.py`, including upstream spelling. Outputs are image-SHA256-bound disease rankings with uncalibrated softmax scores, NOT five-grade DR predictions, calibrated disease probabilities or lesion maps. Results can be downloaded separately from the dashboard. APTOS/IDRiD five-grade evaluation requires a separately trained/validated grading model.

Setup on a Python 3.10 inference host (the local `.venv-retizero` now runs Python 3.10.20):

1. Clone https://github.com/LooKing9218/RetiZero outside this repository. The adapter was inspected against commit `d72aadc692fbe33b182c79711bccb397edffb419`; check out that revision.
2. Download the official `RetiZero.pth` checkpoint using the link in the upstream README. Use only trusted weights. Keep weights out of Git.
3. Create a Python 3.10 virtual environment and install `requirements-retizero.txt`. This retains upstream model dependency versions but uses a newer Pillow for the API. Checkpoint inference was verified locally using Python 3.10.20, torch 1.13.1+cpu and Pillow 12.3.0. Verify separately when changing the host or GPU runtime.
4. Set `RETIZERO_SOURCE` to the absolute cloned repository directory and `RETIZERO_CHECKPOINT` to the absolute `.pth` path. Bio_ClinicalBERT/tokenizer assets are downloaded by upstream Transformers on initial model construction; provision its cache for offline use. Upstream automatically selects CUDA when available, otherwise CPU.
5. Run Uvicorn from `backend` with one worker to avoid duplicate model memory. Set `FRONTEND_ORIGINS=https://aritro123456.github.io` in production. Configure HTTPS and the frontend `VITE_API_URL` as above.

Missing assets or startup failures keep readiness false and prediction returns 503. The adapter computes a checkpoint SHA256 for model provenance. Tests use injected stub outputs only; no actual RetiZero performance or heatmap generation is claimed. Confirm upstream code/weight usage terms before redistribution.

Environment variables may be exported by your host, or loaded explicitly with `python -m uvicorn app.main:app --env-file .env`. Copy `.env.example` to `.env` and adjust paths; it is not auto-loaded.

## Working local installation (22 September 2026)

The official source is installed under `vendor/RetiZero`, checkpoint under `models/RetiZero.pth`, Python environment under `.venv-retizero`, and text encoder cache under `.cache/huggingface`. These large local assets and `.env` are ignored by Git.

- Dashboard: http://127.0.0.1:3000/Diabetes_Rectanomy/dashboard/
- Image-model readiness: http://127.0.0.1:8000/retizero/health
- Actual checkpoint SHA256: `7d06d29441c981898bbb56abdaae1eb97e205448f0a9bc2a68e2aa9431601ede`
- Runtime: Python 3.10.20, torch 1.13.1+cpu. GPU support is not installed. One sample image took 2.81 seconds on CPU; this is a smoke-test timing, not a benchmark or accuracy validation.
- Real API output passed the frontend parser, image-hash verification, 14-score validation and localhost CORS checks.

To restart, run these in two PowerShell terminals from the project root (stop existing instances first if ports are occupied):

```powershell
./backend/start-local.ps1
```

```powershell
./start-frontend.ps1
```

The backend can take a minute to load. Open a permitted image in the workspace; RetiZero analysis starts automatically and the ranking appears near the case summary. The panel also has a manual retry button. The default backend URL is `http://127.0.0.1:8000`. No public hosting is configured.

Repeat real inference from the project root:

```powershell
backend/.venv-retizero/Scripts/python.exe backend/check_local_inference.py backend/local-runtime/retina.jpg
```

Smoke-test image: https://raw.githubusercontent.com/scikit-image/scikit-image/v0.19.3/skimage/data/retina.jpg (public scikit-image sample; stored locally only). Windows Application Control blocked the browser-verification executable, so browser interaction was not automatically verified. The local HTML and API were checked over HTTP.
