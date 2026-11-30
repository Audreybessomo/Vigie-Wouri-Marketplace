"""Volet cybersécurité : lecture d'un journal d'accès et profil de chaque adresse IP.

Format des lignes (Combined Log Format) :
  IP - - [14/Nov/2026:14:15:14 +0100] "GET /chemin HTTP/1.1" 200 1234 "referer" "user-agent"
Le profil d'une adresse résume son comportement : volume, débit, part d'images, adresses interdites
par le robots.txt, et les signes d'un vrai navigateur (feuilles de style et scripts chargés, Referer).
"""
import re
from collections import Counter, defaultdict
from datetime import datetime
from urllib.robotparser import RobotFileParser

LIGNE = re.compile(r'(?P<ip>\S+) \S+ \S+ \[(?P<quand>[^\]]+)\] "(?P<methode>\S+) (?P<chemin>\S+)[^"]*" '
                   r'(?P<code>\d{3}) (?P<taille>\d+|-) "(?P<referer>[^"]*)" "(?P<ua>[^"]*)"')


def lire_journal(chemin):
    """Les lignes lisibles du journal (dictionnaires), et le nombre de lignes illisibles."""
    lignes, illisibles = [], 0
    with open(chemin, encoding="utf-8") as fichier:
        for brute in fichier:
            trouve = LIGNE.match(brute)
            if not trouve:
                illisibles += 1 if brute.strip() else 0
                continue
            ligne = trouve.groupdict()
            ligne["quand"] = datetime.strptime(ligne["quand"], "%d/%b/%Y:%H:%M:%S %z")
            ligne["code"] = int(ligne["code"])
            lignes.append(ligne)
    return lignes, illisibles


def type_de(chemin):
    """image, ressource (feuille de style, script), api, robots ou page."""
    chemin = chemin.split("?")[0]
    if chemin.startswith("/images/"):
        return "image"
    if chemin.startswith("/static/") or chemin.endswith((".css", ".js", ".ico", ".woff2")):
        return "ressource"
    if "/api/" in chemin:
        return "api"
    if chemin == "/robots.txt":
        return "robots"
    return "page"


def lire_robots(chemin):
    robots = RobotFileParser()
    with open(chemin, encoding="utf-8") as fichier:
        robots.parse(fichier.read().splitlines())
    return robots


def profils(lignes, robots=None):
    """Le comportement de chaque adresse IP du journal."""
    par_ip = defaultdict(list)
    for ligne in lignes:
        par_ip[ligne["ip"]].append(ligne)
    resultat = {}
    for ip, ls in par_ip.items():
        minutes = Counter(l["quand"].replace(second=0) for l in ls)
        pages = Counter(l["quand"].replace(second=0) for l in ls if type_de(l["chemin"]) == "page")
        types = Counter(type_de(l["chemin"]) for l in ls)
        interdites = [l["chemin"] for l in ls if robots and not robots.can_fetch("*", l["chemin"])]
        resultat[ip] = {
            "ip": ip,
            "requetes": len(ls),
            "debut": min(l["quand"] for l in ls),
            "fin": max(l["quand"] for l in ls),
            "max_minute": max(minutes.values()),
            "max_pages_minute": max(pages.values(), default=0),
            "images": types["image"],
            "part_images": types["image"] / len(ls),
            "ressources": types["ressource"],
            "part_sans_referer": sum(l["referer"] in ("", "-") for l in ls) / len(ls),
            "refus_429": sum(l["code"] == 429 for l in ls),
            "requetes_interdites": len(interdites),
            "adresses_interdites": len(set(interdites)),
            "user_agents": Counter(l["ua"] for l in ls),
        }
    return resultat
