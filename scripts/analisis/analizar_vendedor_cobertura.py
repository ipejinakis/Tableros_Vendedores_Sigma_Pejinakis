#!/usr/bin/env python3
"""Qué clientes cuenta el tablero en cobertura Unilever para un vendedor y cuáles tienen algo raro (candidatos a sobrar).

Uso (raíz del repo, venv activo):  python scripts/analisis/analizar_vendedor_cobertura.py 103 [corte]   (corte por defecto 2026-11-28)
Solo lee. Marca, por cliente y categoría: cartera de otro vendedor, solo compras de combos, solo origen magento/directa,
compra de 1 sola línea o 1-2 unidades, NC parcial, compras solo en los últimos 2 días antes del corte.
Al final cuenta cuántos clientes tiene cada marca por categoría, para ver cuál explica la diferencia con el oficial.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import negocio as N  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

vid = sys.argv[1] if len(sys.argv) > 1 else "103"
corte = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date(2026, 11, 28)
s = load_settings()
store = Store(s.data_dir, s.store_format)
ini = date(2026, 11, 1)
ventas = TB.cargar_ventas_rango(store, ini, corte)
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")
exc = CS.excepciones_cobertura(ini)
cc = TB.clientes_con_compra(ventas, dim_art, ini, corte, exc)
cc = cc[cc["vendedor_id"].astype(str) == vid]

v = T.ventas_para_objetivos(ventas, dim_art)
v = v[pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte)]
art = dim_art.drop_duplicates("articulo_id").assign(a=lambda d: d["articulo_id"].astype(str)).set_index("a")
cat = art["categoria_cobertura"].astype("object")
for a, c in exc.items():
    cat.loc[str(a)] = None if c == "NINGUNA" else c
v = v.assign(articulo_id=v["articulo_id"].astype(str), vendedor_id=v["vendedor_id"].astype(str), cliente_id=v["cliente_id"].astype(str),
             es_nc=v["es_nc"].astype(bool))
v["categoria"] = v["articulo_id"].map(cat)
combos = set(T.COMBO_CATEGORIA) | set(art.index[art["categoria_cobertura"].astype(str) == "COMBO_SIN_ASIGNAR"])
v["es_combo"] = v["articulo_id"].isin(combos)
v = v[(v["vendedor_id"] == vid) & v["categoria"].isin(N.CATEGORIAS_COBERTURA)]
dc = dim_cli.drop_duplicates("cliente_id").assign(k=lambda d: d["cliente_id"].astype(str)).set_index("k")
filas = []
for r in cc.itertuples():
    g = v[(v["cliente_id"] == r.cliente_id) & (v["categoria"] == r.categoria)]
    comp = g[~g["es_nc"] & (g["unidades"] > 0)]
    nc = g[g["es_nc"] | (g["unidades"] < 0)]
    f = pd.to_datetime(comp["fecha"])
    marcas = []
    if str(dc["vendedor_predeterminado_id"].get(r.cliente_id, "")) != vid:
        marcas.append("cartera_ajena")
    if comp["es_combo"].all():
        marcas.append("solo_combo")
    if set(comp["origen"].dropna()) <= {"magento"}:
        marcas.append("solo_magento")
    if len(comp) == 1:
        marcas.append("1_linea")
    if comp["unidades"].sum() <= 2:
        marcas.append("<=2u")
    if len(nc):
        marcas.append("con_NC")
    if f.min() >= pd.Timestamp(corte - timedelta(days=2)):
        marcas.append("ultimos_2_dias")
    filas.append({"categoria": r.categoria, "cliente": r.cliente_id, "nombre": str(dc["nombre"].get(r.cliente_id, ""))[:26],
                  "rubro": str(dc["rubro"].get(r.cliente_id, ""))[:14], "lineas": len(comp), "u_netas": g["unidades"].sum(),
                  "primera": str(f.min())[:10], "ultima": str(f.max())[:10], "origen": ",".join(sorted(set(comp["origen"].dropna()))),
                  "marcas": " ".join(marcas)})
df = pd.DataFrame(filas)
print(f"Vendedor {vid} · corte {corte} · clientes que cuenta el tablero por categoría: {df.groupby('categoria').size().to_dict()}\n")
print("== Cuántos clientes tienen cada marca (por categoría) ==")
todas = sorted({m for x in df["marcas"] for m in x.split()})
print(pd.DataFrame({m: df[df["marcas"].str.contains(m, regex=False)].groupby("categoria").size() for m in todas}).fillna(0).astype(int).to_string())
print("\n== Clientes con alguna marca ==")
print(df[df["marcas"] != ""].sort_values(["categoria", "marcas"]).to_string(index=False))
