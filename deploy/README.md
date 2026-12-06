# Run locally with Docker Compose

Start Docker Desktop in Linux container mode. From the repository root, run:

```powershell
docker compose up --build -d
docker compose logs -f backend
```

The backend uses the existing `backend/vendor/RetiZero` checkout and `backend/models/RetiZero.pth` checkpoint. See the [RetiZero backend setup](../backend/README.md#retizero-image-prediction) if either asset is missing. Docker keeps those mounts read-only. The Bio_ClinicalBERT cache persists in `.docker-cache/huggingface` and can be populated from the existing `backend/.cache/huggingface` cache. Otherwise allow network access to Hugging Face on first start.

Open [the local dashboard](http://127.0.0.1:3001/dashboard/) and choose a JPEG or PNG for the five-grade diabetic retinopathy estimate. The backend loads `backend/models/aptos-resnet50-state.pth` through `APTOS_DR_CHECKPOINT`. Check [grader health](http://127.0.0.1:3001/api/dr/health) for readiness.

The local weights were extracted from the published [ResNet50-APTOS-DR checkpoint](https://huggingface.co/sakshamkr1/ResNet50-APTOS-DR/blob/b671b9e/diabetic_retinopathy_full_model.pth) (CC BY-NC 4.0, source SHA-256 `d9bb394295213fc527b59cac32e0da85514c6337f2df010bb34d5f8c77d85c84`). The upstream file is a full-model pickle. To reproduce the converted weights, verify that checksum, load the published file on CPU in an isolated container with networking disabled, and save `dict(model.state_dict())` as `aptos-resnet50-state.pth`. The serving process reconstructs the architecture and loads the tensor weights only.

For the RetiZero disease ranking, open **Research workspace**. Once [RetiZero health](http://127.0.0.1:3001/api/retizero/health) reports `model_ready: true`, open the bundled public sample at `backend/local-runtime/retina.jpg`. The same check can be run from PowerShell:

```powershell
python backend/check_local_inference.py backend/local-runtime/retina.jpg http://127.0.0.1:3001/api
```

The frontend and API share the same localhost origin. The retinal image check is accessible from the dashboard. Patients sign in before booking and can reopen saved bookings under **My appointments**. Run `docker compose down` to stop both services.

Use **Book a consultation** to reserve a 30-minute appointment and copy the shared appointment link. Both participants use that link to access the same video room. Demo rooms can be joined immediately. For an appointment with a configured clinician, the room opens ten minutes before the appointment. The default Jitsi service requires the host to sign in to start the call. Appointment times use India Standard Time, and reservations persist in the Docker SQLite volume. The booking flow does not send retinal images to the video service.

The default schedule uses the fictional roster. Patients can register directly on localhost, where email verification is disabled for the demo. Doctor accounts are provisioned by the server operator. Run `docker compose exec backend python -m app.provision_doctor meera doctor@example.org` and enter a password at the prompt. Use `meera`, `arjun`, or `kavya` for demo profiles, or `clinic` once a clinician is configured. Patients and doctors use `/login/`. The account role determines which portal opens after sign-in. Doctors see their assigned patients and appointment and joining times.

Set `CONSULTATION_DOCTOR_NAME` and `CONSULTATION_VIDEO_ORIGIN` for your clinician and approved Jitsi host. Confirm the clinician can cover the configured hours before opening bookings. A shared deployment requires HTTPS reachable by both participants and SMTP for patient email verification. The current flow does not send invitations automatically.

To enable **Create doctor account** for an unclaimed doctor profile, set `DOCTOR_SIGNUP_INVITES` to a JSON object mapping the doctor ID to a random invitation code of at least 24 characters. For example, configure the `clinic` key after setting `CONSULTATION_DOCTOR_NAME`. Share the code privately with that doctor. Each profile can be claimed once.

# Nginx deployment

1. Point your domain at the Linux VPS. Install Nginx with `auth_request` support, Python, Node.js, and a TLS certificate. Keep ports 8000 and the SQLite database private.
2. Set `APP_ORIGIN=https://your-domain`, `AUTH_DB_PATH=/var/lib/retinareview/auth.sqlite3`, and all `SMTP_*` values in `/etc/retinareview/backend.env`. Keep it readable only by the service user. Install `backend/requirements.txt` and the model-specific requirements in `/srv/retinareview/backend/.venv`, install `retinareview.service`, then enable and start it with systemd. It binds one Uvicorn worker to `127.0.0.1:8000`.
3. Run `npm ci` and `npm run build:pages`. Copy `dist-pages` to `/srv/retinareview/dist-pages` or update `root` in `nginx.conf` to the actual absolute path. Give Nginx read access to the static files; give only the backend service user write access to the database directory.
4. Replace `example.com` and the certificate paths in `nginx.conf`. Install it as the site configuration, then run `nginx -t` and reload Nginx. Confirm that your Nginx build includes `ngx_http_auth_request_module` with `nginx -V`.
5. Verify `/` and `/login/` are public; `/dashboard/` redirects to login; `/api/health` returns 401 until sign-in. Register, verify the emailed link, sign in, test both API panels, sign out, and confirm access is revoked. Back up the SQLite file regularly.
6. After the VPS site works, disable GitHub Pages in repository settings so its old public dashboard is no longer available. The Pages workflow is retained until that cutover.

The Nginx config disables access logs for `/auth/` and `/login/` because verification and reset URLs contain one-time tokens. Do not enable request-body logging. The login limiter is in the single backend process; run one worker.
