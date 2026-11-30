"""Mission 6 : rapport d'une exécution de la Vigie (Markdown), pour la modération et la DSI.

Le rapport présente :
  - le nombre d'annonces, d'images et de captures traitées ;
  - les annonces signalées (prix lu différent du prix saisi, photo reprise d'une autre annonce), avec
    une miniature de leur capture ;
  - les photos qui contiennent une position GPS ;
  - les images de Wikimedia Commons retenues, avec leur mention de crédit ;
  - les erreurs de l'exécution (étapes en échec ou absentes, lignes en double dans la base).
Chaque section lit une table de la base commune. Si une mission n'a pas encore rempli sa table, la
section l'indique au lieu de faire échouer le rapport.
"""
import sqlite3
import sys
from datetime import date, datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from volet_cyber.photos_gps import photos_gps  # noqa: E402

DOSSIER_RAPPORTS = RACINE / "rapports"
LARGEUR_MINIATURE = 320

# Clés qui doivent rester uniques : une seconde exécution le même jour ne doit pas créer de doublon
CLES_UNIQUES = {
    "annonces": "id, date_collecte", "captures": "chemin", "photos": "annonce, url", "images": "url",
    "controles": "chemin, jour, source", "verifications": "annonce, date", "signalements": "annonce, type, date",
    "commons": "fichier",
}


def lignes(con, sql, parametres=()):
    """Résultat de la requête, ou None si la table n'existe pas encore (mission pas encore exécutée)."""
    try:
        return con.execute(sql, parametres).fetchall()
    except sqlite3.OperationalError:
        return None


def nombre(con, sql, parametres=()):
    resultat = lignes(con, sql, parametres)
    return resultat[0][0] if resultat else None


def miniature(capture, dossier):
    """Une miniature de la capture, dans le dossier du rapport (les captures, elles, ne sont pas versionnées)."""
    from PIL import Image
    source = Path(capture) if Path(capture).is_absolute() else RACINE / capture
    if not source.exists():
        return None
    cible = dossier / "miniatures" / f"{source.stem}.png"
    cible.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        image.thumbnail((LARGEUR_MINIATURE, LARGEUR_MINIATURE * 2))
        image.save(cible)
    return cible.relative_to(dossier).as_posix()


def doublons(con):
    """[(table, nombre de lignes en trop)] pour les tables dont la clé n'est plus unique."""
    trouves = []
    for table, cle in CLES_UNIQUES.items():
        expression = " || '|' || ".join(f"COALESCE({colonne}, '')" for colonne in cle.split(", "))
        en_trop = nombre(con, f"SELECT COUNT(*) - COUNT(DISTINCT {expression}) FROM {table}")
        if en_trop:
            trouves.append((table, en_trop))
    return trouves


def affiche(valeur):
    return "non disponible" if valeur is None else str(valeur)


