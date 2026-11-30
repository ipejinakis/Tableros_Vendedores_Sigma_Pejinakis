#!/usr/bin/env python3
"""11 Titulares: prueba combinaciones de reglas contra las marcas oficiales (111 clientes de los PDF 101/100/107).

Variables: inicio del período (1/8, 1/9, 1/10, 1/11), NC netas, suma de unidades por línea para Tradicionales (en vez de por
artículo), sacar de Trapiche Reserva los artículos "ALARIS". Cortes: 101/100 -> 27/11, 107 -> 28/11 (args 1 y 2 los cambian).
Imprime el ranking de variantes por diferencias (sin contar ELEMENTOS, que no es reproducible) y el detalle de la mejor.
Uso: python scripts/analisis/probar_reglas_titulares.py [corte101_100] [corte107]    (solo lee)
"""
from __future__ import annotations

import ast
import itertools
import sys
from datetime import date
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "src"))
from sigma_conn import config_campanas as CS  # noqa: E402
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import negocio as N  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

LINEAS = ["ALMA_MORA", "ALARIS", "DADA", "SMIRNOFF_ICE", "FINCA_LAS_MORAS", "LOS_ARBOLES", "SMIRNOFF_FLAVORS", "ANTARES",
          "DON_DAVID", "TRAPICHE_RESERVA", "GORDONS_FLAVOURS", "ELEMENTOS"]


def literal(archivo: str, nombre: str):
    arbol = ast.parse((RAIZ / "scripts" / "analisis" / archivo).read_text(encoding="utf-8"))
    for n in arbol.body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == nombre for t in n.targets):
            return ast.literal_eval(n.value)
    raise KeyError(nombre)


FLAGS = literal("comparar_titulares_clientes.py", "FLAGS")
OF_ = literal("comparar_clientes_oficial.py", "OFICIAL")
UNIVERSO = {"101": list(OF_["101"]), "100": list(OF_["100"]), "107": list(literal("comparar_elementos_107.py", "OF"))}
c1 = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 27)
c2 = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date(2026, 11, 28)
CORTE_CLI = {cli: (c2 if vend == "107" else c1) for vend, cs in UNIVERSO.items() for cli in cs}
OFICIAL = {(cli, LINEAS[int(i) - 1]) for vend, d in FLAGS.items() for cli, fl in d.items() for i in fl.split(",") if i}
CLIS = list(CORTE_CLI)

s = load_settings()
store = Store(s.data_dir, s.store_format)
ventas = TB.cargar_ventas_rango(store, date(2026, 7, 1), date(2026, 12, 31))
dim_art, dim_cli = store.read_table("dim_articulo"), store.read_table("dim_cliente")
cfg, _, _, _ = CS.titulares_vigentes(date(2026, 11, 1), store.read_table("cfg_11_titulares_articulo"))
v = T.ventas_para_objetivos(ventas, dim_art)
v = v.assign(articulo_id=v["articulo_id"].astype(str), cliente_id=v["cliente_id"].astype(str), es_nc=v["es_nc"].astype(bool),
             f=pd.to_datetime(v["fecha"]))
v = v[v["cliente_id"].isin(CLIS)]
v["corte"] = v["cliente_id"].map(CORTE_CLI).map(pd.Timestamp)
v = v[v["f"] <= v["corte"]]
ci = cfg[cfg["incluir"].astype(bool)].assign(articulo_id=lambda d: d["articulo_id"].astype(str))[["articulo_id", "linea"]].rename(columns={"linea": "linea_t"})
m0 = v.merge(ci, on="articulo_id", how="inner")
da = dim_art.drop_duplicates("articulo_id").assign(a=lambda d: d["articulo_id"].astype(str)).set_index("a")
m0["desc"] = m0["articulo_id"].map(da["descripcion"]).astype(str).str.upper()
m0["upb"] = pd.to_numeric(m0["articulo_id"].map(da["unidades_por_bulto"]), errors="coerce").fillna(1).clip(lower=1)
dc = dim_cli.drop_duplicates("cliente_id").assign(c=lambda d: d["cliente_id"].astype(str)).set_index("c")
m0["canal"] = m0["cliente_id"].map(dc["rubro_cod"]).astype("string").map(N.canal_titulares)


