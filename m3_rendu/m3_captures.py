"""Mission 3, pas 1 et 2 : ouvrir chaque fiche comme un acheteur et capturer le bloc de l'annonce.
 
Ce que fait ce fichier :
  1. lister les annonces : celles que la mission 2 a collectées (table annonces de la base commune) ;
  2. ouvrir chaque fiche dans Chromium (Playwright), faire défiler la galerie pour que
     le JavaScript charge les autres photos, attendre la fin du rendu ;
  3. capturer le bloc <article class="annonce"> dans donnees/captures/, et calculer son SHA-256 ;
  4. (pas 2) enregistrer en base : la capture, toutes les photos vues après le rendu
     (toutes les tailles du srcset) et les jetons de contrôle rencontrés.
 
Lancement depuis la racine du dépôt (le site doit tourner) :
    python m3_rendu/m3_captures.py            -> 3 annonces seulement (pour tester)
    python m3_rendu/m3_captures.py --toutes   -> toutes les annonces
"""
import argparse
import hashlib
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))  # stockage_m3 et regles, dans ce dossier
import regles  # noqa: E402  règles de collecte du module commun (mission 1)
import stockage_m3  # noqa: E402
from regles import mission1  # noqa: E402

BASE = "http://127.0.0.1:8000"   # remplacée au lancement par l'adresse du .env (module commun)

# Réglages fixes : mêmes valeurs chaque jour pour que les captures soient comparables
FENETRE = {"width": 1280, "height": 900}
ECHELLE = 1
DOSSIER_CAPTURES = Path("donnees/captures")   # non versionné (.gitignore)


# ------------------------------------------------------------------ annonces de la mission 2
def annonces_de_la_mission2(con, base):
    """Adresses des fiches collectées par la mission 2 lors de sa dernière collecte (table annonces)."""
    try:
        lignes = con.execute("SELECT url FROM annonces WHERE date_collecte = "
                             "(SELECT MAX(date_collecte) FROM annonces) ORDER BY id").fetchall()
    except Exception:  # pas encore de table annonces
        lignes = []
    if not lignes:
        raise SystemExit("Aucune annonce en base : lancer d'abord la mission 2 (scrapy crawl annonces)")
    return [urljoin(base, url) for (url,) in lignes]


# ------------------------------------------------------------------ capture d'une fiche
def photos_du_rendu(page):
    """Toutes les photos de l'annonce après le rendu JavaScript : src + chaque taille du srcset.
 
    Exemple de srcset : "/images/a/p1a2b-400.jpg 400w, /images/a/p1a2b-800.jpg 800w, ..."
    On renvoie une liste de (url absolue, largeur).
    """
    resultat = set()
    for img in page.locator("article.annonce img").all():
        srcset = img.get_attribute("srcset") or ""
        for morceau in srcset.split(","):
            if morceau.strip():
                url, largeur = morceau.split()
                resultat.add((urljoin(BASE, url), int(largeur.rstrip("w"))))
        src = img.get_attribute("src")
        if src:
            m = re.search(r"-(\d+)\.jpg$", src)              # la largeur est dans le nom : ...-800.jpg
            resultat.add((urljoin(BASE, src), int(m.group(1)) if m else None))
    return sorted(resultat)
 
 
def capturer(page, url, jetons_api):
    """Ouvre une fiche, charge toute la galerie, capture le bloc annonce. Renvoie un dict."""
    jetons_api.clear()
    page.goto(url, wait_until="networkidle")
 
    # La galerie (photos 2 et 3) n'est chargée que lorsqu'elle devient visible à l'écran :
    # on la fait défiler dans la fenêtre, puis on attend que toutes ses photos soient là.
    # data-nb donne le nombre de photos attendues.
    suite = page.locator(".galerie-suite")
    if suite.count():
        suite.scroll_into_view_if_needed()
        nb = int(suite.get_attribute("data-nb"))
        page.wait_for_function(
            f"document.querySelectorAll('.galerie-suite img').length >= {nb}", timeout=15000)
 
    # Fin du rendu : polices chargées et toutes les images décodées
    page.evaluate("document.fonts.ready")
    page.wait_for_function(
        "Array.from(document.querySelectorAll('article.annonce img'))"
        ".every(i => i.complete && i.naturalWidth > 0)", timeout=15000)
 
    id_annonce = page.locator("article.annonce").get_attribute("data-id")
    chemin = DOSSIER_CAPTURES / f"{id_annonce}_{datetime.now():%Y-%m-%d}.png"
    page.locator("article.annonce").screenshot(path=str(chemin), animations="disabled")
 
    return {"annonce": id_annonce, "chemin": chemin.as_posix(),
            "sha256": hashlib.sha256(chemin.read_bytes()).hexdigest(),
            "date": datetime.now().isoformat(timespec="seconds"), "url": url,
            "photos": photos_du_rendu(page),
            # jeton de la page : <meta name="wouri-controle" content="...">
            "jeton_html": page.locator('meta[name="wouri-controle"]').get_attribute("content"),
            "jetons_api": list(jetons_api)}
 
 
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--toutes", action="store_true", help="capturer toutes les annonces")
    args = parser.parse_args()
 
    global BASE
    cfg, user_agent = regles.configuration()
    BASE = cfg.url
    DOSSIER_CAPTURES.mkdir(parents=True, exist_ok=True)
    con = stockage_m3.ouvrir()
    robots = mission1.lire_robots_wouri(cfg, con)       # robots.txt lu d'abord, requête journalisée
    rythme = regles.Rythme(robots.delai())               # Crawl-delay entre deux pages
    adresses = annonces_de_la_mission2(con, BASE)
    print(f"{len(adresses)} annonces collectées par la mission 2")
    if not args.toutes:
        adresses = adresses[:3]
    jour = datetime.now().strftime("%Y-%m-%d")
    jetons_api = []                                     # rempli par l'écouteur ci-dessous
 
    def ecouter(reponse):
        """Appelée par Playwright à chaque réponse : on garde le jeton de l'API des photos."""
        if "/api/annonces/" in reponse.url and reponse.ok:
            try:
                chemin_api = reponse.url.replace(BASE, "")
                jetons_api.append((chemin_api, reponse.json()["controle"]))
            except Exception:
                pass
 
    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(viewport=FENETRE, device_scale_factor=ECHELLE,
                                          user_agent=user_agent, locale="fr-FR")
        regles.appliquer(contexte, robots, con)          # robots.txt et journal des requêtes
        page = contexte.new_page()
        page.on("response", ecouter)
        nom_navigateur = f"chromium {navigateur.version}"
        for url in adresses:
            rythme.patienter()                            # Crawl-delay du robots.txt
            try:
                res = capturer(page, url, jetons_api)
                res["navigateur"] = nom_navigateur
                stockage_m3.enregistrer_capture(con, res)
                stockage_m3.enregistrer_photos(con, res["annonce"], res["photos"])
                chemin_page = url.replace(BASE, "")
                stockage_m3.enregistrer_controle(con, chemin_page, res["jeton_html"], jour, "html")
                for chemin_api, jeton in res["jetons_api"]:
                    stockage_m3.enregistrer_controle(con, chemin_api, jeton, jour, "api")
                con.commit()
                print(res["annonce"], res["chemin"], res["sha256"][:12],
                      f"{len(res['photos'])} photos", f"jeton {res['jeton_html']}")
            except Exception as e:                        # une fiche en échec n'arrête pas les autres
                print("ÉCHEC", url, e)
        navigateur.close()
    con.close()
 
 
if __name__ == "__main__":
    main()
 