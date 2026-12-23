"""Tablero Stock de Piso (gerentes y supervisor). La lógica está en `sigma_conn.stock`; acá solo hay diseño."""
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    HERE = Path(__file__).resolve().parent
except NameError:  # pragma: no cover
    HERE = Path.cwd() / "dashboards"
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

import auth_ui  # noqa: E402
import estilo_pej as E  # noqa: E402
from estilo import TXT, mostrar_logo  # noqa: E402
from sigma_conn import stock as SK  # noqa: E402
from sigma_conn import tableros as TB  # noqa: E402
from sigma_conn import transform as T  # noqa: E402
from sigma_conn.store import Store  # noqa: E402

# Hay depósitos que no son mercadería en piso (control, auxiliar, scrap, error, tránsito): no sumar "todos".
DEPOSITOS_POR_DEFECTO = ("01", "02", "44", "12")   # SALTA, MORILLO, CAFAYATE y SALTA-MORILLO (Juan, 2026-12-23)
COLOR_ROT = {"Mayor Rot.": "#40dd60", "Media Rot.": "#ffff40", "Baja Rot.": "#ff6464"}

_sesion = st.session_state.get("usuario")
if not _sesion or _sesion.get("rol") not in ("gerente", "supervisor") or _sesion.get("debe_cambiar"):
    st.error("Acceso restringido: entrá por dashboards/app.py con tu usuario y clave.")
    st.stop()


@st.cache_data(ttl=300, show_spinner="Leyendo stock…")
def cargar(data_dir: str, fmt: str, desde: date, hasta: date):
    s = Store(Path(data_dir), fmt)
    ventas = T.ventas_validas(TB.cargar_ventas_rango(s, desde, hasta))
    try:
        compras = s.read_table("ultima_compra")
    except FileNotFoundError:
        compras = None
    return (ventas[["articulo_id", "fecha", "unidades", "importe_neto"]], s.read_table("dim_articulo"),
            s.read_table("stock"), s.read_table("dim_deposito"), compras)


hoy = datetime.now(ZoneInfo("America/Argentina/Salta")).date()
meses = SK.meses_cerrados(hoy)
desde = pd.Period(meses[0]).start_time.date()
hasta = pd.Period(meses[-1]).end_time.date()
store = TB.abrir_store()
try:
    ventas, articulos, stock, depositos, compras = cargar(str(store.root), store.fmt, desde, hasta)
except FileNotFoundError as exc:
    st.info(f"Todavía no hay datos de stock: correr `python scripts/etl/run_etl.py --solo stock`. ({exc})")
    st.stop()

sb = st.sidebar
sb.divider()
proveedores = sorted(articulos["proveedor"].dropna().astype(str).unique())
ini = next((i for i, p in enumerate(proveedores) if "UNILEVER" in p.upper()), 0)
proveedor = sb.selectbox("Proveedor", proveedores, index=ini)
nombres = {str(r.deposito_id): str(r.descripcion) for r in depositos.itertuples()}
ids = sorted(set(stock["deposito_id"].astype(str)))
depos = sb.multiselect("Depósitos", ids, default=[i for i in ids if i in DEPOSITOS_POR_DEFECTO],
                       format_func=lambda i: f"{i} · {nombres.get(i, 'sin nombre')}")
auth_ui.bloque_usuario(_sesion)

d = SK.armar_tablero(articulos, stock, ventas, proveedor, meses, depos, compras)

mostrar_logo(180)
st.title("📦 Stock de Piso")
st.caption(f"{proveedor} · stock físico en bultos de la última actualización · venta neta sin IVA, promedio de "
           f"{SK.nombre_mes(meses[0])} a {SK.nombre_mes(meses[-1])}")
con_datos = set(pd.to_datetime(ventas["fecha"]).dt.strftime("%Y-%m"))
faltan = [SK.nombre_mes(m) for m in meses if m not in con_datos]
if faltan:
    st.warning("Faltan ventas de: " + ", ".join(faltan) + ". Los promedios quedan más bajos de lo real.")
if d.empty:
    st.info("Sin artículos con stock o ventas para ese proveedor.")
    st.stop()


def entero(x) -> str:
    return f"{x:,.0f}".replace(",", ".")


n = len(d)
c = st.columns(3)
E.tarjeta_kpi("Artículos", entero(n), "en detalle", donde=c[0])
E.tarjeta_kpi("Stock valorizado", TB.fmt_pesos(d["stock_valorizado"].sum()), "a costo de última compra", tono="verde", donde=c[1])
E.tarjeta_kpi("Venta ($/mes)", TB.fmt_pesos(d["venta_prom_pesos"].sum()), "promedio mensual", donde=c[2])
if compras is None:
    st.caption("Sin facturas de compra cargadas: el costo sale de la ficha de cada artículo.")
if d["sin_bulto"].any():
    st.caption(f"{int(d['sin_bulto'].sum())} artículo(s) sin unidades por bulto en SIGMA: se cuentan como 1.")
negativos = int((d["stock"] < 0).sum())
if negativos:
    st.caption(f"{negativos} artículo(s) con stock negativo en SIGMA: se muestran así y valen $0.")
st.divider()

MEDIDAS = {"Stock Valorizado": "stock_valorizado", "Promedio Venta $": "venta_prom_pesos"}


