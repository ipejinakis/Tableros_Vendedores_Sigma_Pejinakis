#!/usr/bin/env python3
"""11 Titulares: para cada marca OFICIAL=SÍ que el tablero no tiene, busca TODAS las compras del cliente de esa marca (por texto de
la descripción, sin mirar la configuración) desde una fecha de inicio (por defecto 2026-08-01) y dice en qué fecha / artículo caen.
Sirve para distinguir: (a) la compra es de octubre o antes (el período oficial es más largo que el bimestre), (b) el artículo
existe pero no está en la lista de la línea, (c) no hay ninguna compra en la base (pedido no facturado / otra fuente).

Uso: python scripts/analisis/titulares_historial_cliente.py [desde=2026-08-01]
Solo lee.
"""
from __future__ import annotations

import ast
import sys
from datetime import date
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "src"))
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

LINEAS = ["ALMA_MORA", "ALARIS", "DADA", "SMIRNOFF_ICE", "FINCA_LAS_MORAS", "LOS_ARBOLES", "SMIRNOFF_FLAVORS", "ANTARES",
          "DON_DAVID", "TRAPICHE_RESERVA", "GORDONS_FLAVOURS", "ELEMENTOS"]
CLAVES = {"ALMA_MORA": ("ALMA MORA",), "ALARIS": ("ALARIS",), "DADA": ("DADA",), "SMIRNOFF_ICE": ("SMIRNOFF ICE", "SMIRNOFF I"),
          "FINCA_LAS_MORAS": ("LAS MORAS", "L.MORAS", "F.L.M", "FLM"), "LOS_ARBOLES": ("ARBOLES", "ARBOL"),
          "SMIRNOFF_FLAVORS": ("SMIRNOFF",), "ANTARES": ("ANTARES",), "DON_DAVID": ("DON DAVID",),
          "TRAPICHE_RESERVA": ("TRAPICHE",), "GORDONS_FLAVOURS": ("GORDON",), "ELEMENTOS": ("ELEMENT", "ELEM ")}


def literal(archivo: str, nombre: str):
    arbol = ast.parse((RAIZ / "scripts" / "analisis" / archivo).read_text(encoding="utf-8"))
    for n in arbol.body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == nombre for t in n.targets):
            return ast.literal_eval(n.value)
    raise KeyError(nombre)


FLAGS = literal("comparar_titulares_clientes.py", "FLAGS")
desde = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 8, 1)
s = load_settings()
store = Store(s.data_dir, s.store_format)
ventas = TB.cargar_ventas_rango(store, desde, date(2026, 12, 31))
dim_art = store.read_table("dim_articulo")
cfg0 = store.read_table("cfg_11_titulares_articulo")
cfg, _, _, _ = CS.titulares_vigentes(date(2026, 11, 1), cfg0)
v = T.ventas_para_objetivos(ventas, dim_art)
v = v.assign(articulo_id=v["articulo_id"].astype(str), cliente_id=v["cliente_id"].astype(str), vendedor_id=v["vendedor_id"].astype(str),
             f=pd.to_datetime(v["fecha"]))
desc = dim_art.drop_duplicates("articulo_id").assign(a=lambda d: d["articulo_id"].astype(str)).set_index("a")["descripcion"].astype(str).str.upper()
v["desc"] = v["articulo_id"].map(desc).fillna("")
inc = cfg.assign(a=cfg["articulo_id"].astype(str))[cfg["incluir"].astype(bool)].groupby("a")["linea"].apply(set).to_dict()
print(f"Ventas desde {desde}: {len(v)} filas · fecha mín {v['f'].min():%Y-%m-%d} · máx {v['f'].max():%Y-%m-%d}")

# nuestras marcas actuales (cortes del script anterior)
cortes = {"101": date(2026, 11, 27), "100": date(2026, 11, 27), "107": date(2026, 11, 28)}
for vend, clientes in FLAGS.items():
    for cli, fl in clientes.items():
        idx = [int(x) for x in fl.split(",") if x]
        cv = v[v["cliente_id"] == cli]
        print(f"\n[{vend}] cliente {cli} · compras totales desde {desde}: {len(cv)} filas, primera {cv['f'].min():%Y-%m-%d}" if len(cv) else f"\n[{vend}] cliente {cli} · SIN NINGUNA compra en la base desde {desde}")
        for i in idx:
            l = LINEAS[i - 1]
            m = cv[cv["desc"].apply(lambda d: any(k in d for k in CLAVES[l]))].sort_values("f")
            if m.empty:
                print(f"   {l:18} oficial SÍ · sin compras de esa marca en la base")
                continue
            tot = m.groupby(m["f"].dt.strftime("%Y-%m-%d"))["unidades"].sum().to_dict()
            dentro = {a: l in inc.get(a, set()) for a in m["articulo_id"].unique()}
            print(f"   {l:18} oficial SÍ · {len(m)} filas · unidades por día {tot}")
            for r in m.itertuples():
                print(f"        {r.f:%Y-%m-%d} vend {r.vendedor_id} art {r.articulo_id} {r.desc[:32]:32} u={r.unidades:g} {'NC' if r.es_nc else ''} "
                      f"{'en lista de la línea' if dentro[r.articulo_id] else 'NO está en la lista'}")
