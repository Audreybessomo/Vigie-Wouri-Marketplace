"""Mission 4, pas 3 : images libres de droits de Wikimedia Commons pour Douala, Yaoundé et Bafoussam.
 
Étapes :
  1. interroger l'API Commons (Action API) sur la catégorie de chaque ville, en suivant la
     « continuation » (l'API renvoie les résultats par paquets et dit comment demander la suite) ;
  2. ne garder que les licences autorisées : domaine public, CC0, CC BY, CC BY-SA
     (donc PAS les licences NC « pas d'usage commercial » ni ND « pas de modification ») ;
  3. télécharger une miniature d'au plus 800 px de large (500 px, avec le téléchargeur du pas 1) ;
  4. générer la mention de crédit (auteur, licence, lien vers la page de description) et tout
     enregistrer dans la table commons.
 
Règles de Wikimedia respectées :
  - User-Agent avec le nom de l'outil ET une adresse de contact réelle (VIGIE_COURRIEL du .env) ;
  - au plus 3 requêtes simultanées ;
  - Retry-After respecté ; sans lui, après 429/503, au moins 5 s puis de plus en plus.
 
Performance :
  - UNE requête API renvoie jusqu'à 50 fichiers AVEC leurs métadonnées, leur SHA-1 et l'adresse de
    la miniature à 800 px (generator + prop=imageinfo) : pas une requête par fichier ;
  - les 3 villes sont interrogées en parallèle (asyncio) ;
  - un fichier déjà téléchargé dont le SHA-1 Commons n'a pas changé n'est pas redemandé du tout.
 
Lancement depuis la racine du dépôt :
    python m4_telechargement/commons.py              -> 10 images par ville (défaut)
    python m4_telechargement/commons.py --max 30
"""
import argparse
import asyncio
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
 
import httpx2
from bs4 import BeautifulSoup
 
import telechargeur                                      # même dossier : on réutilise le pas 1
from telechargeur import mission1                        # module commun de la mission 1 : règles de collecte
 
API = "https://commons.wikimedia.org/w/api.php"
VILLES = {"Douala": "Category:Douala", "Yaoundé": "Category:Yaoundé", "Bafoussam": "Category:Bafoussam"}
LARGEUR_MAX = 800                                         # limite du sujet
LARGEUR_DEMANDEE = 500   # ≤ 800 et taille « standard » de Wikimedia (ses miniatures standard sont servies plus vite)
DOSSIER = Path("donnees/images/commons")
CHEMIN_BASE = Path(os.environ.get("VIGIE_BASE", "donnees/vigie.db"))
 
SCHEMA = """
CREATE TABLE IF NOT EXISTS commons (
    fichier     TEXT PRIMARY KEY,     -- titre Commons, ex. « File:Douala Akwa.jpg »
    ville       TEXT,
    page        TEXT,                 -- page de description sur Commons
    url_miniature TEXT,
    largeur     INTEGER,
    sha1        TEXT,                 -- empreinte de l'original, donnée par l'API
    licence     TEXT,
    licence_url TEXT,
    auteur      TEXT,
    attribution_requise INTEGER,
    credit      TEXT,                 -- mention générée, prête à afficher
    chemin      TEXT,
    date        TEXT
);
"""
 
 
# ------------------------------------------------------------------ licences et crédit
def licence_autorisee(meta):
    """Domaine public, CC0, CC BY ou CC BY-SA (toutes versions). Refuse NC, ND et le reste."""
    code = meta.get("License", {}).get("value", "").lower()          # ex. « cc-by-sa-4.0 », « pd », « cc0 »
    court = meta.get("LicenseShortName", {}).get("value", "").lower()  # ex. « CC BY-SA 4.0 », « Public domain »
    if "nc" in code.split("-") or "nd" in code.split("-"):
        return False
    return bool(re.match(r"^(pd|cc0|cc-by-\d|cc-by-sa-\d)", code)) or court in ("public domain", "cc0")
 
 
