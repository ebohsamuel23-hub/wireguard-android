"""NEXUS VPN - Payment Management.

Aucune transaction réelle n'est lancée tant que les contrats API officiels,
les identifiants marchand et la vérification cryptographique ne sont pas
configurés et testés.
"""
import os
import secrets
import uuid
from datetime import datetime, timezone
from enum import Enum

from .database import record_payment, get_connection, add_notification_event
from .quota import PLANS, TZ, fenetre_nuit
from .providers import mtn_momo
from .markets import get_market, get_market_plan_price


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
                "credentials_present": False,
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
                           phone_number: str, plan_code: str,
                           country_code: str = "CM"):
    """Enregistrer une demande et, si explicitement configuré, l'envoyer à MTN."""
    if type(user_id) is not int or user_id <= 0:
        raise ValueError("Identifiant utilisateur invalide.")
    if type(amount) is not int or amount <= 0:
        raise ValueError("Montant invalide.")
    if provider not in [p.value for p in PaymentProvider]:
        raise ValueError("Fournisseur non supporté.")
    if not isinstance(phone_number, str):
        raise ValueError("Numéro payeur invalide.")
    phone_number = phone_number.strip()
    if not 7 <= len(phone_number) <= 20 or not phone_number.startswith("+"):
        raise ValueError("Le numéro payeur doit être au format international (+...).")
    if not isinstance(plan_code, str) or plan_code not in PLANS:
        raise ValueError("Forfait inconnu.")
    market = get_market(country_code)
    if market is None:
        raise ValueError("Pays non pris en charge.")
    if provider not in market["providers"]:
        raise ValueError("Ce moyen de paiement n'est pas proposé dans ce pays.")
    quote = get_market_plan_price(country_code, plan_code)
    if quote["amount"] is None:
        raise PaymentError("Le tarif de ce forfait dans la devise locale doit être configuré avant le paiement.")
    if amount != quote["amount"]:
        raise ValueError("Montant incorrect. Prix local du forfait : {} {}.".format(
            quote["amount"], quote["currency"]
        ))

    reference = generate_payment_reference()
    provider_reference = None
    submission_status = "not_submitted"
    if provider == PaymentProvider.MTN_MOMO.value:
        readiness = mtn_momo.get_readiness().get(market["country_code"], {})
        if readiness.get("configured"):
            provider_reference = str(uuid.uuid4())

    try:
        payment = record_payment(
            user_id=user_id, amount=amount, provider=provider,
            transaction_id=reference, payment_status=PaymentStatus.PENDING.value,
            phone_number=phone_number, plan_code=plan_code,
            country_code=market["country_code"], currency=quote["currency"],
            provider_reference=provider_reference,
        )
    except ValueError:
        raise
    except Exception as exc:
        raise PaymentError("Impossible d'enregistrer la demande de paiement.") from exc

    if provider == PaymentProvider.MTN_MOMO.value and provider_reference:
        try:
            result = mtn_momo.request_to_pay(
                market["country_code"], phone_number, amount, provider_reference,
                "NEXUS " + plan_code, "Forfait NEXUS",
            )
            submission_status = "accepted_pending_customer_confirmation"
        except (PaymentError, mtn_momo.MomoError):
            # Une coupure réseau peut survenir après acceptation par MTN.
            # Garder la transaction en attente et réconcilier avec la même référence.
            submission_status = "submission_unknown_check_status"
    elif provider == PaymentProvider.ORANGE_MONEY.value:
        submission_status = "blocked_merchant_api_not_integrated"
    else:
        submission_status = "connector_disabled_or_credentials_missing"

    return {
        "reference": reference,
        "payment_id": payment["payment_id"],
        "user_id": user_id,
        "amount": amount,
        "currency": quote["currency"],
        "country_code": market["country_code"],
        "provider": provider,
        "phone_number": phone_number,
        "plan_code": plan_code,
        "provider_reference": provider_reference,
        "submission_status": submission_status,
        "status": PaymentStatus.PENDING.value,
        "created_at": payment["created_at"],
    }


