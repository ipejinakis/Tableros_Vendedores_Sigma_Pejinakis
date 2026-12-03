#!/usr/bin/env python3
"""¿El código aparece en las líneas de factura (fact_ventas) aunque no esté en dim_articulo? Y qué códigos "raros" hay.
Uso: python scripts/analisis/buscar_codigo_en_ventas.py [codigo=999891] [desde=2026-08-01]   (solo lee)"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

cod = sys.argv[1] if len(sys.argv) > 1 else "999891"
desde = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date(2026, 8, 1)
s = load_settings()
store = Store(s.data_dir, s.store_format)
v = TB.cargar_ventas_rango(store, desde, date(2026, 12, 31))
dim = store.read_table("dim_articulo")
v = v.assign(articulo_id=v["articulo_id"].astype(str))
print(f"Ventas desde {desde}: {len(v)} filas · columnas: {list(v.columns)[:30]}")
m = v[v["articulo_id"] == cod]
print(f"\nFilas con articulo_id == {cod}: {len(m)}")
if len(m):
    cols = [c for c in ["fecha", "vendedor_id", "cliente_id", "articulo_id", "descripcion", "unidades", "es_nc", "importe_neto"] if c in m.columns]
    print(m[cols].sort_values("fecha").head(40).to_string(index=False))
da = set(dim["articulo_id"].astype(str))
sin_dim = v[~v["articulo_id"].isin(da)]
print(f"\nArtículos en ventas que NO están en dim_articulo: {sin_dim['articulo_id'].nunique()} códigos, {len(sin_dim)} filas")
if len(sin_dim):
    print(sin_dim.groupby("articulo_id").agg(filas=("unidades", "size"), unidades=("unidades", "sum")).sort_values("filas", ascending=False).head(25).to_string())
alt = v[v["articulo_id"].str.startswith("9998") | v["articulo_id"].str.startswith("99989")]
print(f"\nCódigos que empiezan con 9998: {sorted(alt['articulo_id'].unique())[:20]}")
print(f"En dim_articulo, códigos que empiezan con 999: {sorted(a for a in da if a.startswith('999'))[:20]}")
