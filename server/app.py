
"""
NEXUS VPN - Backend API
Point d'entrée principal du serveur.
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Depends, HTTPException, status
from pydantic import BaseModel, Field

from database import (
    init_db,
    dashboard_stats,
    get_users,
    create_user,
    update_user_status,
)

from auth import require_admin

from scheduler import (
    expire_due_plans,
    start_scheduler,
    stop_scheduler,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialisation et arrêt du backend."""

    init_db()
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
    duration_hours: int = Field(default=24, ge=1, le=720)


class UserStatusUpdate(BaseModel):
    active: bool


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
            duration_hours=data.duration_hours,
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
        result = update_user_status(
            user_id=user_id,
            active=data.active,
        )

        if not result:
            raise HTTPException(
                status_code=404,
                detail="Utilisateur introuvable",
            )

        return {
            "success": True,
            "user_id": user_id,
            "active": data.active,
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Impossible de modifier le statut",
        ) from exc


@app.post("/admin/maintenance/expire")
def admin_expire_plans(admin=Depends(require_admin)):
    try:
        result = expire_due_plans()

        return {
            "success": True,
            "result": result,
        }
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Erreur pendant la vérification des forfaits",
        ) from exc