def produire(con, jour=None, execution=None, etapes=(), dossier=DOSSIER_RAPPORTS):
    """Écrit rapports/rapport_AAAA-MM-JJ.md et renvoie son chemin. etapes : [(nom, statut, durée, message)]."""
    jour = jour or date.today().isoformat()
    dossier.mkdir(parents=True, exist_ok=True)
    md = [f"# Rapport de la Vigie Wouri Marketplace : {jour}", ""]
    if execution:
        md += [f"*Exécution {execution}.*", ""]

    # 1. Volumes traités
    statuts_images = dict(lignes(con, "SELECT statut, COUNT(*) FROM images WHERE annonce IS NOT NULL "
                                      "GROUP BY statut") or [])
    verifs = dict(lignes(con, "SELECT statut, COUNT(*) FROM verifications WHERE date = ? GROUP BY statut", (jour,)) or [])
    # Requêtes de cette exécution (table requetes de la mission 1, dates en UTC) : la Vigie reste-t-elle polie ?
    depuis = (datetime.fromisoformat(execution).astimezone(timezone.utc).isoformat(timespec="seconds")
              if execution else jour)
    requetes = dict(lignes(con, "SELECT statut, COUNT(*) FROM requetes WHERE date >= ? GROUP BY statut", (depuis,)) or [])
    economise = nombre(con, "SELECT SUM(octets) FROM images WHERE statut = 'inchangee'") or 0
    md += ["## 1. Volumes traités", "", "| Élément | Nombre |", "|---|---|",
           f"| Annonces collectées | {affiche(nombre(con, 'SELECT COUNT(DISTINCT id) FROM annonces WHERE date_collecte LIKE ?', (jour + '%',)))} |",
           f"| Partenaires | {affiche(nombre(con, 'SELECT COUNT(DISTINCT id) FROM partenaires'))} |",
           f"| Adresses de photos relevées | {affiche(nombre(con, 'SELECT COUNT(*) FROM photos'))} |",
           f"| Images des annonces téléchargées / inchangées (304) / refusées | "
           f"{statuts_images.get('telechargee', 0)} / {statuts_images.get('inchangee', 0)} / "
           f"{statuts_images.get('refusee', 0) + statuts_images.get('erreur', 0)} |",
           f"| Images de Wikimedia Commons retenues | {affiche(nombre(con, 'SELECT COUNT(*) FROM commons'))} |",
           f"| Captures du jour | {affiche(nombre(con, 'SELECT COUNT(*) FROM captures WHERE date LIKE ?', (jour + '%',)))} |",
           f"| Prix lus sur les captures : conformes / écarts / illisibles / sans prix saisi | "
           f"{verifs.get('conforme', 0)} / {verifs.get('ecart', 0)} / {verifs.get('illisible', 0)} / "
           f"{verifs.get('prix_saisi_inconnu', 0)} |",
           f"| Jetons de contrôle enregistrés aujourd'hui | {affiche(nombre(con, 'SELECT COUNT(*) FROM controles WHERE jour = ?', (jour,)))} |",
           f"| Requêtes envoyées par la Vigie : total / réponses 304 / réponses 429 | "
           f"{sum(requetes.values())} / {requetes.get(304, 0)} / {requetes.get(429, 0)} |",
           f"| Volume économisé grâce aux réponses 304 | {economise / 1e6:.2f} Mo |",
           ""]

    # 2. Annonces signalées, avec leur capture
    signalees = lignes(con, "SELECT annonce, type, detail, capture FROM signalements WHERE date = ? "
                            "ORDER BY annonce, type", (jour,))
    md += ["## 2. Annonces signalées", ""]
    if signalees is None:
        md += ["Non disponible : la lecture des captures (mission 5) n'a pas été exécutée.", ""]
    elif not signalees and not verifs:
        md += ["Aucune capture n'a été lue aujourd'hui : rien à vérifier.", ""]
    elif not signalees and not (verifs.get("conforme") or verifs.get("ecart")):
        md += ["Les prix ont été lus sur les captures, mais les prix saisis sont inconnus (la mission 2 n'a pas "
               "rempli la table annonces) : comparaison impossible.", ""]
    elif not signalees:
        md += ["Aucune annonce suspecte aujourd'hui.", ""]
    else:
        md += [f"{len({s[0] for s in signalees})} annonce(s) signalée(s).", "",
               "| Annonce | Motif | Détail | Capture |", "|---|---|---|---|"]
        for annonce, type_, detail, capture in signalees:
            image = miniature(capture, dossier) if capture else None
            md.append(f"| {annonce} | {'prix affiché différent' if type_ == 'prix' else 'photo reprise'} | "
                      f"{detail} | {f'![{annonce}]({image})' if image else '-'} |")
        md.append("")

    # 3. Photos avec une position GPS
    try:
        gps = photos_gps(con)
    except sqlite3.OperationalError:
        gps = None
    md += ["## 3. Photos contenant une position GPS", ""]
    if gps is None:
        md += ["Non disponible : les métadonnées des images (mission 4) n'ont pas été lues.", ""]
    elif not gps:
        md += ["Aucune photo avec une position GPS.", ""]
    else:
        md += [f"{len(gps)} photo(s) révèlent où elles ont été prises : à nettoyer avec "
               "`volet_cyber/nettoyer_metadonnees.py` avant toute republication.", "",
               "| Annonce | Partenaire | Latitude | Longitude | Appareil |", "|---|---|---|---|---|"]
        md += [f"| {p['annonce']} | {p['partenaire'] or '?'} | {p['latitude']:.5f} | {p['longitude']:.5f} | "
               f"{p['appareil'] or '?'} |" for p in gps]
        md.append("")

    # 4. Images de Wikimedia Commons retenues
    commons = lignes(con, "SELECT ville, fichier, licence, credit, page FROM commons ORDER BY ville, fichier")
    md += ["## 4. Images de Wikimedia Commons retenues", ""]
    if commons is None:
        md += ["Non disponible : Wikimedia Commons (mission 4) n'a pas été interrogé.", ""]
    else:
        md += [f"{len(commons)} image(s) sous licence autorisée.", "", "| Ville | Licence | Mention de crédit |", "|---|---|---|"]
        md += [f"| {ville} | {licence} | {credit} |" for ville, fichier, licence, credit, page in commons]
        md.append("")

    # 5. Erreurs de l'exécution
    echecs = [e for e in etapes if e[1] != "reussie"]
    en_double = doublons(con)
    rejets = nombre(con, "SELECT COUNT(*) FROM rejets")
    md += ["## 5. Erreurs de l'exécution", ""]
    if etapes:
        md += ["| Étape | Statut | Durée | Message |", "|---|---|---|---|"]
        md += [f"| {nom} | {statut} | {duree:.0f} s | {message or ''} |" for nom, statut, duree, message in etapes]
        md.append("")
    if not echecs and not en_double and not rejets:
        md += ["Aucune erreur.", ""]
    if en_double:
        md.append("- Doublons dans la base : " + ", ".join(f"{table} ({n})" for table, n in en_double))
    if rejets:
        md.append(f"- Annonces rejetées par la validation (mission 2) : {rejets}")

    fichier = dossier / f"rapport_{jour}.md"
    fichier.write_text("\n".join(md).rstrip() + "\n", encoding="utf-8")
    return fichier