def sync_mtn_payment_status(reference: str):
    """Vérifier le statut auprès de MTN puis activer le forfait une seule fois."""
    if not isinstance(reference, str) or not reference.strip():
        raise ValueError("Référence obligatoire.")
    with get_connection() as db:
        payment = db.execute(
            "SELECT * FROM payments WHERE transaction_id = ?",
            (reference.strip(),)
        ).fetchone()
    if not payment:
        raise ValueError("Paiement introuvable.")
    payment = dict(payment)
    if payment["provider"] != PaymentProvider.MTN_MOMO.value:
        raise PaymentError("La synchronisation MTN ne concerne que les paiements MTN.")
    if payment["status"] == PaymentStatus.PAID.value:
        return {"reference": reference, "status": "paid", "already_processed": True}
    if not payment.get("country_code") or not payment.get("provider_reference"):
        raise PaymentError("Aucune demande MTN n'a été envoyée pour cette transaction.")
    try:
        result = mtn_momo.get_request_status(
            payment["country_code"], payment["provider_reference"]
        )
    except mtn_momo.MomoError as exc:
        raise PaymentError(str(exc)) from exc
    if result["status"] == PaymentStatus.PENDING.value:
        return {"reference": reference, "status": "pending"}
    if result["status"] == PaymentStatus.FAILED.value:
        with get_connection() as db:
            db.execute(
                "UPDATE payments SET status = 'failed' WHERE id = ? AND status = 'pending'",
                (payment["id"],)
            )
            db.commit()
        return {"reference": reference, "status": "failed"}

    quote = get_market_plan_price(payment["country_code"], payment["plan_code"])
    from decimal import Decimal, InvalidOperation
    try:
        provider_amount = Decimal(str(result.get("amount", "")))
    except InvalidOperation:
        provider_amount = None
    if (result["status"] != PaymentStatus.PAID.value
            or provider_amount != Decimal(payment["amount"])
            or result.get("currency") != payment["currency"]
            or result.get("external_id") != payment["provider_reference"]
            or quote["amount"] != payment["amount"]
            or quote["currency"] != payment["currency"]):
        raise PaymentError("Les détails du paiement MTN ne correspondent pas au forfait NEXUS.")
    plan = PLANS[payment["plan_code"]]
    now = datetime.now(timezone.utc)
    if plan.nuit:
        _, local_end = fenetre_nuit(now.astimezone(TZ))
        expires = local_end.astimezone(timezone.utc)
    else:
        expires = now + plan.duree
    with get_connection() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute(
            "SELECT * FROM payments WHERE id = ?", (payment["id"],)
        ).fetchone()
        if not current:
            raise PaymentError("Transaction NEXUS introuvable.")
        if current["status"] == PaymentStatus.PAID.value:
            return {"reference": reference, "status": "paid", "already_processed": True}
        if current["status"] != PaymentStatus.PENDING.value:
            raise PaymentError("Cette transaction n'est plus en attente.")
        user = db.execute(
            "SELECT public_key FROM users WHERE id = ?", (payment["user_id"],)
        ).fetchone()
        if not user:
            raise PaymentError("Compte NEXUS introuvable.")
        db.execute("UPDATE payments SET status = 'paid' WHERE id = ?", (payment["id"],))
        db.execute(
            """UPDATE users SET plan_id = ?, expires_at = ?, quota_bytes = ?,
               used_bytes = 0, active = ? WHERE id = ?""",
            (payment["plan_code"], expires.isoformat(), plan.quota,
             1 if user["public_key"] else 0, payment["user_id"]),
        )
        add_notification_event(
            db, payment["user_id"], "payment_confirmed", "Paiement confirmé",
            "Ton paiement NEXUS a été confirmé.",
            "payment-confirmed:{}".format(payment["id"])
        )
        add_notification_event(
            db, payment["user_id"], "plan_activated", "Forfait activé",
            "Ton forfait {} est maintenant pris en compte.".format(payment["plan_code"]),
            "plan-activated:{}".format(payment["id"])
        )
        db.commit()
    return {
        "reference": reference,
        "status": "paid",
        "user_id": payment["user_id"],
        "plan_code": payment["plan_code"],
        "active": bool(user["public_key"]),
        "expires_at": expires.isoformat(),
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
