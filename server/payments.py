
import os
import logging
import secrets
from datetime import datetime, timezone
from enum import Enum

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
    """Génère une référence unique de paiement."""
    return "NEXUS-" + secrets.token_hex(8).upper()


def create_payment_request(
    user_id: int,
    amount: int,
    provider: str,
    phone_number: str,
    plan_code: str
):
    """Prépare une demande de paiement en attente."""

    if not user_id or amount <= 0:
        raise ValueError("Utilisateur ou montant invalide.")

    if provider not in [p.value for p in PaymentProvider]:
        raise ValueError("Fournisseur de paiement non supporté.")

    if not phone_number or not plan_code:
        raise ValueError("Téléphone et forfait obligatoires.")

    return {
        "reference": generate_payment_reference(),
        "user_id": user_id,
        "amount": amount,
        "currency": "XAF",
        "provider": provider,
        "phone_number": phone_number,
        "plan_code": plan_code,
        "status": PaymentStatus.PENDING.value,
        "created_at": datetime.now(timezone.utc).isoformat()
    }


def verify_provider_callback(
    provider: str,
    payload: dict,
    signature: str
):
    """
    Vérification à compléter avec la documentation officielle
    et la signature cryptographique du fournisseur.

    Refuse toute confirmation tant que l'intégration réelle
    n'est pas configurée.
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
            "Intégration officielle du fournisseur non configurée."
        )

    # La vérification cryptographique dépend du protocole officiel.
    # Ne jamais accepter un paiement sur la seule présence d'une signature.
    raise PaymentError(
        "Vérification cryptographique officielle à intégrer."
    )


def confirm_payment(reference: str, verified: bool):
    """
    Cette fonction ne confirme rien sans vérification externe.
    La mise à jour définitive devra être effectuée en base de données.
    """

    if not reference:
        raise ValueError("Référence de paiement obligatoire.")

    if verified is not True:
        raise PaymentError("Paiement non vérifié.")

    raise PaymentError(
        "Confirmation impossible : vérification et transaction "
        "en base de données non encore intégrées."
    )


def get_payment_status(reference: str):
    """La lecture du statut sera reliée à la base de données."""

    if not reference:
        raise ValueError("Référence obligatoire.")

    return {
        "reference": reference,
        "status": PaymentStatus.PENDING.value,
        "message": "Recherche en base de données à intégrer."
    }