def texte(meta, cle):
    """Les métadonnées contiennent souvent du HTML (lien vers la page de l'auteur) : on garde le texte."""
    valeur = meta.get(cle, {}).get("value", "")
    if "<" not in valeur:                                  # pas de balise : rien à nettoyer
        return valeur.strip()
    return BeautifulSoup(valeur, "html.parser").get_text(" ", strip=True)
 
 
def mention_credit(titre, auteur, licence, licence_url, page):
    nom = titre.removeprefix("File:")
    lien_licence = f" ({licence_url})" if licence_url else ""
    return f"« {nom} », {auteur or 'auteur inconnu'}, {licence}{lien_licence}, via Wikimedia Commons : {page}"
 
 
# ------------------------------------------------------------------ API Commons
async def requete_api(client, semaphore, params, con=None):
    """Une requête à l'API, avec les règles de Wikimedia (3 simultanées, Retry-After, 5 s minimum)."""
    for essai in range(1, 5):
        async with semaphore:
            depart = time.monotonic()
            try:
                r = await client.get(API, params=params)
            except httpx2.TransportError:
                if con is not None:
                    mission1.enregistrer_requete(con, "commons", API, None, 0, int((time.monotonic() - depart) * 1000))
                await asyncio.sleep(5 * essai)
                continue
            if con is not None:
                mission1.enregistrer_requete(con, "commons", str(r.url), r.status_code, len(r.content),
                                             int((time.monotonic() - depart) * 1000))
        if r.status_code in (429, 503):
            valeur = r.headers.get("Retry-After")
            attente = mission1.delai_retry_after(valeur) if valeur else mission1.ATTENTE_PAR_DEFAUT * essai
            print(f"  Commons {r.status_code}, pause de {attente} s")
            await asyncio.sleep(attente)
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("API Commons indisponible après 4 essais")
 
 
async def fichiers_de_la_ville(client, semaphore, ville, categorie, maximum, con=None):
    """Parcourt la catégorie (et ses sous-catégories directes) en suivant la continuation."""
    trouves, categories, vues = [], [categorie], set()
    while categories and len(trouves) < maximum:
        cat = categories.pop(0)
        if cat in vues:
            continue
        vues.add(cat)
        params = {"action": "query", "format": "json", "formatversion": "2",
                  "generator": "categorymembers", "gcmtitle": cat, "gcmtype": "file|subcat",
                  "gcmlimit": "50", "prop": "imageinfo",
                  "iiprop": "url|sha1|mime|extmetadata", "iiurlwidth": str(LARGEUR_DEMANDEE)}
        suite = {}
        while len(trouves) < maximum:
            donnees = await requete_api(client, semaphore, {**params, **suite}, con)
            for page in donnees.get("query", {}).get("pages", []):
                if page.get("ns") == 14 and cat == categorie:   # sous-catégorie : explorée ensuite (1 niveau)
                    categories.append(page["title"])
                    continue
                info = (page.get("imageinfo") or [{}])[0]
                if not info.get("mime", "").startswith("image/"):
                    continue                                    # vidéos, PDF... : ignorés
                trouves.append({"ville": ville, "titre": page["title"], **info})
            if "continue" not in donnees:                       # plus de résultats dans cette catégorie
                break
            suite = donnees["continue"]                         # ex. {"gcmcontinue": "...", "continue": "gcmcontinue||"}
    return trouves[:maximum]
 
 
