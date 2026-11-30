"""Volet cybersécurité : identifier le robot du 14 novembre 2026 dans le journal d'accès.

Pour le robot : adresse IP et User-Agent, nombre de requêtes, débit maximal par minute, part des requêtes
portant sur des images, et nombre d'adresses interdites par le robots.txt qu'il a demandées.

Usage (depuis la racine du dépôt, après volet_cyber/telecharger_journaux.py) :
    python volet_cyber/robot_14_novembre.py
    python volet_cyber/robot_14_novembre.py chemin/du/journal.log chemin/du/robots.txt
"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from volet_cyber.journal import lire_journal, lire_robots, profils  # noqa: E402

JOURNAL = RACINE / "donnees" / "journaux" / "acces-2026-11-14.log"
ROBOTS = RACINE / "donnees" / "journaux" / "robots.txt"


def identifier_robot(profils_ip):
    """Le robot : l'adresse au plus fort débit (requêtes par minute), puis au plus grand volume."""
    return max(profils_ip.values(), key=lambda p: (p["max_minute"], p["requetes"]))


def analyser(journal=JOURNAL, robots=ROBOTS):
    lignes, illisibles = lire_journal(journal)
    tous = profils(lignes, lire_robots(robots))
    robot = identifier_robot(tous)
    return {
        "lignes": len(lignes), "illisibles": illisibles, "adresses": len(tous),
        "ip": robot["ip"],
        "user_agent": robot["user_agents"].most_common(1)[0][0],
        "debut": robot["debut"], "fin": robot["fin"],
        "requetes": robot["requetes"],
        "debit_max_minute": robot["max_minute"],
        "part_images": robot["part_images"],
        "requetes_interdites": robot["requetes_interdites"],
        "adresses_interdites": robot["adresses_interdites"],
        "refus_429": robot["refus_429"],
        "charge_css_js": robot["ressources"] > 0,
        "part_sans_referer": robot["part_sans_referer"],
        "profils": tous,
    }


def afficher(a):
    print(f"Journal : {a['lignes']} lignes ({a['illisibles']} illisibles), {a['adresses']} adresses IP")
    print(f"Robot : {a['ip']}")
    print(f"  User-Agent : {a['user_agent']}")
    print(f"  période : {a['debut']:%d/%m/%Y %H:%M:%S} -> {a['fin']:%H:%M:%S}")
    print(f"  requêtes : {a['requetes']}")
    print(f"  débit maximal : {a['debit_max_minute']} requêtes par minute")
    print(f"  part des requêtes sur des images : {a['part_images']:.0%}")
    print(f"  adresses interdites par le robots.txt : {a['adresses_interdites']} adresses différentes "
          f"({a['requetes_interdites']} requêtes)")
    print(f"  réponses 429 reçues (et ignorées) : {a['refus_429']}")
    print(f"  comportement : {'charge' if a['charge_css_js'] else 'ne charge aucune'} feuille de style ni script ; "
          f"{a['part_sans_referer']:.0%} des requêtes sans Referer")


if __name__ == "__main__":
    afficher(analyser(*(Path(p) for p in sys.argv[1:3])))
