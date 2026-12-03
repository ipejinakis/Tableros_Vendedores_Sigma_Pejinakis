#!/usr/bin/env python3
"""¿Por qué las tarjetas por canal de 11 Titulares muestran 0? Imprime la configuración vigente y el resultado local.
Uso: python scripts/analisis/diagnosticar_canales_titulares.py [AAAA-MM-DD corte]   (solo lee)"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

s = load_settings()
store = Store(s.data_dir, s.store_format)
ini, fin = date(2026, 11, 1), date(2026, 12, 31)
corte = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 30)
ventas = TB.cargar_ventas_rango(store, ini, fin)
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")
cfg, lineas, oc, osub = CS.titulares_vigentes(ini, store.read_table("cfg_11_titulares_articulo"))
print("Líneas:", {k: (i["objetivo"], bool(i.get("propia"))) for k, i in lineas.items()})
print("Objetivos canal:", oc, "· subcanal:", osub)
c = TB.titulares_compras(ventas, dim_art, dim_cli, cfg, ini, corte)
print(f"\ntitulares_compras: {len(c)} filas · clientes {c['cliente_id'].nunique()}")
print(c["canal"].value_counts(dropna=False).to_string())
r = TB.titulares_resumen(ventas, dim_art, dim_cli, cfg, ini, fin, corte, lineas, oc, osub)
print("\nCanales:\n", r["canales"][["nombre", "logrado", "objetivo"]].to_string(index=False))
print("\nLíneas:\n", r["lineas"][["nombre", "logrado", "objetivo"]].to_string(index=False))
