"""Reglas del tablero Stock de Piso."""
from datetime import date

import pandas as pd
import pytest

from sigma_conn import etl, transform as T
from sigma_conn import stock as SK
from sigma_conn.store import Store

MESES = SK.meses_cerrados(date(2026, 12, 23))


def test_ultimos_seis_meses_cerrados():
    assert MESES == ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]
    assert SK.meses_cerrados(date(2027, 2, 1))[0] == "2026-08"


def _datos():
    art = pd.DataFrame({"articulo_id": list("ABCDE"), "descripcion": list("abcde"), "proveedor": ["U"] * 4 + ["OTRO"],
                        "linea": ["FABRICS"] * 5, "rubro": ["x"] * 5,
                        "costo_ultima_compra": [10.0, 8, 5, 5, 5], "unidades_por_bulto": [1.0, 1, 0, 1, 1]})
    stock = pd.DataFrame({"articulo_id": ["A", "A", "B", "C", "E"], "deposito_id": ["01", "09", "01", "01", "01"],
                          "stock_fisico": [100.0, 50, 2, -3, 7]})
    # venta del semestre: A 450, B 350, C 200 -> participaciones 45 %, 35 %, 20 %
    ventas = pd.DataFrame({"articulo_id": ["A", "B", "B", "C", "E", "A"],
                           "fecha": ["2026-06-10", "2026-07-01", "2026-11-30", "2026-08-05", "2026-08-05", "2026-12-01"],
                           "unidades": [60, 40, -4, 6, 1, 999], "importe_neto": [450.0, 390, -40, 200, 50, 9999]})
    return art, stock, ventas


def test_promedio_participacion_abc_y_substock():
    d = SK.armar_tablero(*_datos(), "U", MESES, ["01"]).set_index("articulo_id")
    assert list(d.index) == ["A", "B", "C"]                      # D no tiene nada y E es de otro proveedor
    assert d.loc["A", "venta_prom_u"] == 10 and d.loc["B", "venta_prom_u"] == 6      # la NC resta; diciembre no entra
    assert d["participacion"].tolist() == pytest.approx([0.45, 0.35, 0.20])
    assert d["abc"].tolist() == ["A", "B", "C"]                  # 45 % | 80 % | 100 %
    assert d["stock"].tolist() == [100, 2, -3]                   # solo el depósito 01
    assert d["precio_costo"].tolist() == [10, 8, 5]              # costo de la ficha
    assert d["stock_valorizado"].tolist() == [1000, 16, 0]
    assert d["sin_bulto"].tolist() == [False, False, True]
    r = SK.resumen_rotacion(d.reset_index())
    assert r["articulos"].tolist() == [1, 1, 1] and r["participacion"].sum() == pytest.approx(1)


def test_bultos_y_costo_de_la_ultima_compra():
    art, stock, ventas = _datos()
    art.loc[0, "unidades_por_bulto"] = 10
    compras = T.build_ultima_compra([
        {"id": 2, "comprobanteTipo": "FACTURA", "fechaIngreso": "2026-11-20",
         "items": [{"articuloId": "A", "cantidad": 5, "precioUnitario": 20, "descuento": 10},
                   {"articuloId": "A", "cantidad": 5, "precioUnitario": 0, "descuento": 0}]},
        {"id": 1, "comprobanteTipo": "FACTURA", "fechaIngreso": "2026-03-01",
         "items": [{"articuloId": "A", "cantidad": 5, "precioUnitario": 99, "descuento": 0}]},
        {"id": 3, "comprobanteTipo": "NOTA DE CRÉDITO", "fechaIngreso": "2026-12-01",
         "items": [{"articuloId": "A", "cantidad": 5, "precioUnitario": 1, "descuento": 0}]}])
    d = SK.armar_tablero(art, stock, ventas, "U", MESES, ["01"], compras).set_index("articulo_id")
    assert d.loc["A", "stock"] == 10 and d.loc["A", "venta_prom_u"] == 1        # 100 u. y 10 u./mes en bultos de 10
    assert d.loc["A", "precio_costo"] == pytest.approx(180)                     # 20 - 10 % = 18 por unidad
    assert d.loc["A", "stock_valorizado"] == pytest.approx(1800)
    assert d.loc["A", "fecha_costo"] == "2026-11-20" and d.loc["B", "precio_costo"] == 8


def test_sin_ventas_todo_es_baja_rotacion():
    art, stock, ventas = _datos()
    d = SK.armar_tablero(art, stock, ventas.iloc[0:0], "U", MESES)
    assert set(d["abc"]) == {"C"} and d["participacion"].sum() == 0


class _Api:
    def get_all(self, endpoint, params=None):
        if endpoint == "ExportStockDepositos":
            return [{"codigo": "01", "descripcion": "Salta"}]
        fila = {"articuloId": "196", "deposito": "01", "stock": 5, "stockFisico": 7, "stockReservado": 2, "stockBloqueado": 0}
        return [dict(fila, lote="x"), dict(fila, lote="y")]


def test_etl_stock_suma_lotes(tmp_path):
    store = Store(tmp_path, "csv")
    res = etl.run(_Api(), store, dde=date(2026, 12, 1), hta=date(2026, 12, 2), chunk_days=7, what="stock")
    assert res["rows"] == {"stock": 1, "dim_deposito": 1}
    s = store.read_table("stock")
    assert s.loc[0, "stock_fisico"] == 14 and str(s.loc[0, "deposito_id"]) == "01"


def test_depositos_vacios():
    assert list(T.build_dim_deposito([]).columns) == ["deposito_id", "descripcion"]
