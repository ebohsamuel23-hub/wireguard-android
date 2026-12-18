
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
                used_bytes INTEGER NOT NULL DEFAULT 0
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
                VALUES (?, ?, 1, ?, ?, ?, 0)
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
                "active": True,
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

        db.commit()

        return {
            "user_id": user_id,
            "active": bool(active),
            "used_bytes": used,
            "quota_bytes": row["quota_bytes"],
            "remaining_bytes": remaining,
            "quota_reached": remaining == 0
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
            "expired_users": cursor.rowcount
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
    plan_code=None
):
    """Enregistrer un paiement."""

    if amount <= 0:
        raise ValueError("Montant invalide")

    if payment_status not in ("pending", "paid", "failed"):
        raise ValueError("Statut de paiement invalide")

    if provider not in ("mtn_momo", "orange_money"):
        raise ValueError("Fournisseur de paiement invalide")

    if not phone_number or not plan_code:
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
                plan_code
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            amount,
            provider,
            transaction_id,
            payment_status,
            now,
            phone_number,
            plan_code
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
