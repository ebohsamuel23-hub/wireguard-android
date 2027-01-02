"""Identifiants clients NEXUS permanents et invisibles.

Chaque compte reçoit un identifiant aléatoire de 16 caractères base 36.
Cet identifiant sert de clé de correspondance interne, jamais de secret
d'authentification.
"""
import secrets

from .database import get_connection

_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_LENGTH = 16


def _new_client_id():
    return "".join(secrets.choice(_ALPHABET) for _ in range(_LENGTH))


def init_client_identity():
    """Ajouter la colonne, migrer les comptes existants et générer les futurs IDs."""
    with get_connection() as db:
        columns = {
            row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()
        }
        if "client_id" not in columns:
            db.execute("ALTER TABLE users ADD COLUMN client_id TEXT")

        # Les anciens comptes reçoivent chacun un identifiant permanent.
        rows = db.execute(
            "SELECT id FROM users WHERE client_id IS NULL OR client_id = ''"
        ).fetchall()
        for row in rows:
            while True:
                candidate = _new_client_id()
                try:
                    db.execute(
                        "UPDATE users SET client_id = ? WHERE id = ?",
                        (candidate, row["id"]),
                    )
                    break
                except Exception as exc:
                    # Une collision est extrêmement improbable ; on régénère.
                    if "UNIQUE constraint failed" not in str(exc):
                        raise

        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_client_id "
            "ON users(client_id)"
        )

        # SQLite génère automatiquement un ID pour chaque nouveau compte,
        # y compris ceux créés par l'ancienne fonction create_user().
        parts = [
            "substr('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
            "(abs(random() % 36) + 1), 1)"
            for _ in range(_LENGTH)
        ]
        expression = " || ".join(parts)
        db.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_users_client_id
            AFTER INSERT ON users
            WHEN NEW.client_id IS NULL OR NEW.client_id = ''
            BEGIN
                UPDATE users SET client_id = ({expression}) WHERE id = NEW.id;
            END
            """
        )
        db.commit()
