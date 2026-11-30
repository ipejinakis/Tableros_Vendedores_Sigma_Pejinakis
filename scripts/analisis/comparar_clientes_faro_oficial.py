#!/usr/bin/env python3
"""Cliente por cliente: Club Faro (Peñaflor) del tablero vs el detalle oficial de los vendedores 101 y 100 (hasta 27/11).

Columnas oficiales usadas (casilleros negros del PDF): SMF = "SMF ICE" (K+T Smirnoff Ice), CIN = Cinzano, ESP = Espumante,
JA = JA FCA LAS MORAS (FLM), EB = ELEMENTO BLANCO, ET = ELEMENTO TINTO. Los PDF muestran solo los primeros clientes de la cartera.

Uso: python scripts/analisis/comparar_clientes_faro_oficial.py     (corte 2026-11-27) — solo lee.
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

OFICIAL = {"101": {"100194": [], "100271": [], "100342": ["SMF"], "100827": [], "100933": [], "100938": [], "100959": [], "100960": [], "100961": [], "101038": [], "101104": [], "101248": [], "101358": [], "101646": [], "101855": ["ET", "EB", "SMF"], "101865": [], "101902": [], "101910": ["ET"], "101912": [], "102053": [], "102103": [], "102107": [], "102160": [], "102176": [], "102220": [], "102258": [], "102353": [], "102381": [], "102472": [], "102501": [], "102595": [], "102624": [], "102729": [], "102769": [], "102886": [], "102797": [], "102898": [], "102939": ["EB"], "103020": [], "103040": [], "103051": [], "103119": ["ET"], "103180": [], "103220": [], "103251": [], "103257": [], "103267": [], "103302": [], "103330": [], "104043": [], "104069": [], "104232": []},
           "100": {"100435": ["ET"], "102904": [], "102989": [], "104674": [], "104711": [], "104716": ["CIN", "SMF", "ESP"], "104759": ["ET", "EB"], "104770": [], "104814": [], "104835": ["ET", "EB"], "104837": ["ET"]}}
LINEA = {"SMF": "SMIRNOFF_ICE_ALM", "CIN": "CINZANO_AASS", "ESP": "ESPUMANTES_SIDRA_AASS", "JA": "FLM_JA_AASS",
         "EB": "ELEMENTOS", "ET": "ELEMENTOS_T"}
ELEMENTOS = ("1019", "1021", "1025", "1026", "2049")            # BLANCOS (+ combo blanco); 2040 = 1026
ELEMENTOS_T = ("1018", "1022", "1023", "1589", "3210", "2019")   # TINTOS (+ combo tinto)

s = load_settings()
store = Store(s.data_dir, s.store_format)
ini = date(2026, 11, 1)
corte = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 27)
ventas = TB.cargar_ventas_rango(store, ini, corte)
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")


def leer(n):
    try:
        return store.read_table(n)
    except FileNotFoundError:
        return None


obj, cfg, lineas = CS.tablas_vigentes("club_faro", ini, leer("obj_club_faro"), leer("cfg_club_faro_articulo"))
arts = {k: set(cfg[(cfg["linea"] == k) & cfg["incluir"].astype(bool)]["articulo_id"].astype(str)) for k in lineas}
arts["ELEMENTOS"] = set(ELEMENTOS)
arts["ELEMENTOS_T"] = set(ELEMENTOS_T)
v = T.ventas_para_objetivos(ventas, dim_art)
v = v[pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte)].copy()
v["articulo_id"] = v["articulo_id"].astype(str)
v["cliente_id"], v["vendedor_id"], v["es_nc"] = v["cliente_id"].astype(str), v["vendedor_id"].astype(str), v["es_nc"].astype(bool)
ad = dim_art.drop_duplicates("articulo_id").assign(articulo_id=lambda d: d["articulo_id"].astype(str)).set_index("articulo_id")
desc = ad["descripcion"] if "descripcion" in ad.columns else pd.Series(dtype=str)
rub = dim_cli.drop_duplicates("cliente_id").assign(cliente_id=lambda d: d["cliente_id"].astype(str)).set_index("cliente_id")
print(f"Corte {corte} · artículos por línea: " + " | ".join(f"{k}: {len(a)}" for k, a in arts.items()) + "\n")

for vend, clientes in OFICIAL.items():
    print(f"=============== Vendedor {vend} · {len(clientes)} clientes del detalle oficial ===============")
    ok = {k: [0, 0] for k in LINEA}
    for cli, marcas in clientes.items():
        tipo = TB.tipo_cliente(rub["rubro_cod"].get(cli, "")) if cli in rub.index else "?"
        for k in LINEA:
            lk = LINEA[k]
            d = v[(v["cliente_id"] == cli) & v["articulo_id"].isin(arts.get(lk, set()))]
            propio = d[d["vendedor_id"] == vend]
            compra = bool((~propio["es_nc"] & (propio["unidades"] > 0)).any())
            neto = compra and propio["unidades"].sum() > 0
            req = lineas.get(lk, {}).get("tipo_cliente")
            ajusta = (req is None) or (req == tipo)
            nuestro = compra and ajusta
            nuestro_neto = neto and ajusta
            of = k in marcas
            ok[k][0] += nuestro == of
            ok[k][1] += 1
            if nuestro != of or nuestro_neto != of:
                print(f"\n  cliente {cli} ({tipo}, rubro {rub['rubro'].get(cli, '?') if cli in rub.index else '?'}) · {k}: "
                      f"oficial={'SÍ' if of else 'no'} | nuestro={'SÍ' if nuestro else 'no'} | neto={'SÍ' if nuestro_neto else 'no'} "
                      f"| línea pide {req or 'AS+K+T'}")
                for r in d.sort_values("fecha").itertuples():
                    print(f"      {str(r.fecha)[:10]} vend {r.vendedor_id} art {r.articulo_id} u={r.unidades:g} {'NC' if r.es_nc else 'FC'} "
                          f"{str(desc.get(r.articulo_id, ''))[:34]}")
                if d.empty:
                    print("      (sin compras de esos artículos)")
    print("\n  Coincidencias (cliente × línea): " + " · ".join(f"{k} {a}/{b}" for k, (a, b) in ok.items()) + "\n")
