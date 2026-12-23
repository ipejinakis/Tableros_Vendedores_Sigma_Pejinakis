"""Punto de entrada de Stock de Piso: servicio y puerto propios (8511), solo gerencia.

    streamlit run dashboards/stock_app.py --server.port 8511

Comparte con Ventas los usuarios y los datos (data/); no es parte del tablero de ventas.
"""
import runpy
import sys
from pathlib import Path

try:
    HERE = Path(__file__).resolve().parent
except NameError:  # pragma: no cover
    HERE = Path.cwd() / "dashboards"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="Stock de Piso · Pejinakis", page_icon="📦", layout="wide")

# Streamlit publica la página con lang="en": el navegador cree que el texto está en inglés, ofrece traducirlo y rompe cosas
# ("M$" pasaba a "millones de dólares", "Escalón alcanzado" a "Escalan alcanzar"). Se marca como español y sin traducción.
try:
    import streamlit.components.v1 as _components
    _components.html("""<script>
      const d = window.parent.document;
      d.documentElement.lang = "es";
      d.documentElement.setAttribute("translate", "no");
      if (!d.querySelector('meta[name="google"]')) {
        const m = d.createElement("meta"); m.name = "google"; m.content = "notranslate"; d.head.appendChild(m);
      }
    </script>""", height=0)
except Exception:  # noqa: BLE001  (si cambia la API, el tablero sigue funcionando)
    pass

# Stock de Piso arranca en tema CLARO. Streamlit guarda la elección en el navegador (por dirección): se escribe una sola
# vez y se recarga; después, si alguien cambia el tema desde el menú, se respeta. El script se inyecta en la página
# principal porque el recuadro del componente no tiene permiso para recargarla.
_components.html("""<script>
  const p = window.parent, s = p.document.createElement("script");
  s.textContent = `try{if(!localStorage.getItem("pj_tema_inicial")){localStorage.setItem("pj_tema_inicial","1");
    if(localStorage.getItem("pj_tema_inicial")){localStorage.setItem("stActiveTheme-"+location.pathname+"-v2",'"Light"');location.reload();}}}catch(e){}`;
  p.document.head.appendChild(s);
</script>""", height=0)

import auth_ui  # noqa: E402
import estilo_pej as E  # noqa: E402
from sigma_conn import auth as A  # noqa: E402

E.aplicar_estilo()                      # el CSS del proyecto también vale para la pantalla de ingreso
E.tema_claro_por_defecto()
usuario = auth_ui.requerir_login()
E.barra_lateral_nav("Stock de Piso", usuario["rol"])
st.session_state["_pj_bloque_ok"] = False
if usuario["rol"] != A.ROL_GERENTE:     # solo gerencia
    st.error("Este tablero es solo para gerencia.")
    auth_ui.bloque_usuario(usuario)
    st.stop()
try:
    runpy.run_path(str(HERE / "stock.py"), run_name="__main__")
finally:
    # La página dibuja el bloque del usuario después de sus filtros. Si se cortó antes (st.stop por falta de datos),
    # se dibuja acá para que siempre se pueda cerrar la sesión.
    if not st.session_state.get("_pj_bloque_ok") and st.session_state.get("usuario"):
        try:
            auth_ui.bloque_usuario(usuario)
        except Exception:  # noqa: BLE001  (no tapar el error original de la página)
            pass