def torta(campo: str, titulo: str, clave: str, colores: dict | None = None, donde=None):
    with donde:
        medida = st.radio("Medida", list(MEDIDAS), horizontal=True, key=clave, label_visibility="collapsed")
        st.subheader(f"{medida} por {titulo}")
        g = d.groupby(campo, as_index=False)[MEDIDAS[medida]].sum().rename(columns={MEDIDAS[medida]: "valor"})
        g = g[g["valor"] > 0].sort_values("valor", ascending=False)
        if g.empty:
            st.info("Sin valores para graficar.")
            return
        g["pct"] = g["valor"] / g["valor"].sum()
        g["orden"] = range(len(g))
        g["monto"] = g["valor"].map(TB.fmt_pesos)
        escala = (alt.Scale(domain=list(colores), range=list(colores.values())) if colores
                  else alt.Scale(scheme="tableau20"))
        base = alt.Chart(g).encode(theta=alt.Theta("valor:Q", stack=True), order=alt.Order("orden:Q"))
        arcos = base.mark_arc(innerRadius=60, outerRadius=130).encode(
            color=alt.Color(f"{campo}:N", title=None, sort=g[campo].tolist(), scale=escala),
            tooltip=[alt.Tooltip(f"{campo}:N", title=titulo), alt.Tooltip("monto:N", title=medida),
                     alt.Tooltip("pct:Q", title="Participación", format=".1%")])
        rotulos = base.transform_filter("datum.pct >= 0.04").mark_text(radius=148, color=TXT).encode(
            text=alt.Text("pct:Q", format=".1%"))
        st.altair_chart(arcos + rotulos, use_container_width=True)


col1, col2 = st.columns(2)
torta("linea", "Segmento", "medida_seg", donde=col1)
torta("rotacion", "Rotación", "medida_rot", colores=COLOR_ROT, donde=col2)


def decimal(x) -> str:
    return f"{x:,.1f}".replace(",", "_").replace(".", ",").replace("_", ".")


def pintar(rot: str) -> str:
    return f"background-color: {COLOR_ROT[rot]}; color: {'#000' if rot == 'Media Rot.' else '#fff'}; font-weight: 600"


st.subheader("Resumen por Rotación")
r = SK.resumen_rotacion(d).rename(columns={"rotacion": "Rotación", "articulos": "Artículos", "stock_valorizado": "Stock Valorizado",
                                          "venta_pesos": "Venta ($/mes)", "participacion": "Partic. %"})
st.dataframe(r.style.map(pintar, subset=["Rotación"])
             .format({"Artículos": entero, "Stock Valorizado": TB.fmt_pesos, "Venta ($/mes)": TB.fmt_pesos,
                      "Partic. %": lambda x: E.formato_pct(100 * x)}), hide_index=True, use_container_width=True)

st.subheader(f"Detalle — {proveedor}")
buscar = st.text_input("🔍 Buscar en la tabla (código, descripción, proveedor, rotación, segmento o genérico)",
                       placeholder="Escribí para filtrar… p. ej. 2115, HELLMANNS, FABRICS o MAYOR").strip().upper()
meses_col = {m: SK.nombre_mes(m) for m in meses}
t = d.assign(venta=d["venta_prom_pesos"]).rename(columns={
    "acumulado": "% Acumulado", "participacion": "Participación", "articulo_id": "COD", "descripcion": "Desc",
    "stock": "Stock (bultos)", "precio_costo": "Precio Costo (bulto)", "fecha_costo": "Fecha compra", "stock_valorizado": "Stock Valorizado",
    "venta_prom_pesos": "Venta Promedio $", "venta_prom_u": "Venta Promedio (bultos)", **meses_col,
    "venta": "Venta", "rotacion": "Rotación ABC", "proveedor": "Tipo", "linea": "Segmento", "rubro": "Genérico"})
t = t[["% Acumulado", "Participación", "COD", "Desc", "Stock (bultos)", "Precio Costo (bulto)", "Fecha compra", "Stock Valorizado", "Venta Promedio $",
       "Venta Promedio (bultos)", *meses_col.values(), "Venta", "Rotación ABC", "Tipo", "Segmento", "Genérico"]]
if buscar:
    texto = t[["COD", "Desc", "Tipo", "Rotación ABC", "Segmento", "Genérico"]].astype(str).agg(" ".join, axis=1)
    t = t[texto.str.upper().str.contains(buscar, regex=False)]
t = t.reset_index(drop=True)

pesos = ["Precio Costo (bulto)", "Stock Valorizado", "Venta Promedio $", "Venta"]
formato = {**{c: TB.fmt_pesos for c in pesos}, **{c: decimal for c in ["Stock (bultos)", "Venta Promedio (bultos)", *meses_col.values()]},
           **{c: (lambda x: E.formato_pct(100 * x)) for c in ["% Acumulado", "Participación"]}}
estilo = t.style.format(formato).map(pintar, subset=["Rotación ABC"])
if len(t):
    estilo = estilo.apply(lambda col: [pintar(x) for x in t["Rotación ABC"]], subset=["% Acumulado"])
st.dataframe(estilo, hide_index=True, use_container_width=True, height=460)
st.caption(f"{len(t)} artículos")
st.download_button("Descargar tabla (CSV)", t.to_csv(index=False).encode("utf-8"),
                   file_name=f"stock_de_piso_{hoy:%Y%m%d}.csv", mime="text/csv")
