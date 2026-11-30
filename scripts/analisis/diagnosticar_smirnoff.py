#!/usr/bin/env python3
"""Qué clientes cuenta el tablero en SMIRNOFF_ICE_ALM y qué atributos tienen (rubro, grupo, zona, localidad).

Uso (raíz del repo, venv activo):
    python scripts/analisis/diagnosticar_smirnoff.py 2026-11-23 120 119 100 111
Solo lee. Corte = primer argumento; el resto son vendedores a listar completos (clientes distintos con unidades netas > 0).
Primero imprime, por vendedor, el desglose de sus clientes por rubro y por grupo del cliente.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

s = load_settings()
store = Store(s.data_dir, s.store_format)
corte = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 23)
listar = [a for a in sys.argv[2:]]
ini, fin = TB.bimestre_de(f"{corte:%Y-%m}")
ventas = TB.cargar_ventas_rango(store, ini, fin)
dim_art, dim_cli, dim_vend = (store.read_table(t) for t in ("dim_articulo", "dim_cliente", "dim_vendedor"))
_, cfg_cf, lineas = CS.tablas_vigentes("club_faro", ini, store.read_table("obj_club_faro"), store.read_table("cfg_club_faro_articulo"))
c = TB.club_faro_compras(ventas, dim_art, dim_cli, cfg_cf, ini, corte, lineas)
c = c[c["linea"] == "SMIRNOFF_ICE_ALM"].drop_duplicates(["vendedor_id", "cliente_id"]).copy()
dc = dim_cli.drop_duplicates("cliente_id").assign(cliente_id=lambda d: d["cliente_id"].astype(str)).set_index("cliente_id")
c["cliente_id"] = c["cliente_id"].astype(str)
for col in ("nombre", "rubro_cod", "rubro", "grupo_cod", "grupo", "zona", "localidad"):
    c[col] = c["cliente_id"].map(dc[col]) if col in dc.columns else ""
nom = dim_vend.drop_duplicates("vendedor_id").assign(i=lambda d: d["vendedor_id"].astype(str)).set_index("i")["nombre"].to_dict()
print(f"Corte {corte} · clientes distintos con compra de la línea: {len(c)}\n")
print("== Por rubro (todos los vendedores) ==")
print(c.groupby(["rubro_cod", "rubro"], dropna=False).size().rename("clientes").sort_values(ascending=False).to_string(), "\n")
print("== Por grupo del cliente (todos los vendedores) ==")
print(c.groupby(["grupo_cod", "grupo"], dropna=False).size().rename("clientes").sort_values(ascending=False).to_string(), "\n")
for vid in listar:
    g = c[c["vendedor_id"].astype(str) == vid].sort_values(["rubro_cod", "cliente_id"])
    print(f"\n=== Vendedor {vid} {str(nom.get(vid, '')).title()} · {len(g)} clientes ===")
    print(g[["cliente_id", "nombre", "rubro_cod", "rubro", "grupo", "zona", "localidad"]].to_string(index=False))
