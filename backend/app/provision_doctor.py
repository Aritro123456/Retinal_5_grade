"""Create a doctor account from the server console."""
import argparse
import getpass
import json
import secrets

from pydantic import EmailStr, TypeAdapter

from .auth import database, hasher, init_db, normalized_email
from .consultations import roster


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("doctor_id", choices=[doctor.id for doctor in roster()])
    parser.add_argument("email")
    parser.add_argument("--generate-demo-password", action="store_true")
    args = parser.parse_args()
    if args.generate_demo_password and args.doctor_id == "clinic":
        parser.error("Choose a password interactively for a clinician account.")
    email = normalized_email(TypeAdapter(EmailStr).validate_python(args.email))
    password = secrets.token_urlsafe(24) if args.generate_demo_password else getpass.getpass("Doctor password: ")
    if len(password) < 12:
        parser.error("Use at least 12 characters.")
    init_db()
    with database() as db:
        if db.execute("SELECT 1 FROM users WHERE email = ? OR doctor_id = ?", (email, args.doctor_id)).fetchone():
            parser.error("That email or doctor already has an account.")
        db.execute(
            "INSERT INTO users (email, password_hash, verified, role, doctor_id) VALUES (?, ?, 1, 'doctor', ?)",
            (email, hasher.hash(password), args.doctor_id),
        )
    if args.generate_demo_password:
        print(json.dumps({"doctor_id": args.doctor_id, "email": email, "password": password}))
    else:
        print("Doctor account created.")


if __name__ == "__main__":
    main()
