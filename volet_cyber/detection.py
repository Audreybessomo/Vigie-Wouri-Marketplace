"""Volet cybersécurité : script de détection, appliqué au journal d'accès.

Règle : une adresse est signalée si elle NE SE COMPORTE PAS COMME UN NAVIGATEUR (aucune feuille de style
ni aucun script chargé, ou plus de 90 % de ses requêtes sans en-tête Referer) ET si, en plus :
  - elle va trop vite : plus de SEUIL_DEBIT requêtes dans une même minute,
  - ou elle demande une adresse interdite par le robots.txt.

Pourquoi deux conditions ? Le débit seul ne suffit pas : le 14 novembre, un visiteur humain qui clique
vite atteint 104 requêtes par minute, parce que son navigateur charge pour chaque page la feuille de style,
les scripts et les photos. À l'inverse, le robot d'indexation (bingbot) ne charge ni style ni script,
mais il va lentement et respecte le robots.txt. Le robot du 14 novembre cumule les deux signes.

Usage : python volet_cyber/detection.py [journal.log] [robots.txt]
"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from volet_cyber.journal import lire_journal, lire_robots, profils  # noqa: E402
from volet_cyber.robot_14_novembre import JOURNAL, ROBOTS, identifier_robot  # noqa: E402

SEUIL_DEBIT = 60            # requêtes par minute
SEUIL_SANS_REFERER = 0.9    # part des requêtes sans Referer
SEUILS_TESTES = (10, 20, 30, 60, 100, 150, 200)


def pas_un_navigateur(profil):
    return profil["ressources"] == 0 or profil["part_sans_referer"] > SEUIL_SANS_REFERER


def raisons(profil, seuil=SEUIL_DEBIT):
    """Les raisons de signaler l'adresse (liste vide : rien à signaler)."""
    if not pas_un_navigateur(profil):
        return []
    trouvees = []
    if profil["max_minute"] > seuil:
        trouvees.append(f"{profil['max_minute']} requêtes en une minute")
    if profil["requetes_interdites"]:
        trouvees.append(f"{profil['adresses_interdites']} adresses interdites par le robots.txt")
    if trouvees:
        trouvees.insert(0, "aucun style ni script chargé" if profil["ressources"] == 0 else "pas de Referer")
    return trouvees


def detecter(profils_ip, seuil=SEUIL_DEBIT):
    return {ip: r for ip, p in profils_ip.items() if (r := raisons(p, seuil))}


def evaluer(profils_ip, robot_ip, seuil=SEUIL_DEBIT):
    """Robot détecté ? Combien de faux positifs (adresses signalées à tort) parmi les autres ?"""
    signalees = detecter(profils_ip, seuil)
    return {"seuil": seuil, "robot_detecte": robot_ip in signalees,
            "faux_positifs": len(set(signalees) - {robot_ip}), "autres_adresses": len(profils_ip) - 1}


if __name__ == "__main__":
    journal, robots = (Path(p) for p in (sys.argv[1:3] or (JOURNAL, ROBOTS)))
    tous = profils(lire_journal(journal)[0], lire_robots(robots))
    robot = identifier_robot(tous)["ip"]
    for ip, liste in detecter(tous).items():
        print(f"SIGNALÉE {ip} : " + ", ".join(liste))
    print("\nSeuil de débit | robot détecté | faux positifs")
    for seuil in SEUILS_TESTES:
        e = evaluer(tous, robot, seuil)
        print(f"{seuil:>14} | {'oui' if e['robot_detecte'] else 'non':>13} | {e['faux_positifs']} sur {e['autres_adresses']}")
