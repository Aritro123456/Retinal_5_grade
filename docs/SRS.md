# Software Requirements Specification — RetinaReview / Model_Retina

Version: 1.0 · 4 October 2026 · Status: prototype requirements, not clinical approval

## 1. Purpose and scope

RetinaReview is a research prototype for reviewing retinal fundus images. The website presents a public landing page and a review dashboard. The dashboard lets a user open an image, inspect it, receive a Model_Retina disease ranking, record a separate human assessment, and export that review. A separate panel accepts eight numeric measurements for a diabetes classifier when its model is available. Neither output is a medical diagnosis.

The deployed target is one Linux VPS: Nginx serves the static website and protects `/dashboard/` and `/api/`; FastAPI runs privately on localhost. The VPS deployment is **not yet live**. Local preview and the public GitHub Pages copy do not provide the same access protection.

## 2. Users and operating environment

- Visitor: views the landing page and account pages.
- Verified user: signs in, opens the protected dashboard, uses the available prediction tools, and exports a review.
- Operator: configures the domain, TLS, SMTP, model files, and persistent SQLite storage.

The client is a modern browser. The frontend is React/TypeScript; the API is Python/FastAPI. Model_Retina uses the official RetiZero checkpoint through a local Python inference adapter. The numeric model is a separate optional artifact.

## 3. Functional requirements

| ID | Requirement | Current status |
| --- | --- | --- |
| FR-01 | Show a public landing page with a link to the dashboard. | Implemented |
| FR-02 | Allow email registration, verification, login, logout, and password reset. | Implemented in FastAPI; SMTP/deployment configuration required |
| FR-03 | Deny unauthenticated requests to dashboard files and `/api/` at the reverse proxy. | Nginx configuration supplied; VPS verification pending |
| FR-04 | Accept a JPEG or PNG retinal image, reject invalid files, and preview the original. | Implemented |
| FR-05 | Automatically submit an opened image to Model_Retina and show a ranked list of 14 candidate labels, including NPDR and PDR. | Implemented locally when the checkpoint and API are running |
| FR-06 | Show model readiness, a controlled unavailable/error state, and the checkpoint identity. | Implemented |
| FR-07 | Keep the model ranking distinct from a human assessment and from five-grade DR severity. | Implemented; no five-grade image grading model is installed |
| FR-08 | Let the user add review notes and export a structured review. | Implemented in browser session |
| FR-09 | Validate eight numeric diabetes inputs and return prediction, risk, optional probability, and model version. | API implemented; trained numeric artifact not supplied |
| FR-10 | Import research predictions/evaluation runs and calculate declared metrics without fabricating missing results. | Implemented for user-provided data |

## 4. Interfaces and data

- `GET /health`: numeric-model readiness.
- `POST /predict`: eight validated numeric fields (`pregnancies`, `glucose`, `blood_pressure`, `skin_thickness`, `insulin`, `bmi`, `diabetes_pedigree_function`, `age`). Returns 503 until its model artifact is installed.
- `GET /retizero/health`: image-model readiness.
- `POST /predict/image`: raw JPEG/PNG bytes, maximum 10 MB; returns image SHA-256, model version, task type, and 14 label scores. Scores are uncalibrated relative rankings, **not** disease probabilities.
- `/auth/*`: account and session endpoints. On the protected deployment, Nginx forwards `/api/*` to FastAPI and checks the session before serving it.

The frontend keeps opened images and review notes in browser memory for the current session. The image API decodes images in memory and does not persist them. Account records and expiring sessions are stored in SQLite on persistent VPS storage. There is no patient-record database.

## 5. Non-functional requirements

- **Privacy:** Do not log passwords, tokens, health inputs, or image bodies. Disclose that an opened image is sent to the configured API. Do not persist prediction inputs.
- **Security:** Use HTTPS in deployment; bind FastAPI to `127.0.0.1`; require verified accounts for protected routes; use Argon2 password hashes, hashed one-time/session tokens, expiring sessions, secure HttpOnly SameSite=Lax cookies, origin checks, and rate limits.
- **Validation:** Return clear 4xx responses for malformed, missing, oversized, or out-of-range inputs. Return controlled 5xx/503 responses without exposing internal exceptions.
- **Traceability:** Include model/checkpoint identity with results; label sample findings and imported evaluation data explicitly.
- **Accessibility:** Keep forms and status/error messages keyboard-accessible and readable by assistive technology.
- **Operations:** Run one backend worker initially, preserve and back up the SQLite database across restarts, and verify Nginx routing and TLS before public cutover.

## 6. Acceptance checks

1. Public `/` and `/login/` load; an anonymous request to `/dashboard/` redirects to login and `/api/health` is denied.
2. A verified account can sign in, access both protected pages and API panels, and sign out; expired or revoked sessions lose access.
3. A valid fundus image produces a 14-label Model_Retina ranking when the image model is ready. Invalid/oversized images fail cleanly. No five-grade severity is invented.
4. Numeric input validation rejects missing or impossible values; unavailable models report 503.
5. Restarting the deployment preserves account data; application and proxy logs do not contain image bytes, medical measurements, passwords, or tokens.

## 7. Explicit exclusions and open dependencies

No clinical diagnosis, treatment advice, validated five-grade DR grading, lesion segmentation, patient-record storage, model training inside the API, or public deployment is claimed. A domain, VPS, TLS certificate, SMTP credentials, and deployment validation are still required. Any future clinical use requires separate dataset evaluation, calibration, privacy review, and regulatory assessment.
