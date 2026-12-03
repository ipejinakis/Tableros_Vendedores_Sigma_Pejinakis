"""Capa de datos de los tableros (pandas puro, sin Streamlit, con tests).

Tablero de gerentes: facturación por vendedor frente a su escala del mes, premio en $ y corte por canal.
Toda cifra de objetivos sale de `ventas_para_objetivos` (sin anuladas, sin Depósito Morillo, sin heladeras y
muebles de Unilever; todos los canales, las NC restan).
"""
from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from dotenv import dotenv_values

from . import negocio as N
from . import objetivos as O
from .config_objetivos import DEFAULT as _CFG0, ConfigFact
from . import transform as T
from .store import Store

ROOT = Path(__file__).resolve().parents[2]

# api = pedidos que entran por la app de preventa (deviceId API), magento = Compre Ahora (UNILEVER-CA),
# directa = cargas directas en SIGMA y notas de crédito.
CANAL_POR_ORIGEN = {"api": "Axum", "magento": "Compre Ahora", "directa": "Directa"}
CANALES = ("Axum", "Compre Ahora", "Directa", "Otro")


# Semáforo de facturación (decidido por Juan, 2026-10-02: "semáforo en todo"). Siempre ícono + texto, nunca solo color.
#   verde    = ya alcanzó al menos el escalón 1
#   amarillo = todavía no, pero al ritmo actual llega al escalón 1
#   rojo     = al ritmo actual no llega al escalón 1
ESTADO_TXT = {"verde": "✔ Escalón alcanzado", "amarillo": "▲ En camino al escalón 1", "rojo": "✖ En riesgo"}
ESTADO_COLOR = {"verde": "#0ca30c", "amarillo": "#fab219", "rojo": "#d03b3b", "sin_objetivo": "#9a9a9a"}  # paleta de estados (fija)


def estado_facturacion(ev: dict) -> str:
    if ev["escalon"] > 0:
        return "verde"
    return "amarillo" if ev["escalones"][0]["proyeccion_alcanza"] else "rojo"


def canal_de_origen(origen) -> str:
    return CANAL_POR_ORIGEN.get(str(origen), "Otro")


# ----------------------------------------------------------------------------- acceso a datos
def abrir_store() -> Store:
    """Abre el Store leyendo SOLO SIGMA_DATA_DIR y SIGMA_STORE_FORMAT (variable de entorno o `.env`).
    No carga el token de la API en el proceso del tablero."""
    env = dotenv_values(ROOT / ".env")
    data_dir = Path(os.getenv("SIGMA_DATA_DIR") or env.get("SIGMA_DATA_DIR") or "./data")
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    fmt = (os.getenv("SIGMA_STORE_FORMAT") or env.get("SIGMA_STORE_FORMAT") or "parquet").strip().lower()
    return Store(data_dir, fmt)


def meses_disponibles(store: Store) -> list[str]:
    """Meses (AAAA-MM) con ventas cargadas, del más viejo al más nuevo."""
    carpeta = store.fact_dir("fact_ventas_item")
    return sorted(p.stem for p in carpeta.glob(f"*.{store.ext}")) if carpeta.exists() else []


def cargar_ventas_mes(store: Store, mes: str) -> pd.DataFrame:
    anio, m = (int(x) for x in mes.split("-"))
    desde = date(anio, m, 1)
    hasta = (pd.Timestamp(desde) + pd.offsets.MonthEnd(0)).date()
    return store.read_facts("fact_ventas_item", desde, hasta)


def ultimo_dia_con_ventas(ventas: pd.DataFrame) -> date | None:
    v = T.ventas_validas(ventas)
    return None if v.empty else pd.to_datetime(v["fecha"]).max().date()


