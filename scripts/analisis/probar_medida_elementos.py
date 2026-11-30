#!/usr/bin/env python3
"""¿Qué mide el renglón "ELEMENTOS BLANCOS SALTA" del avance oficial? Prueba clientes, unidades, cajas, comprobantes, etc.

Uso (raíz del repo, venv activo):  python scripts/analisis/probar_medida_elementos.py [corte ...]   (por defecto 21/11 y 27/11)
Solo lee. Para cada vendedor muestra el oficial y varias medidas de los artículos blancos de Elementos.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import negocio as N  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

OFICIAL = {"120": 5, "101": 3, "105": 16, "119": 18, "117": 11, "100": 10, "107": 23, "115": 3, "110": 11, "102": 7,
           "114": 5, "103": 18, "111": 0}
BLANCOS = ("1019", "1021", "1025", "1026", "2049")
TINTOS = ("1018", "1022", "1023", "1589", "3210", "2019")
s = load_settings()
store = Store(s.data_dir, s.store_format)
ini = date(2026, 11, 1)
cortes = [date.fromisoformat(a) for a in sys.argv[1:]] or [date(2026, 11, 21), date(2026, 11, 27)]
ventas = TB.cargar_ventas_rango(store, ini, max(cortes))
dim_art = store.read_table("dim_articulo")
v = T.ventas_para_objetivos(ventas, dim_art)
v["articulo_id"] = v["articulo_id"].astype(str).replace(N.CLUB_FARO_ARTICULO_EQUIVALENTE)
v["vendedor_id"], v["cliente_id"], v["es_nc"] = v["vendedor_id"].astype(str), v["cliente_id"].astype(str), v["es_nc"].astype(bool)
upb = dim_art.drop_duplicates("articulo_id").assign(a=lambda d: d["articulo_id"].astype(str)).set_index("a").get("unidades_por_bulto")
for nombre, arts in (("BLANCOS", BLANCOS), ("BLANCOS + TINTOS (todo Elementos)", BLANCOS + TINTOS)):
    for corte in cortes:
        d = v[v["articulo_id"].isin(arts) & (pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte))].copy()
        d["bultos"] = d["unidades"] / pd.to_numeric(d["articulo_id"].map(upb), errors="coerce").fillna(1).clip(lower=1)
        print(f"\n=== {nombre} · corte {corte} ===")
        print(f"{'vend':5}{'oficial':>8}{'clientes':>9}{'unidades':>9}{'bultos':>8}{'compr.':>7}{'cli×art':>8}{'cli×día':>8}{'clientes≥3u':>12}")
        for vid, of in OFICIAL.items():
            g = d[d["vendedor_id"] == vid]
            comp = g[~g["es_nc"] & (g["unidades"] > 0)]
            neto = g.groupby("cliente_id")["unidades"].sum()
            print(f"{vid:5}{of:8d}{comp['cliente_id'].nunique():9d}{g['unidades'].sum():9.0f}{g['bultos'].sum():8.0f}"
                  f"{comp['comprobante_id'].nunique() if 'comprobante_id' in comp else len(comp):7d}"
                  f"{len(comp[['cliente_id', 'articulo_id']].drop_duplicates()):8d}"
                  f"{len(comp.assign(_d=pd.to_datetime(comp['fecha']).dt.date)[['cliente_id', '_d']].drop_duplicates()):8d}"
                  f"{int((neto >= 3).sum()):12d}")

# --- Atribución por CARTERA del cliente (vendedor predeterminado en SIGMA) en vez del vendedor que facturó
dim_cli = store.read_table("dim_cliente")
cart = dim_cli.drop_duplicates("cliente_id").assign(c=lambda d: d["cliente_id"].astype(str)).set_index("c")["vendedor_predeterminado_id"]
for nombre, arts in (("BLANCOS", BLANCOS), ("TODO Elementos", BLANCOS + TINTOS)):
    for corte in cortes:
        d = v[v["articulo_id"].isin(arts) & (pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte))].copy()
        d["cartera"] = d["cliente_id"].map(cart).astype(str)
        print(f"\n=== POR CARTERA DEL CLIENTE · {nombre} · corte {corte} (clientes con unidades netas > 0 / quién les facturó) ===")
        print(f"{'vend':5}{'oficial':>8}{'clientes_cartera':>17}{'(facturó otro)':>16}")
        for vid, of in OFICIAL.items():
            g = d[d["cartera"] == vid]
            neto = g.groupby("cliente_id")["unidades"].sum()
            ok = set(neto[neto > 0].index)
            otros = {c for c in ok if not ((g["cliente_id"] == c) & (g["vendedor_id"] == vid) & ~g["es_nc"]).any()}
            print(f"{vid:5}{of:8d}{len(ok):17d}{len(otros):16d}")
