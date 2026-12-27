"""NEXUS beneficiary activation codes.

Codes are created only for settled payments, stored as hashes, expire quickly,
are bound to one payment and beneficiary phone, and can be consumed once.
Delivery (FCM) and phone-recovery SMS are separate transport integrations.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from .database import get_connection

CODE_TTL_MINUTES = 10
MAX_ATTEMPTS = 5


class BeneficiaryCodeError(ValueError):
    pass


def _normalise_phone(phone: str) -> str:
    if not isinstance(phone, str):
        raise BeneficiaryCodeError("Numéro bénéficiaire invalide.")
    value = phone.strip()
    if not value.startswith("+") or not 7 <= len(value) <= 20:
        raise BeneficiaryCodeError("Le numéro doit être au format international (+...).")
    if not value[1:].isdigit():
        raise BeneficiaryCodeError("Le numéro bénéficiaire contient des caractères invalides.")
    return value


def _hash_code(payment_id: int, phone: str, code: str) -> str:
    return hashlib.sha256(
        f"nexus-beneficiary-v1:{payment_id}:{phone}:{code}".encode("utf-8")
    ).hexdigest()


def init_beneficiary_schema() -> None:
    """Create the activation-code table without changing existing user records."""
    with get_connection() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS beneficiary_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                payment_id INTEGER NOT NULL UNIQUE,
                beneficiary_phone TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                consumed_at TEXT,
                FOREIGN KEY(payment_id) REFERENCES payments(id)
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_beneficiary_codes_phone
            ON beneficiary_codes(beneficiary_phone, expires_at)
        """)
        db.commit()


def create_activation_code(payment_id: int, beneficiary_phone: str) -> dict:
    """Create a one-time 5-digit code for an already-paid transaction.

    The plaintext code is returned once to the trusted delivery layer; it is
    never persisted. Calling this again for the same payment is rejected.
    """
    if type(payment_id) is not int or payment_id <= 0:
        raise BeneficiaryCodeError("Référence de paiement invalide.")
    phone = _normalise_phone(beneficiary_phone)
    now = datetime.now(timezone.utc)
    code = f"{secrets.randbelow(100000):05d}"
    expires = now + timedelta(minutes=CODE_TTL_MINUTES)

    with get_connection() as db:
        payment = db.execute(
            "SELECT id, status FROM payments WHERE id = ?", (payment_id,)
        ).fetchone()
        if not payment:
            raise BeneficiaryCodeError("Paiement introuvable.")
        if payment["status"] != "paid":
            raise BeneficiaryCodeError("Le code ne peut être créé qu'après confirmation du paiement.")
        existing = db.execute(
            "SELECT id FROM beneficiary_codes WHERE payment_id = ?", (payment_id,)
        ).fetchone()
        if existing:
            raise BeneficiaryCodeError("Un code a déjà été créé pour ce paiement.")

        db.execute("""
            INSERT INTO beneficiary_codes (
                payment_id, beneficiary_phone, code_hash, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?)
        """, (
            payment_id, phone, _hash_code(payment_id, phone, code),
            now.isoformat(), expires.isoformat()
        ))
        db.commit()

    return {
        "payment_id": payment_id,
        "beneficiary_phone": phone,
        "code": code,
        "expires_at": expires.isoformat(),
        "expires_in_seconds": CODE_TTL_MINUTES * 60,
    }


def verify_activation_code(payment_id: int, beneficiary_phone: str, code: str) -> dict:
    """Verify and consume a code, enforcing expiry and a strict attempt limit."""
    if type(payment_id) is not int or payment_id <= 0:
        raise BeneficiaryCodeError("Référence de paiement invalide.")
    phone = _normalise_phone(beneficiary_phone)
    if not isinstance(code, str) or len(code) != 5 or not code.isdigit():
        raise BeneficiaryCodeError("Le code doit contenir exactement cinq chiffres.")

    now = datetime.now(timezone.utc)
    with get_connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM beneficiary_codes WHERE payment_id = ?",
            (payment_id,)
        ).fetchone()
        if not row:
            raise BeneficiaryCodeError("Code introuvable.")
        if row["consumed_at"]:
            raise BeneficiaryCodeError("Ce code a déjà été utilisé.")
        if row["attempts"] >= MAX_ATTEMPTS:
            raise BeneficiaryCodeError("Trop de tentatives. Demandez un nouveau code.")
        if row["beneficiary_phone"] != phone:
            db.execute(
                "UPDATE beneficiary_codes SET attempts = attempts + 1 WHERE id = ?",
                (row["id"],)
            )
            db.commit()
            raise BeneficiaryCodeError("Code invalide.")
        expires = datetime.fromisoformat(row["expires_at"])
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= now:
            raise BeneficiaryCodeError("Ce code a expiré. Demandez un nouveau code.")

        expected = row["code_hash"]
        supplied = _hash_code(payment_id, phone, code)
        if not hmac.compare_digest(expected, supplied):
            db.execute(
                "UPDATE beneficiary_codes SET attempts = attempts + 1 WHERE id = ?",
                (row["id"],)
            )
            db.commit()
            raise BeneficiaryCodeError("Code invalide.")

        db.execute(
            "UPDATE beneficiary_codes SET consumed_at = ? WHERE id = ? AND consumed_at IS NULL",
            (now.isoformat(), row["id"])
        )
        db.commit()

    return {"payment_id": payment_id, "beneficiary_phone": phone, "verified": True}
