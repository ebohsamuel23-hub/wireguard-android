
"""
NEXUS VPN - Authentication
Protection des routes administrateur.
"""

import os
import secrets

from fastapi import HTTPException, Security, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials


security = HTTPBearer(auto_error=False)


def require_admin(
    credentials: HTTPAuthorizationCredentials = Security(security),
):
    """
    Vérifie le jeton administrateur.
    Le secret doit être défini dans NEXUS_ADMIN_TOKEN.
    """

    expected_token = os.environ.get("NEXUS_ADMIN_TOKEN")

    if not expected_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentification administrateur non configurée",
        )

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton administrateur requis",
            headers={"WWW-Authenticate": "Bearer"},
        )

    supplied_token = credentials.credentials

    if not secrets.compare_digest(
        supplied_token,
        expected_token
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton administrateur invalide",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return {"role": "admin"}
