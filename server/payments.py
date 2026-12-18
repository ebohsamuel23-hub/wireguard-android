
"""
NEXUS VPN - Payment Management
Gestion sécurisée des paiements MTN MoMo et Orange Money.
"""

import os
import secrets
from datetime import datetime, timezone
from enum import Enum

from .database import record_payment, get_connection
from .quota import PLANS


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
    """Créer une référence unique de paiement."""
    return "NEXUS-" + secrets.token_hex(8).upper()


def create_payment_request(
    user_id: int,
    amount: int,
    provider: str,
    phone_number: str,
    plan_code: str
):
    """
    Enregistrer une demande de paiement.

    IMPORTANT :
    Cette fonction ne déclenche pas encore de paiement
    réel auprès de MTN ou Orange.
    """

    if not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("Identifiant utilisateur invalide.")

    if not isinstance(amount, int) or amount <= 0:
        raise ValueError("Montant invalide.")

    if provider not in [p.value for p in PaymentProvider]:
        raise ValueError("Fournisseur non supporté.")

    if not isinstance(phone_number, str):
        raise ValueError("Numéro de téléphone invalide.")

    phone_number = phone_number.strip()

    if not 6 <= len(phone_number) <= 20:
        raise ValueError("Numéro de téléphone invalide.")

    if not isinstance(plan_code, str) or plan_code not in PLANS:
        raise ValueError("Forfait inconnu.")

    plan = PLANS[plan_code]

    if amount != plan.prix:
        raise ValueError(
            f"Montant incorrect. Prix du forfait : {plan.prix} FCFA."
        )

    reference = generate_payment_reference()

    try:
        payment = record_payment(
            user_id=user_id,
            amount=amount,
            provider=provider,
            transaction_id=reference,
            payment_status=PaymentStatus.PENDING.value,
            phone_number=phone_number,
            plan_code=plan_code
        )
    except ValueError:
        raise
    except Exception as exc:
        raise PaymentError(
            "Impossible d'enregistrer la demande de paiement."
        ) from exc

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
        "created_at": payment["created_at"]
    }


def verify_provider_callback(provider, payload, signature):
    """
    Vérifier une notification officielle du fournisseur.

    La vérification cryptographique reste volontairement
    bloquée tant que les spécifications officielles
    MTN MoMo et Orange Money ne sont pas intégrées.
    """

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
        raise PaymentError(
            "Intégration officielle non configurée."
        )

    raise PaymentError(
        "Vérification cryptographique officielle à intégrer."
    )


def confirm_payment(reference: str, verified: bool):
    """
    Refuser toute confirmation manuelle non sécurisée.

    La confirmation devra être réalisée uniquement
    après validation d'une notification officielle.
    """

    if not reference:
        raise ValueError("Référence obligatoire.")

    if verified is not True:
        raise PaymentError("Paiement non vérifié.")

    raise PaymentError(
        "Confirmation refusée : validation officielle "
        "du fournisseur encore nécessaire."
    )


def get_payment_status(reference: str):
    """Consulter le statut d'un paiement."""

    if not isinstance(reference, str) or not reference.strip():
        raise ValueError("Référence obligatoire.")

    with get_connection() as db:
        row = db.execute(
            """
            SELECT *
            FROM payments
            WHERE transaction_id = ?
            """,
            (reference.strip(),)
        ).fetchone()

    if not row:
        return {
            "reference": reference,
            "status": "not_found"
        }

    return dict(row)
