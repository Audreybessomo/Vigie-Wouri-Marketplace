"""Middlewares Scrapy de la mission 2 : Scrapy applique les règles du module commun de la mission 1."""
import logging
import os

from twisted.internet import reactor

from m1_collecte import mission1

log = logging.getLogger("vigie.m2")
ESSAIS = 4


class JournalRequetesMiddleware:
    """Chaque requête de Scrapy est enregistrée dans la table requetes (mission1.enregistrer_requete)."""

    def __init__(self, con=None):
        self.con = con if con is not None else mission1.ouvrir_bd(os.environ.get("VIGIE_BASE", mission1.CHEMIN_BD))

    def process_response(self, request, response):
        duree_ms = int(request.meta.get("download_latency", 0) * 1000)
        mission1.enregistrer_requete(self.con, "wouri", response.url, response.status, len(response.body), duree_ms)
        return response

    def process_exception(self, request, exception):
        mission1.enregistrer_requete(self.con, "wouri", request.url, None, None, 0)


class RetryAfterMiddleware:
    """Après un 429 ou un 503 : plus aucune requête pendant la durée de Retry-After (mission1.delai_retry_after :
    5 s au moins s'il manque, puis de plus en plus à chaque essai), puis la même requête est réessayée."""

    def __init__(self, crawler):
        self.crawler = crawler

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler)

    def process_response(self, request, response):
        if response.status not in mission1.STATUTS_A_RETARDER:
            return response
        essai = request.meta.get("essai_refus", 0) + 1
        if essai >= ESSAIS:
            log.error("abandon après %d refus (%d) : %s", essai, response.status, request.url)
            return response
        valeur = response.headers.get("Retry-After")
        attente = (mission1.delai_retry_after(valeur.decode()) if valeur
                   else mission1.ATTENTE_PAR_DEFAUT * 2 ** (essai - 1))
        log.warning("%d reçu sur %s : pause de %.0f s", response.status, request.url, attente)
        self.crawler.engine.pause()
        reactor.callLater(attente, self.crawler.engine.unpause)
        nouvelle = request.replace(dont_filter=True)
        nouvelle.meta["essai_refus"] = essai
        return nouvelle
