
"""
NEXUS VPN - Database
Gestion de la base de données SQLite.
"""

import sqlite3
from pathlib import Path
from datetime import datetime, timezone

from .quota import PLANS


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "nexus.db"


def get_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    """Créer les tables et mettre à jour les anciennes structures."""

    with get_connection() as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                public_key TEXT UNIQUE,
                plan_id TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                quota_bytes INTEGER NOT NULL,
                used_bytes INTEGER NOT NULL DEFAULT 0,
                last_rx_bytes INTEGER,
                last_tx_bytes INTEGER
            )
        """)

        # Migration de la table users existante.
        user_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(users)"
            ).fetchall()
        }

        if "public_key" not in user_columns:
            db.execute("""
                ALTER TABLE users
                ADD COLUMN public_key TEXT
            """)

        # Un ancien compte actif sans clé ne peut pas être un client VPN valide.
        db.execute("""
            UPDATE users SET active = 0
            WHERE active = 1 AND public_key IS NULL
        """)

        # Compteurs WireGuard persistants pour calculer les deltas entre sondages.
        user_columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(users)").fetchall()
        }
        if "last_rx_bytes" not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN last_rx_bytes INTEGER")
        if "last_tx_bytes" not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN last_tx_bytes INTEGER")

        db.execute("""
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                provider TEXT NOT NULL,
                transaction_id TEXT UNIQUE,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                phone_number TEXT,
                plan_code TEXT,
                country_code TEXT,
                currency TEXT,
                provider_reference TEXT,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        # Migration de la table payments existante.
        payment_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(payments)"
            ).fetchall()
        }

        if "phone_number" not in payment_columns:
            db.execute("""
                ALTER TABLE payments
                ADD COLUMN phone_number TEXT
            """)

        if "plan_code" not in payment_columns:
            db.execute("""
                ALTER TABLE payments
                ADD COLUMN plan_code TEXT
            """)

        if "country_code" not in payment_columns:
            db.execute("ALTER TABLE payments ADD COLUMN country_code TEXT")
        if "currency" not in payment_columns:
            db.execute("ALTER TABLE payments ADD COLUMN currency TEXT")
        if "provider_reference" not in payment_columns:
            db.execute("ALTER TABLE payments ADD COLUMN provider_reference TEXT")

        db.execute("""
            CREATE TABLE IF NOT EXISTS notification_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                event_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                read_at TEXT,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_notifications_user_created
            ON notification_events(user_id, created_at DESC)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_active
            ON users(active)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_expiry
            ON users(expires_at)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_payments_user
            ON payments(user_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_payments_status
            ON payments(status)
        """)

        db.commit()



