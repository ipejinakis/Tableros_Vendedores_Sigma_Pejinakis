#!/usr/bin/env python3
"""¿Desde cuándo y con qué medida el renglón "ELEMENTOS BLANCOS SALTA" del Excel coincide con la base?

Hallazgo previo (detalle del 107): el oficial cuenta octubre, llega hasta el 30/11, no resta NC y mide cajas (botellas ÷ 6).
Prueba varios inicios (1/9, 1/10, 5/10, 1/11) y cortes (26/11, 27/11, 30/11) y varias medidas por vendedor, y las compara con
el Excel (Avance Salta). Uso (raíz del repo, venv activo):  python scripts/analisis/probar_periodo_elementos.py
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

OF = {"120": 5, "101": 3, "105": 16, "119": 18, "117": 11, "100": 10, "107": 23, "115": 3, "110": 11, "102": 7, "114": 5, "103": 18, "111": 0}
BLANCOS = ("1019", "1021", "1025", "1026", "2040")
COMBO_B = "2049"
s = load_settings()
store = Store(s.data_dir, s.store_format)
ventas = TB.cargar_ventas_rango(store, date(2026, 8, 1), date(2026, 12, 31))
dim_art = store.read_table("dim_articulo")
v = T.ventas_para_objetivos(ventas, dim_art)
v = v.assign(articulo_id=v["articulo_id"].astype(str), cliente_id=v["cliente_id"].astype(str), vendedor_id=v["vendedor_id"].astype(str),
             es_nc=v["es_nc"].astype(bool), f=pd.to_datetime(v["fecha"]))
v = v[v["articulo_id"].isin(BLANCOS + (COMBO_B,))]
print(f"Ventas de blancos + combo 2049 desde agosto: {len(v)} líneas · unidades brutas {v[~v['es_nc']]['unidades'].sum():g}\n")
res = []
for ini in (date(2026, 8, 1), date(2026, 9, 1), date(2026, 10, 1), date(2026, 10, 5), date(2026, 11, 1)):
    for fin in (date(2026, 11, 26), date(2026, 11, 27), date(2026, 11, 30)):
        d = v[(v["f"] >= pd.Timestamp(ini)) & (v["f"] <= pd.Timestamp(fin))]
        bruto = d[~d["es_nc"] & (d["unidades"] > 0)]
        medidas = {
            "cajas (u brutas de los 4 blancos ÷6)": bruto[bruto["articulo_id"] != COMBO_B].groupby("vendedor_id")["unidades"].sum() / 6,
            "cajas netas (÷6, NC restan)": d[d["articulo_id"] != COMBO_B].groupby("vendedor_id")["unidades"].sum() / 6,
            "clientes (netos > 0)": d[d["articulo_id"] != COMBO_B].groupby(["vendedor_id", "cliente_id"])["unidades"].sum().pipe(lambda g: g[g > 0]).groupby("vendedor_id").size(),
            "combos 2049 (u)": bruto[bruto["articulo_id"] == COMBO_B].groupby("vendedor_id")["unidades"].sum(),
        }
        for nombre, ser in medidas.items():
            dif = sum(abs(round(float(ser.get(vd, 0)), 2) - o) for vd, o in OF.items())
            ex = sum(abs(float(ser.get(vd, 0)) - o) <= 0.5 for vd, o in OF.items())
            res.append((dif, ex, f"{ini} → {fin}", nombre, ser))
res.sort(key=lambda r: r[0])
print("Mejores combinaciones (|dif| total contra el Excel, vendedores a ±0,5, período, medida):")
for dif, ex, per, nom, _ in res[:8]:
    print(f"  |dif|={dif:7.1f}  ±0,5: {ex:2d}/13   {per}   {nom}")
dif, ex, per, nom, ser = res[0]
print(f"\nDetalle de la mejor ({per} · {nom}): vendedor oficial/nuestro")
print("  " + "  ".join(f"{vd}:{o}/{float(ser.get(vd, 0)):.1f}" for vd, o in OF.items()))
