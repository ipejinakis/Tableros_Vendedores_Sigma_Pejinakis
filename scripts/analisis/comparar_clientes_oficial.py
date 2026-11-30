#!/usr/bin/env python3
"""Compara, cliente por cliente, la cobertura Unilever (FOODS/HC/BPC) del tablero con el detalle oficial por vendedor.

Fuente oficial: "vendedor 101 hasta 27-11-2026 incluido" y "vendedor 100 hasta 27-11-2026 incluido" (casilleros negros por
cliente). OJO: esos PDF muestran solo los primeros clientes de la cartera (52 del 101 y 11 del 100), no toda.

Uso (raíz del repo, venv activo, ETL al día):
    python scripts/analisis/comparar_clientes_oficial.py            # corte 2026-11-27
Solo lee. Muestra los clientes donde el oficial y el tablero no coinciden, con las líneas de venta que explican la diferencia.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

# vendedor -> {cliente: categorías que Unilever marca (F=FOODS, H=HC, B=BPC)}; "" = el cliente figura pero no compra
OFICIAL = {"101": {"100194": "", "100271": "", "100342": "", "100827": "FH", "100933": "", "100938": "", "100959": "", "100960": "FHB", "100961": "H", "101038": "", "101104": "HB", "101248": "FH", "101358": "", "101646": "F", "101855": "FHB", "101865": "", "101902": "", "101910": "", "101912": "", "102053": "HB", "102103": "", "102107": "", "102160": "", "102176": "", "102220": "", "102258": "", "102353": "FHB", "102381": "", "102472": "", "102501": "", "102595": "", "102624": "", "102729": "", "102769": "", "102797": "FH", "102886": "FHB", "102898": "", "102939": "", "103020": "", "103040": "", "103051": "", "103119": "", "103180": "", "103220": "", "103251": "", "103257": "H", "103267": "F", "103302": "H", "103330": "B", "104043": "B", "104069": "B", "104232": ""},
           "100": {"100435": "FHB", "102904": "", "102989": "", "104674": "", "104711": "FHB", "104716": "FHB", "104759": "FH", "104770": "FHB", "104814": "", "104835": "", "104837": ""}}
CAT = {"F": "FOOD", "H": "HC", "B": "BPC"}

s = load_settings()
store = Store(s.data_dir, s.store_format)
corte = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 27)
ventas = TB.cargar_ventas_rango(store, date(2026, 11, 1), corte)
dim_art = store.read_table("dim_articulo")
v = T.ventas_para_objetivos(ventas, dim_art)
v = v[pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte)].copy()
art = dim_art.drop_duplicates("articulo_id").assign(articulo_id=lambda d: d["articulo_id"].astype(str)).set_index("articulo_id")
v["articulo_id"] = v["articulo_id"].astype(str)
v["categoria"] = v["articulo_id"].map(art["categoria_cobertura"])
v["desc"] = v["articulo_id"].map(art["descripcion"]) if "descripcion" in art.columns else ""
v = v[v["categoria"].isin(CAT.values())]
v["vendedor_id"], v["cliente_id"] = v["vendedor_id"].astype(str), v["cliente_id"].astype(str)
v["es_nc"] = v["es_nc"].astype(bool)

for vend, clientes in OFICIAL.items():
    print(f"\n=================== Vendedor {vend} · corte {corte} · {len(clientes)} clientes del detalle oficial ===================")
    tot = {"actual": 0, "neto": 0, "otros_vendedores": 0}
    n_celdas = 0
    mal = []
    for cli, flags in clientes.items():
        vc = v[v["cliente_id"] == cli]
        for k, cat in CAT.items():
            of = k in flags
            d = vc[vc["categoria"] == cat]
            propio = d[d["vendedor_id"] == vend]
            actual = bool((~propio["es_nc"] & (propio["unidades"] > 0)).any())
            neto = bool((~propio["es_nc"] & (propio["unidades"] > 0)).any() and propio["unidades"].sum() > 0)
            otros = bool((~d["es_nc"] & (d["unidades"] > 0)).any())          # cualquier vendedor
            n_celdas += 1
            tot["actual"] += actual == of
            tot["neto"] += neto == of
            tot["otros_vendedores"] += otros == of
            if actual != of or neto != of:
                mal.append((cli, cat, of, actual, neto, otros, d))
    print(f"Celdas (cliente × categoría) que coinciden con el oficial, de {n_celdas}: "
          f"criterio actual {tot['actual']} · netas>0 {tot['neto']} · compras de cualquier vendedor {tot['otros_vendedores']}")
    for cli, cat, of, actual, neto, otros, d in mal:
        print(f"\n  cliente {cli} · {cat}: oficial={'SÍ' if of else 'no'} | actual={'SÍ' if actual else 'no'} | netas>0={'SÍ' if neto else 'no'} "
              f"| cualquier vendedor={'SÍ' if otros else 'no'}")
        for r in d.sort_values("fecha").itertuples():
            print(f"      {str(r.fecha)[:10]} vend {r.vendedor_id} art {r.articulo_id} u={r.unidades:g} imp={getattr(r, 'importe_neto', float('nan')):,.0f} "
                  f"{'NC' if r.es_nc else 'FC'} origen={r.origen} {str(getattr(r, 'desc', ''))[:30]}")
        if d.empty:
            print("      (sin ninguna línea de esa categoría en el período)")
