"""Appointment reservations and shared consultation-room access."""

import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .auth import check_origin, database, require_user

router = APIRouter(prefix="/consultations")
clinic_zone = ZoneInfo("Asia/Kolkata")
duration = timedelta(minutes=30)


def doctor_name():
    return os.getenv("CONSULTATION_DOCTOR_NAME", "").strip()


@dataclass(frozen=True)
class Doctor:
    id: str
    name: str
    focus: str
    weekdays: tuple[int, ...]
    hours: tuple[int, ...]


demo_doctors = (
    Doctor("meera", "Dr. Meera Sanyal", "Retina and diabetic eye care", (0, 2, 4), (9, 10, 11)),
    Doctor("arjun", "Dr. Arjun Mallick", "General ophthalmology", (1, 3), (14, 15, 16)),
    Doctor("kavya", "Dr. Kavya Menon", "Retinal imaging review", (0, 2, 5), (10, 11, 17)),
)


def roster():
    name = doctor_name()
    if name:
        return (Doctor("clinic", name, "Eye care", (0, 1, 2, 3, 4), (9, 10, 11, 14, 15, 16)),)
    return demo_doctors


class Reservation(BaseModel):
    slot: datetime
    doctor_id: str | None = Field(default=None, max_length=40)


class RoomAccess(BaseModel):
    reference: str = Field(pattern=r"^[0-9a-f]{32}$")


def init_consultations():
    with database() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS consultations "
            "(slot TEXT PRIMARY KEY, reference TEXT NOT NULL UNIQUE)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS doctor_consultations "
            "(doctor_id TEXT NOT NULL, doctor_name TEXT NOT NULL, slot TEXT NOT NULL, "
            "reference TEXT NOT NULL UNIQUE, demo INTEGER NOT NULL, PRIMARY KEY (doctor_id, slot))"
        )
        columns = {row["name"] for row in db.execute("PRAGMA table_info(doctor_consultations)")}
        if "patient_id" not in columns:
            db.execute("ALTER TABLE doctor_consultations ADD COLUMN patient_id INTEGER REFERENCES users(id)")


def available_times(now, doctor):
    today = now.astimezone(clinic_zone).date()
    for offset in range(14):
        day = today + timedelta(days=offset)
        if day.weekday() not in doctor.weekdays:
            continue
        for hour in doctor.hours:
            slot = datetime(day.year, day.month, day.day, hour, tzinfo=clinic_zone)
            if slot > now + timedelta(minutes=10):
                yield slot.astimezone(timezone.utc).isoformat()


@router.get("/slots")
def list_slots():
    now = datetime.now(timezone.utc)
    doctors = roster()
    with database() as db:
        booked = {(row["doctor_id"], row["slot"]) for row in db.execute(
            "SELECT doctor_id, slot FROM doctor_consultations WHERE slot >= ?", (now.isoformat(),),
        )}
        booked.update((doctors[0].id, row["slot"]) for row in db.execute(
            "SELECT slot FROM consultations WHERE slot >= ?", (now.isoformat(),),
        ))
    return {"demo": doctors[0].id != "clinic", "minutes": int(duration.total_seconds() / 60),
            "doctors": [{"id": doctor.id, "name": doctor.name, "focus": doctor.focus,
                         "slots": [slot for slot in available_times(now, doctor)
                                   if (doctor.id, slot) not in booked]} for doctor in doctors]}


@router.post("/reserve", status_code=201)
def reserve(body: Reservation, request: Request):
    check_origin(request)
    user = require_user(request)
    if user["role"] != "patient":
        raise HTTPException(403, "Use a patient account to book an appointment.")
    now = datetime.now(timezone.utc)
    doctors = roster()
    doctor = next((item for item in doctors if item.id == body.doctor_id), None)
    if doctor is None:
        if body.doctor_id is not None:
            raise HTTPException(422, "Choose an available doctor.")
        doctor = doctors[0]
    if body.slot.tzinfo is None:
        raise HTTPException(422, "Choose an available appointment time.")
    slot = body.slot.astimezone(timezone.utc).isoformat()
    if slot not in available_times(now, doctor):
        raise HTTPException(422, "Choose an available appointment time.")
    reference = secrets.token_hex(16)
    try:
        with database() as db:
            if doctor.id == doctors[0].id and db.execute(
                "SELECT 1 FROM consultations WHERE slot = ?", (slot,),
            ).fetchone():
                raise HTTPException(409, "That time was just booked. Choose another time.")
            db.execute("INSERT INTO doctor_consultations "
                       "(doctor_id, doctor_name, slot, reference, demo, patient_id) VALUES (?, ?, ?, ?, ?, ?)",
                       (doctor.id, doctor.name, slot, reference, doctor.id != "clinic", user["id"]))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That time was just booked. Choose another time.") from None
    return {"slot": slot, "reference": reference, "doctor": doctor.name}


@router.post("/room")
def room(body: RoomAccess, request: Request):
    with database() as db:
        booking = db.execute(
            "SELECT slot, doctor_name, doctor_id, demo, patient_id FROM doctor_consultations WHERE reference = ?",
            (body.reference,),
        ).fetchone()
        if booking is None:
            booking = db.execute(
                "SELECT slot, ? AS doctor_name, ? AS demo, NULL AS patient_id FROM consultations WHERE reference = ?",
                (doctor_name() or "Demo eye specialist", not doctor_name(), body.reference),
            ).fetchone()
    if booking is None:
        raise HTTPException(404, "This appointment link was not found.")
    if booking["patient_id"] is not None:
        check_origin(request)
        user = require_user(request)
        assigned = (
            user["doctor_id"] == booking["doctor_id"] if user["role"] == "doctor"
            else user["id"] == booking["patient_id"]
        )
        if not assigned:
            raise HTTPException(404, "This appointment link was not found.")
    return room_details(booking, body.reference, datetime.now(timezone.utc))


def room_details(booking, reference, now):
    start = datetime.fromisoformat(booking["slot"])
    opens = start - timedelta(minutes=10)
    closes = start + duration
    demo = bool(booking["demo"])
    details = {"slot": booking["slot"], "doctor": booking["doctor_name"], "opens": opens.isoformat()}
    if not demo and now >= closes:
        return {**details, "state": "closed"}
    if not demo and now < opens:
        return {**details, "state": "waiting"}
    # Derive a room name distinct from the booking reference sent in the site link.
    room_name = hmac.digest(bytes.fromhex(reference), b"retinareview-room-v1", "sha256").hex()
    origin = os.getenv("CONSULTATION_VIDEO_ORIGIN", "https://meet.jit.si").rstrip("/")
    return {**details, "state": "open", "url": f"{origin}/RetinaReview-{room_name}", "demo": demo}


@router.get("/appointments")
def appointments(request: Request):
    user = require_user(request)
    now = datetime.now(timezone.utc)
    doctor = user["role"] == "doctor"
    owner_filter = "bookings.doctor_id = ?" if doctor else "bookings.patient_id = ?"
    owner = user["doctor_id"] if doctor else user["id"]
    with database() as db:
        bookings = db.execute(
            "SELECT bookings.*, patients.email AS patient FROM doctor_consultations AS bookings "
            "JOIN users AS patients ON patients.id = bookings.patient_id "
            f"WHERE {owner_filter} ORDER BY bookings.slot", (owner,),
        ).fetchall()
    return [{**room_details(booking, booking["reference"], now),
             "reference": booking["reference"],
             **({"patient": booking["patient"]} if doctor else {})} for booking in bookings]
