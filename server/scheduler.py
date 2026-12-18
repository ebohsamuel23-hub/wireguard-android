
"""
NEXUS VPN - Scheduler
Gestion automatique de l'expiration des forfaits.
"""

import asyncio
import logging

from .database import expire_due_plans


logger = logging.getLogger("nexus.scheduler")

# Vérification toutes les 60 secondes.
CHECK_INTERVAL = 60

_scheduler_task = None
_running = False


def run_expiration_check():
    """Exécuter une vérification des forfaits expirés."""

    try:
        result = expire_due_plans()
        expired = result.get("expired_users", 0)

        if expired:
            logger.info(
                "%s forfait(s) expiré(s) désactivé(s).",
                expired
            )

        return result

    except Exception:
        logger.exception(
            "Erreur pendant la vérification des expirations."
        )
        return {"expired_users": 0, "error": True}


async def scheduler_loop():
    """Boucle automatique de vérification."""

    while _running:
        await asyncio.to_thread(run_expiration_check)
        await asyncio.sleep(CHECK_INTERVAL)


async def start_scheduler():
    """Démarrer le planificateur automatique."""

    global _scheduler_task, _running

    if _running:
        return

    _running = True

    _scheduler_task = asyncio.create_task(
        scheduler_loop()
    )

    logger.info("NEXUS Scheduler démarré.")


async def stop_scheduler():
    """Arrêter proprement le planificateur."""

    global _scheduler_task, _running

    _running = False

    if _scheduler_task is not None:
        _scheduler_task.cancel()

        try:
            await _scheduler_task
        except asyncio.CancelledError:
            pass

        _scheduler_task = None

    logger.info("NEXUS Scheduler arrêté.")


def scheduler_status():
    """Retourner l'état du planificateur."""

    return {
        "running": _running,
        "interval_seconds": CHECK_INTERVAL
    }
