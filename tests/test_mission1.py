import pytest
import asyncio
from mission1 import (
    AdresseInterdite,
    DELAI_PAR_DEFAUT,
    ErreurConfig,
    Robots,
    enregistrer_requete,
    lire_config,
    ouvrir_bd,
    user_agent_commons,
    user_agent_wouri,
    Portier,
    Reponse,
    delai_retry_after,
    ErreurRobots,
    creer_portier_commons,
    creer_portier_wouri,
    MAX_SIMULTANEES,
    creer_limiteur
)

ENV_OK = {
    "WOURI_URL": "http://127.0.0.1:8001/",
    "WOURI_GROUPE": "G10",
    "WOURI_MOT_DE_PASSE": "motdepasse-de-test",
    "VIGIE_COURRIEL": "test@example.org",
}


def test_config_complete():
    cfg = lire_config(ENV_OK)
    assert cfg.groupe == "G10"
    assert cfg.url == "http://127.0.0.1:8001"  # le slash final est retiré


def test_variable_manquante():
    env = {k: v for k, v in ENV_OK.items() if k != "VIGIE_COURRIEL"}
    with pytest.raises(ErreurConfig, match="VIGIE_COURRIEL"):
        lire_config(env)


def test_courriel_invalide():
    env = {**ENV_OK, "VIGIE_COURRIEL": "pas-une-adresse"}
    with pytest.raises(ErreurConfig):
        lire_config(env)

def test_user_agent_wouri():
    cfg = lire_config(ENV_OK)
    assert user_agent_wouri(cfg) == "VigieWouri/1.0 (+G10; test@example.org)"


def test_user_agent_commons_contient_le_contact():
    cfg = lire_config(ENV_OK)
    ua = user_agent_commons(cfg)
    assert ua.startswith("VigieWouri/")
    assert "test@example.org" in ua


def test_user_agents_ascii():
    cfg = lire_config(ENV_OK)
    user_agent_wouri(cfg).encode("ascii")
    user_agent_commons(cfg).encode("ascii")

ROBOTS_TEST = """User-agent: *
Disallow: /interne/
Disallow: /admin
Crawl-delay: 2
"""
UA = "VigieWouri/1.0 (+G10; test@example.org)"


def test_adresse_autorisee():
    r = Robots(ROBOTS_TEST, UA)
    assert r.autorise("http://127.0.0.1:8001/annonces")


def test_adresse_interdite():
    r = Robots(ROBOTS_TEST, UA)
    assert not r.autorise("http://127.0.0.1:8001/interne/stats")
    with pytest.raises(AdresseInterdite):
        r.verifier("http://127.0.0.1:8001/admin")


def test_crawl_delay_lu():
    assert Robots(ROBOTS_TEST, UA).delai() == 2.0


def test_delai_par_defaut():
    assert Robots("User-agent: *\nDisallow:\n", UA).delai() == DELAI_PAR_DEFAUT

def test_table_requetes_creee():
    conn = ouvrir_bd(":memory:")
    colonnes = [r[1] for r in conn.execute("PRAGMA table_info(requetes)")]
    for c in ["source", "url", "statut", "octets", "duree_ms", "date"]:
        assert c in colonnes


def test_enregistrer_requete():
    conn = ouvrir_bd(":memory:")
    enregistrer_requete(conn, "wouri", "http://127.0.0.1:8001/", 200, 1234, 45)
    ligne = conn.execute(
        "SELECT source, url, statut, octets, duree_ms FROM requetes"
    ).fetchone()
    assert ligne == ("wouri", "http://127.0.0.1:8001/", 200, 1234, 45)


def test_requete_sans_reponse():
    conn = ouvrir_bd(":memory:")
    enregistrer_requete(conn, "wouri", "http://127.0.0.1:8001/", None, None, 15000)
    assert conn.execute("SELECT statut FROM requetes").fetchone() == (None,)

URL = "http://127.0.0.1:8001/annonces"


class FauxTemps:
    """Faux chronomètre : dormir() avance l'heure sans attendre vraiment."""

    def __init__(self):
        self.t = 0.0
        self.pauses = []

    def horloge(self):
        return self.t

    def dormir(self, secondes):
        self.pauses.append(secondes)
        self.t += secondes


def rep(statut, entetes=None):
    return Reponse(statut, entetes or {}, b"corps")


def faux_envoyeur(reponses):
    appels = []

    def envoyer(url, headers):
        appels.append((url, headers))
        return reponses.pop(0)

    envoyer.appels = appels
    return envoyer


def construire(reponses, robots=None, delai=None):
    temps = FauxTemps()
    conn = ouvrir_bd(":memory:")
    envoyeur = faux_envoyeur(reponses)
    portier = Portier("wouri", UA, conn, envoyeur, robots=robots, delai=delai,
                      dormir=temps.dormir, horloge=temps.horloge)
    return portier, temps, conn, envoyeur


def test_adresse_interdite_jamais_demandee():
    portier, _, conn, envoyeur = construire([], robots=Robots(ROBOTS_TEST, UA))
    with pytest.raises(AdresseInterdite):
        portier.requete("http://127.0.0.1:8001/admin")
    assert envoyeur.appels == []  # aucune requête envoyée
    assert conn.execute("SELECT COUNT(*) FROM requetes").fetchone() == (0,)


