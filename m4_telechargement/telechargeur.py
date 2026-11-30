"""Mission 4, pas 1 : téléchargeur asynchrone des photos des annonces (asyncio + httpx2).
 
Pour chaque photo de la table photos (remplie par la M2 et la M3), on télécharge la plus grande
taille (une photo = une image, inutile de prendre 3 fois la même en 400, 800 et 1200 px).
 
Ce que le sujet demande, et où c'est dans le code :
  - reprendre après une erreur temporaire          -> telecharger() : boucle d'essais
  - If-None-Match pour ne pas retélécharger         -> telecharger() : en-tête + réponse 304
  - vérifier type et taille AVANT d'enregistrer     -> verifier_entetes()
  - refuser ce qui n'est pas une image              -> verifier_entetes() + est_une_image()
  - écrire par blocs, sans tout charger en mémoire  -> client.stream() + aiter_bytes()
  - SHA-256                                         -> calculé bloc par bloc pendant l'écriture
(Empreinte perceptuelle et EXIF : analyse_images.py. Commons : pas 3.)
 
Performance (rapide sans être impoli) :
  - une seule taille par photo (la plus grande) : 3 fois moins de téléchargements ;
  - ETag / 304 : une image inchangée ne retransite pas, le bilan affiche les Mo économisés ;
  - asynchrone : pendant qu'une image arrive, les autres requêtes partent ; le débit reste
    plafonné par le Crawl-delay (1 requête/s), qu'on ne contourne pas ;
  - le bilan affiche la durée totale et par photo, pour le mesurer (volet ASI).
 
Lancement depuis la racine du dépôt (le site doit tourner) :
    python m4_telechargement/telechargeur.py          -> 10 photos (pour tester)
    python m4_telechargement/telechargeur.py --toutes
"""
import argparse
import asyncio
import hashlib
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
 
import sys

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from m1_collecte import mission1  # noqa: E402  module commun de la mission 1 : règles de collecte

CHEMIN_BASE = Path(os.environ.get("VIGIE_BASE", "donnees/vigie.db"))
DOSSIER = Path("donnees/images/annonces")             # non versionné (.gitignore : donnees/)
 
TAILLE_MAX = 10 * 1024 * 1024                          # 10 Mo : au-delà, ce n'est pas une photo d'annonce
TYPES_ACCEPTES = ("image/jpeg", "image/png", "image/webp")
ESSAIS = 4
 
SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    url        TEXT PRIMARY KEY,
    annonce    TEXT,
    source     TEXT,              -- 'wouri' ou 'commons'
    chemin     TEXT,
    etag       TEXT,
    type       TEXT,
    octets     INTEGER,
    sha256     TEXT,
    phash      TEXT,              -- pas 2
    appareil   TEXT,              -- pas 2 (EXIF)
    date_prise TEXT,              -- pas 2 (EXIF)
    latitude   REAL,              -- pas 2 (EXIF GPS)
    longitude  REAL,              -- pas 2 (EXIF GPS)
    statut     TEXT,              -- 'telechargee', 'inchangee' (304), 'refusee', 'erreur'
    date       TEXT
);
"""
 
 
class Rythme:
    """Règles de collecte du module commun (mission 1) pour une source :
    - délai minimal entre deux requêtes (Crawl-delay du robots.txt pour Wouri) ;
    - adresses interdites par le robots.txt refusées avant d'être demandées ;
    - chaque requête enregistrée dans la table requetes (mission1.enregistrer_requete)."""
    def __init__(self, delai, robots=None, con=None, source="wouri"):
        self.delai, self.robots, self.con, self.source = delai, robots, con, source
        self.verrou = asyncio.Lock()
        self.dernier = 0.0

    async def attendre(self):
        async with self.verrou:                         # une seule tâche à la fois calcule son tour
            reste = self.dernier + self.delai - time.monotonic()
            if reste > 0:
                await asyncio.sleep(reste)
            self.dernier = time.monotonic()

    def autorise(self, url):
        return self.robots is None or self.robots.autorise(url)

    def journaliser(self, url, statut, octets, depart):
        if self.con is not None:
            duree_ms = int((time.monotonic() - depart) * 1000)
            mission1.enregistrer_requete(self.con, self.source, url, statut, octets, duree_ms)


def attente_apres_refus(reponse, essai):
    """Après un 429 ou un 503 : Retry-After (mission1.delai_retry_after), sinon 5 s, puis de plus en plus."""
    valeur = reponse.headers.get("Retry-After")
    return mission1.delai_retry_after(valeur) if valeur else mission1.ATTENTE_PAR_DEFAUT * essai


def verifier_entetes(reponse):
    """Contrôles AVANT d'écrire quoi que ce soit sur le disque. Renvoie un motif de refus ou None."""
    type_ = reponse.headers.get("Content-Type", "").split(";")[0].strip()
    if type_ not in TYPES_ACCEPTES:
        return f"type refusé : {type_ or 'absent'}"
    taille = reponse.headers.get("Content-Length")
    if taille is not None and int(taille) > TAILLE_MAX:
        return f"trop grande : {taille} octets"
    return None
 
 
