
"""
NEXUS VPN - Backend API
Point d'entrée principaldu serveur.
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from .database import (
    init_db,
    dashboard_stats,
    get_users,
    create_user,
    update_user_status,
    expire_due_plans,
    get_user,
    link_user_public_key,
)

from .auth import require_admin
from .client_identity import init_client_identity
from .client_requests import (
    init_client_requests,
    create_client_request,
    list_client_requests,
    link_client_request,
    authenticate_client_token,
    get_client_phone_for_user,
)
from .database import get_user_notifications, mark_notification_read
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi import Security

from .wireguard import (
    get_peer,
    get_server_status,
    disable_peer,
    WireGuardError,
    WireGuardNotConfigured,
)

from .scheduler import (
    start_scheduler,
    stop_scheduler,
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialisation et arrêt du backend."""

    init_db()
    init_client_identity()
    init_client_requests()
    expire_due_plans()

    await start_scheduler()

    try:
        yield
    finally:
        await stop_scheduler()


app = FastAPI(
    title="NEXUS VPN API",
    description="Backend de gestion des abonnements NEXUS VPN",
    version="0.2.0",
    lifespan=lifespan,
)


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    plan_id: str = Field(min_length=1, max_length=50)


class UserStatusUpdate(BaseModel):
    active: bool


class WireGuardLink(BaseModel):
    public_key: str = Field(min_length=44, max_length=44, pattern=r"^[A-Za-z0-9+/]{43}=$")


@app.get("/")
def root():
    return {
        "service": "NEXUS VPN",
        "status": "online",
        "version": "0.2.0",
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "nexus-backend",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/admin/dashboard")
def admin_dashboard(admin=Depends(require_admin)):
    expire_due_plans()

    try:
        return dashboard_stats()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Impossible de charger le tableau de bord",
        ) from exc


@app.get("/admin/users")
def admin_users(admin=Depends(require_admin)):
    expire_due_plans()

    try:
        return get_users()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Impossible de charger les utilisateurs",
        ) from exc


@app.post("/admin/users", status_code=status.HTTP_201_CREATED)
def admin_create_user(
    data: UserCreate,
    admin=Depends(require_admin),
):
    try:
        return create_user(
            username=data.username,
            plan_id=data.plan_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Impossible de créer l'utilisateur",
        ) from exc


@app.patch("/admin/users/{user_id}/status")
def admin_update_user_status(
    user_id: int,
    data: UserStatusUpdate,
    admin=Depends(require_admin),
):
    try:
        if data.active:
            user = get_user(user_id)
            if not user:
                raise HTTPException(status_code=404, detail="Utilisateur introuvable")
            if not user.get("public_key"):
                raise HTTPException(
                    status_code=409,
                    detail="Impossible d'activer un compte sans clé WireGuard associée.",
                )
            try:
                peer = get_peer(user["public_key"])
            except (WireGuardError, WireGuardNotConfigured) as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            if peer is None:
                raise HTTPException(
                    status_code=409,
                    detail="Impossible d'activer le compte : peer absent de WireGuard.",
                )

        result = update_user_status(
            user_id=user_id,
            active=data.active,
        )

        if not result:
            raise HTTPException(
                status_code=404,
                detail="Utilisateur introuvable",
            )

        user = get_user(user_id)
        peer_removed = False
        if not data.active and user and user.get("public_key"):
            try:
                disable_peer(user["public_key"])
                peer_removed = True
            except (WireGuardError, WireGuardNotConfigured):
                # Le compte est déjà bloqué en base ; le moniteur réessaiera.
                pass

        return {
            "success": True,
            "user_id": user_id,
            "active": data.active,
            "peer_removed": peer_removed,
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Impossible de modifier le statut",
        ) from exc


@app.get("/admin/wireguard")
def admin_wireguard_status(admin=Depends(require_admin)):
    return get_server_status()


