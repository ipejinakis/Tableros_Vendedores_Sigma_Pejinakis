#!/usr/bin/env python3
"""Lista los códigos 999… de dim_articulo (combos/promos) con descripción, estado y ventas desde una fecha.
Uso: python scripts/analisis/listar_codigos_999.py [desde=2026-08-01]    (solo lee)"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

desde = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 8, 1)
s = load_settings()
store = Store(s.data_dir, s.store_format)
dim = store.read_table("dim_articulo").drop_duplicates("articulo_id")
dim = dim.assign(articulo_id=dim["articulo_id"].astype(str))
v = TB.cargar_ventas_rango(store, desde, date(2026, 12, 31))
v = v.assign(articulo_id=v["articulo_id"].astype(str), f=pd.to_datetime(v["fecha"]))
c = dim[dim["articulo_id"].str.startswith("999")]
cols = [x for x in ["articulo_id", "descripcion", "proveedor", "activo", "unidades_por_bulto"] if x in c.columns]
res = []
for r in c.itertuples():
    m = v[v["articulo_id"] == r.articulo_id]
    res.append({**{k: getattr(r, k) for k in cols}, "filas": len(m), "unidades": m["unidades"].sum() if len(m) else 0,
                "primera": m["f"].min().strftime("%Y-%m-%d") if len(m) else "", "ultima": m["f"].max().strftime("%Y-%m-%d") if len(m) else "",
                "clientes": m["cliente_id"].nunique() if len(m) else 0})
pd.set_option("display.width", 250, "display.max_colwidth", 45)
print(pd.DataFrame(res).sort_values("articulo_id").to_string(index=False))
print("\nTodo lo que mencione ELEMENT en la descripción (cualquier código):")
e = dim[dim["descripcion"].astype(str).str.upper().str.contains("ELEMENT|COMBO")]
print(e[[x for x in ["articulo_id", "descripcion", "activo"] if x in e.columns]].sort_values("articulo_id").to_string(index=False))
