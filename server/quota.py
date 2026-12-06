"""Nexus - compteur de quotas (logique pure, sans WireGuard).

Le serveur appelle client.tick(compteur, maintenant) toutes les quelques
secondes. Si la réponse est False, il faut COUPER le client.

compteur = octets reçus + envoyés (cumul lu dans WireGuard).
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Africa/Douala")  # heure locale pour la Nuit (00h-6h)
MO = 1_000_000          # 1 Mo = 1 000 000 octets (hypothèse à confirmer)
GO = 1_000_000_000


@dataclass(frozen=True)
class Plan:
    code: str
    prix: int
    quota: int                      # en octets
    duree: timedelta | None = None  # None pour la Nuit
    nuit: bool = False


H = timedelta(hours=1)
J = timedelta(days=1)

PLANS = {p.code: p for p in [
    Plan("24h_50", 50, 100 * MO, 24 * H),
    Plan("24h_100", 100, 200 * MO, 24 * H),
    Plan("3j_150", 150, 300 * MO, 3 * J),
    Plan("3j_200", 200, 400 * MO, 3 * J),
    Plan("3j_250", 250, 500 * MO, 3 * J),
    Plan("30j_350", 350, 1 * GO, 30 * J),
    Plan("30j_700", 700, 2 * GO, 30 * J),
    Plan("30j_1050", 1050, 3 * GO, 30 * J),
    Plan("30j_1400", 1400, 4 * GO, 30 * J),
    Plan("illimite", 2500, 50 * GO, 30 * J),
    Plan("nuit_250", 250, 3 * GO, None, nuit=True),
]}


def fenetre_nuit(maintenant: datetime):
    """Retourne (début, fin) de la prochaine nuit 00h-6h (ou celle en cours)."""
    minuit = maintenant.replace(hour=0, minute=0, second=0, microsecond=0)
    if maintenant.hour < 6:
        debut = minuit
    else:
        debut = minuit + J
    return debut, debut + 6 * H


@dataclass
class Achat:
    plan: Plan
    utilise: int = 0
    debut: datetime | None = None
    fin: datetime | None = None
    termine: bool = False


@dataclass
class Client:
    achats: list = field(default_factory=list)
    dernier_compteur: int | None = None

    def ajouter(self, plan: Plan):
        """Un nouveau forfait s'ajoute à la suite des autres."""
        self.achats.append(Achat(plan))

    def _courant(self, maintenant):
        """Forfait en cours (le démarre si c'est son tour). None = rien."""
        for a in self.achats:
            if a.termine:
                continue
            if a.debut is None:
                if a.plan.nuit:
                    debut, fin = fenetre_nuit(maintenant)
                    if maintenant < debut:
                        return None  # il attend la nuit (bloque la file)
                    a.debut, a.fin = debut, fin
                else:
                    a.debut = maintenant
                    a.fin = maintenant + a.plan.duree
            if maintenant >= a.fin:
                a.termine = True
                continue
            return a
        return None

    def tick(self, compteur: int, maintenant: datetime) -> bool:
        """True = laisser passer, False = COUPER."""
        if self.dernier_compteur is None:
            delta = 0                      # première lecture : point de départ
        elif compteur >= self.dernier_compteur:
            delta = compteur - self.dernier_compteur
        else:
            delta = compteur               # compteur remis à zéro (redémarrage)
        self.dernier_compteur = compteur

        while True:
            a = self._courant(maintenant)
            if a is None:
                return False
            reste = a.plan.quota - a.utilise
            if delta < reste:
                a.utilise += delta
                return True
            a.utilise = a.plan.quota       # quota atteint : on coupe ce forfait
            a.termine = True
            delta -= reste

    def etat(self, maintenant: datetime):
        """Pour la carte 'Mon forfait' : (octets restants, fin) ou None."""
        a = self._courant(maintenant)
        if a is None:
            return None
        return a.plan.quota - a.utilise, a.fin