@app.post("/admin/users/{user_id}/wireguard")
def admin_link_wireguard_peer(
    user_id: int,
    data: WireGuardLink,
    admin=Depends(require_admin),
):
    try:
        peer = get_peer(data.public_key)
        if peer is None:
            raise HTTPException(
                status_code=404,
                detail="Ce peer n'est pas présent sur l'interface WireGuard.",
            )
        user = link_user_public_key(
            user_id,
            data.public_key,
            peer["transfer_rx"],
            peer["transfer_tx"],
        )
        return {
            "success": True,
            "user_id": user_id,
            "username": user["username"],
            "public_key": data.public_key,
            "message": "Peer associé. Le suivi du quota démarre au prochain relevé.",
        }
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (WireGuardError, WireGuardNotConfigured) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/admin/maintenance/expire")
def admin_expire_plans(admin=Depends(require_admin)):
    try:
        result = expire_due_plans()
        removed = 0
        for public_key in result.pop("public_keys", []):
            try:
                disable_peer(public_key)
                removed += 1
            except (WireGuardError, WireGuardNotConfigured):
                pass
        result["peers_disabled"] = removed

        return {
            "success": True,
            "result": result,
        }
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Erreur pendant la vérification des forfaits",
        ) from exc

from .payments import (
    create_payment_request,
    get_payment_status,
    PaymentError,
    get_payment_readiness,
    sync_mtn_payment_status,
)
from .database import get_payments


class PaymentCreate(BaseModel):
    user_id: int = Field(gt=0)
    amount: int = Field(gt=0)
    provider: str
    phone_number: str = Field(min_length=6, max_length=20)
    plan_code: str = Field(min_length=1, max_length=50)
    country_code: str = Field(default="CM", min_length=2, max_length=2)


@app.get("/admin/payments/readiness")
def admin_payment_readiness(admin=Depends(require_admin)):
    """État réel des intégrations, sans exposer les secrets."""
    return get_payment_readiness()


@app.get("/admin/payments")
def admin_payments(admin=Depends(require_admin)):
    try:
        return get_payments()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Impossible de charger les paiements",
        ) from exc


@app.post("/admin/payments", status_code=status.HTTP_201_CREATED)
def admin_create_payment(
    data: PaymentCreate,
    admin=Depends(require_admin),
):
    try:
        return create_payment_request(
            user_id=data.user_id,
            amount=data.amount,
            provider=data.provider,
            phone_number=data.phone_number,
            plan_code=data.plan_code,
            country_code=data.country_code,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc
    except PaymentError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Impossible de créer le paiement",
        ) from exc


@app.get("/admin/payments/{reference}")
def admin_payment_status(
    reference: str,
    admin=Depends(require_admin),
):
    try:
        result = get_payment_status(reference)
        if result.get("status") == "not_found":
            raise HTTPException(
                status_code=404,
                detail="Paiement introuvable",
            )
        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Impossible de consulter le paiement",
        ) from exc


# Stripe is deliberately limited to TEST secret keys by stripe_checkout.py.
from .stripe_checkout import (
    create_test_checkout,
    process_verified_webhook,
    StripeCheckoutError,
)

class StripeCheckoutCreate(BaseModel):
    user_id: int = Field(gt=0)
    plan_code: str = Field(min_length=1, max_length=50)