# ----------------------------------------------------------------------------- facturación por vendedor
def facturacion_vendedores(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, dim_vendedor: pd.DataFrame,
                           corte: date, cfg: ConfigFact | None = None, feriados=None) -> tuple[pd.DataFrame, dict]:
    """Una fila por vendedor con escala de preventa (aunque no haya vendido) y un resumen.

    `ventas`: ventas del mes (fact_ventas_item). `corte`: último día contado (inclusive).
    `cfg`: configuración de objetivos del mes (escalas, premios, perfiles); sin ella rigen los valores de `negocio.py`.
    `feriados`: fechas que no cuentan como día de venta (sin ellas, solo los domingos).
    Devuelve (tabla, resumen). Las columnas de dinero son neto s/IVA en pesos."""
    cfg = cfg or _CFG0
    v = T.ventas_para_objetivos(ventas, dim_articulo)
    v = v[pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte)].copy()
    v["vendedor_id"] = v["vendedor_id"].astype("string")
    v["canal"] = v["origen"].map(canal_de_origen)

    por_canal = v.pivot_table(index="vendedor_id", columns="canal", values="importe_neto", aggfunc="sum", fill_value=0.0)
    for c in CANALES:
        if c not in por_canal.columns:
            por_canal[c] = 0.0
    por_canal = por_canal[list(CANALES)].astype(float)
    nombres = (dim_vendedor.drop_duplicates("vendedor_id").assign(vendedor_id=lambda d: d["vendedor_id"].astype("string"))
               .set_index("vendedor_id")["nombre"].to_dict()) if len(dim_vendedor) else {}

    filas = []
    for vid, perfil in sorted(cfg.vendedor_perfil.items()):
        canales = por_canal.loc[vid] if vid in por_canal.index else pd.Series(0.0, index=CANALES)
        vendido = float(canales.sum())
        ev = O.evaluar_facturacion(vendido, perfil, corte, cfg, feriados)
        e1, e2, e3 = (e["objetivo"] for e in ev["escalones"])
        sig = ev["siguiente"]
        estado = estado_facturacion(ev)
        sup_id = N.SUPERVISOR_VENDEDOR.get(vid)
        filas.append({
            "vendedor_id": vid, "vendedor": nombres.get(vid, vid), "perfil": perfil,
            "supervisor": N.SUPERVISORES.get(sup_id, "") if sup_id else "",
            "vendido": vendido, **{c: float(canales[c]) for c in CANALES},
            "objetivo_esc1": e1, "objetivo_esc2": e2, "objetivo_esc3": e3,
            "avance_esc1": vendido / e1, "pct_esc3": vendido / e3, "tick_esc1": e1 / e3, "tick_esc2": e2 / e3,
            "estado": estado, "estado_txt": ESTADO_TXT[estado],
            "escalon": ev["escalon"], "premio": ev["premio"], "premio_proyectado": ev["premio_proyectado"],
            "ritmo_diario": ev["ritmo_diario"], "proyeccion": ev["proyeccion"],
            "siguiente_escalon": sig["escalon"] if sig else None,
            "siguiente_objetivo": sig["objetivo"] if sig else None,
            "faltante_siguiente": sig["faltante"] if sig else 0.0,
            "media_necesaria": sig["media_necesaria"] if sig else 0.0,
        })
    tabla = pd.DataFrame(filas)

    fuera = por_canal.drop(index=[i for i in por_canal.index if i in cfg.vendedor_perfil])
    sin_escala = pd.DataFrame({"vendedor_id": fuera.index.astype(str), "vendido": fuera.sum(axis=1).to_numpy()})
    sin_escala["vendedor"] = sin_escala["vendedor_id"].map(lambda i: nombres.get(i, i))
    sin_escala = sin_escala[["vendedor_id", "vendedor", "vendido"]].sort_values("vendido", ascending=False).reset_index(drop=True)

    resumen = {
        "corte": corte, "dias_transcurridos": O.dias_transcurridos(corte, feriados), "dias_restantes": O.dias_restantes(corte, feriados),
        "total_con_escala": float(tabla["vendido"].sum()), "total_sin_escala": float(sin_escala["vendido"].sum()),
        "total_empresa": float(v["importe_neto"].sum()),
        "por_canal_empresa": {c: float(por_canal[c].sum()) for c in CANALES},
        "con_escalon": int((tabla["escalon"] > 0).sum()), "vendedores": len(tabla),
        "por_estado": {e: int((tabla["estado"] == e).sum()) for e in ESTADO_TXT},
        "premio_alcanzado": int(tabla["premio"].sum()), "premio_proyectado": int(tabla["premio_proyectado"].sum()),
        "sin_escala": sin_escala,
    }
    return tabla, resumen


# ----------------------------------------------------------------------------- ritmo del mes
def ritmo_mes(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, corte: date,
              vendedor_ids: list[str] | None = None, cfg: ConfigFact | None = None, feriados=None) -> pd.DataFrame:
    """Venta acumulada día por día del mes de `corte` frente a la ruta de cada escalón.

    Una fila por día calendario del mes. `acumulado` llega hasta `corte` (después es NaN).
    `esc1/esc2/esc3` = ruta recta hasta el objetivo del escalón: objetivo × (días de venta pasados / 26), tope 100 %
    (objetivo diario = mensual / 26; cada feriado del mes baja el 26 en uno y no cuenta como día pasado). Con varios vendedores, el acumulado y los objetivos se suman (la ruta es
    "si todos llegan a ese escalón"). Solo vendedores con escala de preventa."""
    cfg = cfg or _CFG0
    ids = [str(i) for i in (vendedor_ids if vendedor_ids else sorted(cfg.vendedor_perfil)) if str(i) in cfg.vendedor_perfil]
    v = T.ventas_para_objetivos(ventas, dim_articulo)
    v = v[v["vendedor_id"].astype("string").isin(ids)]
    primero = date(corte.year, corte.month, 1)
    ultimo = (pd.Timestamp(primero) + pd.offsets.MonthEnd(0)).date()
    dias = pd.date_range(primero, ultimo, freq="D")
    por_dia = v.assign(dia=pd.to_datetime(v["fecha"]).dt.normalize()).groupby("dia")["importe_neto"].sum()
    diario = por_dia.reindex(dias, fill_value=0.0)
    acumulado = diario.cumsum().where(dias <= pd.Timestamp(corte))
    objetivos = [sum(cfg.escalas[cfg.vendedor_perfil[i]][k] for i in ids) for k in range(3)]
    divisor = O.dias_objetivo_mes(corte.year, corte.month, feriados)
    fraccion = [min(O.dias_de_venta(primero, d.date(), feriados) / divisor, 1.0) for d in dias]
    out = pd.DataFrame({"fecha": dias, "acumulado": acumulado.to_numpy()})
    for k in range(3):
        out[f"esc{k + 1}"] = [objetivos[k] * f for f in fraccion]
    return out


# ----------------------------------------------------------------------------- cobertura (BPC / FOOD / HC)
# Semáforo de avance (Juan, 2026-10-09; reemplaza al de 2026-10-02 que comparaba contra el 80 % del avance esperado):
#   verde    = ya cumplió el objetivo
#   amarillo = todavía no, pero la proyección al ritmo actual lo cumple al cierre del período
#   rojo     = la proyección al ritmo actual no alcanza
# Proyección = avance ÷ avance esperado a hoy (lineal por días de venta). Es la misma lógica del semáforo de facturación.
ESTADO_AVANCE_TXT = {"verde": "✔ Objetivo cumplido", "amarillo": "▲ En camino al objetivo", "rojo": "✖ Proyección insuficiente"}
AYUDA_SEMAFORO_AVANCE = ("Semáforo: ✔ objetivo cumplido; ▲ en camino = todavía no lo cumplió pero, al ritmo actual, lo cumple al cierre; "
                         "✖ proyección insuficiente = al ritmo actual no llega. El tramo azul claro es lo que falta para llegar a la proyección al cierre.")
