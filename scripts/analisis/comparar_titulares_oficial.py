#!/usr/bin/env python3
"""11 Titulares: CCC por línea del tablero (distribuidor entero) contra el "Resumen Peñaflor 30-11-2026" (CCC Peñaflor).

El resumen trae, por línea: TOTALES (suma de los vendedores listados), Resto, y TOTALES - Resto. Se prueban varios cortes.
Uso (raíz del repo, venv activo):  python scripts/analisis/comparar_titulares_oficial.py [corte ...]   (por defecto 21/26/27/28/30-11)
Solo lee.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

LINEAS = ("ALMA_MORA", "ALARIS", "DADA", "SMIRNOFF_ICE", "FINCA_LAS_MORAS", "LOS_ARBOLES", "SMIRNOFF_FLAVORS", "ANTARES",
          "DON_DAVID", "TRAPICHE_RESERVA", "GORDONS_FLAVOURS", "ELEMENTOS")
TOTALES = (90, 61, 67, 221, 58, 20, 150, 3, 62, 9, 13, 193)          # fila TOTALES del resumen (suma de vendedores)
RESTO = (20, 13, 17, 26, 16, 8, 18, 3, 21, 4, 6, 33)                 # fila Resto
NETO = tuple(a - b for a, b in zip(TOTALES, RESTO))                  # TOTALES - Resto (tercera fila)

s = load_settings()
store = Store(s.data_dir, s.store_format)
cortes = [date.fromisoformat(a) for a in sys.argv[1:]] or [date(2026, 11, d) for d in (21, 26, 27, 28, 30)]
ini, fin = TB.bimestre_de(f"{cortes[0]:%Y-%m}")
ventas = TB.cargar_ventas_rango(store, ini, fin)
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")
cfg = store.read_table("cfg_11_titulares_articulo")
cfg, lineas_t, obj_canal, obj_sub = CS.titulares_vigentes(ini, cfg)
print(f"{'línea':18}{'TOTALES':>8}{'Resto':>7}{'T-Resto':>8}" + "".join(f"{c.strftime('%d/%m'):>8}" for c in cortes))
res = {}
for c in cortes:
    r = TB.titulares_resumen(ventas, dim_art, dim_cli, cfg, ini, fin, c, lineas_t, obj_canal, obj_sub, None)
    res[c] = r["lineas"].set_index("linea")["logrado"]
for i, l in enumerate(LINEAS):
    print(f"{l:18}{TOTALES[i]:8d}{RESTO[i]:7d}{NETO[i]:8d}" + "".join(f"{int(res[c].get(l, 0)):8d}" for c in cortes))
print("\n|dif| total contra TOTALES / contra TOTALES-Resto, por corte:")
for c in cortes:
    dt = sum(abs(int(res[c].get(l, 0)) - TOTALES[i]) for i, l in enumerate(LINEAS))
    dn = sum(abs(int(res[c].get(l, 0)) - NETO[i]) for i, l in enumerate(LINEAS))
    print(f"  corte {c}: {dt:4d} / {dn:4d}")
