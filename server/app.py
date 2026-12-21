
"""
NEXUS VPN - Backend API
Point d'entrée principaldu serveur.
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Depends, HTTPException, status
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
from .wireguard import (
    get_peer,
    get_server_status,
    disable_peer,
    enable_peer,
    WireGuardError,
    WireGuardNotConfigured,
)

from .scheduler import (
    start_scheduler,
    stop_scheduler,
)

def expire_and_disable_peers():
    """Expirer les forfaits et retirer immédiatement leurs peers WireGuard."""
    result = expire_due_plans()
    removed = 0
    failures = []
    for public_key in result.get("public_keys", []):
        try:
            disable_peer(public_key)
            removed += 1
        except (WireGuardError, WireGuardNotConfigured, ValueError):
            failures.append(public_key)
    result["peers_disabled"] = removed
    result["peer_disable_failures"] = len(failures)
    return result


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialisation et arrêt du backend."""

    init_db()
    expire_and_disable_peers()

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
    expire_and_disable_peers()

    try:
        return dashboard_stats()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Impossible de charger le tableau de bord",
        ) from exc


@app.get("/admin/users")
def admin_users(admin=Depends(require_admin)):
    expire_and_disable_peers()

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
        user = get_user(user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="Utilisateur introuvable")

        peer_removed = False
        peer_enabled = False

        if data.active and user.get("public_key"):
            allowed_ips = user.get("allowed_ips")
            if not allowed_ips:
                raise HTTPException(
                    status_code=409,
                    detail="Réactivation impossible : les adresses autorisées WireGuard ne sont pas enregistrées.",
                )

            # Valider le forfait en base avant de réinstaller le peer.
            if not update_user_status(user_id=user_id, active=True):
                raise HTTPException(
                    status_code=409,
                    detail="Forfait expiré ou quota épuisé : impossible de réactiver ce compte.",
                )
            try:
                enable_peer(user["public_key"], allowed_ips)
                peer_enabled = True
            except (WireGuardError, WireGuardNotConfigured, ValueError) as exc:
                update_user_status(user_id=user_id, active=False)
                raise HTTPException(
                    status_code=503,
                    detail="Le peer WireGuard n'a pas pu être réactivé.",
                ) from exc
        else:
            result = update_user_status(user_id=user_id, active=data.active)
            if not result:
                raise HTTPException(
                    status_code=409,
                    detail="Forfait expiré, quota épuisé ou utilisateur introuvable.",
                )
            if not data.active and user.get("public_key"):
                try:
                    disable_peer(user["public_key"])
                    peer_removed = True
                except (WireGuardError, WireGuardNotConfigured):
                    # Le compte reste bloqué en base ; le moniteur réessaiera.
                    pass

        return {
            "success": True,
            "user_id": user_id,
            "active": data.active,
            "peer_removed": peer_removed,
            "peer_enabled": peer_enabled,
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
            peer["allowed_ips"],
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
        result = expire_and_disable_peers()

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
)
from .database import get_payments


class PaymentCreate(BaseModel):
    user_id: int = Field(gt=0)
    amount: int = Field(gt=0)
    provider: str
    phone_number: str = Field(min_length=6, max_length=20)
    plan_code: str = Field(min_length=1, max_length=50)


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