# ------------------------------------------------------------------ programme
async def principal(maximum):
    try:                                                 # .env lu et vérifié par le module commun
        cfg = mission1.charger_config()
    except mission1.ErreurConfig as erreur:              # Wikimedia exige une adresse de contact réelle
        raise SystemExit(str(erreur))
    user_agent = mission1.user_agent_commons(cfg)        # nom de l'outil, version et contact (module commun)
    DOSSIER.mkdir(parents=True, exist_ok=True)
    con = mission1.ouvrir_bd(str(CHEMIN_BASE))          # base commune, avec la table requetes
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    con.executescript(telechargeur.SCHEMA)
    debut = time.perf_counter()
 
    semaphore = mission1.creer_limiteur("commons")      # règle Wikimedia : au plus 3 requêtes simultanées
    async with httpx2.AsyncClient(headers={"User-Agent": user_agent}, timeout=30, follow_redirects=True,
                                  limits=httpx2.Limits(max_connections=3)) as client:
        # 1. les trois villes en parallèle
        listes = await asyncio.gather(*(fichiers_de_la_ville(client, semaphore, v, c, maximum, con)
                                        for v, c in VILLES.items()))
        fichiers = [f for liste in listes for f in liste]
        print(f"{len(fichiers)} fichiers trouvés en {time.perf_counter() - debut:.1f} s")
 
        # 2. filtre des licences
        retenus = [f for f in fichiers if licence_autorisee(f.get("extmetadata", {}))]
        print(f"{len(retenus)} retenus (licence autorisée), {len(fichiers) - len(retenus)} écartés")
 
        # 3. miniatures : on saute celles déjà présentes avec le même SHA-1
        rythme = telechargeur.Rythme(0.5, None, con, "commons")  # journal des requêtes
        a_telecharger = []
        for f in retenus:
            deja = con.execute("SELECT sha1, chemin FROM commons WHERE fichier = ?", (f["titre"],)).fetchone()
            if deja and deja["sha1"] == f.get("sha1") and deja["chemin"] and Path(deja["chemin"]).exists():
                continue                                   # PERF : rien n'a changé, aucune requête
            a_telecharger.append(f)
        print(f"{len(a_telecharger)} miniatures à télécharger, {len(retenus) - len(a_telecharger)} déjà à jour")
        resultats = await asyncio.gather(*(
            telechargeur.telecharger(client, semaphore, rythme, f.get("thumburl") or f["url"], None, DOSSIER)
            for f in a_telecharger))
 
    # 4. crédit + base
    maintenant = datetime.now().isoformat(timespec="seconds")
    for f, r in zip(a_telecharger, resultats):
        meta = f.get("extmetadata", {})
        licence = texte(meta, "LicenseShortName") or texte(meta, "License")
        licence_url = texte(meta, "LicenseUrl")
        auteur = texte(meta, "Artist") or texte(meta, "Credit")
        page = f.get("descriptionurl", "")
        credit = mention_credit(f["titre"], auteur, licence, licence_url, page)
        con.execute("""INSERT OR REPLACE INTO commons(fichier, ville, page, url_miniature, largeur, sha1, licence,
                       licence_url, auteur, attribution_requise, credit, chemin, date)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (f["titre"], f["ville"], page, f.get("thumburl"), f.get("thumbwidth"), f.get("sha1"),
                     licence, licence_url, auteur, texte(meta, "AttributionRequired") == "true",
                     credit, r.get("chemin"), maintenant))
        con.execute("""INSERT OR REPLACE INTO images(url, annonce, source, chemin, etag, type, octets, sha256,
                       statut, date) VALUES (?, NULL, 'commons', ?, ?, ?, ?, ?, ?, ?)""",
                    (r["url"], r.get("chemin"), r.get("etag"), r.get("type"), r.get("octets"),
                     r.get("sha256"), r["statut"], maintenant))
        if r["statut"] != "telechargee":
            print("  ", r["statut"], f["titre"], r.get("motif", ""))
    con.commit()
 
    for ligne in con.execute("SELECT ville, credit FROM commons ORDER BY ville LIMIT 3"):
        print(f"  [{ligne['ville']}] {ligne['credit']}")
    print(f"Terminé en {time.perf_counter() - debut:.1f} s")
    con.close()
 
 
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max", type=int, default=10, help="nombre maximal d'images par ville")
    args = parser.parse_args()
    asyncio.run(principal(args.max))
 
 
if __name__ == "__main__":
    main()
 