def est_une_image(debut):
    """Vérifie la « signature » des premiers octets : un serveur peut mentir sur le Content-Type."""
    return (debut.startswith(b"\xff\xd8\xff")                    # JPEG
            or debut.startswith(b"\x89PNG\r\n\x1a\n")            # PNG
            or (debut[:4] == b"RIFF" and debut[8:12] == b"WEBP"))
 
 
def nom_fichier(url):
    """Nom de fichier court et sûr pour Windows.
 
    - on enlève la partie « ?utm_source=... » (urlparse(...).path) ;
    - on ne garde que lettres, chiffres, point, tiret, souligné ;
    - si le nom reste long (titres Commons à rallonge), on le remplace par une empreinte de l'URL :
      Windows refuse les chemins de plus de 260 caractères.
    """
    nom = Path(urlparse(url).path).name
    nom = re.sub(r"[^A-Za-z0-9._-]", "_", nom)
    if len(nom) > 60:
        extension = Path(nom).suffix.lower()[:5] or ".jpg"
        nom = hashlib.sha1(url.encode()).hexdigest()[:20] + extension
    return nom
 
 
async def telecharger(client, semaphore, rythme, url, connu, dossier=DOSSIER):
    """Télécharge une image dans `dossier`. `connu` = ligne déjà en base (pour l'ETag) ou None.
    Sert aussi pour les miniatures de Commons (commons.py). Renvoie un dict."""
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / nom_fichier(url)
    entetes = {}
    if connu and connu["etag"] and chemin.exists():
        entetes["If-None-Match"] = connu["etag"]         # « je l'ai déjà, ne me la renvoie que si elle a changé »
 
    if not rythme.autorise(url):                         # interdite par le robots.txt : jamais demandée
        return {"url": url, "statut": "refusee", "motif": "adresse interdite par le robots.txt"}
    for essai in range(1, ESSAIS + 1):
        async with semaphore:                            # au plus N téléchargements en même temps
            await rythme.attendre()
            depart, statut_http, recus, journalisee = time.monotonic(), None, 0, False
            try:
                async with client.stream("GET", url, headers=entetes) as rep:
                    statut_http = rep.status_code
                    if rep.status_code == 304:
                        return {"url": url, "statut": "inchangee", "chemin": chemin.as_posix(),
                                "etag": connu["etag"], "octets": connu["octets"], "sha256": connu["sha256"],
                                "type": connu["type"]}
                    if rep.status_code in (429, 503) or rep.status_code >= 500:
                        attente = attente_apres_refus(rep, essai)
                        print(f"  {rep.status_code} sur {url}, nouvel essai dans {attente:.0f} s")
                        rythme.journaliser(url, rep.status_code, 0, depart)
                        journalisee = True
                        await asyncio.sleep(attente)
                        continue
                    if rep.status_code != 200:
                        return {"url": url, "statut": "erreur", "motif": f"HTTP {rep.status_code}"}
                    motif = verifier_entetes(rep)
                    if motif:
                        return {"url": url, "statut": "refusee", "motif": motif}
 
                    # Écriture par blocs dans un fichier temporaire, SHA-256 calculé au fil de l'eau
                    sha, octets, debut = hashlib.sha256(), 0, b""
                    temporaire = chemin.with_suffix(chemin.suffix + ".part")
                    with open(temporaire, "wb") as f:
                        async for bloc in rep.aiter_bytes(64 * 1024):
                            if octets == 0:
                                debut = bloc[:16]
                                if not est_une_image(debut):
                                    break
                            octets += len(bloc)
                            if octets > TAILLE_MAX:
                                break
                            sha.update(bloc)
                            f.write(bloc)
                    recus = octets
                    if not est_une_image(debut) or octets > TAILLE_MAX:
                        temporaire.unlink(missing_ok=True)
                        return {"url": url, "statut": "refusee", "motif": "contenu qui n'est pas une image"}
                    temporaire.replace(chemin)          # le fichier final n'apparaît qu'une fois complet
                    return {"url": url, "statut": "telechargee", "chemin": chemin.as_posix(),
                            "etag": rep.headers.get("ETag"), "octets": octets, "sha256": sha.hexdigest(),
                            "type": rep.headers.get("Content-Type")}
            except httpx2.TransportError as e:           # coupure réseau, délai dépassé... : temporaire
                print(f"  erreur réseau sur {url} ({e.__class__.__name__}), essai {essai}/{ESSAIS}")
                rythme.journaliser(url, None, 0, depart)
                journalisee = True
                await asyncio.sleep(mission1.ATTENTE_PAR_DEFAUT * essai)
            except Exception as e:                       # erreur imprévue (disque, nom...) : on note et on
                return {"url": url, "statut": "erreur",   # passe à l'image suivante, sans tout arrêter
                        "motif": f"{e.__class__.__name__} : {e}"}
            finally:
                if not journalisee:                      # chaque requête va dans la table requetes
                    rythme.journaliser(url, statut_http, recus, depart)
    return {"url": url, "statut": "erreur", "motif": f"échec après {ESSAIS} essais"}
 
 
