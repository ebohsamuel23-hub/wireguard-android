"""NEXUS - surveillance WireGuard et expiration des forfaits."""

import asyncio
import logging
import time

from .database import (expire_due_plans, get_linked_users, record_peer_usage,
                       get_pending_mtn_payments)
from .wireguard import get_peers, disable_peer, WireGuardError, WireGuardNotConfigured

logger = logging.getLogger("nexus.scheduler")
CHECK_INTERVAL = 5
_scheduler_task = None
_running = False
_last_payment_poll = 0.0
PAYMENT_POLL_INTERVAL = 30


def _disable_expired(public_keys):
    """Retirer réellement les peers dont le forfait est terminé."""
    removed = 0
    for public_key in public_keys:
        try:
            disable_peer(public_key)
            removed += 1
        except (WireGuardError, WireGuardNotConfigured, ValueError):
            logger.exception("Impossible de retirer un peer WireGuard expiré.")
    return removed


def _poll_pending_mtn_payments():
    """Réconcilier les demandes MTN par statut API authentifié, sans callback non signé."""
    global _last_payment_poll
    now = time.monotonic()
    if _last_payment_poll and now - _last_payment_poll < PAYMENT_POLL_INTERVAL:
        return {"payment_checks": 0, "payment_activations": 0}
    _last_payment_poll = now
    try:
        pending = get_pending_mtn_payments()
    except Exception:
        logger.exception("Impossible de charger les paiements MTN en attente.")
        return {"payment_checks": 0, "payment_activations": 0}
    checked = activated = 0
    from .payments import sync_mtn_payment_status
    for payment in pending:
        try:
            result = sync_mtn_payment_status(payment["transaction_id"])
            checked += 1
            if result.get("status") == "paid" and not result.get("already_processed"):
                activated += 1
        except Exception:
            # Une panne fournisseur ne doit ni confirmer ni annuler la transaction.
            logger.exception("Synchronisation MTN impossible pour %s.", payment["transaction_id"])
    return {"payment_checks": checked, "payment_activations": activated}


def run_expiration_check():
    """Synchroniser les compteurs WireGuard et couper les forfaits épuisés."""
    result = {"expired_users": 0, "peers_disabled": 0, "usage_updates": 0,
              "wireguard_available": False, "payment_checks": 0,
              "payment_activations": 0}
    try:
        expired = expire_due_plans()
        result["expired_users"] = expired.get("expired_users", 0)
        result["peers_disabled"] += _disable_expired(expired.get("public_keys", []))
    except Exception:
        logger.exception("Erreur pendant l'expiration des forfaits.")
        result["database_error"] = True
        return result

    payment_result = _poll_pending_mtn_payments()
    result.update(payment_result)

    try:
        peers = {peer["public_key"]: peer for peer in get_peers()}
        result["wireguard_available"] = True
    except (WireGuardError, WireGuardNotConfigured):
        logger.warning("Surveillance des quotas suspendue : WireGuard indisponible.", exc_info=True)
        return result
    except Exception:
        logger.exception("Lecture des compteurs WireGuard impossible.")
        return result

    try:
        linked_users = get_linked_users()
    except Exception:
        logger.exception("Impossible de charger les comptes liés à WireGuard.")
        result["database_error"] = True
        return result

    for user in linked_users:
        peer = peers.get(user["public_key"])
        if peer is None:
            # Ne pas désactiver un compte simplement parce que le peer est absent.
            continue
        try:
            usage = record_peer_usage(
                user["public_key"], peer["transfer_rx"], peer["transfer_tx"]
            )
            if usage.get("matched"):
                result["usage_updates"] += 1
            if usage.get("should_disable"):
                try:
                    disable_peer(user["public_key"])
                    result["peers_disabled"] += 1
                except (WireGuardError, WireGuardNotConfigured, ValueError):
                    logger.exception("Quota atteint, mais retrait WireGuard impossible.")
        except Exception:
            logger.exception("Erreur de suivi du quota pour l'utilisateur %s.", user["id"])

    if result["expired_users"] or result["peers_disabled"] or result["payment_activations"]:
        logger.info("NEXUS : %s forfait(s) expiré(s), %s peer(s) retiré(s), %s paiement(s) activé(s).",
                    result["expired_users"], result["peers_disabled"], result["payment_activations"])
    return result


async def scheduler_loop():
    """Une erreur isolée ne doit pas arrêter définitivement la surveillance."""
    while _running:
        try:
            await asyncio.to_thread(run_expiration_check)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Erreur inattendue dans le moniteur NEXUS.")
        await asyncio.sleep(CHECK_INTERVAL)


async def start_scheduler():
    global _scheduler_task, _running
    if _running and _scheduler_task is not None and not _scheduler_task.done():
        return
    _running = True
    _scheduler_task = asyncio.create_task(scheduler_loop())
    logger.info("NEXUS monitor démarré (intervalle : %ss).", CHECK_INTERVAL)


async def stop_scheduler():
    global _scheduler_task, _running
    _running = False
    if _scheduler_task is not None:
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except asyncio.CancelledError:
            pass
        _scheduler_task = None
    logger.info("NEXUS monitor arrêté.")


def scheduler_status():
    return {"running": _running, "interval_seconds": CHECK_INTERVAL}
