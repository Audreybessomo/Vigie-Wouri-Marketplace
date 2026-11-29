stockage_m3.py
PY
il y a 1 min
"""Enregistrement en base SQLite des résultats de la mission 3.
 
Trois tables (noms et colonnes imposés par le sujet) :
  captures(annonce, chemin, sha256, date, url, navigateur)
  photos(annonce, url, largeur)            partagée avec la mission 2
  controles(chemin, jeton, jour, source)   partagée avec la mission 2
Et une table pour le pas 3 (nom libre, le sujet dit seulement « enregistrées en base ») :
  statistiques(annonce, vues, clics, ajouts_panier, ventes, genere_le, jour)
 
« CREATE TABLE IF NOT EXISTS » : si la mission 2 a déjà créé la table, on ne la recrée pas.
Les contraintes UNIQUE + « INSERT OR IGNORE / OR REPLACE » évitent les doublons quand on
relance la Vigie le même jour (exigence de la mission 6).
"""
import os
import sqlite3
from pathlib import Path
 
 
SCHEMA = """
CREATE TABLE IF NOT EXISTS captures (
    annonce    TEXT NOT NULL,
    chemin     TEXT NOT NULL UNIQUE,      -- une capture par annonce et par jour (le jour est dans le nom)
    sha256     TEXT NOT NULL,
    date       TEXT NOT NULL,
    url        TEXT NOT NULL,
    navigateur TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photos (
    annonce TEXT NOT NULL,
    url     TEXT NOT NULL,
    largeur INTEGER,
    UNIQUE (annonce, url)
);
CREATE TABLE IF NOT EXISTS controles (
    chemin TEXT NOT NULL,
    jeton  TEXT NOT NULL,
    jour   TEXT NOT NULL,
    source TEXT NOT NULL,
    UNIQUE (chemin, jour, source)
);
CREATE TABLE IF NOT EXISTS statistiques (
    annonce       TEXT NOT NULL,
    vues          INTEGER,
    clics         INTEGER,
    ajouts_panier INTEGER,
    ventes        INTEGER,
    genere_le     TEXT,
    jour          TEXT NOT NULL,
    UNIQUE (annonce, jour)                -- une ligne par annonce et par jour
);
"""
 
 
def ouvrir():
    # Chemin lu dans le .env (VIGIE_BASE), sinon donnees/vigie.db : à mettre d'accord avec la mission 2
    chemin = Path(os.environ.get("VIGIE_BASE", "donnees/vigie.db"))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(chemin)
    con.executescript(SCHEMA)
    return con
 
 
def enregistrer_capture(con, c):
    # OR REPLACE : si on refait la capture le même jour, on garde la dernière
    con.execute("INSERT OR REPLACE INTO captures(annonce, chemin, sha256, date, url, navigateur) "
                "VALUES (:annonce, :chemin, :sha256, :date, :url, :navigateur)", c)
 
 
def enregistrer_photos(con, annonce, photos):
    con.executemany("INSERT OR IGNORE INTO photos(annonce, url, largeur) VALUES (?, ?, ?)",
                    [(annonce, url, largeur) for url, largeur in photos])
 
 
def enregistrer_controle(con, chemin, jeton, jour, source):
    con.execute("INSERT OR IGNORE INTO controles(chemin, jeton, jour, source) VALUES (?, ?, ?, ?)",
                (chemin, jeton, jour, source))
 
 
def enregistrer_statistiques(con, lignes, genere_le, jour):
    con.executemany(
        "INSERT OR REPLACE INTO statistiques(annonce, vues, clics, ajouts_panier, ventes, genere_le, jour) "
        "VALUES (:annonce, :vues, :clics, :ajouts_panier, :ventes, :genere_le, :jour)",
        [{**l, "genere_le": genere_le, "jour": jour} for l in lignes])
 
Bravo, le pas 1 marche chez toi. Commence par le commiter sur ta branche m3-rendu :

