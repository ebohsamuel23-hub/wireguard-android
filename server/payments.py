
import os
import logging
import secrets
from datetime import datetime, timezone
from enum import Enum

from database import record_payment, get_connection

logger = logging.getLogger("nexus.payments")


class PaymentStatus(str, Enum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PaymentProvider(str, Enum):
    MTN_MOMO = "mtn_momo"
    ORANGE_MONEY = "orange_money"


class PaymentError(Exception):
    pass


def generate_payment_reference():
    return "NEXUS-" + secrets.token_hex(8).upper()


def create_payment_request(
    user_id: int,
    amount: int,
    provider: str,
    phone_number: str,
    plan_code: str
):
    if not user_id or amount <= 0:
        raise ValueError("Utilisateur ou montant invalide.")

    if provider not in [p.value for p in PaymentProvider]:
        raise ValueError("Fournisseur non supporté.")

    if not phone_number or not plan_code:
        raise ValueError("Téléphone et forfait obligatoires.")

    reference = generate_payment_reference()

    payment = record_payment(
        user_id=user_id,
        amount=amount,
        provider=provider,
        transaction_id=reference,
        payment_status=PaymentStatus.PENDING.value
    )

    return {
        "reference": reference,
        "payment_id": payment["payment_id"],
        "user_id": user_id,
        "amount": amount,
        "currency": "XAF",
        "provider": provider,
        "phone_number": phone_number,
        "plan_code": plan_code,
        "status": PaymentStatus.PENDING.value,
        "created_at": datetime.now(timezone.utc).isoformat()
    }


def verify_provider_callback(provider, payload, signature):
    if not isinstance(payload, dict):
        raise PaymentError("Notification invalide.")

    if not signature:
        raise PaymentError("Signature absente.")

    if provider == PaymentProvider.MTN_MOMO.value:
        secret = os.getenv("MTN_MOMO_CALLBACK_SECRET")
    elif provider == PaymentProvider.ORANGE_MONEY.value:
        secret = os.getenv("ORANGE_MONEY_CALLBACK_SECRET")
    else:
        raise PaymentError("Fournisseur inconnu.")

    if not secret:
        raise PaymentError("Intégration officielle non configurée.")

    raise PaymentError(
        "Vérification cryptographique officielle à intégrer."
    )


def confirm_payment(reference: str, verified: bool):
    if not reference:
        raise ValueError("Référence obligatoire.")

    if verified is not True:
        raise PaymentError("Paiement non vérifié.")

    raise PaymentError(
        "Confirmation refusée : validation officielle du fournisseur "
        "encore nécessaire."
    )


def get_payment_status(reference: str):
    if not reference:
        raise ValueError("Référence obligatoire.")

    with get_connection() as db:
        row = db.execute(
            "SELECT * FROM payments WHERE transaction_id = ?",
            (reference,)
        ).fetchone()

    if not row:
        return {
            "reference": reference,
            "status": "not_found"
        }

    return dict(row)
