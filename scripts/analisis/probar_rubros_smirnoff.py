#!/usr/bin/env python3
"""Prueba qué conjunto de rubros reproduce el avance oficial de SMIRNOFF ICE ALM (K+T), por vendedor.

Uso (raíz del repo, venv activo):  python scripts/analisis/probar_rubros_smirnoff.py [corte ...]   (por defecto 23..26/11)
Solo lee. Cuenta clientes distintos con compra de la línea, filtrando por rubro, y lo compara con el oficial (Avance Salta).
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

OFICIAL = {"120": 14, "101": 11, "105": 25, "119": 1, "117": 26, "100": 0, "107": 20, "115": 12, "110": 17,
           "102": 18, "114": 17, "103": 21, "111": 0}
CONJUNTOS = {
    "02+03+12+81 (kiosco, almacén, maxikiosco, maxi almacén)": {"02", "03", "12", "81"},
    "03+12+81 (sin kiosco común)": {"03", "12", "81"},
    "02+03+12 (sin maxi almacén)": {"02", "03", "12"},
    "03+12 (almacén + maxikiosco)": {"03", "12"},
    "02+03+12+81+61 (+ mayorista propio)": {"02", "03", "12", "81", "61"},
    "todo lo que hoy cuenta el tablero": None,
}
s = load_settings()
store = Store(s.data_dir, s.store_format)
cortes = [date.fromisoformat(a) for a in sys.argv[1:]] or [date(2026, 11, d) for d in (23, 24, 25, 26)]
ini, fin = TB.bimestre_de(f"{cortes[0]:%Y-%m}")
ventas = TB.cargar_ventas_rango(store, ini, fin)
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")
_, cfg_cf, lineas = CS.tablas_vigentes("club_faro", ini, store.read_table("obj_club_faro"), store.read_table("cfg_club_faro_articulo"))
rub = dim_cli.drop_duplicates("cliente_id").assign(cliente_id=lambda d: d["cliente_id"].astype(str)).set_index("cliente_id")["rubro_cod"]
art_cf = cfg_cf[cfg_cf["incluir"].astype(bool)][["articulo_id", "linea"]].rename(columns={"linea": "linea_cf"}).assign(
    articulo_id=lambda d: d["articulo_id"].astype("string"))
base = T.ventas_para_objetivos(ventas, dim_art)
base = base.assign(articulo_id=base["articulo_id"].astype("string"), vendedor_id=base["vendedor_id"].astype(str),
                   cliente_id=base["cliente_id"].astype(str)).merge(art_cf, on="articulo_id", how="inner")
base = base[base["linea_cf"] == "SMIRNOFF_ICE_ALM"]
base["rubro"] = base["cliente_id"].map(rub)
base["es_nc"] = base["es_nc"].astype(bool)


def clientes(corte, conj, neto):
    d = base[pd.to_datetime(base["fecha"]) <= pd.Timestamp(corte)]
    if conj is not None:
        d = d[d["rubro"].isin(conj)]
    g = d.assign(_c=~d["es_nc"] & (d["unidades"] > 0)).groupby(["vendedor_id", "cliente_id"]).agg(n=("unidades", "sum"), c=("_c", "any"))
    g = g[g["c"] & ((g["n"] > 0) if neto else True)].reset_index()
    return g.groupby("vendedor_id")["cliente_id"].nunique()


for corte in cortes:
    print(f"\n######## CORTE {corte}   (|dif| total · exactas de 11 · sin contar 100 y 111 que el oficial muestra en 0)")
    for nombre, conj in CONJUNTOS.items():
        for neto in (False, True):
            n = clientes(corte, conj, neto)
            dif = {v: int(n.get(v, 0)) - o for v, o in OFICIAL.items()}
            tot = sum(abs(x) for v, x in dif.items() if v not in ("100", "111"))
            ex = sum(x == 0 for v, x in dif.items() if v not in ("100", "111"))
            print(f"  {nombre:56} {'NETAS' if neto else 'brutas'} |dif|={tot:3d}  exactas={ex:2d}/11")
            if len(cortes) == 1 and neto:
                print("      " + " ".join(f"{v}:{int(n.get(v, 0))}/{o}" for v, o in OFICIAL.items()))
