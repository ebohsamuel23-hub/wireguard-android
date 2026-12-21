"""NEXUS VPN - Payment Management.

Aucune transaction réelle n'est lancée tant que les contrats API officiels,
les identifiants marchand et la vérification cryptographique ne sont pas
configurés et testés.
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


def get_payment_readiness():
    """Expose explicit activation gates; secrets alone never enable payments."""
    providers = {
        PaymentProvider.MTN_MOMO.value: {
            "enabled": False,
            "mode": "disabled",
            "credentials_present": bool(os.getenv("MTN_MOMO_CALLBACK_SECRET")),
            "api_integration": "not_implemented",
            "signature_verification": "not_implemented",
        },
        PaymentProvider.ORANGE_MONEY.value: {
            "enabled": False,
            "mode": "disabled",
            "credentials_present": bool(os.getenv("ORANGE_MONEY_CALLBACK_SECRET")),
            "api_integration": "not_implemented",
            "signature_verification": "not_implemented",
        },
        "stripe": {
            "enabled": False,
            "mode": "test_only" if os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_test_") else "disabled",
            "credentials_present": bool(os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_test_")),
            "api_integration": "checkout_test_implemented",
            "signature_verification": "webhook_hmac_implemented",
        },
    }
    return {
        "real_payments_enabled": False,
        "currency": "XAF",
        "providers": providers,
        "activation_requirements": [
            "Official merchant API documentation and account approval",
            "Server-side provider API integration",
            "Cryptographic callback verification",
            "Idempotent transaction processing",
            "End-to-end sandbox tests before production",
        ],
    }


def generate_payment_reference():
    """Créer une référence unique de paiement."""
    return "NEXUS-" + secrets.token_hex(8).upper()


def create_payment_request(user_id: int, amount: int, provider: str,
                           phone_number: str, plan_code: str):
    """Enregistrer une demande locale en attente, sans débiter le client."""
    if type(user_id) is not int or user_id <= 0:
        raise ValueError("Identifiant utilisateur invalide.")
    if type(amount) is not int or amount <= 0:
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
        raise ValueError(f"Montant incorrect. Prix du forfait : {plan.prix} FCFA.")

    reference = generate_payment_reference()
    try:
        payment = record_payment(
            user_id=user_id, amount=amount, provider=provider,
            transaction_id=reference, payment_status=PaymentStatus.PENDING.value,
            phone_number=phone_number, plan_code=plan_code
        )
    except ValueError:
        raise
    except Exception as exc:
        raise PaymentError("Impossible d'enregistrer la demande de paiement.") from exc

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
    """Fail closed until each provider's official signature scheme is implemented."""
    if not isinstance(payload, dict):
        raise PaymentError("Notification invalide.")
    if not signature:
        raise PaymentError("Signature absente.")
    if provider not in [p.value for p in PaymentProvider]:
        raise PaymentError("Fournisseur inconnu.")
    readiness = get_payment_readiness()["providers"][provider]
    if not readiness["credentials_present"]:
        raise PaymentError("Intégration officielle non configurée.")
    raise PaymentError("Vérification cryptographique officielle à intégrer.")


def confirm_payment(reference: str, verified: bool):
    """No manual or caller-supplied boolean can settle a payment."""
    if not reference:
        raise ValueError("Référence obligatoire.")
    if verified is not True:
        raise PaymentError("Paiement non vérifié.")
    raise PaymentError(
        "Confirmation refusée : validation officielle du fournisseur encore nécessaire."
    )


def get_payment_status(reference: str):
    """Consulter le statut d'un paiement."""
    if not isinstance(reference, str) or not reference.strip():
        raise ValueError("Référence obligatoire.")
    with get_connection() as db:
        row = db.execute(
            "SELECT * FROM payments WHERE transaction_id = ?",
            (reference.strip(),)
        ).fetchone()
    if not row:
        return {"reference": reference, "status": "not_found"}
    return dict(row)