def calificados(inicio: date, neto: bool, suma_linea: bool, fix_trapiche: bool, sin_lata: bool = False, modo: str = "acum") -> set:
    """modo: 'acum' = el mínimo se mide acumulando todo el período; 'dia' = alcanza con UNA fecha de compra que llegue al mínimo;
    'mes' = alcanza con UN mes. En 'dia'/'mes' además se pide que el neto del período (con NC) del artículo/línea sea > 0."""
    m = m0[m0["f"] >= pd.Timestamp(inicio)]
    if fix_trapiche:
        m = m[~((m["linea_t"] == "TRAPICHE_RESERVA") & m["desc"].str.contains("ALARIS"))]
    if sin_lata:
        m = m[~((m["linea_t"] == "SMIRNOFF_ICE") & m["desc"].str.contains("LATA"))]
    base = ["cliente_id", "linea_t", "articulo_id", "canal", "upb"]
    mp = m[~m["es_nc"] & (m["unidades"] > 0)] if not neto or modo != "acum" else m
    clave = {"acum": None, "dia": m["f"].dt.strftime("%Y-%m-%d"), "mes": m["f"].dt.strftime("%Y-%m")}[modo]
    if modo == "acum":
        g = mp.groupby(base, as_index=False, dropna=False)["unidades"].sum() if neto else \
            m[~m["es_nc"] & (m["unidades"] > 0)].groupby(base, as_index=False, dropna=False)["unidades"].sum()
        gl = g
    else:
        pos = m[~m["es_nc"] & (m["unidades"] > 0)]
        k = pos["f"].dt.strftime("%Y-%m-%d" if modo == "dia" else "%Y-%m")
        g = pos.assign(k=k).groupby(base + ["k"], as_index=False, dropna=False)["unidades"].sum()
        gl = g
    por_caja = g["canal"].isin(N.TITULARES_CANALES_POR_CAJA)
    minimo = g["upb"].where(por_caja, float(N.TITULARES_UNIDADES_NO_AS))
    ok = set(map(tuple, g[g["unidades"] >= minimo][["cliente_id", "linea_t"]].to_numpy()))
    if suma_linea:
        cols = ["cliente_id", "linea_t"] + (["k"] if modo != "acum" else [])
        t = g[~por_caja].groupby(cols)["unidades"].sum().reset_index()
        ok |= set(map(tuple, t[t["unidades"] >= N.TITULARES_UNIDADES_NO_AS][["cliente_id", "linea_t"]].to_numpy()))
    if neto and modo != "acum":   # el neto del período por (cliente, línea) debe ser positivo
        net = m.groupby(["cliente_id", "linea_t"])["unidades"].sum()
        ok = {x for x in ok if net.get(x, 0) > 0}
    return ok


def dif(ok: set):
    a = {(c, l) for c, l in ok if l != "ELEMENTOS"}
    o = {(c, l) for c, l in OFICIAL if l != "ELEMENTOS"}
    return sorted(o - a), sorted(a - o)


res = []
for ini, neto, suma, fix, modo in itertools.product([date(2026, 9, 1), date(2026, 9, 14), date(2026, 9, 21), date(2026, 9, 25), date(2026, 9, 28), date(2026, 9, 29),
                                                    date(2026, 10, 1), date(2026, 10, 5)],
                                                   [True], [False, True], [True], ["acum"]):
    ok = calificados(ini, neto, suma, fix, False, modo)
    f1, f2 = dif(ok)
    res.append((len(f1) + len(f2), len(f1), len(f2), ini, neto, suma, fix, False, modo))
res.sort(key=lambda r: r[0])
print(f"Cortes: 101/100 {c1} · 107 {c2}. Marcas oficiales (sin ELEMENTOS): {len({x for x in OFICIAL if x[1] != 'ELEMENTOS'})}\n")
print(f"{'difs':>5} {'of SÍ/no':>9} {'of no/SÍ':>9}  inicio      NC netas  suma_línea  fix_trapiche  modo")
for r in res[:16]:
    print(f"{r[0]:5d} {r[1]:9d} {r[2]:9d}  {r[3]}  {str(r[4]):8}  {str(r[5]):10}  {str(r[6]):12}  {r[8]}")
mejor = res[0]
f1, f2 = dif(calificados(*mejor[3:]))
print(f"\n=== Mejor variante: inicio {mejor[3]} neto={mejor[4]} suma={mejor[5]} fix={mejor[6]} modo={mejor[8]} ===")
print("Oficial SÍ / nuestro no:", f1)
print("Oficial no / nuestro SÍ:", f2)
for tag, lst in (("SÍ/no", f1), ("no/SÍ", f2)):
    for cli, l in lst:
        mm = m0[(m0["cliente_id"] == cli) & (m0["linea_t"] == l) & (m0["f"] >= pd.Timestamp(mejor[3]))].sort_values("f")
        print(f"\n  [{tag}] {cli} {l} (canal {mm['canal'].iloc[0] if len(mm) else '?'}):")
        for r in mm.itertuples():
            print(f"     {r.f:%Y-%m-%d} art {r.articulo_id} {r.desc[:32]:32} u={r.unidades:g} UxB {r.upb:g} {'NC' if r.es_nc else ''}")
