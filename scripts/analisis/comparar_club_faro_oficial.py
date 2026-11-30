#!/usr/bin/env python3
"""Compara el avance de Club Faro (Peñaflor) del tablero con el reporte oficial "Avance Salta 26.11.26".

Prueba, por vendedor y línea, cuatro formas de contar y dice cuál reproduce el oficial:
  clientes (distintos) o pares cliente×SKU, y cada una sin / con las notas de crédito restando (neto > 0).
Además prueba la línea "AS+K+T ELEMENTOS BLANCOS SALTA", que está en el oficial pero NO en las líneas de Club Faro del tablero
(se prueba con los artículos de ELEMENTOS de 11 Titulares).

Uso (raíz del repo, venv activo, ETL al día y data/config bajada del servidor):
    python scripts/analisis/comparar_club_faro_oficial.py            # corte 2026-11-26
Solo lee.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import negocio as N  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

# vendedor -> avance oficial por línea: (SMIRNOFF ICE, JA FLM, CINZANO, ESPUMANTES, ELEMENTOS BLANCOS SALTA)
OFICIAL = {"120": (14, 0, 0, 0, 5), "101": (11, 0, 0, 0, 3), "105": (25, 0, 0, 0, 16), "119": (1, 0, 0, 9, 18), "117": (26, 0, 0, 0, 11),
           "100": (0, 0, 4, 6, 10), "107": (20, 0, 1, 0, 23), "115": (12, 0, 0, 0, 3), "110": (17, 0, 1, 1, 11), "102": (18, 0, 0, 0, 7),
           "114": (17, 0, 0, 0, 5), "103": (21, 0, 1, 0, 18), "111": (0, 0, 0, 0, 0)}
LINEAS = ("SMIRNOFF_ICE_ALM", "FLM_JA_AASS", "CINZANO_AASS", "ESPUMANTES_SIDRA_AASS", "ELEMENTOS_BLANCOS")
ELEMENTOS = ("1019", "1025", "1026", "2049")    # solo BLANCOS: Chardonnay, Torrontés, Torrontés Dulce Low Alco y COMBO ELEMENTO BLANCO (2040 = 1026)

s = load_settings()
store = Store(s.data_dir, s.store_format)
ini = date(2026, 11, 1)
corte = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 26)
ventas = TB.cargar_ventas_rango(store, ini, corte)
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")


def leer(nombre):
    try:
        return store.read_table(nombre)
    except FileNotFoundError:
        return None


obj, cfg, lineas = CS.tablas_vigentes("club_faro", ini, leer("obj_club_faro"), leer("cfg_club_faro_articulo"))
print(f"Corte {corte} · líneas vigentes del bimestre: {list(lineas)}\n")

# ---- ventas candidatas: artículos incluidos de cada línea (+ Elementos), con el tipo de cliente que pide la línea
v = T.ventas_para_objetivos(ventas, dim_art)
v = v[pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte)].copy()
v["articulo_id"] = v["articulo_id"].astype(str).replace(N.CLUB_FARO_ARTICULO_EQUIVALENTE)
v["vendedor_id"], v["cliente_id"], v["es_nc"] = v["vendedor_id"].astype(str), v["cliente_id"].astype(str), v["es_nc"].astype(bool)
art = cfg[cfg["incluir"].astype(bool)][["articulo_id", "linea"]].assign(articulo_id=lambda d: d["articulo_id"].astype(str))
extra = pd.DataFrame({"articulo_id": list(ELEMENTOS), "linea": "ELEMENTOS_BLANCOS"})
vv = v.merge(pd.concat([art.rename(columns={"linea": "linea_cf"}), extra.rename(columns={"linea": "linea_cf"})]), on="articulo_id", how="inner")
rubro = dim_cli.drop_duplicates("cliente_id").assign(cliente_id=lambda d: d["cliente_id"].astype(str)).set_index("cliente_id")["rubro_cod"]
vv["tipo"] = vv["cliente_id"].map(rubro).map(TB.tipo_cliente)
req = {k: i["tipo_cliente"] for k, i in lineas.items()}
vv = vv[vv["linea_cf"].map(lambda k: req.get(k, "TODOS")).pipe(lambda m: (m == "TODOS") | (m == vv["tipo"]))]


def contar(d, modo, neto):
    cols = ["vendedor_id", "linea_cf", "cliente_id"] + (["articulo_id"] if modo == "pares" else [])
    if neto:
        g = d.groupby(cols)["unidades"].sum()
        g = g[g > 0].reset_index()
    else:
        g = d[~d["es_nc"] & (d["unidades"] > 0)][cols].drop_duplicates()
    return g.groupby(["vendedor_id", "linea_cf"]).size()


variantes = {"clientes": contar(vv, "clientes", False), "pares": contar(vv, "pares", False),
             "clientes neto": contar(vv, "clientes", True), "pares neto": contar(vv, "pares", True)}
print("Coincidencias exactas con el oficial (de 13 vendedores) por línea y forma de contar:")
print(f"{'línea':26}" + "".join(f"{k:>16}" for k in variantes))
for j, lin in enumerate(LINEAS):
    fila = f"{lin:26}"
    for nombre, ser in variantes.items():
        ok = sum(int(ser.get((vid, lin), 0)) == of[j] for vid, of in OFICIAL.items())
        fila += f"{ok:16d}"
    print(fila)

print("\nDetalle por vendedor (oficial | clientes | pares | clientes neto | pares neto):")
for j, lin in enumerate(LINEAS):
    if lin == "FLM_JA_AASS":
        continue
    print(f"\n  {lin}")
    for vid, of in OFICIAL.items():
        vals = [int(variantes[k].get((vid, lin), 0)) for k in variantes]
        print(f"    {vid}: oficial {of[j]:3d} | " + " | ".join(f"{x:3d}" for x in vals))

print("\nLo que muestra HOY el tablero (club_faro_vendedores, mismo corte):")
cf, _ = TB.club_faro_vendedores(TB.cargar_ventas_rango(store, ini, date(2026, 12, 31)), dim_art, dim_cli, store.read_table("dim_vendedor"),
                                cfg, obj, ini, date(2026, 12, 31), corte, lineas)
print(cf.pivot_table(index="vendedor_id", columns="linea", values="logrado", aggfunc="first").to_string())
