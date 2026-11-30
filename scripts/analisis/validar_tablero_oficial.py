#!/usr/bin/env python3
"""Validación final: las funciones REALES del tablero contra los reportes oficiales de noviembre 2026.

Cobertura (Unilever, cierre sábado 28/11):  tableros.clientes_con_compra  vs  FOODS / HC / BPC por vendedor.
Club Faro (Peñaflor, cierre sábado 21/11):  tableros.club_faro_compras    vs  avance por línea y vendedor.
Para Club Faro se fuerza en memoria lo que Mauro debe cargar en la app: modo `clientes` en las 4 líneas y la línea nueva
ELEMENTOS_BLANCOS (tipo AS+TRAD, artículos 1019, 1025, 1026, 2049). No modifica nada.

Uso (raíz del repo, venv activo, ETL al día):
    python scripts/analisis/validar_tablero_oficial.py [corte_cobertura] [corte_club_faro]
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

COB = {  # vendedor -> (FOODS, HC, BPC) oficial Unilever
    "101": (64, 56, 68), "102": (97, 86, 83), "103": (80, 85, 81), "105": (108, 100, 123), "107": (80, 97, 88),
    "110": (93, 92, 72), "114": (91, 95, 76), "115": (94, 97, 83), "117": (114, 134, 115),
    "100": (30, 34, 33), "119": (33, 34, 34), "120": (51, 43, 53), "111": (22, 22, 26), "122": (24, 28, 25),
    "118": (2, 2, 2), "126": (0, 1, 0)}
CATS = ("FOOD", "HC", "BPC")
CF = {  # vendedor -> (SMIRNOFF ICE, JA FLM, CINZANO, ESPUMANTES, ELEMENTOS BLANCOS) oficial Peñaflor
    "120": (14, 0, 0, 0, 5), "101": (11, 0, 0, 0, 3), "105": (25, 0, 0, 0, 16), "119": (1, 0, 0, 9, 18), "117": (26, 0, 0, 0, 11),
    "100": (0, 0, 4, 6, 10), "107": (20, 0, 1, 0, 23), "115": (12, 0, 0, 0, 3), "110": (17, 0, 1, 1, 11), "102": (18, 0, 0, 0, 7),
    "114": (17, 0, 0, 0, 5), "103": (21, 0, 1, 0, 18), "111": (0, 0, 0, 0, 0)}
LINEAS = ("SMIRNOFF_ICE_ALM", "FLM_JA_AASS", "CINZANO_AASS", "ESPUMANTES_SIDRA_AASS", "ELEMENTOS_BLANCOS")
ELEMENTOS_BLANCOS = ("1019", "1021", "1025", "1026", "2049")

s = load_settings()
store = Store(s.data_dir, s.store_format)
ini = date(2026, 11, 1)
corte_cob = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 28)
corte_cf = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date(2026, 11, 21)
ventas = TB.cargar_ventas_rango(store, ini, max(corte_cob, corte_cf))
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")

# ------------------------------------------------------------------ Cobertura Unilever
cc = TB.clientes_con_compra(ventas, dim_art, ini, corte_cob, CS.excepciones_cobertura(ini))
n = cc.groupby(["vendedor_id", "categoria"])["cliente_id"].nunique()
print(f"=== COBERTURA Unilever · corte {corte_cob} (oficial: FOODS/HC/BPC; formato tablero/oficial) ===")
tot = ex = 0
for vid, of in COB.items():
    mio = tuple(int(n.get((vid, c), 0)) for c in CATS)
    tot += sum(abs(a - b) for a, b in zip(mio, of))
    ex += sum(a == b for a, b in zip(mio, of))
    print(f"  {vid}: " + "  ".join(f"{c} {a}/{b}" + ("" if a == b else f" ({a - b:+d})") for c, a, b in zip(CATS, mio, of)))
print(f"  → |dif| total {tot} · celdas exactas {ex} de {3 * len(COB)}\n")

# ------------------------------------------------------------------ Club Faro Peñaflor
def leer(nombre):
    try:
        return store.read_table(nombre)
    except FileNotFoundError:
        return None


obj, cfg, lineas = CS.tablas_vigentes("club_faro", ini, leer("obj_club_faro"), leer("cfg_club_faro_articulo"))
lineas = {k: {**i, "modo": "clientes"} for k, i in lineas.items()}
lineas["ELEMENTOS_BLANCOS"] = {"nombre": "AS+K+T · Elementos Blancos Salta", "tipo_cliente": "AS+TRAD", "modo": "clientes"}
cfg = pd.concat([cfg, pd.DataFrame({"articulo_id": list(ELEMENTOS_BLANCOS), "linea": "ELEMENTOS_BLANCOS", "incluir": True})], ignore_index=True)
c = TB.club_faro_compras(ventas, dim_art, dim_cli, cfg, ini, corte_cf, lineas)
c = c.assign(vendedor_id=c["vendedor_id"].astype(str))
if len(sys.argv) > 3 and sys.argv[3] == "cartera":      # prueba: el cliente cuenta solo para el vendedor al que está asignado en SIGMA
    cart = dim_cli.drop_duplicates("cliente_id").assign(k=lambda d: d["cliente_id"].astype(str)).set_index("k")["vendedor_predeterminado_id"].astype(str)
    c = c[c["cliente_id"].astype(str).map(cart) == c["vendedor_id"]]
    print("*** VARIANTE: Club Faro solo con clientes de la cartera del vendedor ***")
n = c.groupby(["vendedor_id", "linea"])["cliente_id"].nunique()
print(f"=== CLUB FARO Peñaflor · corte {corte_cf} (clientes distintos, NC restan, K+T = rubros 02/03/12/81) ===")
print("  vend   " + "  ".join(f"{l[:12]:>12}" for l in LINEAS))
resumen = {l: [0, 0] for l in LINEAS}
for vid, of in CF.items():
    mio = tuple(int(n.get((vid, l), 0)) for l in LINEAS)
    for l, a, b in zip(LINEAS, mio, of):
        resumen[l][0] += abs(a - b)
        resumen[l][1] += a == b
    print(f"  {vid:5}  " + "  ".join(f"{a:>4}/{b:<3}" + ("  " if a == b else f"{a - b:+d}".ljust(2)) + "  " for a, b in zip(mio, of)))
print("\n  línea                    |dif| · exactas de", len(CF))
for l, (d, e) in resumen.items():
    print(f"  {l:24} {d:4d} · {e:2d}")