PROYECCION_TXT = "Proyección al ritmo actual"
ESTADO_CF_TXT = {**ESTADO_AVANCE_TXT, "sin_objetivo": "• Sin objetivo cargado"}   # Club Faro: vendedor de la base sin objetivo en el Excel


def bimestre_de(mes: str) -> tuple[date, date]:
    """Bimestre calendario (ene–feb, mar–abr, …, sep–oct, …) al que pertenece el mes AAAA-MM."""
    anio, m = (int(x) for x in mes.split("-"))
    m0 = m if m % 2 == 1 else m - 1
    inicio = date(anio, m0, 1)
    fin = (pd.Timestamp(date(anio, m0 + 1, 1)) + pd.offsets.MonthEnd(0)).date()
    return inicio, fin


def cargar_ventas_rango(store: Store, desde: date, hasta: date) -> pd.DataFrame:
    return store.read_facts("fact_ventas_item", desde, hasta)


def estado_avance(avance: float, esperado: float) -> str:
    """`avance` = logrado / objetivo; `esperado` = fracción del objetivo que debería llevar a hoy (0–1).
    Verde si ya cumplió; amarillo si lleva al menos lo esperado (la proyección cumple); rojo si no."""
    if avance >= 1:
        return "verde"
    return "amarillo" if avance >= esperado else "rojo"


def proyeccion_avance(avance: float, esperado: float) -> float:
    """Avance proyectado al cierre del período si sigue al ritmo actual: avance ÷ avance esperado a hoy (lineal por días de venta).
    Si todavía no hay avance esperado (primer día) no se puede proyectar y devuelve el avance actual."""
    return avance / esperado if esperado and esperado > 0 else avance


def agregar_proyeccion(df: pd.DataFrame, tope: float = 1.5) -> pd.DataFrame:
    """Columnas para dibujar el tramo de proyección en las barras de avance (necesita `avance`, `esperado_pct` y `estado`).

    `proyeccion_pct` (sin tope) y `proy_txt` ('120%' o '—'); `tramo_fin` = hasta dónde llega el tramo azul (tope `tope`, el mismo
    de las barras): solo si todavía no cumplió (avance < 1), hay objetivo y la proyección supera lo logrado; si no, es el avance."""
    d = df.copy()
    av = pd.to_numeric(d["avance"], errors="coerce").fillna(0.0)
    esp = pd.to_numeric(d["esperado_pct"], errors="coerce")
    proy = pd.Series([proyeccion_avance(a, e) if pd.notna(e) else float("nan") for a, e in zip(av, esp)], index=d.index, dtype=float)
    hay = proy.notna() & (d["estado"] != "sin_objetivo")
    d["proyeccion_pct"] = proy.where(hay)
    d["proy_txt"] = d["proyeccion_pct"].map(lambda p: "—" if pd.isna(p) else f"{p * 100:.0f}%")
    aplica = hay & (av < 1) & (proy > av)
    d["tramo_fin"] = av.clip(upper=tope).where(~aplica, proy.clip(upper=tope))
    d["tramo"] = PROYECCION_TXT
    return d


def fraccion_esperada(inicio: date, fin: date, corte: date, feriados=None) -> float:
    """Avance lineal esperado por días de venta (lun–sáb) entre `inicio` y `fin` (sin feriados), medido hasta `corte` inclusive."""
    total = O.dias_de_venta(inicio, fin, feriados)
    if total == 0:
        return 1.0
    return min(O.dias_de_venta(inicio, min(corte, fin), feriados) / total, 1.0)


def clientes_con_compra(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, inicio: date, corte: date,
                        excepciones: dict | None = None) -> pd.DataFrame:
    """Una fila por (vendedor, categoría, cliente) con unidades NETAS > 0 de la categoría entre `inicio` y `corte`.

    Criterio del reporte oficial de Unilever: las notas de crédito restan unidades; si la NC deja al cliente en 0 o menos
    en esa categoría, ya no cuenta (si devolvió solo una parte, sigue contando). Además hace falta al menos una compra
    (no NC) con unidades > 0. Se parte de `ventas_para_objetivos` (sin anuladas, sin Morillo, sin VARIOS de Unilever).
    La categoría sale de `categoria_cobertura` (los combos van a la de su asignación); los combos sin asignar no cuentan."""
    v = T.ventas_para_objetivos(ventas, dim_articulo)
    f = pd.to_datetime(v["fecha"])
    v = v[(f >= pd.Timestamp(inicio)) & (f <= pd.Timestamp(corte))]
    cat = dim_articulo.drop_duplicates("articulo_id").assign(articulo_id=lambda d: d["articulo_id"].astype("string")) \
        .set_index("articulo_id")["categoria_cobertura"]
    if excepciones:       # artículos que los supervisores reasignaron a otra categoría (o a ninguna) en este bimestre
        cat = cat.astype("object")
        for a, c in excepciones.items():
            cat.loc[str(a)] = None if c == "NINGUNA" else c
    v = v.assign(categoria=v["articulo_id"].astype("string").map(cat), vendedor_id=v["vendedor_id"].astype("string"))
    v = v[v["categoria"].isin(N.CATEGORIAS_COBERTURA)]
    v = v.assign(_compra=~v["es_nc"].astype(bool) & (v["unidades"] > 0))
    g = v.groupby(["vendedor_id", "categoria", "cliente_id"], as_index=False).agg(
        neto=("unidades", "sum"), compro=("_compra", "any"))
    return g[g["compro"] & (g["neto"] > 0)][["vendedor_id", "categoria", "cliente_id"]].reset_index(drop=True)


