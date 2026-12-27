"""Catalogue des marchés de paiement prévus pour NEXUS.

Ce catalogue décrit la couverture produit retenue. Il ne certifie pas
l'activation d'un compte marchand ni la disponibilité d'identifiants API.
Les paiements restent désactivés tant que les intégrations officielles
et leurs contrôles de signature ne sont pas validés.
"""

MARKETS = (
    {
        "country_code": "CM",
        "country": "Cameroun",
        "currency": "XAF",
        "providers": ("mtn_momo", "orange_money"),
    },
    {
        "country_code": "NG",
        "country": "Nigeria",
        "currency": "NGN",
        "providers": ("mtn_momo",),
    },
    {
        "country_code": "GH",
        "country": "Ghana",
        "currency": "GHS",
        "providers": ("mtn_momo",),
    },
    {
        "country_code": "ZA",
        "country": "Afrique du Sud",
        "currency": "ZAR",
        "providers": ("mtn_momo",),
    },
    {
        "country_code": "BJ",
        "country": "Bénin",
        "currency": "XOF",
        "providers": ("mtn_momo",),
    },
    {
        "country_code": "CI",
        "country": "Côte d'Ivoire",
        "currency": "XOF",
        "providers": ("mtn_momo", "orange_money"),
    },
    {
        "country_code": "CG",
        "country": "Congo-Brazzaville",
        "currency": "XAF",
        "providers": ("mtn_momo",),
    },
    {
        "country_code": "RW",
        "country": "Rwanda",
        "currency": "RWF",
        "providers": ("mtn_momo",),
    },
    {
        "country_code": "ZM",
        "country": "Zambie",
        "currency": "ZMW",
        "providers": ("mtn_momo",),
    },
    {
        "country_code": "SS",
        "country": "Soudan du Sud",
        "currency": "SSP",
        "providers": ("mtn_momo",),
    },
    {
        "country_code": "LR",
        "country": "Liberia",
        "currency": "LRD",
        "providers": ("mtn_momo", "orange_money"),
    },
    {
        "country_code": "SN",
        "country": "Sénégal",
        "currency": "XOF",
        "providers": ("orange_money",),
    },
    {
        "country_code": "ML",
        "country": "Mali",
        "currency": "XOF",
        "providers": ("orange_money",),
    },
    {
        "country_code": "GN",
        "country": "Guinée",
        "currency": "GNF",
        "providers": ("orange_money",),
    },
    {
        "country_code": "GW",
        "country": "Guinée-Bissau",
        "currency": "XOF",
        "providers": ("orange_money",),
    },
    {
        "country_code": "BW",
        "country": "Botswana",
        "currency": "BWP",
        "providers": ("orange_money",),
    },
    {
        "country_code": "MG",
        "country": "Madagascar",
        "currency": "MGA",
        "providers": ("orange_money",),
    },
    {
        "country_code": "SL",
        "country": "Sierra Leone",
        "currency": "SLE",
        "providers": ("orange_money",),
    },
)


# Tarifs déjà définis en FCFA : XAF et XOF ont la même parité nominale.
# Aucun tarif n'est inventé pour les marchés utilisant une autre devise.
CFA_PLAN_PRICES = {
    "24h_50": 50, "24h_100": 100,
    "3j_150": 150, "3j_200": 200, "3j_250": 250,
    "30j_350": 350, "30j_700": 700, "30j_1050": 1050,
    "30j_1400": 1400, "illimite": 2500, "nuit_250": 250,
}

def get_market(country_code):
    """Trouver un marché par code ISO alpha-2."""
    if not isinstance(country_code, str):
        return None
    code = country_code.strip().upper()
    return next((m for m in MARKETS if m["country_code"] == code), None)

def get_market_plan_price(country_code, plan_code):
    """Retourner le prix uniquement lorsqu'un tarif local est défini."""
    if plan_code not in CFA_PLAN_PRICES:
        raise ValueError("Forfait inconnu.")
    market = get_market(country_code)
    if market is None:
        raise ValueError("Pays non pris en charge.")
    if market["currency"] in ("XAF", "XOF"):
        return {"country_code": market["country_code"], "currency": market["currency"],
                "plan_code": plan_code, "amount": CFA_PLAN_PRICES[plan_code],
                "price_status": "configured"}
    return {"country_code": market["country_code"], "currency": market["currency"],
            "plan_code": plan_code, "amount": None,
            "price_status": "local_price_required"}


MTN_PLATFORM_STATUS = {
    "CM": "platform_live", "NG": "platform_migration_in_progress",
    "GH": "platform_live", "ZA": "platform_live", "BJ": "platform_live",
    "CI": "platform_live", "CG": "platform_live", "RW": "platform_live",
    "ZM": "platform_live", "SS": "platform_migration_in_progress",
    "LR": "platform_live",
}

def get_payment_markets():
    """Retourner le catalogue public sans exposer de secrets."""
    return {
        "coverage_status": "catalogue_only",
        "real_payments_enabled": False,
        "market_count": len(MARKETS),
        "provider_market_counts": {
            "mtn_momo": sum("mtn_momo" in m["providers"] for m in MARKETS),
            "orange_money": sum("orange_money" in m["providers"] for m in MARKETS),
        },
        "markets": [
            {
                **market,
                "providers": list(market["providers"]),
                "integration_status": "pending_merchant_credentials_and_validation",
                "provider_status": {
                    provider: (MTN_PLATFORM_STATUS.get(market["country_code"], "not_applicable")
                               if provider == "mtn_momo"
                               else "official_api_available_merchant_approval_required")
                    for provider in market["providers"]
                },
                "pricing_status": "configured" if market["currency"] in ("XAF", "XOF") else "local_price_required",
                "available_plan_prices": CFA_PLAN_PRICES if market["currency"] in ("XAF", "XOF") else {},
            }
            for market in MARKETS
        ],
    }
