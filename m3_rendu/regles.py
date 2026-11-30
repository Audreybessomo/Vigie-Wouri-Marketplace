"""Mission 3 : le navigateur piloté (Playwright) applique les règles du module commun (m1_collecte/mission1.py).

- configuration et User-Agent : lus par le module commun (fichier .env) ;
- chaque requête du navigateur vers une adresse interdite par le robots.txt est bloquée avant d'être envoyée ;
- chaque réponse reçue par le navigateur est enregistrée dans la table requetes ;
- une page n'est ouverte qu'après le Crawl-delay du robots.txt (Rythme.patienter).
"""
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))
from m1_collecte import mission1  # noqa: E402


def configuration():
    """(configuration du .env, User-Agent du groupe) ; mission1.ErreurConfig si le .env est incomplet."""
    cfg = mission1.charger_config()
    return cfg, mission1.user_agent_wouri(cfg)


def filtrer(route, robots):
    """Une requête du navigateur : envoyée si le robots.txt l'autorise, bloquée sinon."""
    url = route.request.url
    if robots.autorise(url):
        route.continue_()
    else:
        print("  requête du navigateur bloquée (robots.txt) :", url)
        route.abort()


def journaliser(reponse, con):
    """Une réponse reçue par le navigateur va dans la table requetes, comme celles du portier."""
    duree_ms = int(max(0, reponse.request.timing.get("responseEnd", 0)))
    taille = int(reponse.headers.get("content-length") or 0)
    mission1.enregistrer_requete(con, "wouri", reponse.url, reponse.status, taille, duree_ms)


def appliquer(contexte, robots, con):
    """Soumet toutes les pages du contexte Playwright aux règles de collecte."""
    contexte.route("**/*", lambda route: filtrer(route, robots))
    contexte.on("response", lambda reponse: journaliser(reponse, con))


class Rythme:
    """Délai minimal entre deux pages ouvertes par le navigateur : le Crawl-delay du robots.txt."""

    def __init__(self, delai, dormir=time.sleep, horloge=time.monotonic):
        self.delai, self.dormir, self.horloge = delai, dormir, horloge
        self.dernier = None

    def patienter(self):
        if self.dernier is not None:
            reste = self.dernier + self.delai - self.horloge()
            if reste > 0:
                self.dormir(reste)
        self.dernier = self.horloge()