def cobertura_vendedores(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, dim_vendedor: pd.DataFrame,
                         obj_cobertura: pd.DataFrame, inicio: date, fin: date, corte: date,
                         excepciones: dict | None = None, feriados=None) -> tuple[pd.DataFrame, dict]:
    """Cobertura (clientes con compra) por vendedor y categoría contra su objetivo del bimestre.

    Devuelve (tabla, resumen). La tabla trae una fila por (vendedor con objetivo × categoría), aunque no tenga clientes.
    El resumen trae, por categoría, los clientes distintos de TODA la distribuidora frente al objetivo total."""
    cc = clientes_con_compra(ventas, dim_articulo, inicio, corte, excepciones)
    por_vc = cc.groupby(["vendedor_id", "categoria"])["cliente_id"].nunique()
    esperado = fraccion_esperada(inicio, fin, corte, feriados)
    nombres = (dim_vendedor.drop_duplicates("vendedor_id").assign(vendedor_id=lambda d: d["vendedor_id"].astype("string"))
               .set_index("vendedor_id")["nombre"].to_dict()) if len(dim_vendedor) else {}
    filas = []
    for r in obj_cobertura.itertuples():
        vid, cat = str(r.vendedor_id), str(r.categoria)
        clientes = int(por_vc.get((vid, cat), 0))
        objetivo = float(r.objetivo)
        avance = clientes / objetivo if objetivo else 0.0
        estado = estado_avance(avance, esperado)
        filas.append({
            "vendedor_id": vid, "vendedor": nombres.get(vid, vid), "grupo": r.grupo, "categoria": cat,
            "clientes": clientes, "objetivo": objetivo, "avance": avance, "esperado_pct": esperado,
            "esperado_clientes": objetivo * esperado, "faltan": max(objetivo - clientes, 0.0),
            "estado": estado, "estado_txt": ESTADO_AVANCE_TXT[estado],
        })
    tabla = pd.DataFrame(filas)
    por_cat = {}
    for cat in N.CATEGORIAS_COBERTURA:
        sub = obj_cobertura[obj_cobertura["categoria"] == cat]
        total = float(sub["total_distribuidora"].iloc[0]) if len(sub) else 0.0
        clientes = int(cc.loc[cc["categoria"] == cat, "cliente_id"].nunique())
        av = clientes / total if total else 0.0
        por_cat[cat] = {"clientes": clientes, "objetivo": total, "avance": av, "esperado_clientes": total * esperado,
                        "estado": estado_avance(av, esperado)}
    resumen = {"inicio": inicio, "fin": fin, "corte": corte, "esperado_pct": esperado, "por_categoria": por_cat,
               "periodo": str(obj_cobertura["periodo"].iloc[0]) if len(obj_cobertura) else ""}
    return tabla, resumen


# ----------------------------------------------------------------------------- Mis Ventas (campañas Unilever)
def mis_ventas_vendedores(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, dim_vendedor: pd.DataFrame,
                          obj_mis_ventas: pd.DataFrame, cfg_campana: pd.DataFrame,
                          inicio: date, fin: date, corte: date, nombres_camp: dict | None = None, feriados=None) -> pd.DataFrame:
    """Avance de cada vendedor en cada campaña de Mis Ventas contra su target del bimestre.

    Una fila por fila de `obj_mis_ventas` (vendedor × campaña × tipo). Los artículos de cada campaña salen de
    `cfg_campana` (solo los de `incluir=True`). **COBERTURA** = clientes distintos con al menos una compra de la
    campaña (sin NC, unidades > 0); **VOLUMEN** = unidades netas de la campaña (las NC restan). Mismas reglas de
    base que el resto de los objetivos (`ventas_para_objetivos`, todos los canales). Semáforo = `estado_avance`.
    `nombres_camp`: {clave de campaña: nombre} del bimestre (sin él, las de `negocio.py`)."""
    nombres_camp = N.CAMPANA_NOMBRE if nombres_camp is None else nombres_camp
    v = T.ventas_para_objetivos(ventas, dim_articulo)
    f = pd.to_datetime(v["fecha"])
    v = v[(f >= pd.Timestamp(inicio)) & (f <= pd.Timestamp(corte))].copy()
    v["articulo_id"] = v["articulo_id"].astype("string")
    v["vendedor_id"] = v["vendedor_id"].astype("string")
    cfg = cfg_campana[cfg_campana["incluir"].astype(bool)][["articulo_id", "campana"]].astype({"articulo_id": "string"})
    vc = v.merge(cfg, on="articulo_id", how="inner")
    unidades = vc.groupby(["vendedor_id", "campana"])["unidades"].sum()
    compras = vc[~vc["es_nc"].astype(bool) & (vc["unidades"] > 0)]
    clientes = compras.groupby(["vendedor_id", "campana"])["cliente_id"].nunique()
    esperado = fraccion_esperada(inicio, fin, corte, feriados)
    nombres = (dim_vendedor.drop_duplicates("vendedor_id").assign(vendedor_id=lambda d: d["vendedor_id"].astype("string"))
               .set_index("vendedor_id")["nombre"].to_dict()) if len(dim_vendedor) else {}
    filas = []
    for r in obj_mis_ventas.itertuples():
        vid, camp, tipo = str(r.vendedor_id), str(r.campana), str(r.tipo)
        logrado = float(clientes.get((vid, camp), 0)) if tipo == "COBERTURA" else float(unidades.get((vid, camp), 0.0))
        target = float(r.target)
        avance = logrado / target if target else 0.0
        estado = estado_avance(avance, esperado)
        unidad = "clientes" if tipo == "COBERTURA" else "unidades"
        filas.append({
            "vendedor_id": vid, "vendedor": nombres.get(vid, vid), "campana": camp,
            "campana_nombre": nombres_camp.get(camp, camp), "tipo": tipo, "unidad": unidad,
            "panel": f"{nombres_camp.get(camp, camp)} · {tipo.lower()} ({unidad})",
            "logrado": logrado, "target": target, "avance": avance, "esperado_pct": esperado,
            "esperado_valor": target * esperado, "faltan": max(target - logrado, 0.0),
            "estado": estado, "estado_txt": ESTADO_AVANCE_TXT[estado],
        })
    return pd.DataFrame(filas)