def photos_a_telecharger(con, limite):
    """Une URL par photo : la plus grande taille connue dans la table photos."""
    lignes = con.execute("""
        SELECT annonce, url, largeur FROM photos p
        WHERE largeur = (SELECT MAX(largeur) FROM photos q
                         WHERE q.annonce = p.annonce
                           AND replace(q.url, '-' || q.largeur || '.jpg', '') = replace(p.url, '-' || p.largeur || '.jpg', ''))
        ORDER BY annonce, url""").fetchall()
    return lignes[:limite] if limite else lignes
 
 
async def principal(limite):
    cfg = mission1.charger_config()                      # .env lu et vérifié par le module commun
    DOSSIER.mkdir(parents=True, exist_ok=True)
    con = mission1.ouvrir_bd(str(CHEMIN_BASE))           # base commune, avec la table requetes
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    robots = mission1.lire_robots_wouri(cfg, con)        # robots.txt lu d'abord, requête journalisée
    a_faire = photos_a_telecharger(con, limite)
    print(f"{len(a_faire)} photos à traiter")
    debut = time.perf_counter()
 
    semaphore = mission1.creer_limiteur("wouri")         # requêtes simultanées vers Wouri (module commun)
    rythme = Rythme(robots.delai(), robots, con, "wouri")  # Crawl-delay du robots.txt de Wouri
    limites = httpx2.Limits(max_connections=mission1.MAX_SIMULTANEES["wouri"])
    async with httpx2.AsyncClient(headers={"User-Agent": mission1.user_agent_wouri(cfg)}, timeout=20,
                                  limits=limites) as client:
        taches = []
        for ligne in a_faire:
            connu = con.execute("SELECT * FROM images WHERE url = ?", (ligne["url"],)).fetchone()
            taches.append(telecharger(client, semaphore, rythme, ligne["url"], connu))
        resultats = await asyncio.gather(*taches)
 
    maintenant = datetime.now().isoformat(timespec="seconds")
    compte = {}
    for ligne, r in zip(a_faire, resultats):
        compte[r["statut"]] = compte.get(r["statut"], 0) + 1
        if r["statut"] in ("refusee", "erreur"):
            print("  ", r["statut"], r["url"], r.get("motif"))
        # INSERT ... ON CONFLICT : met à jour la ligne existante au lieu de créer un doublon
        con.execute("""
            INSERT INTO images(url, annonce, source, chemin, etag, type, octets, sha256, statut, date)
            VALUES (?, ?, 'wouri', ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET chemin=excluded.chemin, etag=excluded.etag, type=excluded.type,
                octets=excluded.octets, statut=excluded.statut, date=excluded.date,
                -- PERF : si le contenu a changé, on efface l'empreinte pour que analyse_images.py
                -- la recalcule ; s'il est identique, on garde le travail déjà fait.
                phash = CASE WHEN images.sha256 IS excluded.sha256 THEN images.phash ELSE NULL END,
                sha256=excluded.sha256""",
            (r["url"], ligne["annonce"], r.get("chemin"), r.get("etag"), r.get("type"), r.get("octets"),
             r.get("sha256"), r["statut"], maintenant))
    con.commit()
    con.close()
    duree = time.perf_counter() - debut
    recus = sum(r.get("octets") or 0 for r in resultats if r["statut"] == "telechargee")
    evites = sum(r.get("octets") or 0 for r in resultats if r["statut"] == "inchangee")
    print("Bilan :", compte)
    print(f"Durée : {duree:.1f} s, soit {duree / max(len(a_faire), 1):.2f} s par photo")
    print(f"Reçus : {recus / 1e6:.2f} Mo ; économisés grâce aux 304 : {evites / 1e6:.2f} Mo")
 
 
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--toutes", action="store_true")
    args = parser.parse_args()
    asyncio.run(principal(None if args.toutes else 10))
 
 
if __name__ == "__main__":
    main()
 