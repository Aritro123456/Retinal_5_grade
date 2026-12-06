from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth, consultations


def test_booking_conflict_and_shared_room(tmp_path, monkeypatch):
    class Clock(datetime):
        current = datetime(2026, 12, 7, 0, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz)

    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(consultations, "datetime", Clock)
    monkeypatch.setenv("CONSULTATION_VIDEO_ORIGIN", "https://video.example.test")
    monkeypatch.setenv("CONSULTATION_DOCTOR_NAME", "Test clinician")
    monkeypatch.setattr(auth, "attempts", type(auth.attempts)(auth.attempts.default_factory))
    auth.init_db()
    password = "test password twelve"
    with auth.database() as db:
        for email, role, doctor_id in (
            ("patient@example.org", "patient", None), ("other@example.org", "patient", None),
            ("doctor@example.org", "doctor", "clinic"), ("unassigned@example.org", "doctor", "other"),
        ):
            db.execute("INSERT INTO users (email,password_hash,verified,role,doctor_id) VALUES (?,?,1,?,?)",
                       (email, auth.hasher.hash(password), role, doctor_id))
    consultations.init_consultations()
    app = FastAPI()
    app.include_router(consultations.router)
    app.include_router(auth.router)

    with TestClient(app, headers={"Origin": auth.APP_ORIGIN}) as client:
        slot = client.get("/consultations/slots").json()["doctors"][0]["slots"][0]
        assert client.post("/consultations/reserve", json={"slot": slot}).status_code == 401
        def sign_in(email):
            return client.post("/auth/login", json={"email": email, "password": password})
        assert sign_in("patient@example.org").json()["role"] == "patient"
        reservation = client.post("/consultations/reserve", json={"slot": slot})
        assert reservation.status_code == 201
        assert client.post("/consultations/reserve", json={"slot": slot}).status_code == 409
        assert slot not in client.get("/consultations/slots").json()["doctors"][0]["slots"]

        ref = {"reference": reservation.json()["reference"]}
        assert client.post("/consultations/room", json=ref).json()["state"] == "waiting"
        client.cookies.clear()
        assert sign_in("unassigned@example.org").json()["role"] == "doctor"
        assert client.get("/consultations/appointments").json() == []
        assert client.post("/consultations/room", json=ref).status_code == 404
        client.cookies.clear()
        assert sign_in("doctor@example.org").json()["role"] == "doctor"
        entry = client.get("/consultations/appointments").json()[0]
        assert entry["patient"] == "patient@example.org"
        assert entry["opens"] == (datetime.fromisoformat(slot) - timedelta(minutes=10)).isoformat()
        assert client.post("/consultations/reserve", json={"slot": slot}).status_code == 403
        client.cookies.clear()
        assert sign_in("other@example.org").json()["role"] == "patient"
        assert client.get("/consultations/appointments").json() == []
        assert client.post("/consultations/room", json=ref).status_code == 404
        client.cookies.clear()
        auth.attempts.clear()
        assert sign_in("patient@example.org").json()["role"] == "patient"
        monkeypatch.delenv("CONSULTATION_DOCTOR_NAME")
        doctors = client.get("/consultations/slots").json()["doctors"]
        assert len(doctors) == 3
        assert doctors[0]["slots"] != doctors[1]["slots"]
        common_slot = next(slot for slot in doctors[0]["slots"] if slot in doctors[2]["slots"])
        assert client.post("/consultations/reserve", json={"slot": common_slot, "doctor_id": "unknown"}).status_code == 422
        for doctor in (doctors[0], doctors[2]):
            booked = client.post("/consultations/reserve", json={"slot": common_slot, "doctor_id": doctor["id"]})
            assert booked.status_code == 201
            demo = client.post("/consultations/room", json={"reference": booked.json()["reference"]}).json()
            assert demo["state"] == "open" and demo["demo"] is True and demo["doctor"] == doctor["name"]
        monkeypatch.setenv("CONSULTATION_DOCTOR_NAME", "Test clinician")

        Clock.current = datetime.fromisoformat(slot) - timedelta(minutes=5)
        first = client.post("/consultations/room", json=ref).json()
        assert first["state"] == "open"
        assert first["doctor"] == "Test clinician"
        assert first["url"].startswith("https://video.example.test/RetinaReview-")
        assert ref["reference"] not in first["url"]
        assert client.post("/consultations/room", json=ref).json() == first

        Clock.current += timedelta(minutes=35)
        assert client.post("/consultations/room", json=ref).json()["state"] == "closed"
