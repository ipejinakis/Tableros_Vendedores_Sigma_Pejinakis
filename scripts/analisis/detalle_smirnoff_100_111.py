#!/usr/bin/env python3
"""Líneas de venta de Smirnoff Ice de los clientes K+T de los vendedores 100 y 111 (el oficial les muestra 0 y el tablero 2-3).

Uso (raíz del repo, venv activo):  python scripts/analisis/detalle_smirnoff_100_111.py [corte]    (por defecto 2026-11-21)
Solo lee. Para cada cliente muestra fecha, vendedor que facturó, origen, comprobante, artículo y unidades (NC marcadas), para ver
si el oficial los atribuye a otro vendedor, a otro origen o a una fecha posterior al corte.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import negocio as N  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

VENDEDORES = ("100", "111")
s = load_settings()
store = Store(s.data_dir, s.store_format)
ini = date(2026, 11, 1)
corte = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 21)
ventas = TB.cargar_ventas_rango(store, ini, date(2026, 11, 30))
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")
_, cfg, lineas = CS.tablas_vigentes("club_faro", ini, store.read_table("obj_club_faro"), store.read_table("cfg_club_faro_articulo"))
arts = set(cfg[(cfg["linea"] == "SMIRNOFF_ICE_ALM") & cfg["incluir"].astype(bool)]["articulo_id"].astype(str))
v = T.ventas_para_objetivos(ventas, dim_art)
v = v.assign(articulo_id=v["articulo_id"].astype(str), cliente_id=v["cliente_id"].astype(str), vendedor_id=v["vendedor_id"].astype(str))
v = v[v["articulo_id"].isin(arts)]
dc = dim_cli.drop_duplicates("cliente_id").assign(c=lambda d: d["cliente_id"].astype(str)).set_index("c")
cart = dc["vendedor_predeterminado_id"]
cl = TB.club_faro_compras(ventas, dim_art, dim_cli, cfg, ini, corte, lineas)
cl = cl[cl["linea"] == "SMIRNOFF_ICE_ALM"].assign(cliente_id=lambda d: d["cliente_id"].astype(str), vendedor_id=lambda d: d["vendedor_id"].astype(str))
print(f"Corte {corte} · artículos de Smirnoff Ice en la línea: {sorted(arts)}\n")
for vid in VENDEDORES:
    clientes = sorted(cl.loc[cl["vendedor_id"] == vid, "cliente_id"].unique())
    print(f"================ Vendedor {vid}: el tablero cuenta {len(clientes)} clientes ================")
    for c in clientes:
        print(f"\n  cliente {c} · {dc['nombre'].get(c, '?')} · rubro {dc['rubro'].get(c, '?')} · zona {dc['zona'].get(c, '?')} · "
              f"cartera (vendedor asignado) = {cart.get(c, '?')}")
        d = v[v["cliente_id"] == c].sort_values("fecha")
        for r in d.itertuples():
            marca = "  <- posterior al corte" if pd.Timestamp(r.fecha) > pd.Timestamp(corte) else ""
            print(f"      {str(r.fecha)[:10]} vend {r.vendedor_id} origen={r.origen} comp={getattr(r, 'comprobante_id', '?')} art {r.articulo_id} "
                  f"u={r.unidades:g} {'NC' if r.es_nc else 'FC'}{marca}")
