"""Stock de Piso: cálculos del tablero (sin Streamlit y sin nada propio de SIGMA).

Para reusarlo con otra fuente (CHESS) alcanza con entregar estas tablas:
    articulos: articulo_id, descripcion, proveedor, linea, rubro, unidades_por_bulto, costo_ultima_compra
    compras:   articulo_id, fecha_compra, costo_unitario   (opcional: la última compra de cada artículo)
    stock:     articulo_id, deposito_id, stock_fisico
    ventas:    articulo_id, fecha, unidades, importe_neto   (sin anuladas; las NC restan)

Reglas (maqueta de Juan, 2026-12-23):
- Venta promedio = suma de los últimos 6 meses cerrados / 6 (unidades y $).
- Participación = venta promedio $ del artículo / venta promedio $ de su proveedor.
- ABC sobre el acumulado, de mayor a menor venta: A hasta 50 %, B hasta 85 %, C el resto.
- Cantidades SIEMPRE en bultos (unidades / unidades_por_bulto); el precio de costo es por bulto.
- Costo = el de la última compra; si no hay compra cargada, el costo de última compra de la ficha del artículo.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

MESES_PROMEDIO = 6
CORTE_A, CORTE_B = 0.50, 0.85
ROTACIONES = {"A": "Mayor Rot.", "B": "Media Rot.", "C": "Baja Rot."}
_NOMBRES_MES = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
                "Septiembre", "Octubre", "Noviembre", "Diciembre")


def meses_cerrados(corte: date, n: int = MESES_PROMEDIO) -> list[str]:
    """Los `n` meses completos anteriores al mes de `corte`, como 'YYYY-MM', del más viejo al más nuevo."""
    fin = pd.Period(corte, freq="M") - 1
    return [str(fin - i) for i in range(n - 1, -1, -1)]


def nombre_mes(mes: str) -> str:
    anio, m = mes.split("-")
    return f"{_NOMBRES_MES[int(m) - 1]} {anio}"


def _clave(s: pd.Series) -> pd.Series:
    return s.astype("string").str.strip()


def armar_tablero(articulos: pd.DataFrame, stock: pd.DataFrame, ventas: pd.DataFrame, proveedor: str,
                  meses: list[str], depositos: list[str] | None = None,
                  compras: pd.DataFrame | None = None) -> pd.DataFrame:
    """Una fila por artículo del proveedor que tenga stock o ventas en el período, ordenada por venta $."""
    art = articulos.assign(articulo_id=_clave(articulos["articulo_id"])).drop_duplicates("articulo_id")
    art = art[art["proveedor"] == proveedor].set_index("articulo_id")

    s = stock.assign(articulo_id=_clave(stock["articulo_id"]))
    if depositos is not None:
        s = s[_clave(s["deposito_id"]).isin(depositos)]
    s = s.groupby("articulo_id")["stock_fisico"].sum()

    v = ventas.assign(articulo_id=_clave(ventas["articulo_id"]),
                      mes=pd.to_datetime(ventas["fecha"]).dt.strftime("%Y-%m"))
    v = v[v["mes"].isin(meses) & v["articulo_id"].isin(art.index)]
    unid = v.pivot_table(index="articulo_id", columns="mes", values="unidades", aggfunc="sum")
    pesos = v.groupby("articulo_id")["importe_neto"].sum()

    d = art[["descripcion", "proveedor", "linea", "rubro"]].copy()
    d["stock"] = s.reindex(d.index).fillna(0.0)
    costo = pd.to_numeric(art["costo_ultima_compra"], errors="coerce")
    d["fecha_costo"] = pd.NA
    if compras is not None and len(compras):
        c = compras.assign(articulo_id=_clave(compras["articulo_id"])).set_index("articulo_id")
        ultimo = c["costo_unitario"].reindex(d.index)
        costo = ultimo.where(ultimo > 0, costo)
        d["fecha_costo"] = c["fecha_compra"].reindex(d.index).where(ultimo > 0)
    upb = pd.to_numeric(art["unidades_por_bulto"], errors="coerce")
    d["sin_bulto"] = ~(upb > 0)
    upb = upb.where(upb > 0, 1.0)
    d["stock_valorizado"] = d["stock"].clip(lower=0) * costo.fillna(0.0)
    d["precio_costo"] = costo.fillna(0.0) * upb          # por bulto
    d["stock"] = d["stock"] / upb                        # en bultos
    for m in meses:
        d[m] = (unid[m] if m in unid.columns else pd.Series(dtype=float)).reindex(d.index).fillna(0.0).astype(float) / upb
    d["venta_prom_u"] = d[meses].sum(axis=1) / len(meses)
    d["venta_prom_pesos"] = pesos.reindex(d.index).fillna(0.0).astype(float) / len(meses)
    d = d[(d["stock"] != 0) | (d[meses] != 0).any(axis=1) | (d["venta_prom_pesos"] != 0)]

    d = d.reset_index().sort_values(["venta_prom_pesos", "venta_prom_u", "articulo_id"],
                                    ascending=[False, False, True], kind="stable").reset_index(drop=True)
    positiva = d["venta_prom_pesos"].clip(lower=0)      # un neto negativo (más NC que ventas) no participa
    total = positiva.sum()
    d["participacion"] = positiva / total if total > 0 else 0.0
    d["acumulado"] = d["participacion"].cumsum()
    acum = d["acumulado"].round(9)
    d["abc"] = "C"
    if total > 0:
        d.loc[(acum <= CORTE_B) & (positiva > 0), "abc"] = "B"
        d.loc[(acum <= CORTE_A) & (positiva > 0), "abc"] = "A"
    d["rotacion"] = d["abc"].map(ROTACIONES)
    for c in ("linea", "rubro"):
        d[c] = d[c].astype("string").str.strip().replace("", pd.NA).fillna("SIN DATO")
    return d


def resumen_rotacion(d: pd.DataFrame) -> pd.DataFrame:
    g = d.groupby("rotacion").agg(articulos=("articulo_id", "size"), stock_valorizado=("stock_valorizado", "sum"),
                                  venta_pesos=("venta_prom_pesos", "sum"), participacion=("participacion", "sum"))
    return g.reindex(list(ROTACIONES.values())).fillna(0).reset_index()
