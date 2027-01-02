"""Stripe Checkout sandbox integration for NEXUS. Only sk_test_ keys are accepted."""
import hashlib
import hmac
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from .database import get_connection, get_user, record_payment, add_notification_event
from .payments import generate_payment_reference
from .quota import PLANS, TZ, fenetre_nuit


class StripeCheckoutError(Exception):
    pass


def _settings():
    key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
    success_url = os.getenv("STRIPE_SUCCESS_URL", "").strip()
    cancel_url = os.getenv("STRIPE_CANCEL_URL", "").strip()
    if not key.startswith("sk_test_"):
        raise StripeCheckoutError("Une cle Stripe de TEST (sk_test_) est requise.")
    if not webhook_secret or not success_url.startswith("https://") or not cancel_url.startswith("https://"):
        raise StripeCheckoutError("Configurez STRIPE_WEBHOOK_SECRET, STRIPE_SUCCESS_URL et STRIPE_CANCEL_URL.")
    return key, webhook_secret, success_url, cancel_url


def create_test_checkout(user_id: int, plan_code: str):
    key, _, success_url, cancel_url = _settings()
    if not get_user(user_id):
        raise ValueError("Utilisateur introuvable.")
    if plan_code not in PLANS:
        raise ValueError("Forfait inconnu.")
    plan = PLANS[plan_code]
    reference = generate_payment_reference()
    record_payment(
        user_id=user_id, amount=plan.prix, provider="stripe",
        transaction_id=reference, payment_status="pending",
        phone_number=None, plan_code=plan_code,
    )
    fields = {
        "mode": "payment",
        "success_url": success_url + ("&" if "?" in success_url else "?") + "session_id={CHECKOUT_SESSION_ID}",
        "cancel_url": cancel_url,
        "client_reference_id": reference,
        "line_items[0][price_data][currency]": "xaf",
        "line_items[0][price_data][unit_amount]": str(plan.prix),
        "line_items[0][price_data][product_data][name]": "NEXUS - " + plan_code,
        "line_items[0][quantity]": "1",
        "metadata[reference]": reference,
        "metadata[user_id]": str(user_id),
        "metadata[plan_code]": plan_code,
    }
    request = urllib.request.Request(
        "https://api.stripe.com/v1/checkout/sessions",
        data=urllib.parse.urlencode(fields).encode(),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            session = json.loads(response.read().decode())
    except Exception as exc:
        raise StripeCheckoutError("Stripe Checkout test n'a pas pu creer la session.") from exc
    if not session.get("id") or not session.get("url"):
        raise StripeCheckoutError("Reponse Stripe Checkout invalide.")
    return {
        "reference": reference, "checkout_session_id": session["id"],
        "checkout_url": session["url"], "amount": plan.prix,
        "currency": "XAF", "plan_code": plan_code,
        "status": "pending", "mode": "test",
    }


def _verify_signature(payload: bytes, signature_header: str, secret: str):
    parts = {}
    for item in signature_header.split(","):
        if "=" in item:
            key, value = item.split("=", 1)
            parts.setdefault(key, []).append(value)
    try:
        timestamp = int(parts["t"][0])
        signatures = parts["v1"]
    except (KeyError, ValueError, IndexError) as exc:
        raise StripeCheckoutError("Signature Stripe absente ou invalide.") from exc
    if abs(time.time() - timestamp) > 300:
        raise StripeCheckoutError("Signature Stripe expiree.")
    expected = hmac.new(
        secret.encode(), str(timestamp).encode() + b"." + payload, hashlib.sha256
    ).hexdigest()
    if not any(hmac.compare_digest(expected, candidate) for candidate in signatures):
        raise StripeCheckoutError("Signature Stripe invalide.")


def process_verified_webhook(payload: bytes, signature_header: str):
    _, webhook_secret, _, _ = _settings()
    _verify_signature(payload, signature_header, webhook_secret)
    try:
        event = json.loads(payload.decode())
        event_type = event["type"]
        session = event["data"]["object"]
    except (ValueError, KeyError, TypeError) as exc:
        raise StripeCheckoutError("Evenement Stripe mal forme.") from exc
    if event_type != "checkout.session.completed":
        return {"received": True, "ignored": True, "event_type": event_type}
    if session.get("livemode") is not False:
        raise StripeCheckoutError("Seules les sessions Stripe de test sont acceptees.")
    if session.get("payment_status") != "paid":
        raise StripeCheckoutError("La session Checkout n'est pas payee.")
    metadata = session.get("metadata") or {}
    reference = metadata.get("reference")
    try:
        user_id = int(metadata.get("user_id", ""))
        plan_code = metadata.get("plan_code")
    except (TypeError, ValueError) as exc:
        raise StripeCheckoutError("Metadonnees de paiement invalides.") from exc
    if not reference or plan_code not in PLANS:
        raise StripeCheckoutError("Reference ou forfait invalide.")
    plan = PLANS[plan_code]
    if session.get("currency", "").lower() != "xaf" or session.get("amount_total") != plan.prix:
        raise StripeCheckoutError("Montant ou devise Stripe incorrects.")
    with get_connection() as db:
        payment = db.execute(
            "SELECT * FROM payments WHERE transaction_id = ?", (reference,)
        ).fetchone()
        if (not payment or payment["user_id"] != user_id
                or payment["plan_code"] != plan_code or payment["amount"] != plan.prix
                or payment["provider"] != "stripe"):
            raise StripeCheckoutError("Paiement NEXUS introuvable ou incoherent.")
        if payment["status"] == "paid":
            return {"received": True, "already_processed": True, "reference": reference}
        if payment["status"] != "pending":
            raise StripeCheckoutError("Ce paiement n'est plus en attente.")
        now = datetime.now(timezone.utc)
        if plan.nuit:
            _, local_end = fenetre_nuit(now.astimezone(TZ))
            expires = local_end.astimezone(timezone.utc)
        else:
            expires = now + plan.duree
        user = db.execute(
            "SELECT public_key FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if not user:
            raise StripeCheckoutError("Compte NEXUS introuvable.")
        db.execute("UPDATE payments SET status = 'paid' WHERE id = ?", (payment["id"],))
        db.execute(
            """UPDATE users SET plan_id = ?, expires_at = ?, quota_bytes = ?,
               used_bytes = 0, active = ? WHERE id = ?""",
            (plan_code, expires.isoformat(), plan.quota,
             1 if user["public_key"] else 0, user_id),
        )
        add_notification_event(
            db, user_id, "payment_confirmed", "Paiement confirmé",
            "Ton paiement NEXUS a été confirmé.",
            "payment-confirmed:{}".format(payment["id"])
        )
        add_notification_event(
            db, user_id, "plan_activated", "Forfait activé",
            "Ton forfait {} est maintenant pris en compte.".format(plan_code),
            "plan-activated:{}".format(payment["id"])
        )
        db.commit()
    return {
        "received": True, "paid": True, "reference": reference,
        "user_id": user_id, "plan_code": plan_code,
        "active": bool(user["public_key"]), "expires_at": expires.isoformat(),
    }
