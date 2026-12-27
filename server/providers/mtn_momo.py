"""Connecteur MTN MoMo Collections (Request to Pay).

Utilise la plateforme MoMo One API annoncée par MTN en octobre 2026.
Aucun appel n'est effectué sans activation explicite et identifiants par pays.
Les résultats restent asynchrones : un HTTP 202 ne signifie PAS paiement réussi.
"""
import base64
import json
import os
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = "https://momoapi.momo.africa"
TARGET_ENVIRONMENTS = {
    "CM": "mtncameroon",
    "NG": "mtnnigeria",
    "GH": "mtnghana",
    "ZA": "mtnsouthafrica",
    "BJ": "mtnbenin",
    "CI": "mtnivorycoast",
    "CG": "mtncongo",
    "RW": "mtnrwanda",
    "ZM": "mtnzambia",
    "SS": "mtnsouthsudan",
    "LR": "mtnliberia",
}
CURRENCIES = {
    "CM": "XAF", "NG": "NGN", "GH": "GHS", "ZA": "ZAR",
    "BJ": "XOF", "CI": "XOF", "CG": "XAF", "RW": "RWF",
    "ZM": "ZMW", "SS": "SSP", "LR": "LRD",
}
# MTN's own platform update marks Nigeria and South Sudan as in progress.
PLATFORM_STATUS = {
    "CM": "platform_live",
    "NG": "platform_migration_in_progress",
    "GH": "platform_live",
    "ZA": "platform_live",
    "BJ": "platform_live",
    "CI": "platform_live",
    "CG": "platform_live",
    "RW": "platform_live",
    "ZM": "platform_live",
    "SS": "platform_migration_in_progress",
    "LR": "platform_live",
}


class MomoError(Exception):
    """Erreur contrôlée du connecteur MTN MoMo."""


def _settings(country_code):
    code = str(country_code or "").strip().upper()
    if code not in TARGET_ENVIRONMENTS:
        raise MomoError("MTN MoMo n'est pas prévu pour ce pays.")
    if PLATFORM_STATUS[code] != "platform_live":
        raise MomoError("La migration MTN de ce pays n'est pas confirmée comme terminée.")
    if os.getenv("NEXUS_MTN_MOMO_ENABLED", "").lower() != "true":
        raise MomoError("Le connecteur MTN reste désactivé.")
    if os.getenv("NEXUS_MTN_MOMO_LIVE_APPROVED", "").lower() != "true":
        raise MomoError("L'activation des paiements MTN en production n'a pas été approuvée.")
    prefix = "MTN_MOMO_" + code + "_"
    values = {
        "user_id": os.getenv(prefix + "USER_ID", "").strip(),
        "credential_token": os.getenv(prefix + "CREDENTIAL_TOKEN", "").strip(),
        "subscription_key": os.getenv(prefix + "SUBSCRIPTION_KEY", "").strip(),
    }
    if not all(values.values()):
        raise MomoError("Identifiants marchands MTN incomplets pour ce pays.")
    return code, TARGET_ENVIRONMENTS[code], values


