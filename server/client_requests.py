"""Demandes de rattachement client NEXUS et jetons d'accès privés.

Aucun SMS/e-mail n'est envoyé ici. Le jeton client n'est affiché qu'une fois
à l'administrateur lors du rattachement et seul son condensat est conservé.
"""
import hashlib
import re
import secrets
from datetime import datetime, timezone

from .database import get_connection, get_user


def init_client_requests():
    with get_connection() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS client_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone_number TEXT NOT NULL,
                email TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                user_id INTEGER,
                created_at TEXT NOT NULL,
                linked_at TEXT,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_client_requests_status
            ON client_requests(status, created_at DESC)
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS client_access_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                revoked_at TEXT,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)
        db.commit()


def create_client_request(phone_number, email):
    phone = re.sub(r"[\s().-]", "", str(phone_number))
    address = str(email).strip().lower()
    if not re.fullmatch(r"\+?[0-9]{6,20}", phone):
        raise ValueError("Numéro de téléphone invalide.")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", address):
        raise ValueError("Adresse e-mail invalide.")
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as db:
        existing = db.execute(
            """SELECT id FROM client_requests
               WHERE phone_number = ? AND email = ? AND status = 'pending'
               ORDER BY id DESC LIMIT 1""", (phone, address)
        ).fetchone()
        if existing:
            return {"success": True, "request_id": existing["id"], "status": "pending"}
        cursor = db.execute(
            """INSERT INTO client_requests(phone_number,email,status,created_at)
               VALUES(?,?,'pending',?)""", (phone, address, now)
        )
        db.commit()
        return {"success": True, "request_id": cursor.lastrowid, "status": "pending"}


def list_client_requests():
    with get_connection() as db:
        rows = db.execute(
            """SELECT r.id, r.phone_number, r.email, r.status, r.user_id,
                      r.created_at, r.linked_at, u.username
               FROM client_requests r
               LEFT JOIN users u ON u.id = r.user_id
               ORDER BY CASE WHEN r.status='pending' THEN 0 ELSE 1 END,
                        r.created_at DESC"""
        ).fetchall()
        return [dict(row) for row in rows]


def link_client_request(request_id, user_id):
    if not get_user(user_id):
        raise ValueError("Compte NEXUS introuvable.")
    raw_token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as db:
        request_row = db.execute(
            "SELECT id, status FROM client_requests WHERE id = ?", (request_id,)
        ).fetchone()
        if request_row is None:
            raise ValueError("Demande introuvable.")
        if request_row["status"] != "pending":
            raise ValueError("Cette demande a déjà été traitée.")
        db.execute(
            """INSERT INTO client_access_tokens(user_id,token_hash,created_at,revoked_at)
               VALUES(?,?,?,NULL)
               ON CONFLICT(user_id) DO UPDATE SET
                 token_hash=excluded.token_hash,
                 created_at=excluded.created_at,
                 revoked_at=NULL""",
            (user_id, digest, now)
        )
        db.execute(
            """UPDATE client_requests SET status='linked', user_id=?, linked_at=?
               WHERE id=? AND status='pending'""", (user_id, now, request_id)
        )
        db.commit()
    return {
        "success": True,
        "request_id": request_id,
        "user_id": user_id,
        "client_access_token": raw_token,
        "warning": "Copiez ce jeton maintenant : il ne sera plus affiché."
    }


def get_client_phone_for_user(user_id):
    """Numéro destinataire enregistré lors de la demande client liée au compte."""
    with get_connection() as db:
        row = db.execute(
            """SELECT phone_number FROM client_requests
               WHERE user_id = ? AND status = 'linked'
               ORDER BY linked_at DESC, id DESC LIMIT 1""",
            (user_id,)
        ).fetchone()
        return row["phone_number"] if row else None


def authenticate_client_token(raw_token):
    if not isinstance(raw_token, str) or len(raw_token) < 32 or len(raw_token) > 256:
        return None
    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    with get_connection() as db:
        row = db.execute(
            """SELECT user_id FROM client_access_tokens
               WHERE token_hash=? AND revoked_at IS NULL""", (digest,)
        ).fetchone()
        return int(row["user_id"]) if row else None
