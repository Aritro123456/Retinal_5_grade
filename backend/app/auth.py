import hashlib
import hmac
import json
import os
import secrets
import smtplib
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from email.message import EmailMessage
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field


router = APIRouter(prefix="/auth")
DB_PATH = Path(os.getenv("AUTH_DB_PATH", Path(__file__).parents[1] / "auth.sqlite3"))
APP_ORIGIN = os.getenv("APP_ORIGIN", "http://127.0.0.1:3000").rstrip("/")
COOKIE_SECURE = APP_ORIGIN.startswith("https://")
SESSION_SECONDS = 7 * 24 * 3600
hasher = PasswordHasher()
attempts: dict[str, deque[float]] = defaultdict(deque)


class Credentials(BaseModel):
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=12, max_length=1024)


class DoctorCredentials(Credentials):
    invitation: str = Field(min_length=24, max_length=128)


class EmailOnly(BaseModel):
    email: EmailStr = Field(max_length=254)


class ResetPassword(BaseModel):
    token: str
    password: str = Field(min_length=12, max_length=1024)


@contextmanager
def database():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db():
    with database() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS tokens (
                hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                purpose TEXT NOT NULL, expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires INTEGER NOT NULL
            );
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
        if "role" not in columns:
            db.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'patient'")
        if "doctor_id" not in columns:
            db.execute("ALTER TABLE users ADD COLUMN doctor_id TEXT")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_doctor_id ON users(doctor_id)")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalized_email(email: str) -> str:
    return email.lower()


def check_origin(request: Request):
    if request.headers.get("origin") != APP_ORIGIN:
        raise HTTPException(403, "Invalid request origin")


def limit(request: Request, action: str, count: int = 5):
    # ponytail: one-process rate limit; move to shared storage if running multiple workers.
    key = f"{action}:{request.headers.get('x-real-ip') or (request.client.host if request.client else 'unknown')}"
    now = time.monotonic()
    hits = attempts[key]
    while hits and hits[0] < now - 900:
        hits.popleft()
    if len(hits) >= count:
        raise HTTPException(429, "Too many attempts. Try again later")
    hits.append(now)


def send_link(email: str, purpose: str, token: str):
    host = os.environ["SMTP_HOST"]
    sender = os.environ["SMTP_FROM"]
    message = EmailMessage()
    message["From"] = sender
    message["To"] = email
    message["Subject"] = "Verify your RetinaReview account" if purpose == "verify" else "Reset your RetinaReview password"
    path = f"/auth/verify?token={token}" if purpose == "verify" else f"/login/?reset={token}"
    message.set_content(f"Open this link within one hour: {APP_ORIGIN}{path}\n\nIf you did not request this, ignore this email.")
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=15) as smtp:
        smtp.starttls()
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)


def issue_token(db: sqlite3.Connection, user_id: int, purpose: str) -> str:
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM tokens WHERE user_id=? AND purpose=?", (user_id, purpose))
    db.execute("INSERT INTO tokens VALUES (?,?,?,?)", (token_hash(token), user_id, purpose, int(time.time()) + 3600))
    return token


def session_user(request: Request):
    token = request.cookies.get("rr_session")
    if not token:
        return None
    with database() as db:
        return db.execute("SELECT users.id, users.email, users.role, users.doctor_id FROM sessions JOIN users ON users.id=sessions.user_id WHERE sessions.hash=? AND sessions.expires>? AND users.verified=1", (token_hash(token), int(time.time()))).fetchone()


def require_user(request: Request):
    user = session_user(request)
    if user is None:
        raise HTTPException(401, "Sign in to continue.")
    return user


@router.get("/session")
def session(request: Request, response: Response):
    user = require_user(request)
    response.headers["Cache-Control"] = "no-store"
    return {"email": user["email"], "role": user["role"]}


@router.get("/check")
def check(request: Request):
    if session_user(request) is None:
        raise HTTPException(401, "Sign in required")
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/register", status_code=202)
def register(payload: Credentials, request: Request):
    check_origin(request)
    limit(request, "register", 3)
    email = normalized_email(payload.email)
    with database() as db:
        existing = db.execute("SELECT id,password_hash,verified,role FROM users WHERE email=?", (email,)).fetchone()
        if existing:
            try:
                if existing["role"] != "patient" or existing["verified"] or not hasher.verify(existing["password_hash"], payload.password):
                    return {"message": "If registration is available, check your email."}
            except VerifyMismatchError:
                return {"message": "If registration is available, check your email."}
            user_id = existing["id"]
        else:
            user_id = db.execute("INSERT INTO users(email,password_hash) VALUES (?,?)", (email, hasher.hash(payload.password))).lastrowid
        if os.getenv("LOCAL_PATIENT_SIGNUP") == "1" and APP_ORIGIN in {
            "http://127.0.0.1:3001", "http://localhost:3001",
        }:
            db.execute("UPDATE users SET verified=1 WHERE id=?", (user_id,))
            return {"message": "Patient account created. Sign in to book an appointment."}
        token = issue_token(db, user_id, "verify")
        try:
            send_link(email, "verify", token)
        except Exception:
            raise HTTPException(503, "Email delivery is unavailable. Try again later") from None
    return {"message": "Check your email to verify your account."}