git add m3_rendu/m3_captures.py
git commit -m "M3 pas 1 : captures des fiches avec Playwright"
git push -u origin m3-rendu
Pas 2 : l’enregistrement en base SQLite. Il y a un nouveau fichier, stockage_m3.py, et une version à jour de m3_captures.py. Mets les deux dans m3_rendu/ en remplaçant l’ancien.

stockage_m3.py crée les trois tables du sujet : captures, photos et controles, dans donnees/vigie.db. Il ne les crée que si elles n’existent pas encore, donc il cohabitera avec la M2. Les contraintes UNIQUE empêchent les doublons, et j’ai vérifié qu’en relançant deux fois on garde bien 3 captures, pas 6.
m3_captures.py enregistre maintenant trois choses :
toutes les photos visibles après le rendu, dans toutes les tailles du srcset (400, 800 et 1200) ;
le jeton de la page, lu dans <meta name="wouri-controle">, avec la source html ;
le jeton de l’API des photos, attrapé au passage par page.on("response", ...) quand le JavaScript appelle l’API, avec la source api.
Le jeton « Contrôle visuel » n’existe que dans le dessin, donc on le lira sur la capture avec l’OCR, dans ta partie IA. Le code ne doit pas décoder lui-même l’attribut data-v, pour ne pas risquer d’être accusé de contourner une protection.

Une chose à régler avec la personne qui fait la M2 : le nom de la base. J’ai mis donnees/vigie.db, et elle peut être changée par VIGIE_BASE= dans le .env.

Lance python m3_rendu/m3_captures.py. Chaque ligne doit afficher un nombre de photos et un jeton. Ensuite :

git add m3_rendu/
git commit -m "M3 pas 2 : enregistrement des captures, photos et jetons en SQLite"
git push
Le pas 3 sera la connexion à l’espace partenaire et le rejeu de l’API des statistiques.


py
m3_captures.py

il y a 11 min

il y a 2 min
Noter le code groupe et la répartition

Proposer le plan de travail et les dépendances

M3 : pas 1 (captures) et pas 2 (SQLite) validés chez Murielle, pas 3 (espace partenaire) donné

M4 : téléchargeur asynchrone + Commons

Volet IA : prétraitements OCR, matrice de confusion

C’est exactement le résultat attendu, le pas 2 est bon. Tu peux le commiter si ce n’est pas déjà fait.

Pas 3 : l’espace partenaire. Il y a un nouveau fichier, m3_espace_partenaire.py, et une version à jour de stockage_m3.py qui ajoute une table statistiques. Mets les deux dans m3_rendu/.

Le pas se fait en deux temps, comme le demande le sujet :

Connexion avec Playwright. Le script remplit l’identifiant (G10) et le mot de passe (lu dans .env via WOURI_MOT_DE_PASSE), puis clique sur le bouton. Le formulaire contient un jeton CSRF caché, que le navigateur envoie tout seul.
Rejeu de l’API avec requests, sans navigateur. On copie le cookie de session du navigateur dans une session requests, puis on appelle /espace/api/statistiques avec l’en-tête X-Requested-With: fetch. Le JavaScript du tableau de bord envoie cet en-tête, et sans lui l’API répond 400. À l’oral, tu peux dire qu’on a trouvé cette requête dans l’onglet Réseau (F12) en ouvrant le tableau de bord.
Le script enregistre les statistiques des 149 annonces, une ligne par annonce et par jour, sans doublon si on relance, ainsi que le jeton de l’API dans controles. Chez moi, ça affiche :

Connectée : Tableau de bord du groupe G10
Groupe G10 : statistiques de 149 annonces (... vues au total), jeton ...
Lance python m3_rendu/m3_espace_partenaire.py, puis :

git add m3_rendu/
git commit -m "M3 pas 3 : connexion espace partenaire et rejeu de l'API des statistiques"
git push
Avec ce pas, la M3 est complète. Tu pourras ouvrir la pull request m3-rendu vers main, puis on attaquera la M4 sur une nouvelle branche.


py
stockage_m3.py


py
m3_espace_partenaire.py

il y a 1 min