RESUMEN_MV_COLUMNAS = ["vendedor_id", "vendedor", "objetivo", "avance", "pct_avance", "proyectado", "pct_proyeccion", "media_necesaria"]


def resumen_mis_ventas(mv: pd.DataFrame, tipo: str) -> pd.DataFrame:
    """Resumen de Mis Ventas por vendedor para un tipo (`COBERTURA` = clientes, `VOLUMEN` = unidades).

    Suma las campañas de cada vendedor: `objetivo` = suma de los targets; `avance` = suma de lo logrado; `proyectado` = suma de
    lo que cada campaña llegaría a lograr al cierre del bimestre al ritmo actual (logrado ÷ avance esperado a hoy; si todavía no
    hay avance esperado, lo logrado). `pct_avance` = avance ÷ objetivo y `pct_proyeccion` = proyectado ÷ objetivo (fracciones; NaN sin
    objetivo). `media_necesaria` = avance actual ÷ objetivo (definición de Juan, 2026-10-09: es el mismo número que `pct_avance`).
    Acepta la tabla de `mis_ventas_vendedores` (columna `target`) o la de la vista del vendedor (renombrada a `objetivo`)."""
    d = mv[mv["tipo"] == tipo]
    if d.empty:
        return pd.DataFrame(columns=RESUMEN_MV_COLUMNAS)
    col_obj = "target" if "target" in d.columns else "objetivo"
    esp = pd.to_numeric(d["esperado_pct"], errors="coerce")
    d = d.assign(_obj=pd.to_numeric(d[col_obj], errors="coerce"), _lg=pd.to_numeric(d["logrado"], errors="coerce"))
    d["_proy"] = d["_lg"].where(~(esp > 0), d["_lg"] / esp.where(esp > 0, 1.0))
    g = d.groupby(["vendedor_id", "vendedor"], as_index=False, sort=False).agg(
        objetivo=("_obj", "sum"), avance=("_lg", "sum"), proyectado=("_proy", "sum"))
    hay = g["objetivo"] > 0
    g["pct_avance"] = (g["avance"] / g["objetivo"]).where(hay)
    g["pct_proyeccion"] = (g["proyectado"] / g["objetivo"]).where(hay)
    g["media_necesaria"] = g["pct_avance"]
    return g[RESUMEN_MV_COLUMNAS].sort_values("vendedor").reset_index(drop=True)


def ventas_sin_escala(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, dim_vendedor: pd.DataFrame, corte: date,
                      vendedor_ids) -> pd.DataFrame:
    """Venta neta del mes hasta `corte` por vendedor (y por canal) para vendedores SIN escala de preventa.

    Una fila por vendedor pedido (aunque no haya vendido): vendedor_id, vendedor, vendido y una columna por canal.
    Misma base que la facturación (`ventas_para_objetivos`)."""
    ids = [str(i) for i in vendedor_ids]
    v = T.ventas_para_objetivos(ventas, dim_articulo)
    v = v[pd.to_datetime(v["fecha"]) <= pd.Timestamp(corte)].copy()
    v["vendedor_id"] = v["vendedor_id"].astype("string")
    v = v[v["vendedor_id"].isin(ids)]
    v["canal"] = v["origen"].map(canal_de_origen)
    pc = v.pivot_table(index="vendedor_id", columns="canal", values="importe_neto", aggfunc="sum", fill_value=0.0) \
        if not v.empty else pd.DataFrame()
    nombres = (dim_vendedor.drop_duplicates("vendedor_id").assign(vendedor_id=lambda d: d["vendedor_id"].astype("string"))
               .set_index("vendedor_id")["nombre"].to_dict()) if len(dim_vendedor) else {}
    filas = []
    for vid in ids:
        r = {c: float(pc.loc[vid, c]) if (vid in pc.index and c in pc.columns) else 0.0 for c in CANALES}
        filas.append({"vendedor_id": vid, "vendedor": nombres.get(vid, vid), "vendido": float(sum(r.values())), **r})
    return pd.DataFrame(filas, columns=["vendedor_id", "vendedor", "vendido", *CANALES])


# ----------------------------------------------------------------------------- Club Faro (Peñaflor)
def tipo_cliente(rubro_cod) -> str:
    """AS (autoservicio), TRAD (K+T: kioscos, maxikioscos, almacenes, maxi almacenes) u OTRO (vinotecas, tiendas de
    bebidas, mayoristas, sin rubro...) según el rubro del cliente en SIGMA. OTRO no cuenta en ninguna línea de Club Faro."""
    r = str(rubro_cod).strip()
    return "AS" if r in N.RUBROS_AS else "TRAD" if r in N.RUBROS_KT else "OTRO"


