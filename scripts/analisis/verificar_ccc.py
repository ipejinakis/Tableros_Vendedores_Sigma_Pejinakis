#!/usr/bin/env python3
"""Verifica la cobertura (CCC = clientes con compra) del tablero contra un recálculo independiente.

Uso (desde la raíz del repo, venv activo):
    python scripts/analisis/verificar_ccc.py                       # bimestre de hoy, corte = último día con ventas
    python scripts/analisis/verificar_ccc.py 2026-11-01 2026-11-30 # bimestre que empieza ese día, corte dado

Solo lee. Compara, por vendedor y categoría (FOOD/HC/BPC), lo que calcula `tableros.cobertura_vendedores` con un conteo propio
hecho acá desde las ventas crudas, y muestra también los vendedores que compran pero no tienen objetivo (p. ej. el 111).
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import config_bimestre as CB  # noqa: E402
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import negocio as N  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

s = load_settings()
store = Store(s.data_dir, s.store_format)
hoy = date.today()
ini_ref = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else hoy
ini, fin = TB.bimestre_de(f"{ini_ref:%Y-%m}")
ventas = TB.cargar_ventas_rango(store, ini, fin)
corte = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else (TB.ultimo_dia_con_ventas(ventas) or ini)
dim_art, dim_vend = store.read_table("dim_articulo"), store.read_table("dim_vendedor")
obj = CB.objetivos_vigentes("cobertura", ini, store.read_table("obj_cobertura"))
exc = CS.excepciones_cobertura(ini)
print(f"Bimestre {ini} – {fin} · corte {corte} · {len(obj)} filas de objetivo · {len(exc)} artículos reasignados de categoría\n")

# --- 1) lo que muestra el tablero
tabla, res = TB.cobertura_vendedores(ventas, dim_art, dim_vend, obj, ini, fin, corte, exc)

# --- 2) recálculo independiente: ventas válidas -> sin NC, unidades > 0 -> categoría del artículo -> clientes distintos
v = T.ventas_para_objetivos(ventas, dim_art)
v = v[(pd.to_datetime(v["fecha"]) >= pd.Timestamp(ini)) & (pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte))]
v = v[~v["es_nc"].astype(bool) & (v["unidades"] > 0)].copy()
cat = dim_art.drop_duplicates("articulo_id").set_index(dim_art.drop_duplicates("articulo_id")["articulo_id"].astype(str))["categoria_cobertura"]
cat = cat.astype(object)
for a, c in exc.items():
    cat.loc[str(a)] = None if c == "NINGUNA" else c
v["categoria"] = v["articulo_id"].astype(str).map(cat)
v = v[v["categoria"].isin(N.CATEGORIAS_COBERTURA)]
v["vendedor_id"], v["cliente_id"] = v["vendedor_id"].astype(str), v["cliente_id"].astype(str)
lineas = v.groupby(["vendedor_id", "categoria"]).size()                              # ítems de factura (con repeticiones)
indep = v.groupby(["vendedor_id", "categoria"])["cliente_id"].nunique()              # clientes distintos

# --- 3) comparación
filas, dif = [], 0
for r in tabla.itertuples():
    mio = int(indep.get((str(r.vendedor_id), r.categoria), 0))
    ok = mio == r.clientes
    dif += (not ok)
    filas.append({"vendedor": f"{r.vendedor_id} {r.vendedor}", "cat": r.categoria, "tablero": r.clientes, "independiente": mio,
                  "ítems de factura": int(lineas.get((str(r.vendedor_id), r.categoria), 0)), "objetivo": r.objetivo, "OK": "ok" if ok else "DIFIERE"})
print(pd.DataFrame(filas).to_string(index=False))
print(f"\nFilas que difieren: {dif} de {len(filas)}")

print("\nTotal distribuidora (clientes distintos de toda la empresa) — tablero vs independiente:")
for c in N.CATEGORIAS_COBERTURA:
    print(f"  {c}: {res['por_categoria'][c]['clientes']} vs {v.loc[v['categoria'] == c, 'cliente_id'].nunique()}  (objetivo {res['por_categoria'][c]['objetivo']:.0f})")

sin = sorted(set(indep.index.get_level_values(0)) - set(tabla["vendedor_id"].astype(str)))
nom = dim_vend.drop_duplicates("vendedor_id").assign(i=lambda d: d["vendedor_id"].astype(str)).set_index("i")["nombre"].to_dict()
print("\nVendedores con compras pero SIN objetivo de cobertura:")
for vid in sin:
    print(f"  {vid} {nom.get(vid, '?')}: " + ", ".join(f"{c}={int(indep.get((vid, c), 0))}" for c in N.CATEGORIAS_COBERTURA))
