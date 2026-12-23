import pytest

from sigma_conn import sso

CONF = {"cookie": {"name": "c", "key": "clave-de-prueba-" * 3, "expiry_days": 7},
        "credentials": {"usernames": {"jefa": {"name": "Jefa", "roles": ["gerencia"], "password": "x"},
                                      "super": {"name": "Sup", "roles": ["supervisor"], "password": "x"}}}}


def test_token_valido_solo_para_gerencia():
    s = sso.validar_token(CONF, sso.emitir_token(CONF, "jefa"))
    assert s["rol"] == "gerente" and s["sso"] and s["nombre"] == "Jefa"
    assert sso.validar_token(CONF, sso.emitir_token(CONF, "super")) is None
    assert sso.validar_token(CONF, sso.emitir_token(CONF, "nadie")) is None


def test_token_vencido_alterado_o_de_otra_clave():
    t = sso.emitir_token(CONF, "jefa", ahora=0)
    assert sso.validar_token(CONF, t) is None
    bueno = sso.emitir_token(CONF, "jefa")
    otro = {**CONF, "cookie": {**CONF["cookie"], "key": "otra-clave-" * 4}}
    assert sso.validar_token(otro, bueno) is None
    cab, datos, _ = bueno.split(".")
    for malo in (f"{cab}.{datos}.", f"{cab}.{datos}.abc", "basura", "", None):
        assert sso.validar_token(CONF, malo) is None


def test_clave_bcrypt():
    bcrypt = pytest.importorskip("bcrypt")
    h = bcrypt.hashpw(b"secreta-123", bcrypt.gensalt(4)).decode()
    conf = {**CONF, "credentials": {"usernames": {"jefa": {"roles": ["gerencia"], "password": h}}}}
    assert sso.autenticar(conf, " Jefa ", "secreta-123")["usuario"] == "jefa"
    assert sso.autenticar(conf, "jefa", "otra") is None


def test_sin_archivo_queda_apagado(monkeypatch, tmp_path):
    monkeypatch.setenv("SIGMA_SSO_CONFIG", str(tmp_path / "no-esta.yaml"))
    assert sso.leer_config() is None
