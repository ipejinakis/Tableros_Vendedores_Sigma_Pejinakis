"""Ingreso único de gerencia con los tableros de Rentabilidad y Torre de control (repo tableros-pejinakis).

Esos tableros usan `auth_config.yaml` (streamlit-authenticator): usuarios con clave en bcrypt y una cookie JWT (HS256)
escrita para `.pejinakisit.com`. Acá se LEE ese archivo (nunca se escribe) para:
- reconocer esa cookie y dejar pasar como gerente,
- aceptar el usuario y clave de gerencia en el ingreso de Ventas y Stock, y emitir la misma cookie.

Solo entra quien tenga el rol `gerencia`. Vendedores y supervisores siguen con sus usuarios de SIGMA.
Si el archivo no existe o no se puede leer (desarrollo), el ingreso único queda apagado.
El archivo tiene la clave que firma las sesiones: no copiarla a logs, docs ni git.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time
from pathlib import Path

from sigma_conn.auth import ROL_GERENTE

log = logging.getLogger(__name__)
RUTA_POR_DEFECTO = "/opt/tableros-pejinakis/auth_config.yaml"
ROL_GERENCIA = "gerencia"


def leer_config() -> dict | None:
    ruta = Path(os.environ.get("SIGMA_SSO_CONFIG") or RUTA_POR_DEFECTO)
    try:
        if not ruta.exists():
            return None
        import yaml

        conf = yaml.safe_load(ruta.read_text(encoding="utf-8"))
        cookie = conf["cookie"]
        if not (cookie.get("name") and cookie.get("key") and isinstance(conf["credentials"]["usernames"], dict)):
            return None
        return conf
    except Exception as exc:  # noqa: BLE001  (sin permisos o mal formado: se sigue con los usuarios de SIGMA)
        log.warning("Ingreso único apagado: no se pudo leer %s (%s)", ruta, type(exc).__name__)
        return None


def sesion_de(conf: dict, usuario: str | None) -> dict | None:
    """Sesión de gerente para un usuario de auth_config con rol `gerencia`; None para cualquier otro."""
    if not isinstance(usuario, str):
        return None
    d = conf["credentials"]["usernames"].get(usuario)
    if not d or ROL_GERENCIA not in (d.get("roles") or []):
        return None
    nombre = d.get("name") or " ".join(x for x in (d.get("first_name"), d.get("last_name")) if x) or usuario
    return {"usuario": usuario, "rol": ROL_GERENTE, "nombre": nombre, "vendedor_id": None, "supervisor_id": None,
            "debe_cambiar": False, "sso": True}


def autenticar(conf: dict, usuario: str, clave: str) -> dict | None:
    usuario = (usuario or "").strip().lower()
    sesion = sesion_de(conf, usuario)
    if not sesion:
        return None
    try:
        import bcrypt

        guardado = str(conf["credentials"]["usernames"][usuario]["password"])
        return sesion if bcrypt.checkpw(clave.encode(), guardado.encode()) else None
    except (KeyError, ValueError):
        return None


def _b64(dato: bytes) -> str:
    return base64.urlsafe_b64encode(dato).rstrip(b"=").decode()


def _des64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _firma(conf: dict, mensaje: str) -> str:
    return _b64(hmac.new(str(conf["cookie"]["key"]).encode(), mensaje.encode(), hashlib.sha256).digest())


def emitir_token(conf: dict, usuario: str, ahora: float | None = None) -> str:
    """El mismo JWT que escribe streamlit-authenticator: {username, exp_date}."""
    exp = (time.time() if ahora is None else ahora) + float(conf["cookie"]["expiry_days"]) * 86400
    cuerpo = ".".join(_b64(json.dumps(x, separators=(",", ":")).encode())
                      for x in ({"alg": "HS256", "typ": "JWT"}, {"username": usuario, "exp_date": exp}))
    return f"{cuerpo}.{_firma(conf, cuerpo)}"


def validar_token(conf: dict, token: str | None, ahora: float | None = None) -> dict | None:
    """Sesión si la firma es válida, no venció y el usuario sigue teniendo rol `gerencia`."""
    try:
        cabecera, datos, firma = str(token).split(".")
        if not hmac.compare_digest(firma, _firma(conf, f"{cabecera}.{datos}")):
            return None
        if json.loads(_des64(cabecera)).get("alg") != "HS256":
            return None
        d = json.loads(_des64(datos))
        if float(d["exp_date"]) <= (time.time() if ahora is None else ahora):
            return None
        return sesion_de(conf, d["username"])
    except Exception:  # noqa: BLE001  (cualquier token mal formado es inválido)
        return None
