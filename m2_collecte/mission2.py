"""Mission 2 : collecte des annonces, partenaires et photos.

Cette première partie ne fait que LIRE des pages HTML déjà téléchargées.
"""
import json
import re
from datetime import date
from typing import Literal

from parsel import Selector
from pydantic import BaseModel, Field


# ---------------------------------------------------------------
# 1. Modèles de validation (Pydantic)
# ---------------------------------------------------------------
class Annonce(BaseModel):
    id: str = Field(pattern=r"^A\d{4}$")
    titre: str = Field(min_length=1)
    auteur: str = Field(min_length=1)
    isbn: str = Field(pattern=r"^\d{13}$")
    prix: int = Field(gt=0)
    etat: Literal["neuf", "bon état", "usé"]
    partenaire: str = Field(min_length=1)  # identifiant dans l'adresse
    publiee_le: date
    url: str
    jeton: str = Field(min_length=1)
    date_collecte: str


class Partenaire(BaseModel):
    id: str = Field(pattern=r"^P\d+$")
    nom: str = Field(min_length=1)
    adresse: str = Field(min_length=1)
    depuis: date
    nb_annonces: int = Field(ge=0)
    url: str
    jeton: str = Field(min_length=1)
    date_collecte: str


# ---------------------------------------------------------------
# 2. Lecture des pages
# ---------------------------------------------------------------
def _jeton(sel: Selector):
    return sel.css('meta[name="wouri-controle"]::attr(content)').get()


def lire_srcset(srcset: str) -> list:
    """'a.jpg 400w, b.jpg 800w' -> [('a.jpg', 400), ('b.jpg', 800)]"""
    return [(u, int(w)) for u, w in re.findall(r"(\S+)\s+(\d+)w", srcset or "")]


def _photos(sel: Selector, css_img: str) -> list:
    """Toutes les photos (toutes tailles) trouvées avec ce sélecteur, sans doublon."""
    vues = {}
    for img in sel.css(css_img):
        for url, largeur in lire_srcset(img.attrib.get("srcset", "")):
            vues[url] = largeur
        src = img.attrib.get("src")
        if src and src not in vues:
            vues[src] = None  # taille inconnue
    return list(vues.items())


def lire_liste(html: str) -> dict:
    sel = Selector(text=html)
    return {
        "jeton": _jeton(sel),
        "annonces": [
            {"id": c.attrib.get("data-id"),
             "url": c.css("h2 a::attr(href)").get()}
            for c in sel.css("li.carte")
        ],
        "suivante": sel.css('nav.pagination a[rel="next"]::attr(href)').get(),
    }


def lire_fiche(html: str, url: str, jour: str) -> dict:
    """Retourne {'annonce': dict à valider, 'photos': [(url, largeur), ...]}."""
    sel = Selector(text=html)
    ld = json.loads(sel.css('script[type="application/ld+json"]::text').get() or "{}")
    offre = ld.get("offers", {})
    lien = sel.css("p.vendeur a::attr(href)").get() or ""
    return {
        "annonce": {
            "id": sel.css("article.annonce::attr(data-id)").get(),
            "titre": ld.get("name"),
            "auteur": sel.css("p.auteur::text").get(),
            "isbn": ld.get("isbn"),
            "prix": offre.get("price"),
            "etat": offre.get("itemCondition"),
            "partenaire": lien.rstrip("/").rsplit("/", 1)[-1],
            "publiee_le": sel.xpath(
                '//th[normalize-space()="Publiée le"]/following-sibling::td/text()'
            ).get(),
            "url": url,
            "jeton": _jeton(sel),
            "date_collecte": jour,
        },
        "photos": _photos(sel, "article.annonce img"),
    }


def lire_partenaire(html: str, url: str, jour: str) -> dict:
    sel = Selector(text=html)
    texte_nb = sel.css("p.nb-annonces::text").get() or ""
    m = re.search(r"\d+", texte_nb)
    depuis = (sel.css("p.depuis::text").get() or "").strip()
    m_date = re.search(r"\d{4}-\d{2}-\d{2}", depuis)
    return {
        "partenaire": {
            "id": sel.css("section.partenaire::attr(data-id)").get(),
            "nom": sel.css("section.partenaire h1::text").get(),
            "adresse": sel.css("p.adresse::text").get(),
            "depuis": m_date.group(0) if m_date else None,
            "nb_annonces": int(m.group(0)) if m else None,
            "url": url,
            "jeton": _jeton(sel),
            "date_collecte": jour,
        },
        "photos": _photos(sel, ".photos-ville img"),
    }