@app.post("/admin/payments/stripe/test-checkout", status_code=status.HTTP_201_CREATED)
def admin_create_stripe_test_checkout(
    data: StripeCheckoutCreate,
    admin=Depends(require_admin),
):
    try:
        return create_test_checkout(data.user_id, data.plan_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except StripeCheckoutError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/payments/stripe/webhook")
async def stripe_test_webhook(request: Request):
    payload = await request.body()
    signature = request.headers.get("Stripe-Signature", "")
    try:
        return process_verified_webhook(payload, signature)
    except StripeCheckoutError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


from .markets import get_payment_markets, get_market_plan_price


@app.get("/payments/markets")
def public_payment_markets():
    """Liste les marchés et opérateurs prévus, sans prétendre activer les paiements."""
    return get_payment_markets()


class PaymentQuoteRequest(BaseModel):
    country_code: str = Field(min_length=2, max_length=2)
    plan_code: str = Field(min_length=1, max_length=50)


@app.post("/payments/quote")
def public_payment_quote(data: PaymentQuoteRequest):
    """Prix du forfait dans la devise locale, sans lancer de paiement."""
    try:
        return get_market_plan_price(data.country_code, data.plan_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/admin/payments/{reference}/sync")
def admin_sync_payment(reference: str, admin=Depends(require_admin)):
    """Synchroniser un paiement MTN avec son statut authentifié côté fournisseur."""
    try:
        return sync_mtn_payment_status(reference)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PaymentError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc




# Demandes client : numéro + e-mail, sans envoi de SMS ni d'e-mail automatique.
class ClientRequestCreate(BaseModel):
    phone_number: str = Field(min_length=6, max_length=25)
    email: str = Field(min_length=5, max_length=254)


class ClientRequestLink(BaseModel):
    user_id: int = Field(gt=0)


client_bearer = HTTPBearer(auto_error=False)


@app.post("/client-requests", status_code=status.HTTP_201_CREATED)
def public_create_client_request(data: ClientRequestCreate):
    try:
        return create_client_request(data.phone_number, data.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/admin/client-requests")
def admin_list_client_requests(admin=Depends(require_admin)):
    return list_client_requests()


@app.post("/admin/client-requests/{request_id}/link")
def admin_link_client_request(
    request_id: int,
    data: ClientRequestLink,
    admin=Depends(require_admin),
):
    try:
        return link_client_request(request_id, data.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def require_client(
    credentials: HTTPAuthorizationCredentials = Security(client_bearer),
):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Jeton client requis")
    user_id = authenticate_client_token(credentials.credentials)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Jeton client invalide")
    return user_id


@app.get("/client/notifications")
def client_notifications(user_id: int = Depends(require_client)):
    return get_user_notifications(user_id)


class NotificationRead(BaseModel):
    notification_id: int = Field(gt=0)


@app.post("/client/notifications/read")
def client_mark_notification_read(
    data: NotificationRead,
    user_id: int = Depends(require_client),
):
    changed = mark_notification_read(user_id, data.notification_id)
    if not changed:
        raise HTTPException(status_code=404, detail="Notification introuvable ou déjà lue")
    return {"success": True}


# Authenticated client checkout: the recipient is the phone already linked
# to this account; the app cannot choose an arbitrary beneficiary or amount.
import os
import re
from .markets import get_market_plan_price


class ClientPaymentCreate(BaseModel):
    provider: str = Field(min_length=3, max_length=30)
    payer_phone_number: str = Field(min_length=6, max_length=25)
    recipient_phone_number: str = Field(min_length=6, max_length=25)
    plan_code: str = Field(min_length=1, max_length=50)
    country_code: str = Field(default="CM", min_length=2, max_length=2)


def _normalize_payment_phone(value):
    return re.sub(r"[\s().-]", "", str(value))


@app.post("/client/payments", status_code=status.HTTP_201_CREATED)
def client_create_payment(
    data: ClientPaymentCreate,
    user_id: int = Depends(require_client),
):
    """Create a payment for the authenticated account; amount is server-calculated."""
    if os.getenv("NEXUS_CLIENT_PAYMENTS_ENABLED", "").lower() != "true":
        raise HTTPException(
            status_code=503,
            detail="Le paiement client reste désactivé jusqu'à la validation du serveur.",
        )
    registered_phone = get_client_phone_for_user(user_id)
    if not registered_phone:
        raise HTTPException(
            status_code=409,
            detail="Aucun numéro destinataire lié à ce compte NEXUS.",
        )
    if _normalize_payment_phone(data.recipient_phone_number) != _normalize_payment_phone(registered_phone):
        raise HTTPException(
            status_code=403,
            detail="Le numéro destinataire doit être celui enregistré sur ce compte NEXUS.",
        )
    try:
        quote = get_market_plan_price(data.country_code, data.plan_code)
        if quote["amount"] is None:
            raise HTTPException(
                status_code=409,
                detail="Le tarif local de ce forfait n'est pas encore configuré.",
            )
        return create_payment_request(
            user_id=user_id,
            amount=quote["amount"],
            provider=data.provider,
            phone_number=_normalize_payment_phone(data.payer_phone_number),
            plan_code=data.plan_code,
            country_code=data.country_code,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PaymentError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/client/payments/{reference}")
def client_payment_status(
    reference: str,
    user_id: int = Depends(require_client),
):
    """A client may only read transactions belonging to their own account."""
    result = get_payment_status(reference)
    if result.get("status") == "not_found" or result.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="Paiement introuvable.")
    return result
