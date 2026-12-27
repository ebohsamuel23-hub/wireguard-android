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
        "country_code": "UG",
        "country": "Ouganda",
        "currency": "UGX",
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
                "integration_status": "pending_official_credentials_and_validation",
            }
            for market in MARKETS
        ],
    }
