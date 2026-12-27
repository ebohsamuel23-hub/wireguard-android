"""Firebase Phone Authentication bridge for NEXUS.

The Android Firebase SDK sends/verifies the SMS OTP. The backend never sends
or stores OTP codes; it verifies the signed Firebase ID token server-side.
"""
import base64
import hashlib
import hmac
import json
import os
import time
from threading import Lock

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/auth/firebase", tags=["authentication"])
_firebase_app = None
_firebase_lock = Lock()


def _get_firebase_app():
    """Initialize Firebase Admin lazily so local tests need no cloud credentials."""
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    with _firebase_lock:
        if _firebase_app is not None:
            return _firebase_app

        try:
            import firebase_admin
            from firebase_admin import credentials
        except ImportError as exc:
            raise RuntimeError("firebase-admin n'est pas installé") from exc

        service_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON")
        project_id = os.environ.get("FIREBASE_PROJECT_ID")
        if service_json:
            try:
                service_account = json.loads(service_json)
                credential = credentials.Certificate(service_account)
            except (ValueError, TypeError) as exc:
                raise RuntimeError("FIREBASE_SERVICE_ACCOUNT_JSON est invalide") from exc
            options = {"projectId": project_id or service_account.get("project_id")}
            _firebase_app = firebase_admin.initialize_app(credential, options=options)
        else:
            # Supports GOOGLE_APPLICATION_CREDENTIALS / workload identity.
            options = {"projectId": project_id} if project_id else None
            _firebase_app = firebase_admin.initialize_app(options=options)
        return _firebase_app


def verify_firebase_phone_token(id_token: str) -> dict:
    """Verify signature, expiry and revocation; accept only verified phone identities."""
    try:
        from firebase_admin import auth as firebase_auth
        claims = firebase_auth.verify_id_token(
            id_token, app=_get_firebase_app(), check_revoked=True
        )
    except Exception as exc:
        raise ValueError("Jeton Firebase invalide ou expiré") from exc

    uid = claims.get("uid")
    phone_number = claims.get("phone_number")
    if not uid or not phone_number:
        raise ValueError("Le jeton ne contient pas d'identité téléphonique")
    if claims.get("phone_number_verified") is False:
        raise ValueError("Le numéro de téléphone n'est pas vérifié")
    return {"firebase_uid": uid, "phone_number": phone_number}


def get_or_create_phone_account(firebase_uid: str, phone_number: str) -> dict:
    """Create the account once, or update its verified phone after a SIM change."""
    from .database import get_connection

    with get_connection() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS phone_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                firebase_uid TEXT NOT NULL UNIQUE,
                phone_number TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                last_login_at TEXT NOT NULL
            )
        """)
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        row = db.execute(
            "SELECT id, phone_number FROM phone_accounts WHERE firebase_uid = ?",
            (firebase_uid,),
        ).fetchone()

        if row:
            try:
                db.execute("""
                    UPDATE phone_accounts
                    SET phone_number = ?, last_login_at = ?
                    WHERE firebase_uid = ?
                """, (phone_number, now, firebase_uid))
            except Exception as exc:
                raise ValueError("Ce numéro est déjà associé à un autre compte") from exc
            return {"account_id": row["id"], "phone_number": phone_number, "created": False}

        try:
            cursor = db.execute("""
                INSERT INTO phone_accounts
                    (firebase_uid, phone_number, created_at, last_login_at)
                VALUES (?, ?, ?, ?)
            """, (firebase_uid, phone_number, now, now))
        except Exception as exc:
            raise ValueError("Ce numéro est déjà associé à un autre compte") from exc
        return {"account_id": cursor.lastrowid, "phone_number": phone_number, "created": True}


class FirebaseSessionRequest(BaseModel):
    id_token: str = Field(min_length=100, max_length=10000)


@router.post("/session")
def create_firebase_session(data: FirebaseSessionRequest):
    """Exchange a verified Firebase phone token for the NEXUS account identity."""
    try:
        identity = verify_firebase_phone_token(data.id_token)
        account = get_or_create_phone_account(
            identity["firebase_uid"], identity["phone_number"]
        )
        session = create_session_token(
            account_id=account["account_id"],
            firebase_uid=identity["firebase_uid"],
            phone_number=account["phone_number"],
        )
        return {
            "authenticated": True,
            "account_id": account["account_id"],
            "phone_number": account["phone_number"],
            "created": account["created"],
            "auth_provider": "firebase_phone",
            "session_token": session,
            "token_type": "Bearer",
            "expires_in": 3600,
        }
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

 
SESSION_TTL_SECONDS = 3600


def _session_secret() -> bytes:
    secret = os.environ.get("NEXUS_SESSION_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError("NEXUS_SESSION_SECRET doit contenir au moins 32 octets")
    return secret.encode("utf-8")


def create_session_token(account_id: int, firebase_uid: str, phone_number: str) -> str:
    """Create a one-hour signed NEXUS bearer token; no session secret means no login."""
    now = int(time.time())
    payload = {
        "sub": int(account_id),
        "firebase_uid": firebase_uid,
        "phone_number": phone_number,
        "iat": now,
        "exp": now + SESSION_TTL_SECONDS,
        "iss": "nexus",
        "aud": "nexus-api",
    }
    body = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).rstrip(b"=")
    signature = hmac.new(_session_secret(), body, hashlib.sha256).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=")
    return (body + b"." + encoded_signature).decode("ascii")


def verify_session_token(token: str) -> dict:
    """Verify signature, issuer, audience and expiry of a NEXUS bearer token."""
    try:
        body_part, signature_part = token.encode("ascii").split(b".", 1)
        supplied_signature = base64.urlsafe_b64decode(
            signature_part + b"=" * (-len(signature_part) % 4)
        )
        expected_signature = hmac.new(
            _session_secret(), body_part, hashlib.sha256
        ).digest()
        if not hmac.compare_digest(supplied_signature, expected_signature):
            raise ValueError("Signature invalide")
        payload = json.loads(base64.urlsafe_b64decode(
            body_part + b"=" * (-len(body_part) % 4)
        ))
        if payload.get("iss") != "nexus" or payload.get("aud") != "nexus-api":
            raise ValueError("Jeton destiné à un autre service")
        if not isinstance(payload.get("exp"), int) or payload["exp"] <= int(time.time()):
            raise ValueError("Session expirée")
        if not isinstance(payload.get("sub"), int) or payload["sub"] <= 0:
            raise ValueError("Identité de session invalide")
        return payload
    except RuntimeError:
        raise
    except Exception as exc:
        raise ValueError("Jeton de session invalide ou expiré") from exc
