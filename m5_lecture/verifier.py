"""Mission 5 : lire le prix affiché sur chaque capture, le comparer au prix saisi, signaler les annonces suspectes.

Entrées, dans la base commune (donnees/vigie.db, ou le chemin de VIGIE_BASE) :
  captures(annonce, chemin, date, url)   mission 3 : la fiche telle que l'acheteur la voit
  annonces(id, prix, date_collecte)      mission 2 : le prix saisi par le partenaire
  images(annonce, url, phash)            mission 4 : empreinte perceptuelle des photos (dHash 256 bits)
Sorties :
  verifications(annonce, prix_saisi, prix_lu, ecart, statut, source, date)
  signalements(annonce, type, detail, capture, date)     type : « prix » ou « photo »
  controles(chemin, jeton, jour, source='capture')       jeton du contrôle visuel, lu sur la capture

Deux sortes d'annonces suspectes :
  - prix : le prix lu sur la capture diffère du prix saisi (écart = prix lu - prix saisi ; négatif,
    l'acheteur a vu un prix plus bas que celui qu'il paiera) ;
  - photo : une de ses photos est presque identique à la photo d'une autre annonce.
Une seconde exécution le même jour remplace les lignes au lieu de les dupliquer.

Usage (depuis la racine du dépôt) : python m5_lecture/verifier.py
"""
import os
import sqlite3
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from m5_lecture import lecture_prix  # noqa: E402

SEUIL_PHOTO = 40  # bits différents sur 256 : même seuil que la mission 4 (copies 0-31, photos différentes ≥ 70)

SCHEMA = """
CREATE TABLE IF NOT EXISTS verifications (
    annonce    TEXT NOT NULL,
    prix_saisi INTEGER,
    prix_lu    INTEGER,
    ecart      INTEGER,               -- prix lu - prix saisi
    statut     TEXT NOT NULL,         -- conforme, ecart, illisible ou prix_saisi_inconnu
    source     TEXT,                  -- où le prix a été lu : bandeau ou page
    date       TEXT NOT NULL,
    UNIQUE (annonce, date)
);
CREATE TABLE IF NOT EXISTS signalements (
    annonce TEXT NOT NULL,
    type    TEXT NOT NULL,            -- prix ou photo
    detail  TEXT,
    capture TEXT,                     -- capture à montrer dans le rapport
    date    TEXT NOT NULL,
    UNIQUE (annonce, type, date)
);
CREATE TABLE IF NOT EXISTS controles (
    chemin TEXT NOT NULL,
    jeton  TEXT NOT NULL,
    jour   TEXT NOT NULL,
    source TEXT NOT NULL,
    UNIQUE (chemin, jour, source)
);
"""


def ouvrir():
    chemin = Path(os.environ.get("VIGIE_BASE", RACINE / "donnees" / "vigie.db"))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(chemin)
    con.executescript(SCHEMA)
    return con


# ---------------------------------------------------------------- Règles
def comparer(prix_saisi, prix_lu):
    """(écart, statut) entre le prix lu sur la capture et le prix saisi."""
    if prix_lu is None:
        return None, "illisible"
    if prix_saisi is None:
        return None, "prix_saisi_inconnu"
    ecart = prix_lu - prix_saisi
    return ecart, "conforme" if ecart == 0 else "ecart"


def distance(h1, h2):
    """Distance de Hamming entre deux empreintes hexadécimales : le nombre de bits différents."""
    return bin(int(h1, 16) ^ int(h2, 16)).count("1")


def photos_proches(images, seuil=SEUIL_PHOTO):
    """images : liste de (annonce, url, phash). Paires d'annonces DIFFÉRENTES dont une photo est presque
    identique : [(annonce1, annonce2, distance, url1, url2)]."""
    paires = []
    for rang, (a1, u1, h1) in enumerate(images):
        for a2, u2, h2 in images[rang + 1:]:
            if a1 != a2 and h1 and h2 and len(h1) == len(h2):
                d = distance(h1, h2)
                if d <= seuil:
                    paires.append((a1, a2, d, u1, u2))
    return paires


