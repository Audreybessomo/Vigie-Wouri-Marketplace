"""Réglages Scrapy de la mission 2 : les règles de collecte viennent du module commun (m1_collecte/mission1.py)."""
from m1_collecte import mission1

BOT_NAME = "vigie"
SPIDER_MODULES = ["m2_collecte.araignee"]

try:
    USER_AGENT = mission1.user_agent_wouri(mission1.charger_config())  # VigieWouri/1.0 (+CODE_GROUPE; courriel)
except mission1.ErreurConfig:
    USER_AGENT = "VigieWouri/1.0"  # l'araignée s'arrête au démarrage avec un message clair (voir araignee.py)

ROBOTSTXT_OBEY = True                       # robots.txt lu avant la première requête, adresses interdites refusées
DOWNLOAD_DELAY = mission1.DELAI_PAR_DEFAUT  # Crawl-delay: 1 du robots.txt du site
DOWNLOAD_DELAY_JITTER = 0                   # délai fixe de 1 s, sans variation aléatoire
CONCURRENT_REQUESTS = 1                     # une seule requête à la fois vers le site
CONCURRENT_REQUESTS_PER_DOMAIN = 1
AUTOTHROTTLE_ENABLED = False
COOKIES_ENABLED = False                     # pages publiques seulement

# 429 et 503 : gérés par RetryAfterMiddleware (Retry-After, 5 s au moins sans lui), pas par Scrapy
RETRY_HTTP_CODES = [500, 502, 504, 522, 524, 408]
DOWNLOADER_MIDDLEWARES = {
    "m2_collecte.intermediaires.RetryAfterMiddleware": 560,
    "m2_collecte.intermediaires.JournalRequetesMiddleware": 950,  # au plus près du réseau : chaque requête
}
ITEM_PIPELINES = {
    "m2_collecte.pipelines.ValidationPipeline": 100,
    "m2_collecte.pipelines.SQLitePipeline": 200,
}
LOG_LEVEL = "INFO"
TELNETCONSOLE_ENABLED = False