@router.get("/verify")
def verify(token: str):
    with database() as db:
        row = db.execute("SELECT user_id FROM tokens WHERE hash=? AND purpose='verify' AND expires>?", (token_hash(token), int(time.time()))).fetchone()
        if not row:
            raise HTTPException(400, "Verification link is invalid or expired")
        db.execute("UPDATE users SET verified=1 WHERE id=?", (row["user_id"],))
        db.execute("DELETE FROM tokens WHERE hash=?", (token_hash(token),))
    return RedirectResponse("/login/?verified=1", status_code=303)


@router.post("/register-doctor", status_code=201)
def register_doctor(payload: DoctorCredentials, request: Request):
    check_origin(request)
    limit(request, "register-doctor", 5)
    from .consultations import roster

    try:
        invites = json.loads(os.getenv("DOCTOR_SIGNUP_INVITES") or "{}")
        if not isinstance(invites, dict):
            raise ValueError
    except ValueError:
        raise HTTPException(503, "Doctor registration is unavailable.") from None
    doctor = next((doctor for doctor in roster()
                   if isinstance(code := invites.get(doctor.id), str)
                   and len(code) >= 24
                   and hmac.compare_digest(code.encode(), payload.invitation.encode())), None)
    if doctor is None:
        raise HTTPException(403, "This doctor invitation is invalid or unavailable.")
    try:
        with database() as db:
            db.execute("INSERT INTO users (email,password_hash,verified,role,doctor_id) VALUES (?,?,1,'doctor',?)",
                       (normalized_email(payload.email), hasher.hash(payload.password), doctor.id))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "This invitation or email is already in use.") from None
    return {"message": "Doctor account created. You can now sign in."}


@router.post("/login")
def login(payload: Credentials, request: Request, response: Response):
    check_origin(request)
    limit(request, "login")
    with database() as db:
        row = db.execute("SELECT id,password_hash,verified,role FROM users WHERE email=?", (normalized_email(payload.email),)).fetchone()
        try:
            valid = bool(row and hasher.verify(row["password_hash"], payload.password))
        except VerifyMismatchError:
            valid = False
        if not valid or not row["verified"]:
            raise HTTPException(401, "Invalid credentials or unverified account")
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES (?,?,?)", (token_hash(token), row["id"], int(time.time()) + SESSION_SECONDS))
    response.set_cookie("rr_session", token, max_age=SESSION_SECONDS, httponly=True, secure=COOKIE_SECURE, samesite="lax", path="/")
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True, "role": row["role"]}


@router.post("/logout")
def logout(request: Request, response: Response):
    check_origin(request)
    token = request.cookies.get("rr_session")
    if token:
        with database() as db:
            db.execute("DELETE FROM sessions WHERE hash=?", (token_hash(token),))
    response.delete_cookie("rr_session", path="/")
    return {"ok": True}


@router.post("/forgot", status_code=202)
def forgot(payload: EmailOnly, request: Request):
    check_origin(request)
    limit(request, "forgot", 3)
    email = normalized_email(payload.email)
    with database() as db:
        row = db.execute("SELECT id FROM users WHERE email=? AND verified=1", (email,)).fetchone()
        if row:
            token = issue_token(db, row["id"], "reset")
            try:
                send_link(email, "reset", token)
            except Exception:
                raise HTTPException(503, "Email delivery is unavailable. Try again later") from None
    return {"message": "If the account exists, check your email."}


@router.post("/reset")
def reset(payload: ResetPassword, request: Request):
    check_origin(request)
    limit(request, "reset")
    with database() as db:
        row = db.execute("SELECT user_id FROM tokens WHERE hash=? AND purpose='reset' AND expires>?", (token_hash(payload.token), int(time.time()))).fetchone()
        if not row:
            raise HTTPException(400, "Reset link is invalid or expired")
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (hasher.hash(payload.password), row["user_id"]))
        db.execute("DELETE FROM tokens WHERE user_id=?", (row["user_id"],))
        db.execute("DELETE FROM sessions WHERE user_id=?", (row["user_id"],))
    return {"ok": True}
