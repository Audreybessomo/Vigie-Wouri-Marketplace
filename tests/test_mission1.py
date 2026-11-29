import pytest

from mission1 import ErreurConfig, lire_config, user_agent_wouri, user_agent_commons, Robots, AdresseInterdite, DELAI_PAR_DEFAUT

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