def _request(method, path, headers, payload=None, timeout=20):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw.decode("utf-8")) if raw else {}
    except HTTPError as exc:
        # Ne pas propager le corps brut : il peut contenir des informations internes.
        raise MomoError("MTN MoMo a refusé la requête (HTTP {}).".format(exc.code)) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise MomoError("Service MTN MoMo momentanément inaccessible.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MomoError("Réponse MTN MoMo illisible.") from exc


def _access_token(target, credentials):
    basic = base64.b64encode(
        (credentials["user_id"] + ":" + credentials["credential_token"]).encode("utf-8")
    ).decode("ascii")
    headers = {
        "Authorization": "Basic " + basic,
        "Ocp-Apim-Subscription-Key": credentials["subscription_key"],
        "X-Target-Environment": target,
        "Cache-Control": "no-cache",
    }
    status, data = _request("POST", "/collection/token", headers)
    token = data.get("access_token") if isinstance(data, dict) else None
    if status not in (200, 201) or not token:
        raise MomoError("MTN MoMo n'a pas fourni de jeton d'accès valide.")
    return token


def request_to_pay(country_code, payer_msisdn, amount, external_id, payer_message, payee_note):
    """Initier une demande de paiement. HTTP 202 reste au statut pending."""
    code, target, credentials = _settings(country_code)
    if not isinstance(payer_msisdn, str) or not payer_msisdn.startswith("+"):
        raise MomoError("Le numéro payeur doit être au format international (+...).")
    if not isinstance(amount, int) or amount <= 0:
        raise MomoError("Montant MTN invalide.")
    try:
        reference = str(uuid.UUID(str(external_id), version=4))
    except (ValueError, TypeError, AttributeError) as exc:
        raise MomoError("Référence de paiement invalide.") from exc
    token = _access_token(target, credentials)
    headers = {
        "Authorization": "Bearer " + token,
        "Ocp-Apim-Subscription-Key": credentials["subscription_key"],
        "X-Target-Environment": target,
        "X-Reference-Id": reference,
        "Content-Type": "application/json",
        "Cache-Control": "no-cache",
    }
    payload = {
        "amount": str(amount),
        "currency": CURRENCIES[code],
        "externalId": reference,
        "payer": {"partyIdType": "MSISDN", "partyId": payer_msisdn.lstrip("+")},
        "payerMessage": str(payer_message)[:160],
        "payeeNote": str(payee_note)[:160],
    }
    status, _ = _request("POST", "/collection/v1_0/requesttopay", headers, payload)
    if status != 202:
        raise MomoError("MTN MoMo n'a pas accepté la demande de paiement.")
    return {
        "provider": "mtn_momo",
        "country_code": code,
        "currency": CURRENCIES[code],
        "provider_reference": reference,
        "status": "pending",
    }


def get_request_status(country_code, provider_reference):
    """Interroger MTN pour obtenir le statut final de la transaction."""
    code, target, credentials = _settings(country_code)
    try:
        reference = str(uuid.UUID(str(provider_reference)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise MomoError("Référence MTN invalide.") from exc
    token = _access_token(target, credentials)
    headers = {
        "Authorization": "Bearer " + token,
        "Ocp-Apim-Subscription-Key": credentials["subscription_key"],
        "X-Target-Environment": target,
        "Cache-Control": "no-cache",
    }
    status, data = _request(
        "GET", "/collection/v1_0/requesttopay/" + reference, headers
    )
    if status != 200 or not isinstance(data, dict):
        raise MomoError("Statut MTN indisponible.")
    provider_status = str(data.get("status", "")).upper()
    mapped = {
        "PENDING": "pending",
        "SUCCESSFUL": "paid",
        "FAILED": "failed",
    }.get(provider_status)
    if mapped is None:
        raise MomoError("Statut MTN inconnu : paiement maintenu en attente.")
    return {
        "provider": "mtn_momo",
        "country_code": code,
        "provider_reference": reference,
        "status": mapped,
        "reason": data.get("reason"),
        "amount": data.get("amount"),
        "currency": data.get("currency"),
        "external_id": data.get("externalId"),
    }


def get_readiness():
    """État par marché sans exposer les valeurs des secrets."""
    markets = {}
    for code in TARGET_ENVIRONMENTS:
        prefix = "MTN_MOMO_" + code + "_"
        credentials_present = all(os.getenv(prefix + key, "").strip()
                                  for key in ("USER_ID", "CREDENTIAL_TOKEN", "SUBSCRIPTION_KEY"))
        live = PLATFORM_STATUS[code] == "platform_live"
        enabled = (
            os.getenv("NEXUS_MTN_MOMO_ENABLED", "").lower() == "true"
            and os.getenv("NEXUS_MTN_MOMO_LIVE_APPROVED", "").lower() == "true"
        )
        markets[code] = {
            "platform_status": PLATFORM_STATUS[code],
            "credentials_present": credentials_present,
            "configured": credentials_present and live and enabled,
        }
    return markets
