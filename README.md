# Vigie Wouri Marketplace

TP de groupe du cours « Scraping de données », Master 1, KEYCE 2026-2027.

La Vigie collecte chaque jour les annonces de Wouri Marketplace et leurs images, capture les pages telles
que l'acheteur les voit, lit le prix affiché sur ces captures, le compare au prix saisi, et produit un
rapport pour la modération et la DSI.

## Installation

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    playwright install chromium
    brew install tesseract          # OCR de la mission 5 (Linux : apt install tesseract-ocr)
    cp .env.example .env            # puis remplir .env : code du groupe, mot de passe, courriel

Le fichier `.env` n'est jamais versionné : il contient le mot de passe de l'espace partenaire et
l'adresse de contact envoyée dans le User-Agent.

## Lancer le site

Dans le dossier du site (hors dépôt) : `groupe.env` contient `WOURI_GROUPE=<code du groupe>`, puis

    pip install aiohttp pillow
    python serveur.py               # http://127.0.0.1:8000

## Lancer la Vigie : une seule commande

    python vigie.py                 # exécution complète, puis le rapport
    python vigie.py --vider         # repartir d'une base vide (nouveau code de groupe)
    python vigie.py --sans commons  # sauter une étape (option répétable)

| Ordre | Étape | Programme |
|---|---|---|
| 1 | Mission 2 : annonces, partenaires, photos | `scrapy crawl annonces` |
| 2 | Mission 3 : captures des fiches | `m3_rendu/m3_captures.py --toutes` |
| 3 | Mission 3 : API du tableau de bord | `m3_rendu/m3_espace_partenaire.py` |
| 4 | Mission 4 : photos des annonces | `m4_telechargement/telechargeur.py --toutes` |
| 5 | Mission 4 : Wikimedia Commons | `m4_telechargement/commons.py` |
| 6 | Mission 4 : empreintes et EXIF (photos des annonces et de Commons) | `m4_telechargement/analyse_images.py` |
| 7 | Mission 5 : lecture des captures | `m5_lecture/verifier.py` |
| 8 | Volet cyber : journaux du serveur | `volet_cyber/telecharger_journaux.py` |
| 9 | Mission 6 : rapport | `m6_production/rapport.py` (appelé par `vigie.py`) |

Chaque étape tourne dans un processus à part : une étape en échec, ou pas encore écrite, est notée dans le
journal `donnees/vigie.log` et dans la table `executions`, et n'interrompt pas les suivantes. Le code de
sortie vaut 1 si une étape a échoué (pour l'alerte du volet ASI).

Le rapport est écrit dans `rapports/rapport_AAAA-MM-JJ.md`, avec les miniatures des captures signalées
dans `rapports/miniatures/`.

## Base de données

Toutes les étapes écrivent dans `donnees/vigie.db` (ou le chemin de la variable `VIGIE_BASE`).
Les clés des tables (date de collecte, chemin, adresse…) empêchent les doublons quand on relance la Vigie
le même jour ; le rapport signale toute table où des lignes seraient en double.

## Analyses

| Commande | Résultat |
|---|---|
| `python m5_lecture/taux_reference.py` | taux de prix bien lus sur l'échantillon `m5_lecture/reference.csv` |
| `python m5_lecture/taux_reference.py --pretraitement binarise` | même mesure avec un autre prétraitement (volet IA) |
| `python volet_ia/comparaison_pretraitements.py` | volet IA : taux de prix bien lus pour chaque prétraitement ; le meilleur est enregistré dans `volet_ia/pretraitement_retenu.json` et utilisé par la Vigie |
| `python volet_ia/matrice_confusion.py` | volet IA : matrice de confusion, précision et rappel de la détection des annonces suspectes |
| `python volet_cyber/robot_14_novembre.py` | robot du 14 novembre : IP, User-Agent, débit, images, adresses interdites |
| `python volet_cyber/detection.py` | règle de détection appliquée au journal, et faux positifs pour plusieurs seuils |
| `python volet_cyber/photos_gps.py` | photos qui contiennent une position GPS (et `donnees/photos_gps.csv`) |
| `python volet_cyber/nettoyer_metadonnees.py entree.jpg sortie.jpg` | retire toutes les métadonnées d'une image |
## Volet ASI (exploitation)

| Commande | Résultat |
|---|---|
| `python -m volet_asi.mesures` | durée de chaque étape et volume échangé, par exécution |
| `python -m volet_asi.inventaire` | nombre et taille des fichiers produits |
| `python -m volet_asi.economie_304` | après une seconde exécution : réponses 304 et octets économisés |
| `python -m volet_asi.purge [--appliquer]` | captures de plus de 30 jours et images des annonces retirées |
| `python -m volet_asi.sauvegarde` | sauvegarde de la base dans `sauvegardes/` (14 gardées) |
| `python -m volet_asi.alerte --echecs` | alerte si une étape de la dernière exécution a échoué |
| `python -m volet_asi.rotation` | rotation des journaux : une archive compressée par semaine, 8 gardées |
| `bash volet_asi/deploy/installer_cron.sh [--installer] [--heure HH:MM] [--retirer]` | tâches cron de la Vigie pour ce dépôt (macOS ou Linux) |

Planification : `volet_asi/deploy/`. Sur macOS (la machine de la soutenance), `installer_cron.sh` installe les
tâches cron ; `run_vigie.sh` remplace `flock` par un verrou `mkdir` et `logrotate` par `volet_asi/rotation.py`,
qui n'existent pas sur macOS. Il faut donner à cron l'« Accès complet au disque » (Réglages Système >
Confidentialité et sécurité), sinon il ne peut pas ouvrir un dépôt rangé dans Documents. Sous Linux, les
timers systemd et `logrotate-vigie` restent utilisables.
Les alertes se règlent dans `.env` (voir `.env.example`) : webhook, courriel, ou notification à l'écran sur
macOS (`ALERTE_NOTIFICATION=1`).

## Tests

    python -m pytest

Les tests s'exécutent sans le site, à partir de pages, de captures, d'images et d'un extrait de journal
enregistrés dans `tests/fixtures/`.

## Règles de collecte

- User-Agent `VigieWouri/1.0 (+CODE_GROUPE; courriel)` vers le site, et un User-Agent avec contact vers Commons ;
- robots.txt lu avant la première requête, adresses interdites refusées (dont `/images/originaux/`), Crawl-delay ;
- au plus trois requêtes simultanées vers Commons ; Retry-After respecté, cinq secondes au moins sans lui ;
- collecte uniquement par HTTP ou par un navigateur piloté : la Vigie ne lit ni n'importe aucun fichier du site.