def club_faro_compras(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, dim_cliente: pd.DataFrame,
                      cfg_art: pd.DataFrame, inicio: date, corte: date, lineas: dict | None = None) -> pd.DataFrame:
    """Compras que cuentan para Club Faro: una fila por (vendedor, línea, cliente, artículo) entre `inicio` y `corte`.

    Compra válida = ítem de `ventas_para_objetivos` que no es nota de crédito y tiene unidades > 0 (con 1 unidad alcanza),
    de un cliente cuyas unidades netas en la línea (las NC restan) son > 0; solo artículos con INCLUIR = S. Solo cuentan los clientes de la cartera del vendedor. El cliente tiene que ser del tipo que pide la línea (AS, TRAD = K+T, o AS+TRAD según su rubro).
    `lineas`: catálogo de líneas del bimestre (sin él, el de `negocio.py`)."""
    lineas = N.CLUB_FARO_LINEAS if lineas is None else lineas
    v = T.ventas_para_objetivos(ventas, dim_articulo)
    f = pd.to_datetime(v["fecha"])
    v = v[(f >= pd.Timestamp(inicio)) & (f <= pd.Timestamp(corte))]
    art = cfg_art[cfg_art["incluir"].astype(bool)][["articulo_id", "linea"]].rename(columns={"linea": "linea_cf"}).assign(
        articulo_id=lambda d: d["articulo_id"].astype("string"))   # `linea` ya existe en ventas (línea de SIGMA)
    v = v.assign(articulo_id=v["articulo_id"].astype("string"), vendedor_id=v["vendedor_id"].astype("string"),
                 cliente_id=v["cliente_id"].astype("string"))
    v = v.merge(art, on="articulo_id", how="inner")
    # mismo producto con dos códigos: se cuenta una sola vez (p. ej. 2040 = 1026)
    v["articulo_id"] = v["articulo_id"].replace(N.CLUB_FARO_ARTICULO_EQUIVALENTE)
    rubro = dim_cliente.drop_duplicates("cliente_id").assign(cliente_id=lambda d: d["cliente_id"].astype("string")) \
        .set_index("cliente_id")["rubro_cod"]
    v["tipo_cliente"] = v["cliente_id"].map(rubro).map(tipo_cliente)
    # Peñaflor mide por cartera: el cliente cuenta solo para el vendedor al que está asignado en SIGMA (validado con el
    # avance oficial: al 100 le facturó a dos clientes de otras carteras y el oficial le muestra 0). Sin la columna, no filtra.
    if "vendedor_predeterminado_id" in dim_cliente.columns:
        cartera = dim_cliente.drop_duplicates("cliente_id").assign(cliente_id=lambda d: d["cliente_id"].astype("string")) \
            .set_index("cliente_id")["vendedor_predeterminado_id"].astype("string")
        v = v[v["cliente_id"].map(cartera).fillna("") == v["vendedor_id"]]
    # AS+TRAD = la línea cuenta clientes AS y K+T (los de tipo OTRO no cuentan en ninguna línea)
    pide = v["linea_cf"].map(lambda k: lineas[k]["tipo_cliente"])
    v = v[(v["tipo_cliente"] == pide) | ((pide == "AS+TRAD") & v["tipo_cliente"].isin(["AS", "TRAD"]))]
    # NC restan (criterio del avance oficial de Peñaflor): el cliente cuenta en la línea si sus unidades NETAS son > 0
    # (sumando los artículos de la línea). Después, los pares (cliente, artículo) son los de compras reales (no NC, > 0).
    v = v.assign(_compra=~v["es_nc"].astype(bool) & (v["unidades"] > 0))
    neto = v.groupby(["vendedor_id", "linea_cf", "cliente_id"])["unidades"].transform("sum")
    v = v[v["_compra"] & (neto > 0)]
    return v[["vendedor_id", "linea_cf", "cliente_id", "articulo_id"]].rename(columns={"linea_cf": "linea"}) \
        .drop_duplicates().reset_index(drop=True)


