"""Mission 2 : l'araignée Scrapy parcourt la place de marché en suivant la pagination, puis les fiches des
annonces et les pages partenaires. La lecture de chaque page est faite par m2_collecte/mission2.py.

Lancement (depuis la racine du dépôt, le site doit tourner) : scrapy crawl annonces
"""
from datetime import date
from urllib.parse import urlparse

import scrapy

from m1_collecte import mission1
from m2_collecte.mission2 import lire_fiche, lire_liste, lire_partenaire


def chemin(url):
    adresse = urlparse(url)
    return adresse.path + (f"?{adresse.query}" if adresse.query else "")


def controle(response, jeton):
    """Le jeton de contrôle de la page, pour la table controles(chemin, jeton, jour, source)."""
    return {"_type": "controle", "chemin": chemin(response.url), "jeton": jeton, "source": "html"} if jeton else None


class AnnoncesSpider(scrapy.Spider):
    name = "annonces"

    async def start(self):
        cfg = mission1.charger_config()  # ErreurConfig si le .env est incomplet : on s'arrête tout de suite
        yield scrapy.Request(cfg.url + "/annonces/", callback=self.parse_liste)
        yield scrapy.Request(cfg.url + "/partenaires/", callback=self.parse_partenaires)

    @staticmethod
    def jour():
        return date.today().isoformat()

    def parse_liste(self, response):
        """Une page de la place de marché : chaque fiche à visiter, puis la page suivante."""
        page = lire_liste(response.text)
        if jeton := controle(response, page["jeton"]):
            yield jeton
        for carte in page["annonces"]:
            if carte["url"]:
                yield response.follow(carte["url"], callback=self.parse_fiche)
        if page["suivante"]:
            yield response.follow(page["suivante"], callback=self.parse_liste)

    def parse_fiche(self, response):
        fiche = lire_fiche(response.text, chemin(response.url), self.jour())
        annonce = fiche["annonce"]
        if jeton := controle(response, annonce["jeton"]):
            yield jeton
        yield {"_type": "annonce", **annonce}
        for url, largeur in fiche["photos"]:
            yield {"_type": "photo", "annonce": annonce["id"], "url": response.urljoin(url), "largeur": largeur}

    def parse_partenaires(self, response):
        if jeton := controle(response, response.css('meta[name="wouri-controle"]::attr(content)').get()):
            yield jeton
        for lien in response.css('main a[href^="/partenaire/"]::attr(href)').getall():
            yield response.follow(lien, callback=self.parse_partenaire)

    def parse_partenaire(self, response):
        page = lire_partenaire(response.text, chemin(response.url), self.jour())
        partenaire = page["partenaire"]
        if jeton := controle(response, partenaire["jeton"]):
            yield jeton
        yield {"_type": "partenaire", **partenaire}
        slug = urlparse(response.url).path.rstrip("/").rsplit("/", 1)[-1]
        for url, largeur in page["photos"]:
            yield {"_type": "photo_partenaire", "partenaire": slug, "url": response.urljoin(url), "largeur": largeur}
