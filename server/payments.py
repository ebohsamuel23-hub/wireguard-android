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
from .providers import mtn_momo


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
    """État technique par fournisseur et par marché, sans exposer les secrets."""
    mtn_markets = mtn_momo.get_readiness()
    mtn_configured = any(item["configured"] for item in mtn_markets.values())
    orange_credentials = bool(os.getenv("ORANGE_MONEY_MERCHANT_ID")) and bool(
        os.getenv("ORANGE_MONEY_API_TOKEN")
    )
    return {
        "real_payments_enabled": False,
        "providers": {
            PaymentProvider.MTN_MOMO.value: {
                "enabled": False,
                "mode": "disabled",
                "credentials_present": mtn_configured,
                "api_integration": "request_to_pay_and_status_polling_implemented",
                "signature_verification": "authenticated_status_polling",
                "markets": mtn_markets,
                "activation_gate": "manual_end_to_end_validation_required",
            },
            PaymentProvider.ORANGE_MONEY.value: {
                "enabled": False,
                "mode": "disabled",
                "credentials_present": orange_credentials,
                "api_integration": "awaiting_country_merchant_api_contract",
                "signature_verification": "not_implemented",
                "activation_gate": "merchant_approval_and_official_api_credentials_required",
            },
            "stripe": {
                "enabled": False,
                "mode": "test_only" if os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_test_") else "disabled",
                "credentials_present": bool(os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_test_")),
                "api_integration": "checkout_test_implemented",
                "signature_verification": "webhook_hmac_implemented",
            },
        },
        "activation_requirements": [
            "Merchant approval and credentials for each country/operator",
            "Successful end-to-end sandbox tests",
            "Production credentials and provider go-live approval",
            "Idempotent settlement and VPN provisioning validation",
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