def club_faro_vendedores(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, dim_cliente: pd.DataFrame,
                         dim_vendedor: pd.DataFrame, cfg_art: pd.DataFrame, obj: pd.DataFrame,
                         inicio: date, fin: date, corte: date, lineas: dict | None = None,
                         feriados=None) -> tuple[pd.DataFrame, dict]:
    """Avance de Club Faro por vendedor y línea contra su objetivo (clientes con compra) y lo que falta.

    Líneas con modo `clientes`: clientes distintos con compra. Línea `cliente_sku` (blancos dulces): cada par
    (cliente, SKU) suma 1. Devuelve (tabla, resumen); la tabla trae una fila por (vendedor con objetivo × línea), con
    las mismas columnas de semáforo que cobertura (`logrado`, `objetivo`, `avance`, `esperado_valor`, `faltan`, `estado`)."""
    lineas = N.CLUB_FARO_LINEAS if lineas is None else lineas
    compras = club_faro_compras(ventas, dim_articulo, dim_cliente, cfg_art, inicio, corte, lineas)
    logrado = {}
    for (vid, linea), g in compras.groupby(["vendedor_id", "linea"]):
        modo = lineas[linea]["modo"]
        logrado[(str(vid), linea)] = int(g["cliente_id"].nunique() if modo == "clientes" else len(g))
    esperado = fraccion_esperada(inicio, fin, corte, feriados)
    nombres = (dim_vendedor.drop_duplicates("vendedor_id").assign(vendedor_id=lambda d: d["vendedor_id"].astype("string"))
               .set_index("vendedor_id")["nombre"].to_dict()) if len(dim_vendedor) else {}
    filas = []
    for r in obj[obj["vendedor_id"].astype(str) != ""].itertuples():
        vid, linea = str(r.vendedor_id), str(r.linea)
        lg = logrado.get((vid, linea), 0)
        objetivo = float(r.objetivo)
        avance = lg / objetivo if objetivo else 0.0
        estado = estado_avance(avance, esperado)
        filas.append({
            "vendedor_id": vid, "vendedor": nombres.get(vid) or r.nombre_excel, "nombre_excel": r.nombre_excel,
            "supervisor": r.supervisor_excel,
            "linea": linea, "panel": lineas[linea]["nombre"], "tipo_cliente": r.tipo_cliente,
            "logrado": lg, "objetivo": objetivo, "avance": avance, "esperado_pct": esperado,
            "esperado_valor": objetivo * esperado, "faltan": max(objetivo - lg, 0.0),
            "estado": estado, "estado_txt": ESTADO_AVANCE_TXT[estado], "supuesto": bool(r.supuesto)})
    # Vendedores de la base que compraron-vendieron la línea pero no tienen objetivo en el Excel: aparecen igual
    con_obj = {(f["vendedor_id"], f["linea"]) for f in filas}
    for (vid, linea), lg in sorted(logrado.items()):
        if (vid, linea) in con_obj or lg <= 0 or vid not in nombres:
            continue
        filas.append({
            "vendedor_id": vid, "vendedor": nombres[vid], "nombre_excel": "", "supervisor": "",
            "linea": linea, "panel": lineas[linea]["nombre"], "tipo_cliente": lineas[linea]["tipo_cliente"],
            "logrado": lg, "objetivo": 0.0, "avance": 0.0, "esperado_pct": float("nan"),
            "esperado_valor": 0.0, "faltan": 0.0,
            "estado": "sin_objetivo", "estado_txt": ESTADO_CF_TXT["sin_objetivo"], "supuesto": False})
    tabla = pd.DataFrame(filas)
    por_linea = {}
    for linea in lineas:
        sub = tabla[(tabla["linea"] == linea) & (tabla["objetivo"] > 0)] if len(tabla) else tabla
        lg, ob = (float(sub["logrado"].sum()), float(sub["objetivo"].sum())) if len(sub) else (0.0, 0.0)
        av = lg / ob if ob else 0.0
        por_linea[linea] = {"logrado": lg, "objetivo": ob, "avance": av, "faltan": max(ob - lg, 0.0),
                            "esperado_valor": ob * esperado, "estado": estado_avance(av, esperado)}
    resumen = {"inicio": inicio, "fin": fin, "corte": corte, "esperado_pct": esperado, "por_linea": por_linea,
               "periodo": str(obj["periodo"].iloc[0]) if len(obj) else ""}
    return tabla, resumen


# ----------------------------------------------------------------------------- 11 Titulares (Peñaflor, distribuidor)
def titulares_compras(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, dim_cliente: pd.DataFrame,
                      cfg_art: pd.DataFrame, inicio: date, corte: date) -> pd.DataFrame:
    """Clientes que califican en cada línea de 11 Titulares: una fila por (cliente, línea) con canal y subcanal.

    Base: `ventas_para_objetivos` entre `inicio` y `corte`, solo artículos con INCLUIR. Las NC RESTAN: se suman las unidades
    netas del cliente por artículo (validado contra el oficial de Peñaflor, noviembre 2026).
    Un cliente califica en una línea si, en UN mismo artículo de la línea, su neto llega al mínimo de su canal: Autoservicios y
    OP & VTK = 1 caja cerrada/bulto (unidades >= unidades por bulto); Tradicionales = 3 unidades iguales, mismo SKU
    (`TITULARES_UNIDADES_NO_AS`)."""
    v = T.ventas_para_objetivos(ventas, dim_articulo)
    f = pd.to_datetime(v["fecha"])
    v = v[(f >= pd.Timestamp(inicio)) & (f <= pd.Timestamp(corte))]       # con NC: restan
    art = cfg_art[cfg_art["incluir"].astype(bool)][["articulo_id", "linea"]].rename(columns={"linea": "linea_t"}).assign(
        articulo_id=lambda d: d["articulo_id"].astype("string"))   # `linea` ya existe en ventas (línea de SIGMA)
    v = v.assign(articulo_id=v["articulo_id"].astype("string"), cliente_id=v["cliente_id"].astype("string")).merge(
        art, on="articulo_id", how="inner")
    cols = ["cliente_id", "linea", "canal", "subcanal"]
    if v.empty:
        return pd.DataFrame(columns=cols)
    g = v.groupby(["cliente_id", "linea_t", "articulo_id"], as_index=False)["unidades"].sum()
    da = dim_articulo.drop_duplicates("articulo_id").assign(articulo_id=lambda d: d["articulo_id"].astype("string"))
    upb = da.set_index("articulo_id")["unidades_por_bulto"] if "unidades_por_bulto" in da.columns else pd.Series(dtype=float)
    g["upb"] = pd.to_numeric(g["articulo_id"].map(upb), errors="coerce").fillna(1).clip(lower=1)
    dc = dim_cliente.drop_duplicates("cliente_id").assign(cliente_id=lambda d: d["cliente_id"].astype("string")).set_index("cliente_id")
    g["rubro_cod"] = g["cliente_id"].map(dc["rubro_cod"]).astype("string")
    g["canal"] = g["rubro_cod"].map(N.canal_titulares)
    g["subcanal"] = g["rubro_cod"].map(N.TITULARES_SUBCANAL_RUBRO)
    minimo = g["upb"].where(g["canal"].isin(N.TITULARES_CANALES_POR_CAJA), float(N.TITULARES_UNIDADES_NO_AS))
    ok = g[g["unidades"] >= minimo]
    return ok.rename(columns={"linea_t": "linea"})[cols].drop_duplicates(["cliente_id", "linea"]).reset_index(drop=True)