def test_user_agent_envoye():
    portier, _, _, envoyeur = construire([rep(200)], delai=1.0)
    portier.requete(URL)
    assert envoyeur.appels[0][1]["User-Agent"] == UA


def test_requete_journalisee():
    portier, _, conn, _ = construire([rep(200)], delai=1.0)
    portier.requete(URL)
    ligne = conn.execute("SELECT source, url, statut, octets FROM requetes").fetchone()
    assert ligne == ("wouri", URL, 200, 5)


def test_delai_entre_requetes():
    portier, temps, _, _ = construire([rep(200), rep(200)], delai=2.0)
    portier.requete(URL)
    portier.requete(URL)
    assert temps.pauses == [2.0]


@pytest.mark.parametrize("statut", [429, 503])
def test_retry_after_respecte(statut):
    portier, temps, _, _ = construire(
        [rep(statut, {"retry-after": "7"}), rep(200)], delai=1.0
    )
    portier.requete(URL)
    portier.requete(URL)
    assert temps.pauses == [7.0]


@pytest.mark.parametrize("statut", [429, 503])
def test_sans_retry_after_attend_5s(statut):
    portier, temps, _, _ = construire([rep(statut), rep(200)], delai=1.0)
    portier.requete(URL)
    portier.requete(URL)
    assert temps.pauses == [5.0]


def test_retry_after_invalide():
    assert delai_retry_after("3") == 3.0
    assert delai_retry_after(None) == 5.0
    assert delai_retry_after("Wed, 21 Oct 2026 07:28:00 GMT") == 5.0    

ROBOTS_WOURI = """User-agent: *
Disallow: /recherche
Disallow: /images/originaux/
Crawl-delay: 1

User-agent: GPTBot
User-agent: CCBot
Disallow: /
"""
BASE = "http://127.0.0.1:8001"


def test_robots_wouri_adresses():
    r = Robots(ROBOTS_WOURI, UA)
    assert r.autorise(BASE + "/")
    assert r.autorise(BASE + "/images/miniatures/a.jpg")
    assert not r.autorise(BASE + "/recherche?q=livre")
    assert not r.autorise(BASE + "/images/originaux/photo.jpg")


def test_robots_wouri_delai_et_groupes():
    assert Robots(ROBOTS_WOURI, UA).delai() == 1.0
    # Notre User-Agent relève du groupe *, pas du groupe GPTBot/CCBot.
    assert not Robots(ROBOTS_WOURI, "GPTBot/1.0").autorise(BASE + "/")

def construire_wouri(reponse_robots):
    temps = FauxTemps()
    conn = ouvrir_bd(":memory:")
    envoyeur = faux_envoyeur([reponse_robots, rep(200)])
    portier = creer_portier_wouri(lire_config(ENV_OK), conn, envoyeur,
                                  dormir=temps.dormir, horloge=temps.horloge)
    return portier, conn, envoyeur


def test_assemblage_lit_et_applique_le_robots():
    portier, conn, envoyeur = construire_wouri(
        Reponse(200, {}, ROBOTS_WOURI.encode())
    )
    assert envoyeur.appels[0][0] == BASE + "/robots.txt"
    with pytest.raises(AdresseInterdite):
        portier.requete(BASE + "/recherche?q=livre")
    assert len(envoyeur.appels) == 1  # la page interdite n'est pas partie
    portier.requete(BASE + "/")
    assert len(envoyeur.appels) == 2
    assert conn.execute("SELECT COUNT(*) FROM requetes").fetchone() == (2,)


def test_assemblage_robots_absent_aucune_restriction():
    portier, _, _ = construire_wouri(rep(404))
    portier.requete(BASE + "/recherche")  # autorisé : pas de robots.txt


def test_assemblage_robots_illisible_refuse_de_demarrer():
    with pytest.raises(ErreurRobots):
        construire_wouri(rep(500))


def test_portier_commons():
    temps = FauxTemps()
    conn = ouvrir_bd(":memory:")
    envoyeur = faux_envoyeur([rep(200)])
    portier = creer_portier_commons(lire_config(ENV_OK), conn, envoyeur,
                                    dormir=temps.dormir, horloge=temps.horloge)
    portier.requete("https://commons.wikimedia.org/w/api.php")
    ua = envoyeur.appels[0][1]["User-Agent"]
    assert "test@example.org" in ua
    assert conn.execute("SELECT source FROM requetes").fetchone() == ("commons",)

def test_limite_commons_au_plus_trois():
    assert MAX_SIMULTANEES["commons"] <= 3


def test_limiteur_jamais_plus_de_trois_en_meme_temps():
    async def scenario():
        limiteur = creer_limiteur("commons")
        actifs = 0
        pic = 0

        async def tache():
            nonlocal actifs, pic
            async with limiteur:
                actifs += 1
                pic = max(pic, actifs)
                await asyncio.sleep(0.01)
                actifs -= 1

        await asyncio.gather(*(tache() for _ in range(10)))
        return pic

    assert asyncio.run(scenario()) == 3

def test_portier_expose_son_delai():
    portier, _, _, _ = construire([], delai=2.0)
    assert portier.delai == 2.0