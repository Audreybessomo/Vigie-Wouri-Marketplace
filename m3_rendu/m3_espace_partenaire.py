"""Mission 3, pas 3 : espace partenaire et API interne du tableau de bord.
 
Deux temps, comme demandé par le sujet :
  1. se connecter comme un humain, avec Playwright : le formulaire contient un jeton CSRF caché,
     le navigateur s'en occupe tout seul ;
  2. récupérer le cookie de session, puis REJOUER directement la requête de l'API interne
     (/espace/api/statistiques) avec un client HTTP (requests), sans navigateur.
     On l'a trouvée en regardant l'onglet Réseau des outils de développement (F12) :
     le JavaScript du tableau de bord envoie l'en-tête « X-Requested-With: fetch »,
     sans lequel l'API répond 400.
 
Lancement depuis la racine du dépôt (le site doit tourner) :
    python m3_rendu/m3_espace_partenaire.py
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import requests
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))  # stockage_m3 et regles, dans ce dossier
import regles  # noqa: E402  règles de collecte du module commun (mission 1)
import stockage_m3  # noqa: E402
from regles import mission1  # noqa: E402

API = "/espace/api/statistiques"


def se_connecter(cfg, user_agent, robots, con):
    """Connexion avec Playwright, soumis aux règles de collecte ; renvoie les cookies du navigateur."""
    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(user_agent=user_agent, locale="fr-FR")
        regles.appliquer(contexte, robots, con)            # robots.txt et journal des requêtes
        page = contexte.new_page()
        page.goto(urljoin(cfg.url, "/espace/connexion"))
        page.fill("#identifiant", cfg.groupe)
        page.fill("#mot_de_passe", cfg.mot_de_passe)       # jamais écrit dans le code : il est dans .env
        page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")
        if "/espace/connexion" in page.url:                # renvoyé vers le formulaire = refusé
            raise RuntimeError("connexion refusée : vérifier WOURI_GROUPE et WOURI_MOT_DE_PASSE")
        print("Connectée :", page.locator("h1").inner_text())
        cookies = contexte.cookies()
        navigateur.close()
    return cookies


def envoyer_avec_session(cookies):
    """Fonction d'envoi pour le portier de la mission 1 : la requête part avec le cookie de session du navigateur
    et l'en-tête X-Requested-With que le JavaScript du tableau de bord envoie (sans lui, l'API répond 400)."""
    session = requests.Session()
    for c in cookies:                                      # on transfère les cookies du navigateur
        session.cookies.set(c["name"], c["value"], domain=c["domain"], path=c["path"])

    def envoyer(url, headers):
        r = session.get(url, headers={**headers, "X-Requested-With": "fetch"}, timeout=15)
        return mission1.Reponse(r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.content)
    return envoyer


def rejouer_api(cfg, user_agent, robots, con, cookies):
    """Rejoue directement la requête de l'API, par le portier de la mission 1 (robots.txt, délai, journal)."""
    portier = mission1.Portier("wouri", user_agent, con, envoyer=envoyer_avec_session(cookies), robots=robots)
    reponse = portier.requete(urljoin(cfg.url, API))
    if reponse.statut != 200:
        raise RuntimeError(f"API des statistiques : statut {reponse.statut}")
    return json.loads(reponse.corps)


def main():
    cfg, user_agent = regles.configuration()
    con = stockage_m3.ouvrir()
    robots = mission1.lire_robots_wouri(cfg, con)        # robots.txt lu d'abord, requête journalisée
    cookies = se_connecter(cfg, user_agent, robots, con)
    donnees = rejouer_api(cfg, user_agent, robots, con, cookies)
    jour = datetime.now().strftime("%Y-%m-%d")
    stockage_m3.enregistrer_statistiques(con, donnees["annonces"], donnees["genere_le"], jour)
    stockage_m3.enregistrer_controle(con, API, donnees["controle"], jour, "api")
    con.commit()
    con.close()
 
    total_vues = sum(a["vues"] for a in donnees["annonces"])
    print(f"Groupe {donnees['groupe']} : statistiques de {len(donnees['annonces'])} annonces "
          f"({total_vues} vues au total), jeton {donnees['controle']}")
 
 
if __name__ == "__main__":
    main()
 