def trimestre_de(mes_o_fecha) -> tuple[date, date]:
    """Trimestre calendario (ene–mar, abr–jun, jul–sep, oct–dic) al que pertenece el mes 'AAAA-MM' o la fecha dada."""
    if isinstance(mes_o_fecha, str):
        anio, m = (int(x) for x in mes_o_fecha.split("-"))
    else:
        anio, m = mes_o_fecha.year, mes_o_fecha.month
    m0 = 3 * ((m - 1) // 3) + 1
    return date(anio, m0, 1), (pd.Timestamp(date(anio, m0 + 2, 1)) + pd.offsets.MonthEnd(0)).date()


def esperado_hitos(hitos, inicio: date, corte: date, feriados=None) -> float:
    """Valor acumulado esperado a `corte` según los objetivos ACUMULADOS por mes (`hitos`, uno por mes desde `inicio`):
    dentro de cada mes se interpola por días de venta entre el hito anterior (0 al arrancar) y el de ese mes."""
    if corte < inicio:
        return 0.0
    previo = 0.0
    for k, h in enumerate(hitos):
        m0 = inicio.month - 1 + k
        ini_k = date(inicio.year + m0 // 12, m0 % 12 + 1, 1)
        fin_k = (pd.Timestamp(ini_k) + pd.offsets.MonthEnd(0)).date()
        if corte > fin_k:
            previo = float(h)
            continue
        return previo + (float(h) - previo) * fraccion_esperada(ini_k, fin_k, corte, feriados)
    return previo


def titulares_resumen(ventas: pd.DataFrame, dim_articulo: pd.DataFrame, dim_cliente: pd.DataFrame, cfg_art: pd.DataFrame,
                      inicio: date, fin: date, corte: date, lineas_t: dict | None = None, obj_canal: dict | None = None,
                      obj_subcanal: dict | None = None, feriados=None) -> dict:
    """CCC de 11 Titulares del distribuidor: por línea, por canal y por subcanal de OP & VTK, contra sus objetivos.

    `inicio`/`fin` son los del TRIMESTRE (las compras cuentan desde `inicio`). Una línea con `hitos` (objetivos acumulados por
    mes) tiene su propio avance esperado, interpolado entre hitos; sin hitos y en canales/subcanales, el esperado es lineal.

    Devuelve {'lineas', 'canales', 'subcanales'} (DataFrames con logrado, objetivo, avance, esperado_valor, faltan, estado)
    y 'esperado_pct'. Por canal/subcanal el logrado son clientes distintos que califican en AL MENOS una línea."""
    lineas_t = N.TITULARES_LINEAS if lineas_t is None else lineas_t          # líneas, objetivos y canales del bimestre (sin ellos, los de `negocio.py`)
    obj_canal = N.TITULARES_OBJ_CANAL if obj_canal is None else obj_canal
    obj_subcanal = N.TITULARES_OBJ_SUBCANAL if obj_subcanal is None else obj_subcanal
    propias = tuple(k for k, i in lineas_t.items() if i.get("propia"))
    c = titulares_compras(ventas, dim_articulo, dim_cliente, cfg_art, inicio, corte)
    esperado = fraccion_esperada(inicio, fin, corte, feriados)

    def fila(nombre, logrado, objetivo, hitos=None, **extra):
        esp_v = esperado_hitos(hitos, inicio, corte, feriados) if hitos else objetivo * esperado
        esp = esp_v / objetivo if objetivo else esperado
        av = logrado / objetivo if objetivo else 0.0
        est = estado_avance(av, esp) if objetivo else "sin_objetivo"
        return {**extra, "nombre": nombre, "logrado": int(logrado), "objetivo": float(objetivo), "avance": av,
                "esperado_valor": esp_v, "esperado_pct": esp, "faltan": max(objetivo - logrado, 0.0), "estado": est,
                "estado_txt": ESTADO_CF_TXT[est]}
    lineas = pd.DataFrame([fila(i["nombre"], c.loc[c["linea"] == k, "cliente_id"].nunique(), i["objetivo"], i.get("hitos"), linea=k)
                           for k, i in lineas_t.items()])
    c_of = c[~c["linea"].isin(propias)]   # canales y subcanales: solo las líneas que pide Peñaflor (no "Elementos")
    canales = pd.DataFrame([fila(k, c_of.loc[c_of["canal"] == k, "cliente_id"].nunique(), obj_canal.get(k, 0)) for k in N.TITULARES_CANALES])
    sub = [fila(k, c_of.loc[c_of["subcanal"] == k, "cliente_id"].nunique(), o) for k, o in obj_subcanal.items()]
    return {"lineas": lineas, "canales": canales, "subcanales": pd.DataFrame(sub), "esperado_pct": esperado,
            "inicio": inicio, "fin": fin, "corte": corte}


# ----------------------------------------------------------------------------- formato (es-AR)
def fmt_actualizado(meta) -> str:
    """'07/10/2026 11:24' a partir del `written_at` de la última corrida del ETL; 's/d' si no hay dato."""
    try:
        return datetime.fromisoformat(str((meta or {})["written_at"])).strftime("%d/%m/%Y %H:%M")
    except (KeyError, ValueError, TypeError):
        return "s/d"



def fmt_pesos(x) -> str:
    """$ 1.234.567 (punto de miles, sin decimales)."""
    if x is None or x != x:
        return "—"
    return "$ " + f"{x:,.0f}".replace(",", ".")


def fmt_millones(x, dec: int = 1) -> str:
    """Importe completo en pesos: `$ 48.260.000`. Antes salía "48,3 M$" y el traductor del navegador lo mostraba como
    "millones de dólares"; el nombre y `dec` se conservan para no tocar a los que la llaman."""
    return fmt_pesos(x)
