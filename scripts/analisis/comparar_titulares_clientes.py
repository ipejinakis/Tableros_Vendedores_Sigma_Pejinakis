#!/usr/bin/env python3
"""11 Titulares cliente por cliente: marcas del detalle oficial (PDF de los vendedores 101, 100 y 107) contra el tablero.

Orden de líneas del PDF: 1 Alma Mora, 2 Alaris, 3 Dada, 4 Smirnoff Ice, 5 Finca Las Moras, 6 Los Arboles, 7 Smirnoff Flavors,
8 Antares, 9 Don David, 10 Trapiche Reserva, 11 Gordon's Flavours, 12 Elementos. Los PDF muestran solo los primeros clientes de la
cartera (101: 52, 100: 11, 107: 48), y los clientes sin marca figuran con todo en 0.
Cortes: 101 y 100 hasta el 27/11 (según el título del PDF); 107 al 30/11 (su detalle incluye compras del 30/11). Se pueden pasar
otros: python scripts/analisis/comparar_titulares_clientes.py [corte101_100] [corte107]
Solo lee. Muestra, por línea, cuántas marcas coinciden y, en cada diferencia, las compras del cliente en los artículos de esa línea.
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
FLAGS = {"101": {"100342": "7,", "101855": "1,2,3,4,6,7,9,12,", "101910": "7,9,12,", "102886": "9,", "102939": "1,2,5,12,", "103119": "4,7,12,"},
         "100": {"100435": "1,5,7,10,11,12,", "102904": "3,7,", "102989": "4,7,11,", "104716": "2,3,4,9,", "104759": "1,4,5,9,12,", "104770": "9,", "104814": "1,6,9,", "104835": "1,2,3,9,12,", "104837": "1,2,5,6,9,10,12,"},
         "107": {"100253": "4,5,7,9,12,", "100292": "4,7,", "100384": "4,7,", "100995": "1,5,12,", "101000": "12,", "101112": "4,", "101124": "4,", "101131": "4,7,12,", "101261": "4,12,", "101327": "5,12,", "102424": "12,", "102483": "2,3,4,5,6,7,9,12,", "102550": "4,5,12,", "102768": "12,", "102871": "4,7,", "103177": "7,12,", "103222": "12,"}}


def literal(archivo: str, nombre: str) -> dict:
    """Lee un diccionario literal (OFICIAL / OF) de otro script de análisis sin ejecutarlo."""
    arbol = ast.parse((RAIZ / "scripts" / "analisis" / archivo).read_text(encoding="utf-8"))
    for n in arbol.body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == nombre for t in n.targets):
            return ast.literal_eval(n.value)
    raise KeyError(nombre)


UNIVERSO = {"101": list(literal("comparar_clientes_oficial.py", "OFICIAL")["101"]), "100": list(literal("comparar_clientes_oficial.py", "OFICIAL")["100"]),
            "107": list(literal("comparar_elementos_107.py", "OF"))}
CORTES = {"101": date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 27)}
CORTES["100"] = CORTES["101"]
CORTES["107"] = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date(2026, 11, 30)

s = load_settings()
store = Store(s.data_dir, s.store_format)
ini = date(2026, 11, 1)
ventas = TB.cargar_ventas_rango(store, ini, date(2026, 12, 31))
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")
cfg = store.read_table("cfg_11_titulares_articulo")
cfg, lineas_t, _, _ = CS.titulares_vigentes(ini, cfg)
print(f"Líneas vigentes: {list(lineas_t)}")
print("Artículos incluidos por línea: " + " | ".join(f"{l}: {int(cfg[(cfg['linea'] == l) & cfg['incluir'].astype(bool)]['articulo_id'].nunique())}" for l in LINEAS))
v = T.ventas_para_objetivos(ventas, dim_art)
v = v.assign(articulo_id=v["articulo_id"].astype(str), cliente_id=v["cliente_id"].astype(str), vendedor_id=v["vendedor_id"].astype(str),
             es_nc=v["es_nc"].astype(bool), f=pd.to_datetime(v["fecha"]))
art_linea = cfg.assign(articulo_id=cfg["articulo_id"].astype(str)).groupby("articulo_id").apply(
    lambda g: [(r.linea, bool(r.incluir)) for r in g.itertuples()], include_groups=False).to_dict()
desc = dim_art.drop_duplicates("articulo_id").assign(a=lambda d: d["articulo_id"].astype(str)).set_index("a")
upb = desc["unidades_por_bulto"] if "unidades_por_bulto" in desc.columns else pd.Series(dtype=float)
nombre = desc["descripcion"] if "descripcion" in desc.columns else pd.Series(dtype=str)

tot = {l: [0, 0, 0, 0] for l in LINEAS}        # coinciden, oficial sí/nuestro no, oficial no/nuestro sí, total
difs = []
for vend, clientes in UNIVERSO.items():
    corte = CORTES[vend]
    tc = TB.titulares_compras(ventas, dim_art, dim_cli, cfg, ini, corte)
    nuestro = {(str(r.cliente_id), r.linea) for r in tc.itertuples()}
    for cli in clientes:
        of = {LINEAS[int(i) - 1] for i in FLAGS[vend].get(cli, "").split(",") if i}
        for l in LINEAS:
            o, n = l in of, (cli, l) in nuestro
            tot[l][3] += 1
            if o == n:
                tot[l][0] += 1
            else:
                tot[l][1 if o else 2] += 1
                difs.append((vend, cli, l, o, n, corte))
print("\nCoincidencias por línea (cliente × línea, 111 clientes de los PDF):")
print(f"{'línea':18}{'coinciden':>10}{'oficial SÍ / nuestro no':>25}{'oficial no / nuestro SÍ':>25}")
for l, (a, b, c, t) in tot.items():
    print(f"{l:18}{a:6d}/{t:<3d}{b:25d}{c:25d}")
print(f"\n=== {len(difs)} diferencias, con las compras del cliente en los artículos candidatos de la línea ===")
for vend, cli, l, o, n, corte in difs:
    arts = [a for a, ls in art_linea.items() if any(x[0] == l for x in ls)]
    d = v[(v["cliente_id"] == cli) & v["articulo_id"].isin(arts) & (v["f"] <= pd.Timestamp(corte))].sort_values("fecha")
    print(f"\n  [{vend}] cliente {cli} · {l}: oficial={'SÍ' if o else 'no'} nuestro={'SÍ' if n else 'no'} (corte {corte})")
    for r in d.itertuples():
        incl = next((x[1] for x in art_linea[r.articulo_id] if x[0] == l), False)
        print(f"      {str(r.fecha)[:10]} vend {r.vendedor_id} art {r.articulo_id} {str(nombre.get(r.articulo_id, ''))[:30]:30} u={r.unidades:g} "
              f"(UxB {upb.get(r.articulo_id, '?')}) {'NC' if r.es_nc else ''} {'incluido' if incl else 'NO incluido en cfg'}")
    if d.empty:
        print("      (sin compras de artículos candidatos de esa línea)")
