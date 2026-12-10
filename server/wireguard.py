
import os
import shutil
import subprocess
import logging

logger = logging.getLogger("nexus.wireguard")

WG_INTERFACE = os.getenv("NEXUS_WG_INTERFACE", "wg0")


class WireGuardNotConfigured(Exception):
    pass


class WireGuardError(Exception):
    pass


def _check_wireguard():
    """Vérifie que WireGuard est disponible sur le serveur."""
    if not shutil.which("wg"):
        raise WireGuardNotConfigured(
            "La commande WireGuard 'wg' est introuvable sur ce serveur."
        )

    if not WG_INTERFACE:
        raise WireGuardNotConfigured(
            "Interface WireGuard non configurée."
        )


def _run_wg(arguments):
    """Exécute une commande WireGuard sans passer par un shell."""
    _check_wireguard()

    try:
        result = subprocess.run(
            ["wg"] + arguments,
            capture_output=True,
            text=True,
            timeout=10,
            check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise WireGuardError(
            "La commande WireGuard a dépassé le délai autorisé."
        ) from exc

    if result.returncode != 0:
        raise WireGuardError(
            result.stderr.strip() or "Erreur WireGuard."
        )

    return result.stdout.strip()


def check_interface():
    """Vérifie que l'interface VPN existe."""
    output = _run_wg(["show", WG_INTERFACE])
    return {
        "interface": WG_INTERFACE,
        "available": True,
        "details": output
    }


def get_peers():
    """Récupère les statistiques des clients WireGuard."""
    output = _run_wg(["show", WG_INTERFACE, "dump"])
    lines = output.splitlines()

    peers = []

    for line in lines[1:]:
        fields = line.split("\t")

        if len(fields) < 8:
            continue

        peers.append({
            "public_key": fields[0],
            "allowed_ips": fields[3],
            "latest_handshake": int(fields[4]),
            "transfer_rx": int(fields[5]),
            "transfer_tx": int(fields[6]),
            "persistent_keepalive": fields[7]
        })

    return peers


def get_peer(public_key):
    """Recherche un client par sa clé publique."""
    for peer in get_peers():
        if peer["public_key"] == public_key:
            return peer

    return None


def disable_peer(public_key):
    """
    Retire un client de l'interface WireGuard.
    Action réelle : nécessite les privilèges administrateur.
    """
    if not public_key:
        raise ValueError("Clé publique obligatoire.")

    _run_wg([
        "set",
        WG_INTERFACE,
        "peer",
        public_key,
        "remove"
    ])

    logger.info("Peer WireGuard désactivé.")
    return True


def enable_peer(public_key, allowed_ips):
    """
    Ajoute un client à l'interface.
    La clé publique et les adresses autorisées doivent être vérifiées.
    """
    if not public_key or not allowed_ips:
        raise ValueError(
            "Clé publique et allowed_ips obligatoires."
        )

    _run_wg([
        "set",
        WG_INTERFACE,
        "peer",
        public_key,
        "allowed-ips",
        allowed_ips
    ])

    logger.info("Peer WireGuard configuré.")
    return True


def get_server_status():
    """Retourne l'état général de WireGuard."""
    try:
        peers = get_peers()

        return {
            "configured": True,
            "interface": WG_INTERFACE,
            "peer_count": len(peers),
            "status": "online"
        }

    except (WireGuardNotConfigured, WireGuardError) as exc:
        return {
            "configured": False,
            "interface": WG_INTERFACE,
            "peer_count": 0,
            "status": "unavailable",
            "error": str(exc)
        }
