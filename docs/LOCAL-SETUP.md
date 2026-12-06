# Download and run RetinaReview on your computer

Use Docker Compose to run the website and API together. You can try patient registration, appointment booking, and the doctor portal with the downloaded source alone. The five-grade retinal classifier and the optional RetiZero model require separate downloads.

## 1. Install Docker and download the source

Install and start Docker Desktop on Windows or macOS, or install Docker Engine with the Compose plugin on Linux. Use Linux containers. The backend uses pinned x86-64 CPU packages. On an ARM computer, an x86-64 Docker build may require emulation. [Docker installation instructions](https://docs.docker.com/get-docker/)

With Git installed, run:

```sh
git clone https://github.com/Aritro123456/Retinal_5_grade.git
cd Retinal_5_grade
```

Alternatively, [download the ZIP](https://github.com/Aritro123456/Retinal_5_grade/archive/refs/heads/main.zip), extract it, and open a terminal in the extracted folder that contains `compose.yaml`.

## 2. Start the website

Create the empty folders `backend/models` and `backend/vendor/RetiZero` inside the project. Docker mounts both folders even if you skip model setup. Then run these commands from the folder containing `compose.yaml`:

```sh
docker compose version
docker compose up --build -d
docker compose ps
```

The first build downloads dependencies. When both services are running, open [RetinaReview](http://127.0.0.1:3001/).

- **Patient demo.** Open [Sign in](http://127.0.0.1:3001/login/), create a patient account, and book a slot with a demo doctor. Local patient registration skips email verification.
- **Doctor demo.** Run the command below, enter a password at the prompt, and sign in with the same email on the same sign-in page. Book with the Meera profile to see that appointment in the doctor portal.

```sh
docker compose exec backend python -m app.provision_doctor meera doctor@example.org
```

The site binds to your own computer. Its localhost address only works there. The consultation uses an external video room and requires internet access. The default Jitsi service requires the host to sign in to start the call. For shared hosting, see the [server deployment instructions](../deploy/README.md#nginx-deployment).

## 3. Enable five-grade retinal image checking

If you have the converted tensor-only checkpoint, put it at `backend/models/aptos-resnet50-state.pth`. Otherwise, download the pinned [upstream ResNet50-APTOS-DR checkpoint](https://huggingface.co/sakshamkr1/ResNet50-APTOS-DR/blob/b671b9e/diabetic_retinopathy_full_model.pth) to `backend/models/diabetic_retinopathy_full_model.pth`. The download is a full-model pickle that can execute code when loaded. Use the pinned source, verify the SHA-256 below, and convert it in the network-disabled container shown here.

```text
d9bb394295213fc527b59cac32e0da85514c6337f2df010bb34d5f8c77d85c84
```

To check the checksum, use `Get-FileHash backend/models/diabetic_retinopathy_full_model.pth -Algorithm SHA256` in PowerShell, `shasum -a 256 backend/models/diabetic_retinopathy_full_model.pth` on macOS, or `sha256sum backend/models/diabetic_retinopathy_full_model.pth` on Linux.

Build the conversion image from the project's backend Dockerfile:

```sh
docker build -f deploy/backend.Dockerfile -t retinareview-checkpoint-tools .
```

In the next command, replace `ABSOLUTE_MODELS_PATH` with the full path to your `backend/models` folder. Keep the double quotes around the mount argument.

```sh
docker run --rm --network none --mount "type=bind,source=ABSOLUTE_MODELS_PATH,target=/weights" retinareview-checkpoint-tools python -c "import torch; model = torch.load('/weights/diabetic_retinopathy_full_model.pth', map_location='cpu'); torch.save(dict(model.state_dict()), '/weights/aptos-resnet50-state.pth')"
```

Reload the backend and check readiness:

```sh
docker compose restart backend
```

Open [grader health](http://127.0.0.1:3001/api/dr/health) and verify that `model_ready` is `true`. In the [dashboard](http://127.0.0.1:3001/dashboard/), open **Check a retinal image**, upload a retinal JPEG or PNG, and run the check to see the model's grade from 0 to 4. The classifier is a research prototype.

For the separate RetiZero disease ranking, follow the [RetiZero setup instructions](../backend/README.md#retizero-image-prediction). Put the pinned source under `backend/vendor/RetiZero` and the official `RetiZero.pth` under `backend/models`, then restart the backend.

## Troubleshoot and stop

| Symptom | What to check |
| --- | --- |
| Docker cannot connect to its daemon | Start Docker Desktop or your Linux Docker service, then retry. |
| Docker reports a missing bind mount | Verify that both directories from step 2 exist relative to `compose.yaml`. |
| The website opens but the grader is unavailable | Confirm the converted filename, restart the backend, and inspect `docker compose logs --tail 100 backend`. |
| Port 3001 is already in use | Stop the app using port 3001 before starting RetinaReview. |

Run `docker compose down` to stop the website. Patient and doctor accounts and bookings stay in the Compose volume for the next start.
