#!/usr/bin/env python3
"""Explora ExportStockDepositos y ExportStock para diseñar el tablero de stock.
Uso: python scripts/analisis/explorar_stock.py
Solo lee de la API. Guarda la foto en data/exploracion/ (ignorado por git)."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import load_settings  # noqa: E402
from sigma_conn.client import SigmaClient  # noqa: E402

s = load_settings()
api = SigmaClient(s)

depositos = pd.DataFrame(api.get_json("ExportStockDepositos"))
print("== Depósitos ==")
print(depositos.to_string(index=False))

# completo=S: una fila por artículo, depósito y lote. vernegativo=S: no esconder negativos.
stock = pd.DataFrame(api.get_all("ExportStock", {"completo": "S", "vernegativo": "S"}))
if stock.empty:
    sys.exit("\nExportStock no devolvió filas (revisar conf_ApiSigma_Depositos/Proveedores en SIGMA).")

nums = ["stock", "stockFisico", "stockReservado", "stockBloqueado"]
stock[nums] = stock[nums].apply(pd.to_numeric, errors="coerce")

out = s.data_dir / "exploracion"
out.mkdir(parents=True, exist_ok=True)
stock.to_csv(out / "stock.csv", index=False)

print(f"\n== Stock: {len(stock)} filas, {stock['articuloId'].nunique()} artículos ==")
print("Columnas:", ", ".join(stock.columns))
print("\nPor depósito (unidades):")
print(stock.groupby("deposito", dropna=False).agg(
    filas=("articuloId", "size"), articulos=("articuloId", "nunique"),
    **{c: (c, "sum") for c in nums}).to_string())
print("\nFilas con stock negativo:", int((stock["stock"] < 0).sum()))
for c in ["lote", "loteVencim"]:
    if c in stock.columns:
        print(f"Filas con {c} cargado:", int(stock[c].notna().sum()))
print("\nEjemplo (10 filas con más stock físico):")
print(stock.nlargest(10, "stockFisico").to_string(index=False))
print(f"\nFoto guardada en {out / 'stock.csv'}")

# ---- ¿el costo calculado de las facturas de compra coincide con el "costo última compra" de la ficha?
from datetime import date  # noqa: E402
from sigma_conn import etl  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

store = Store(s.data_dir, s.store_format)
try:
    etl.load_compras(api, store, date.today())
    u = store.read_table("ultima_compra").astype({"articulo_id": str})
    a = store.read_table("dim_articulo").astype({"articulo_id": str})
    m = u.merge(a[["articulo_id", "descripcion", "costo_ultima_compra"]], on="articulo_id")
    m["relacion"] = m["costo_unitario"] / m["costo_ultima_compra"].where(m["costo_ultima_compra"] > 0)
    print(f"\n== Compras: {len(u)} artículos | difieren más de 2% de la ficha: {int(((m['relacion'] - 1).abs() > 0.02).sum())} ==")
    print(m.sort_values("fecha_compra", ascending=False).head(15).to_string(index=False))
except Exception as exc:  # noqa: BLE001
    print("\nNo se pudieron leer las facturas de compra:", exc)
