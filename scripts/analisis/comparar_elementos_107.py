#!/usr/bin/env python3
"""Elementos del detalle oficial del vendedor 107 (Nieva), cliente por cliente, contra las ventas de la base.

Hallazgo: en el oficial "ELEMENTO BLANCO" no es una cantidad de clientes sino CAJAS EQUIVALENTES (botellas / 6: 0,83 = 5/6,
1,83 = 11/6, 1 = 6/6); el total del vendedor sería la suma. "CANT COMBO ELEMENTO" = combos, "ELEMENTO TINTO" idem blanco.
Este script prueba esa hipótesis con los 48 clientes que muestra el PDF (los primeros de la cartera).

Uso (raíz del repo, venv activo):  python scripts/analisis/comparar_elementos_107.py [corte ...]   (por defecto 27 y 28/11)
Solo lee. Por cliente: oficial (EB, ET, combos) vs lo calculado (unidades netas de blancos/tintos ÷ 6 y unidades del combo).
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

VEND = "107"
# cliente -> (ELEMENTO BLANCO, ELEMENTO TINTO, CANT COMBO ELEMENTO, SMF ICE) del PDF oficial del 107
OF = {"100137": (0, 0, 0, 0), "100253": (0, 1, 0, 0), "100292": (0, 0, 0, 1), "100384": (0, 0, 0, 1), "100447": (0, 0, 0, 0), "100461": (0, 0, 0, 0), "100531": (0, 0, 0, 0), "100564": (0, 0, 0, 0), "100993": (0, 0, 0, 0), "100994": (0, 0, 0, 0), "100995": (1.83, 5, 1, 0), "100999": (0, 0, 0, 0), "101000": (0.83, 1, 1, 0), "101112": (0, 0, 0, 1), "101124": (0, 0, 0, 0), "101128": (0, 0, 0, 0), "101129": (0, 0, 0, 0), "101131": (0.83, 1, 1, 1), "101261": (1, 1, 0, 0), "101327": (0, 1, 0, 0), "101388": (0, 0, 0, 0), "101434": (0, 0, 0, 0), "101615": (0, 0, 0, 0), "102191": (0, 0, 0, 0), "102197": (0, 0, 0, 0), "102207": (0, 0, 0, 0), "102227": (0, 0, 0, 0), "102257": (0, 0, 0, 0), "102424": (0.83, 0, 1, 0), "102483": (0.83, 0.5, 1, 1), "102527": (0, 0, 0, 0), "102550": (2, 0, 0, 0), "102620": (0, 0, 0, 0), "102719": (0, 0, 0, 0), "102725": (0, 0, 0, 0), "102768": (0, 1, 0, 0), "102871": (0, 0, 0, 0), "102959": (0, 0, 0, 0), "103081": (0, 0, 0, 0), "103177": (0.83, 0, 1, 0), "103192": (0, 0, 0, 0), "103222": (0, 1, 0, 0), "103269": (0, 0, 0, 0), "103277": (0, 0, 0, 0), "103371": (0, 0, 0, 0), "103390": (0, 0, 0, 0), "103799": (0, 0, 0, 0), "105408": (0, 0, 0, 0)}
BLANCOS = ("1019", "1021", "1025", "1026", "2040")      # 2040 = 1026
TINTOS = ("1018", "1022", "1023", "1589", "3210")
COMBO_B, COMBO_T = "2049", "2019"

s = load_settings()
store = Store(s.data_dir, s.store_format)
ini = date(2026, 11, 1)
cortes = [date.fromisoformat(a) for a in sys.argv[1:]] or [date(2026, 11, 27), date(2026, 11, 28)]
ventas = TB.cargar_ventas_rango(store, ini, max(cortes))
dim_art = store.read_table("dim_articulo")
v = T.ventas_para_objetivos(ventas, dim_art)
v = v.assign(articulo_id=v["articulo_id"].astype(str), cliente_id=v["cliente_id"].astype(str), vendedor_id=v["vendedor_id"].astype(str))
v = v[v["cliente_id"].isin(OF)]
print(f"Clientes del PDF con ventas de Elementos en la base: {v[v['articulo_id'].isin(BLANCOS + TINTOS + (COMBO_B, COMBO_T))]['cliente_id'].nunique()}")
for corte in cortes:
    d = v[pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte)]
    d = d[d["vendedor_id"] == VEND]
    u = lambda arts: d[d["articulo_id"].isin(arts)].groupby("cliente_id")["unidades"].sum()
    ub, ut, cb, ct = u(BLANCOS), u(TINTOS), u((COMBO_B,)), u((COMBO_T,))
    filas = []
    for cli, (eb, et, comb, _smf) in OF.items():
        filas.append({"cliente": cli, "of_EB": eb, "u_blancos": ub.get(cli, 0), "u_blancos/6": round(ub.get(cli, 0) / 6, 2), "u_combo2049": cb.get(cli, 0),
                      "of_ET": et, "u_tintos": ut.get(cli, 0), "u_tintos/6": round(ut.get(cli, 0) / 6, 2), "u_combo2019": ct.get(cli, 0), "of_combos": comb})
    df = pd.DataFrame(filas)
    e = df["of_EB"].sub(df["u_blancos/6"]).abs()
    print(f"\n######## CORTE {corte}: suma EB oficial = {df['of_EB'].sum():.2f} · suma blancos/6 nuestra = {df['u_blancos/6'].sum():.2f} · "
          f"clientes con EB igual (±0,02) = {(e <= 0.02).sum()} de {len(df)}")
    mal = df[(df["of_EB"] > 0) | (df["u_blancos"] != 0) | (df["u_combo2049"] != 0) | (df["of_ET"] > 0) | (df["u_tintos"] != 0)]
    print(mal.to_string(index=False))

# --- Todas las líneas de Elementos y combos de los clientes con EB/ET/combo oficial, SIN filtro de fecha ni de vendedor
ventas_all = TB.cargar_ventas_rango(store, date(2026, 10, 1), date(2026, 12, 31))
va = T.ventas_para_objetivos(ventas_all, dim_art)
va = va.assign(articulo_id=va["articulo_id"].astype(str), cliente_id=va["cliente_id"].astype(str), vendedor_id=va["vendedor_id"].astype(str))
EL = set(BLANCOS + TINTOS + (COMBO_B, COMBO_T, "2021", "2022", "2023", "2024", "2044", "2045", "999999917", "2040"))
sel = [c for c, (eb, et, comb, _s) in OF.items() if eb > 0 or et > 0 or comb > 0]
d = va[va["cliente_id"].isin(sel) & va["articulo_id"].isin(EL)].sort_values(["cliente_id", "fecha"])
print("\n######## Líneas de Elementos/combos (oct–dic, cualquier vendedor y fecha) de los clientes con Elemento en el oficial ########")
print("cliente | oficial (EB, ET, combos) | fecha | vendedor | origen | art | unidades")
for cli in sel:
    g = d[d["cliente_id"] == cli]
    print(f"\n  {cli}  oficial={OF[cli][:3]}" + ("  (sin ninguna línea de Elementos en la base)" if g.empty else ""))
    for r in g.itertuples():
        print(f"      {str(r.fecha)[:10]} vend {r.vendedor_id} {r.origen} art {r.articulo_id} u={r.unidades:g} {'NC' if r.es_nc else ''}")
