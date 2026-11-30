#!/usr/bin/env python3
"""Compara la cobertura Unilever (FOODS / HC / BPC) del tablero contra el Resumen oficial de Unilever del 30/11/2026,
probando variantes de criterio para ver cuál reproduce los números oficiales.

Uso (desde la raíz del repo, venv activo, con el ETL al día):
    python scripts/analisis/comparar_cobertura_oficial.py            # corte 2026-11-30
    python scripts/analisis/comparar_cobertura_oficial.py 2026-11-28 # otro corte

Solo lee. Los números oficiales son los de la hoja "Resumen Unilever 30-11-2026" (columnas FOODS, HC, BPC; una fila por vendedor).
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sigma_conn import load_settings  # noqa: E402
from sigma_conn import negocio as N  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

# vendedor -> (FOODS, HC, BPC) del reporte oficial
OFICIAL = {
    "101": (64, 56, 68), "102": (97, 86, 83), "103": (80, 85, 81), "105": (108, 100, 123), "107": (80, 97, 88),
    "110": (93, 92, 72), "114": (91, 95, 76), "115": (94, 97, 83), "117": (114, 134, 115),
    "100": (30, 34, 33), "119": (33, 34, 34), "120": (51, 43, 53), "111": (22, 22, 26), "122": (24, 28, 25),
    "118": (2, 2, 2), "126": (0, 1, 0),
}
CATS = ("FOOD", "HC", "BPC")          # mismo orden que OFICIAL (FOODS, HC, BPC)

s = load_settings()
store = Store(s.data_dir, s.store_format)
ini = date(2026, 11, 1)
corte = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 30)
ventas = TB.cargar_ventas_rango(store, ini, date(2026, 12, 31))
dim_art = store.read_table("dim_articulo")
dim_cli = store.read_table("dim_cliente")

v = T.ventas_para_objetivos(ventas, dim_art)
f = pd.to_datetime(v["fecha"])
v = v[(f >= pd.Timestamp(ini)) & (f <= pd.Timestamp(corte))].copy()
art = dim_art.drop_duplicates("articulo_id").assign(articulo_id=lambda d: d["articulo_id"].astype(str))
v["articulo_id"] = v["articulo_id"].astype(str)
v["categoria"] = v["articulo_id"].map(art.set_index("articulo_id")["categoria_cobertura"])
v = v[v["categoria"].isin(CATS)]
v["vendedor_id"], v["cliente_id"] = v["vendedor_id"].astype(str), v["cliente_id"].astype(str)
v["es_nc"] = v["es_nc"].astype(bool)
combos = set(T.COMBO_CATEGORIA) | set(art.loc[art["categoria_cobertura"].astype(str) == "COMBO_SIN_ASIGNAR", "articulo_id"])
cartera = dim_cli.drop_duplicates("cliente_id").assign(cliente_id=lambda d: d["cliente_id"].astype(str)) \
    .set_index("cliente_id")["vendedor_predeterminado_id"].astype(str)
print(f"Corte {corte} · {len(v)} ítems de Unilever FOOD/HC/BPC · origenes: {v['origen'].value_counts().to_dict()}\n")


def contar(d: pd.DataFrame) -> dict:
    g = d.groupby(["vendedor_id", "categoria"])["cliente_id"].nunique()
    return {vid: tuple(int(g.get((vid, c), 0)) for c in CATS) for vid in OFICIAL}


def neto_positivo(d: pd.DataFrame) -> pd.DataFrame:
    s_ = d.groupby(["vendedor_id", "categoria", "cliente_id"])["unidades"].transform("sum")
    return d[s_ > 0]


compra = v[~v["es_nc"] & (v["unidades"] > 0)]
variantes = {
    "0. criterio actual del tablero": compra,
    "1. sin combos": compra[~compra["articulo_id"].isin(combos)],
    "2. cliente con unidades NETAS > 0 (las NC restan)": neto_positivo(v).pipe(lambda d: d[~d["es_nc"] & (d["unidades"] > 0)]),
    "3. solo clientes de la cartera propia (vendedor predeterminado)": compra[compra["cliente_id"].map(cartera) == compra["vendedor_id"]],
    "4. sin combos + netas > 0": neto_positivo(v).pipe(lambda d: d[~d["es_nc"] & (d["unidades"] > 0) & ~d["articulo_id"].isin(combos)]),
}
# --- variantes sobre la base "netas > 0" (la mejor hasta ahora)
def neto_global(d: pd.DataFrame) -> pd.DataFrame:
    """NC de cualquier vendedor restan: neto por (cliente, categoría) sumando TODOS los vendedores."""
    s_ = d.groupby(["cliente_id", "categoria"])["unidades"].transform("sum")
    return d[s_ > 0]


def neto_importe(d: pd.DataFrame) -> pd.DataFrame:
    s_ = d.groupby(["vendedor_id", "categoria", "cliente_id"])["importe_neto"].transform("sum")
    return d[s_ > 0]


def solo_compras(d: pd.DataFrame) -> pd.DataFrame:
    return d[~d["es_nc"] & (d["unidades"] > 0)]


variantes["6. netas > 0 sumando TODOS los vendedores (NC de otro vendedor restan)"] = solo_compras(neto_global(v))
variantes["7. netas > 0 por IMPORTE en vez de unidades"] = solo_compras(neto_importe(v))
variantes["8. netas > 0 sin origen magento"] = solo_compras(neto_positivo(v[v["origen"] != "magento"]))
variantes["9. netas > 0 global + sin origen magento"] = solo_compras(neto_global(v[v["origen"] != "magento"]))
variantes["10. netas > 0 global + cartera propia"] = solo_compras(neto_global(v)).pipe(
    lambda d: d[d["cliente_id"].map(cartera) == d["vendedor_id"]])

for o in sorted(v["origen"].dropna().unique()):
    variantes[f"5. solo origen {o}"] = compra[compra["origen"] == o]

resultados = {}
for nombre, d in variantes.items():
    cnt = contar(d)
    absd = sum(abs(cnt[k][i] - OFICIAL[k][i]) for k in OFICIAL for i in range(3))
    sig = sum(cnt[k][i] - OFICIAL[k][i] for k in OFICIAL for i in range(3))
    exactas = sum(cnt[k][i] == OFICIAL[k][i] for k in OFICIAL for i in range(3))
    resultados[nombre] = (absd, sig, exactas, cnt)
print(f"{'variante':66} {'|dif| total':>11} {'dif neta':>9} {'exactas (de ' + str(3 * len(OFICIAL)) + ')':>16}")
for nombre, (absd, sig, ex, _) in sorted(resultados.items(), key=lambda kv: kv[1][0]):
    print(f"{nombre:66} {absd:11d} {sig:+9d} {ex:16d}")

mejor = min(resultados, key=lambda k: resultados[k][0])
print(f"\nDetalle de la variante más cercana: {mejor}   (FOODS/HC/BPC: tablero vs oficial)")
base = resultados["0. criterio actual del tablero"][3]
for vid in OFICIAL:
    a, b, o = base[vid], resultados[mejor][3][vid], OFICIAL[vid]
    print(f"  {vid}: oficial {o} | actual {a} | variante {b}")