# ---------------------------------------------------------------- Lecture de la base
def dernieres_captures(con):
    """La capture la plus récente de chaque annonce : [(annonce, chemin, url)]."""
    return con.execute("SELECT annonce, chemin, url, MAX(date) FROM captures GROUP BY annonce "
                       "ORDER BY annonce").fetchall()


def prix_saisis(con):
    """Prix saisi de chaque annonce, d'après sa collecte la plus récente (mission 2)."""
    try:
        return dict(con.execute("SELECT id, prix FROM annonces a WHERE date_collecte = "
                                "(SELECT MAX(date_collecte) FROM annonces b WHERE b.id = a.id)"))
    except sqlite3.OperationalError:  # la mission 2 n'a pas encore rempli la base
        print("Attention : pas de table annonces (mission 2) : les prix saisis sont inconnus")
        return {}


def empreintes(con):
    try:
        return con.execute("SELECT annonce, url, phash FROM images "
                           "WHERE annonce IS NOT NULL AND phash IS NOT NULL").fetchall()
    except sqlite3.OperationalError:  # la mission 4 n'a pas encore rempli la base
        print("Attention : table images de la mission 4 absente ou sans empreinte (phash) : "
              "pas de recherche de photos proches")
        return []


# ---------------------------------------------------------------- Étape complète
def executer(con=None, jour=None, lire_prix=None, lire_jeton=None):
    """Vérifie toutes les captures. lire_prix et lire_jeton sont remplaçables (tests sans Tesseract)."""
    con = con or ouvrir()
    con.executescript(SCHEMA)
    jour = jour or date.today().isoformat()
    lire_prix = lire_prix or lecture_prix.lire_prix_affiche
    lire_jeton = lire_jeton or lecture_prix.lire_controle_visuel
    from PIL import Image

    saisis = prix_saisis(con)
    bilan = {"conforme": 0, "ecart": 0, "illisible": 0, "prix_saisi_inconnu": 0, "jetons": 0, "photos": 0}
    captures = {}
    for annonce, chemin, url, _ in dernieres_captures(con):
        fichier = Path(chemin) if Path(chemin).is_absolute() else RACINE / chemin
        if not fichier.exists():
            print(f"capture introuvable pour {annonce} : {chemin}")
            continue
        captures[annonce] = chemin
        with Image.open(fichier) as capture:
            lu = lire_prix(capture)
            jeton = lire_jeton(capture)
        ecart, statut = comparer(saisis.get(annonce), lu["prix"])
        con.execute("INSERT OR REPLACE INTO verifications VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (annonce, saisis.get(annonce), lu["prix"], ecart, statut, lu["source"], jour))
        if statut == "ecart":
            detail = f"prix affiché {lu['prix']} FCFA ({lu['source']}), prix saisi {saisis[annonce]} FCFA, écart {ecart:+d}"
            con.execute("INSERT OR REPLACE INTO signalements VALUES (?, 'prix', ?, ?, ?)", (annonce, detail, chemin, jour))
        if jeton:
            con.execute("INSERT OR IGNORE INTO controles VALUES (?, ?, ?, 'capture')", (urlparse(url).path, jeton, jour))
            bilan["jetons"] += 1
        bilan[statut] += 1

    for a1, a2, d, u1, u2 in photos_proches(empreintes(con)):
        for annonce, autre, photo in ((a1, a2, u1), (a2, a1, u2)):
            detail = f"photo presque identique à une photo de {autre} ({d} bits sur 256) : {photo}"
            con.execute("INSERT OR REPLACE INTO signalements VALUES (?, 'photo', ?, ?, ?)",
                        (annonce, detail, captures.get(annonce), jour))
        bilan["photos"] += 1
    con.commit()
    return bilan


if __name__ == "__main__":
    if not lecture_prix.tesseract_disponible():
        sys.exit("Tesseract n'est pas installé (macOS : brew install tesseract)")
    resultat = executer()
    print("Mission 5 :", ", ".join(f"{cle} {valeur}" for cle, valeur in resultat.items()))
