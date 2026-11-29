import pytest

from mission1 import ErreurConfig, lire_config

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