#!/usr/bin/env python3
"""Separa los clientes con compra de cada vendedor en "de su cartera" y "de otro vendedor".

Cartera = `vendedor_predeterminado_id` del cliente en SIGMA (dim_cliente). Sirve para ver si la diferencia con el reporte
oficial (que solo cuenta la cartera, hipótesis) viene de clientes que le compran a un vendedor que no es su asignado.

Uso (raíz del repo, venv activo, ETL al día):
    python scripts/analisis/comparar_cartera.py                       # bimestre de hoy, corte = último día con ventas
    python scripts/analisis/comparar_cartera.py 2026-11-01 2026-11-27 # bimestre que empieza ese día y corte dado

Solo lee. Imprime la cartera por vendedor, luego por vendedor y categoría de cobertura el total del tablero y cuántos son
de cartera / de otros, la lista de clientes "ajenos", y lo mismo para cada línea de Club Faro.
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

s = load_settings()
store = Store(s.data_dir, s.store_format)
ini_ref = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
ini, fin = TB.bimestre_de(f"{ini_ref:%Y-%m}")
ventas = TB.cargar_ventas_rango(store, ini, fin)
corte = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else (TB.ultimo_dia_con_ventas(ventas) or ini)
dim_art, dim_vend, dim_cli = (store.read_table(t) for t in ("dim_articulo", "dim_vendedor", "dim_cliente"))
nombre = (dim_vend.drop_duplicates("vendedor_id").assign(i=lambda d: d["vendedor_id"].astype(str))
          .set_index("i")["nombre"].to_dict())

dc = dim_cli.drop_duplicates("cliente_id").assign(cliente_id=lambda d: d["cliente_id"].astype(str))
cartera = dc.set_index("cliente_id")["vendedor_predeterminado_id"].astype("object")
print(f"Bimestre {ini} – {fin} · corte {corte}")
print(f"Clientes en dim_cliente: {len(dc)} · con vendedor asignado: {int(cartera.notna().sum())}")
print("Clientes por vendedor asignado (cartera total, activos y no):")
print(cartera.value_counts().rename_axis("vendedor_asignado").rename("clientes").to_string(), "\n")


def etiquetar(df: pd.DataFrame) -> pd.DataFrame:
    df = df.assign(cliente_id=df["cliente_id"].astype(str), vendedor_id=df["vendedor_id"].astype(str))
    df["asignado"] = df["cliente_id"].map(cartera).fillna("").astype(str)
    df["de_cartera"] = df["asignado"] == df["vendedor_id"]
    return df


def resumen(df: pd.DataFrame, clave: str, etiqueta: str) -> None:
    print(f"\n=== {etiqueta} ===")
    filas = []
    for (vid, k), g in df.groupby(["vendedor_id", clave]):
        u = g.drop_duplicates("cliente_id")
        filas.append({"vendedor": f"{vid} {str(nombre.get(vid, '')).title()[:18]}", clave: k, "tablero": len(u),
                      "de_cartera": int(u["de_cartera"].sum()), "de_otro_vendedor": int((~u["de_cartera"]).sum())})
    if filas:
        print(pd.DataFrame(filas).to_string(index=False))


# --- Cobertura Unilever (criterio de unidades netas)
exc = CS.excepciones_cobertura(ini)
cc = etiquetar(TB.clientes_con_compra(ventas, dim_art, ini, corte, exc))
resumen(cc, "categoria", "COBERTURA Unilever (netas > 0)")
ajenos = cc[~cc["de_cartera"]].copy()
ajenos["asignado_nombre"] = ajenos["asignado"].map(lambda a: str(nombre.get(a, a)).title() if a else "(sin asignar)")
ajenos["cliente_nombre"] = ajenos["cliente_id"].map(dc.set_index("cliente_id")["nombre"])
print("\nClientes con compra que NO son de la cartera del vendedor (cobertura):")
print(ajenos[["vendedor_id", "categoria", "cliente_id", "cliente_nombre", "asignado", "asignado_nombre"]]
      .sort_values(["vendedor_id", "categoria", "cliente_id"]).to_string(index=False))

# --- Club Faro
obj0, cfg0 = store.read_table("obj_club_faro"), store.read_table("cfg_club_faro_articulo")
obj_cf, cfg_cf, lineas = CS.tablas_vigentes("club_faro", ini, obj0, cfg0)
cf = etiquetar(TB.club_faro_compras(ventas, dim_art, dim_cli, cfg_cf, ini, corte, lineas))
resumen(cf, "linea", "CLUB FARO (clientes distintos por línea)")
