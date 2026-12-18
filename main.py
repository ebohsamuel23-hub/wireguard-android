"""Point d’entrée ASGI du backend NEXUS."""

# Le déploiement doit démarrer la véritable API (auth, base,
# gestion des forfaits et paiements), pas une API de démonstration.
from server.app import app
