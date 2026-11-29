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
import os
from datetime import datetime
from urllib.parse import urljoin
 
import requests
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright
 
import stockage_m3
 
load_dotenv()
BASE = os.environ.get("WOURI_URL", "http://127.0.0.1:8000")
GROUPE = os.environ["WOURI_GROUPE"]                     # l'identifiant est le code du groupe
MOT_DE_PASSE = os.environ["WOURI_MOT_DE_PASSE"]         # jamais écrit dans le code : il est dans .env
COURRIEL = os.environ.get("VIGIE_COURRIEL", "")
USER_AGENT = f"VigieWouri/1.0 (+{GROUPE}; {COURRIEL})"
API = "/espace/api/statistiques"
 
 
def se_connecter():
    """Connexion avec Playwright ; renvoie les cookies du navigateur."""
    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(user_agent=USER_AGENT, locale="fr-FR")
        page = contexte.new_page()
        page.goto(urljoin(BASE, "/espace/connexion"))
        page.fill("#identifiant", GROUPE)
        page.fill("#mot_de_passe", MOT_DE_PASSE)
        page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")
        if "/espace/connexion" in page.url:                # renvoyé vers le formulaire = refusé
            raise RuntimeError("connexion refusée : vérifier WOURI_GROUPE et WOURI_MOT_DE_PASSE")
        print("Connectée :", page.locator("h1").inner_text())
        cookies = contexte.cookies()
        navigateur.close()
    return cookies
 
 
def rejouer_api(cookies):
    """Rejoue la requête de l'API avec requests, en réutilisant le cookie de session."""
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    for c in cookies:                                      # on transfère les cookies du navigateur
        session.cookies.set(c["name"], c["value"], domain=c["domain"], path=c["path"])
    r = session.get(urljoin(BASE, API), headers={"X-Requested-With": "fetch"}, timeout=15)
    r.raise_for_status()
    return r.json()
 
 
def main():
    cookies = se_connecter()
    donnees = rejouer_api(cookies)
    jour = datetime.now().strftime("%Y-%m-%d")
 
    con = stockage_m3.ouvrir()
    stockage_m3.enregistrer_statistiques(con, donnees["annonces"], donnees["genere_le"], jour)
    stockage_m3.enregistrer_controle(con, API, donnees["controle"], jour, "api")
    con.commit()
    con.close()
 
    total_vues = sum(a["vues"] for a in donnees["annonces"])
    print(f"Groupe {donnees['groupe']} : statistiques de {len(donnees['annonces'])} annonces "
          f"({total_vues} vues au total), jeton {donnees['controle']}")
 
 
if __name__ == "__main__":
    main()
 