def add_notification_event(db, user_id, event_type, title, message, event_key):
    """Ajouter un événement de notification de façon idempotente."""
    db.execute(
        """INSERT OR IGNORE INTO notification_events
           (user_id, event_type, title, message, event_key, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (user_id, event_type, title, message, event_key,
         datetime.now(timezone.utc).isoformat())
    )


def get_user_notifications(user_id, limit=50):
    """Lire les notifications d'un compte, les plus récentes d'abord."""
    if not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("Identifiant utilisateur invalide")
    limit = max(1, min(int(limit), 100))
    with get_connection() as db:
        rows = db.execute(
            """SELECT id, event_type, title, message, created_at, read_at
               FROM notification_events
               WHERE user_id = ?
               ORDER BY created_at DESC, id DESC
               LIMIT ?""",
            (user_id, limit)
        ).fetchall()
        return [dict(row) for row in rows]


def mark_notification_read(user_id, notification_id):
    """Marquer comme lue uniquement une notification appartenant au compte."""
    with get_connection() as db:
        cursor = db.execute(
            """UPDATE notification_events SET read_at = ?
               WHERE id = ? AND user_id = ? AND read_at IS NULL""",
            (datetime.now(timezone.utc).isoformat(), notification_id, user_id)
        )
        db.commit()
        return cursor.rowcount > 0


def create_user(username, plan_id, duration_hours=None):
    """Créer un utilisateur avec la durée réelle de son forfait."""

    username = username.strip()

    if len(username) < 3 or len(username) > 50:
        raise ValueError("Nom d'utilisateur invalide")

    if plan_id not in PLANS:
        raise ValueError("Forfait inconnu")

    plan = PLANS[plan_id]
    now = datetime.now(timezone.utc)

    if plan.nuit:
        from .quota import TZ, fenetre_nuit

        local_now = now.astimezone(TZ)
        debut, fin = fenetre_nuit(local_now)

        expires_at = fin.astimezone(timezone.utc)

    else:
        if plan.duree is None:
            raise ValueError("Durée du forfait non configurée")

        expires_at = now + plan.duree

    with get_connection() as db:
        try:
            cursor = db.execute("""
                INSERT INTO users (
                    username,
                    plan_id,
                    active,
                    created_at,
                    expires_at,
                    quota_bytes,
                    used_bytes
                )
                VALUES (?, ?, 0, ?, ?, ?, 0)
            """, (
                username,
                plan_id,
                now.isoformat(),
                expires_at.isoformat(),
                plan.quota
            ))

            db.commit()

            return {
                "id": cursor.lastrowid,
                "username": username,
                "plan_id": plan_id,
                "active": False,
                "status": "pending_wireguard",
                "expires_at": expires_at.isoformat(),
                "quota_bytes": plan.quota,
                "used_bytes": 0
            }

        except sqlite3.IntegrityError as exc:
            raise ValueError(
                "Ce nom d'utilisateur existe déjà"
            ) from exc


def record_usage(user_id, bytes_delta):
    """
    Enregistrer la consommation réelle du client.

    bytes_delta = nouveaux octets reçus + envoyés
    mesurés par WireGuard depuis la dernière lecture.
    """

    if not isinstance(bytes_delta, int) or bytes_delta < 0:
        raise ValueError("Volume de données invalide")

    with get_connection() as db:

        row = db.execute("""
            SELECT active, used_bytes, quota_bytes, expires_at
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

        if not row:
            raise ValueError("Utilisateur introuvable")

        if not row["active"]:
            return {
                "user_id": user_id,
                "active": False,
                "used_bytes": row["used_bytes"],
                "quota_bytes": row["quota_bytes"],
                "remaining_bytes": max(
                    0,
                    row["quota_bytes"] - row["used_bytes"]
                )
            }

        expiration = datetime.fromisoformat(row["expires_at"])

        if expiration.tzinfo is None:
            expiration = expiration.replace(tzinfo=timezone.utc)

        if expiration <= datetime.now(timezone.utc):

            db.execute("""
                UPDATE users
                SET active = 0
                WHERE id = ?
            """, (user_id,))
            add_notification_event(
                db, user_id, "plan_expired", "Forfait expiré",
                "La durée de ton forfait NEXUS est terminée.",
                "expiry:{}:{}".format(user_id, row["expires_at"])
            )
            db.commit()

            return {
                "user_id": user_id,
                "active": False,
                "reason": "duration_expired"
            }

        used = min(
            row["used_bytes"] + bytes_delta,
            row["quota_bytes"]
        )

        remaining = max(
            0,
            row["quota_bytes"] - used
        )

        active = 1 if remaining > 0 else 0

        db.execute("""
            UPDATE users
            SET used_bytes = ?, active = ?
            WHERE id = ?
        """, (used, active, user_id))
        if not active:
            add_notification_event(
                db, user_id, "quota_exhausted", "Forfait épuisé",
                "Le quota de données de ton forfait NEXUS est atteint.",
                "quota:{}:{}:{}".format(user_id, row["expires_at"], row["quota_bytes"])
            )

        db.commit()

        return {
            "user_id": user_id,
            "active": bool(active),
            "used_bytes": used,
            "quota_bytes": row["quota_bytes"],
            "remaining_bytes": remaining,
            "quota_reached": remaining == 0
        }


def link_user_public_key(user_id, public_key, rx_bytes=None, tx_bytes=None):
    """Associer une clé publique WireGuard à un utilisateur."""
    if not isinstance(public_key, str) or len(public_key) != 44:
        raise ValueError("Clé publique WireGuard invalide")
    try:
        import base64
        decoded = base64.b64decode(public_key, validate=True)
    except Exception as exc:
        raise ValueError("Clé publique WireGuard invalide") from exc
    if len(decoded) != 32:
        raise ValueError("Clé publique WireGuard invalide")

    if rx_bytes is not None and (not isinstance(rx_bytes, int) or rx_bytes < 0):
        raise ValueError("Compteur RX invalide")
    if tx_bytes is not None and (not isinstance(tx_bytes, int) or tx_bytes < 0):
        raise ValueError("Compteur TX invalide")

    with get_connection() as db:
        try:
            row = db.execute(
                "SELECT public_key FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Utilisateur introuvable")
            if row["public_key"] and row["public_key"] != public_key:
                raise ValueError("Ce compte possède déjà une autre clé WireGuard")
            cursor = db.execute(
                """UPDATE users
                   SET public_key = ?, last_rx_bytes = ?, last_tx_bytes = ?,
                       active = 1
                   WHERE id = ?
                     AND expires_at > ?
                     AND used_bytes < quota_bytes""",
                (public_key, rx_bytes, tx_bytes, user_id,
                 datetime.now(timezone.utc).isoformat())
            )
            if cursor.rowcount == 0:
                raise ValueError("Le forfait est expiré ou son quota est épuisé")
            db.commit()
        except sqlite3.IntegrityError as exc:
            raise ValueError("Cette clé WireGuard est déjà associée à un compte") from exc
    return get_user(user_id)


def get_linked_users():
    """Utilisateurs actifs associés à une clé WireGuard."""
    with get_connection() as db:
        rows = db.execute(
            "SELECT id, public_key, active FROM users WHERE public_key IS NOT NULL"
        ).fetchall()
        return [dict(row) for row in rows]


def record_peer_usage(public_key, rx_bytes, tx_bytes):
    """Enregistrer les deltas RX/TX lus dans WireGuard et détecter l'épuisement."""
    if (not isinstance(rx_bytes, int) or not isinstance(tx_bytes, int)
            or rx_bytes < 0 or tx_bytes < 0):
        raise ValueError("Compteurs WireGuard invalides")

    now = datetime.now(timezone.utc)
    with get_connection() as db:
        row = db.execute(
            """SELECT id, active, used_bytes, quota_bytes, expires_at,
                      last_rx_bytes, last_tx_bytes
               FROM users WHERE public_key = ?""",
            (public_key,)
        ).fetchone()
        if not row:
            return {"matched": False, "should_disable": False}

        if not row["active"]:
            return {"matched": True, "user_id": row["id"], "active": False,
                    "should_disable": True}

        expiry = datetime.fromisoformat(row["expires_at"])
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry <= now:
            db.execute("UPDATE users SET active = 0, last_rx_bytes = ?, last_tx_bytes = ? WHERE id = ?",
                       (rx_bytes, tx_bytes, row["id"]))
            add_notification_event(
                db, row["id"], "plan_expired", "Forfait expiré",
                "La durée de ton forfait NEXUS est terminée.",
                "expiry:{}:{}".format(row["id"], row["expires_at"])
            )
            db.commit()
            return {"matched": True, "user_id": row["id"], "active": False,
                    "should_disable": True, "reason": "duration_expired"}

        # Première lecture = point de départ. En cas de remise à zéro du
        # compteur WireGuard, le nouveau compteur devient le delta.
        if row["last_rx_bytes"] is None or row["last_tx_bytes"] is None:
            delta = 0
        else:
            delta_rx = rx_bytes - row["last_rx_bytes"] if rx_bytes >= row["last_rx_bytes"] else rx_bytes
            delta_tx = tx_bytes - row["last_tx_bytes"] if tx_bytes >= row["last_tx_bytes"] else tx_bytes
            delta = delta_rx + delta_tx

        used = min(row["used_bytes"] + delta, row["quota_bytes"])
        active = used < row["quota_bytes"]
        db.execute(
            """UPDATE users SET used_bytes = ?, active = ?,
                      last_rx_bytes = ?, last_tx_bytes = ? WHERE id = ?""",
            (used, int(active), rx_bytes, tx_bytes, row["id"])
        )
        if not active:
            add_notification_event(
                db, row["id"], "quota_exhausted", "Forfait épuisé",
                "Le quota de données de ton forfait NEXUS est atteint.",
                "quota:{}:{}:{}".format(row["id"], row["expires_at"], row["quota_bytes"])
            )
        db.commit()
        return {
            "matched": True, "user_id": row["id"], "active": active,
            "used_bytes": used, "quota_bytes": row["quota_bytes"],
            "remaining_bytes": max(0, row["quota_bytes"] - used),
            "bytes_added": delta, "should_disable": not active,
            "reason": "quota_reached" if not active else None
        }


def get_users():
    """Récupérer tous les utilisateurs."""

    with get_connection() as db:
        rows = db.execute("""
            SELECT *
            FROM users
            ORDER BY created_at DESC
        """).fetchall()

        return [dict(row) for row in rows]


def get_user(user_id):
    """Récupérer un utilisateur par son identifiant."""

    with get_connection() as db:
        row = db.execute("""
            SELECT *
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

        return dict(row) if row else None


def update_user_status(user_id, active):
    """Modifier le statut d'un utilisateur."""

    with get_connection() as db:
        if active:
            cursor = db.execute("""
                UPDATE users
                SET active = 1
                WHERE id = ?
                AND expires_at > ?
                AND used_bytes < quota_bytes
                AND public_key IS NOT NULL
            """, (
                user_id,
                datetime.now(timezone.utc).isoformat()
            ))
        else:
            cursor = db.execute("""
                UPDATE users
                SET active = 0
                WHERE id = ?
            """, (user_id,))

        db.commit()

        return cursor.rowcount > 0


def expire_due_plans():
    """
    Désactiver les forfaits dont la durée
    OU le quota de données est épuisé.
    """

    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as db:
        rows = db.execute(
            """SELECT id, public_key, plan_id, expires_at, used_bytes, quota_bytes
               FROM users
               WHERE active = 1
               AND (expires_at <= ? OR used_bytes >= quota_bytes)""",
            (now,)
        ).fetchall()
        public_keys = [row["public_key"] for row in rows if row["public_key"]]

        for row in rows:
            quota_reached = row["used_bytes"] >= row["quota_bytes"]
            if quota_reached:
                event_type = "quota_exhausted"
                title = "Forfait épuisé"
                message = "Le quota de données de ton forfait NEXUS est atteint."
                event_key = "quota:{}:{}:{}".format(row["id"], row["plan_id"], row["expires_at"])
            else:
                event_type = "plan_expired"
                title = "Forfait expiré"
                message = "La durée de ton forfait NEXUS est terminée."
                event_key = "expiry:{}:{}".format(row["id"], row["expires_at"])
            add_notification_event(db, row["id"], event_type, title, message, event_key)

        cursor = db.execute("""
            UPDATE users
            SET active = 0
            WHERE active = 1
            AND (
                expires_at <= ?
                OR used_bytes >= quota_bytes
            )
        """, (now,))

        db.commit()

        return {
            "expired_users": cursor.rowcount,
            "public_keys": public_keys
        }


def dashboard_stats():
    """Statistiques générales du tableau de bord."""

    with get_connection() as db:

        users = db.execute("""
            SELECT
                COUNT(*) AS total_users,
                SUM(CASE WHEN active = 1 THEN 1 ELSE 0 END)
                    AS active_users,
                SUM(CASE WHEN active = 0 THEN 1 ELSE 0 END)
                    AS inactive_users
            FROM users
        """).fetchone()

        payments = db.execute("""
            SELECT
                COUNT(*) AS total_payments,
                COALESCE(SUM(
                    CASE WHEN status = 'paid'
                    THEN amount ELSE 0 END
                ), 0) AS total_revenue
            FROM payments
        """).fetchone()

        return {
            "total_users": users["total_users"] or 0,
            "active_users": users["active_users"] or 0,
            "inactive_users": users["inactive_users"] or 0,
            "total_payments": payments["total_payments"] or 0,
            "total_revenue": payments["total_revenue"] or 0,
            "currency": "XAF"
        }


def record_payment(
    user_id,
    amount,
    provider,
    transaction_id=None,
    payment_status="pending",
    phone_number=None,
    plan_code=None,
    country_code=None,
    currency=None,
    provider_reference=None
):
    """Enregistrer un paiement."""

    if amount <= 0:
        raise ValueError("Montant invalide")

    if payment_status not in ("pending", "paid", "failed"):
        raise ValueError("Statut de paiement invalide")

    if provider not in ("mtn_momo", "orange_money", "stripe"):
        raise ValueError("Fournisseur de paiement invalide")

    if (provider != "stripe" and not phone_number) or not plan_code:
        raise ValueError(
            "Téléphone et code du forfait obligatoires"
        )

    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as db:

        user = db.execute(
            "SELECT id FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        if not user:
            raise ValueError("Utilisateur introuvable")

        cursor = db.execute("""
            INSERT INTO payments (
                user_id,
                amount,
                provider,
                transaction_id,
                status,
                created_at,
                phone_number,
                plan_code,
                country_code,
                currency,
                provider_reference
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            amount,
            provider,
            transaction_id,
            payment_status,
            now,
            phone_number,
            plan_code,
            country_code,
            currency,
            provider_reference
        ))

        db.commit()

        return {
            "payment_id": cursor.lastrowid,
            "user_id": user_id,
            "amount": amount,
            "provider": provider,
            "transaction_id": transaction_id,
            "status": payment_status,
            "phone_number": phone_number,
            "plan_code": plan_code,
            "country_code": country_code,
            "currency": currency,
            "provider_reference": provider_reference,
            "created_at": now
        }


def get_payments():
    """Récupérer l'historique des paiements."""

    with get_connection() as db:
        rows = db.execute("""
            SELECT
                payments.*,
                users.username
            FROM payments
            JOIN users ON users.id = payments.user_id
            ORDER BY payments.created_at DESC
        """).fetchall()

        return [dict(row) for row in rows]


def get_pending_mtn_payments():
    """Transactions MTN en attente, déjà soumises au fournisseur."""
    with get_connection() as db:
        rows = db.execute(
            """SELECT transaction_id, country_code, provider_reference
               FROM payments
               WHERE provider = 'mtn_momo' AND status = 'pending'
                 AND provider_reference IS NOT NULL
               ORDER BY created_at ASC"""
        ).fetchall()
        return [dict(row) for row in rows]
