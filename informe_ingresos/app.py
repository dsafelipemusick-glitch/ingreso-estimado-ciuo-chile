"""Informe interactivo: Ingreso promedio estimado en comunas y ciudades de Chile.

Ingreso Promedio = Ingreso Total / Trabajadores (Ocupados)
Fuentes: microdatos Censo 2024 (ocupados por CIUO) y ESI (ingreso medio por grupo CIUO).

Ejecutar localmente:  streamlit run app.py
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

import datos as D
import reportes as R

st.set_page_config(page_title="Ingreso promedio estimado · Chile", page_icon="📊", layout="wide")

TODOS_CIUO = list(range(1, 11))


# ----------------------------------------------------------------------------------------
# Datos en caché
# ----------------------------------------------------------------------------------------
@st.cache_data(show_spinner="Cargando datos…")
def datos_comunas():
    return D.cargar_comunas()


@st.cache_data(show_spinner="Cargando datos…")
def datos_ciudades():
    return D.cargar_ciudades()


@st.cache_data(show_spinner="Cargando mapa…")
def geojson():
    return D.cargar_geojson()


def etiquetas_ciuo(cat: pd.DataFrame) -> dict[int, str]:
    return {int(r.ciuo): f"{int(r.ciuo)} · {r.grupo}" for r in cat.itertuples() if int(r.ciuo) != D.CIUO_DESOCUPADOS}


def clp(x):  # formato $ con punto de miles
    return D.formato_clp(x)


# ----------------------------------------------------------------------------------------
# Barra lateral
# ----------------------------------------------------------------------------------------
st.sidebar.title("📊 Parámetros")
fuente_txt = st.sidebar.radio(
    "Fuente de datos (tablas independientes)",
    ["Comunas CIUO", "Ciudades CIUO"],
    help="Los dos archivos Excel no se mezclan: cada uno se analiza por separado.",
)
fuente = "comunas" if fuente_txt.startswith("Comunas") else "ciudades"

if fuente == "comunas":
    df, cat = datos_comunas()
else:
    df, cat = datos_ciudades()

regiones_all = D.ordenar_regiones(df.region)
regiones = st.sidebar.multiselect("Región", regiones_all, default=[], placeholder="Todas las regiones")
sel_reg = regiones or regiones_all

provincias, ciudades_sel = [], []
if fuente == "comunas":
    prov_all = sorted(df[df.region.isin(sel_reg)].provincia.unique())
    provincias = st.sidebar.multiselect("Provincia", prov_all, default=[], placeholder="Todas las provincias")
else:
    ciu_all = sorted(df[df.region.isin(sel_reg)].ciudad.unique())
    ciudades_sel = st.sidebar.multiselect("Ciudad / conurbación", ciu_all, default=[], placeholder="Todas")

lab = etiquetas_ciuo(cat)
ciuo_sel = st.sidebar.multiselect("Grupo ocupacional (CIUO)", options=list(lab), default=[],
                                  format_func=lambda k: lab[k], placeholder="Todos los grupos")
ciuo_efectivo = ciuo_sel or TODOS_CIUO

incluir_desoc = st.sidebar.checkbox(
    "Incluir población desocupada (CIUO 99) en el denominador", value=False,
    help="Por defecto el promedio se calcula solo sobre ocupados (Ingreso Total / Ocupados). "
         "Active esta casilla para replicar el cálculo de la hoja resumen original, que divide por todos "
         "los registros, incluidos los desocupados.")
min_oc = st.sidebar.number_input("Mínimo de ocupados por unidad", min_value=0, value=0, step=500,
                                 help="Oculta unidades pequeñas cuya estructura ocupacional es inestable.")

# ----------------------------------------------------------------------------------------
# Alcance geográfico
# ----------------------------------------------------------------------------------------
scope = df[df.region.isin(sel_reg)]
if fuente == "comunas" and provincias:
    scope = scope[scope.provincia.isin(provincias)]
if fuente == "ciudades" and ciudades_sel:
    scope = scope[scope.ciudad.isin(ciudades_sel)]

if scope.empty:
    st.warning("No hay datos para la selección actual.")
    st.stop()

if not regiones:
    alcance = "Chile (todas las regiones)"
else:
    alcance = ("Región " if len(regiones) == 1 else "Regiones ") + ", ".join(regiones)
if provincias:
    alcance += " · Provincia " + ", ".join(provincias)
if ciudades_sel:
    alcance += " · " + ", ".join(ciudades_sel)

filtros = [("Región", ", ".join(regiones) or "todas")]
if fuente == "comunas":
    filtros.append(("Provincia", ", ".join(provincias) or "todas"))
else:
    filtros.append(("Ciudad", ", ".join(ciudades_sel) or "todas"))
filtros += [("CIUO", ", ".join(map(str, ciuo_sel)) if ciuo_sel else "todos (1 a 10)"),
            ("Denominador", "ocupados + desocupados" if incluir_desoc else "solo ocupados"),
            ("Mínimo de ocupados", str(min_oc))]

unidad = "comuna" if fuente == "comunas" else "ciudad"
claves = ["cod_comuna", "comuna", "provincia", "region"] if fuente == "comunas" else ["ciudad", "region"]

rank = D.agregar(scope, claves, ciuo=ciuo_efectivo, incluir_desocupados=incluir_desoc)
rank = rank[rank.ocupados >= max(min_oc, 1)].sort_values("ingreso_promedio", ascending=False).reset_index(drop=True)
if rank.empty:
    st.warning("Ninguna unidad cumple el mínimo de ocupados con estos filtros.")
    st.stop()

nacional = D.promedio_nacional(scope[scope[unidad].isin(rank[unidad])], ciuo=ciuo_efectivo, incluir_desocupados=incluir_desoc)

# ----------------------------------------------------------------------------------------
# Encabezado
# ----------------------------------------------------------------------------------------
st.title("Ingreso promedio estimado en " + ("las comunas" if fuente == "comunas" else "las ciudades y conurbaciones") + " de Chile")
st.caption(f"**Ingreso Promedio = Ingreso Total / Ocupados** · Alcance: {alcance} · "
           "Fuentes: microdatos Censo 2024 y ESI (INE)")

mx, mn = rank.iloc[0], rank.iloc[-1]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Ingreso promedio estimado", clp(nacional))
c2.metric("Ocupados analizados", D.formato_miles(rank.ocupados.sum()))
c3.metric(f"Mayor: {mx[unidad]}", clp(mx.ingreso_promedio))
c4.metric(f"Menor: {mn[unidad]}", clp(mn.ingreso_promedio),
          help=f"Razón máx/mín: {mx.ingreso_promedio / mn.ingreso_promedio:.2f}×")

if len(ciuo_efectivo) == 1:
    st.info("Con **un solo grupo CIUO** el ingreso promedio es el mismo en todas las unidades (el ingreso se "
            "asigna por grupo con la ESI). Use **Ocupados** o **% de ocupados** para ver diferencias territoriales.")

tabs = st.tabs(["🗺️ Mapa" if fuente == "comunas" else "🏙️ Ciudades", "🏆 Rankings", "👷 Por CIUO",
                "📍 Región y provincia" if fuente == "comunas" else "📍 Por región", "🧮 Datos",
                "📐 Metodología", "✅ Conclusión y referencias", "⬇️ Descargas"])

# ----------------------------------------------------------------------------------------
# Mapa (solo comunas) / panorama de ciudades
# ----------------------------------------------------------------------------------------
with tabs[0]:
    if fuente == "comunas":
        etiquetas_metrica = {"ingreso_promedio": "Ingreso promedio estimado ($/mes)", "ocupados": "Ocupados",
                             "pct_ocupados": "% de ocupados en los grupos CIUO elegidos"}
        metrica = st.radio("Variable a mapear", list(etiquetas_metrica), format_func=etiquetas_metrica.get,
                           horizontal=True, index=1 if len(ciuo_efectivo) == 1 else 0)
        gj = geojson()
        cods = set(rank.cod_comuna)
        feats = [f for f in gj["features"] if f["properties"]["cod_comuna"] in cods]
        gsel = {"type": "FeatureCollection", "features": feats}

        # encuadre automático sobre lo seleccionado (se ignoran islas remotas si hay territorio continental)
        pts = []
        for f in feats:
            polys = [f["geometry"]["coordinates"]] if f["geometry"]["type"] == "Polygon" else f["geometry"]["coordinates"]
            lon, lat = R._centroide(f["geometry"])
            cont = lon > -76.5 and lat > -57
            for p in polys:
                a = np.asarray(p[0])
                pts.append((cont, a))
        cont_pts = [a for c, a in pts if c] or [a for _, a in pts]
        allp = np.vstack(cont_pts)
        lon0, lon1, lat0, lat1 = allp[:, 0].min(), allp[:, 0].max(), allp[:, 1].min(), allp[:, 1].max()
        lat_mid = (lat0 + lat1) / 2
        z_lat = np.log2(650 * 360 * np.cos(np.radians(lat_mid)) / (256 * max(lat1 - lat0, 0.05) * 1.15))
        z_lon = np.log2(900 * 360 / (256 * max(lon1 - lon0, 0.05) * 1.15))
        zoom = float(np.clip(min(z_lat, z_lon), 3, 11))

        rank_map = rank.rename(columns={"comuna": "Comuna", "provincia": "Provincia", "region": "Región"})
        kw = dict(geojson=gsel, locations="cod_comuna", featureidkey="properties.cod_comuna", color=metrica,
                  hover_name="Comuna", hover_data={"cod_comuna": False, "Provincia": True, "Región": True,
                                                   "ocupados": ":,.0f", "ingreso_promedio": ":,.0f",
                                                   "pct_ocupados": ":.1f"},
                  color_continuous_scale="Viridis", center={"lat": float(lat_mid), "lon": float((lon0 + lon1) / 2)},
                  zoom=zoom, opacity=0.85, labels={"ingreso_promedio": "Ingreso prom. ($)", "ocupados": "Ocupados",
                                                  "pct_ocupados": "% en grupos CIUO"})
        if hasattr(px, "choropleth_map"):
            fig = px.choropleth_map(rank_map, map_style="carto-positron", **kw)
        else:  # plotly < 5.24
            fig = px.choropleth_mapbox(rank_map, mapbox_style="carto-positron", **kw)
        fig.update_layout(height=650, margin=dict(l=0, r=0, t=0, b=0), coloraxis_colorbar_title=etiquetas_metrica[metrica][:22])
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Pase el cursor sobre una comuna para ver sus valores. Los filtros de la barra lateral "
                   "(región, provincia, CIUO) redibujan el mapa.")
    else:
        st.subheader("Ciudades y conurbaciones")
        st.info("El archivo de ciudades no incluye geometrías: se presenta en gráficos y tablas, segmentado por "
                "región y grupo CIUO. (El mapa por comuna está disponible en la fuente «Comunas CIUO».)")
        fig = px.scatter(rank, x="ocupados", y="ingreso_promedio", color="region", hover_name="ciudad", log_x=True,
                         labels={"ocupados": "Ocupados (escala log)", "ingreso_promedio": "Ingreso promedio ($/mes)",
                                 "region": "Región"}, height=560)
        fig.update_traces(marker=dict(size=11, line=dict(width=0.5, color="white")))
        st.plotly_chart(fig, use_container_width=True)

# ----------------------------------------------------------------------------------------
# Rankings
# ----------------------------------------------------------------------------------------
with tabs[1]:
    n = st.slider("Cantidad de unidades a mostrar", 5, min(50, len(rank)), min(15, len(rank))) if len(rank) > 5 else len(rank)
    a, b = st.columns(2)
    with a:
        st.markdown("**Mayores ingresos estimados**")
        top = rank.head(n).iloc[::-1]
        st.plotly_chart(px.bar(top, x="ingreso_promedio", y=unidad, orientation="h", color_discrete_sequence=["#2e75b6"],
                               labels={"ingreso_promedio": "$ / mes", unidad: ""}, height=max(320, 24 * n)), use_container_width=True)
    with b:
        st.markdown("**Menores ingresos estimados**")
        bot = rank.tail(n)
        st.plotly_chart(px.bar(bot, x="ingreso_promedio", y=unidad, orientation="h", color_discrete_sequence=["#c0504d"],
                               labels={"ingreso_promedio": "$ / mes", unidad: ""}, height=max(320, 24 * n)), use_container_width=True)
    st.markdown("**Tamaño del mercado laboral vs. ingreso**")
    st.plotly_chart(px.scatter(rank, x="ocupados", y="ingreso_promedio", color="region", hover_name=unidad, log_x=True,
                               labels={"ocupados": "Ocupados (escala log)", "ingreso_promedio": "Ingreso promedio ($/mes)",
                                       "region": "Región"}, height=480), use_container_width=True)

# ----------------------------------------------------------------------------------------
# Por CIUO
# ----------------------------------------------------------------------------------------
with tabs[2]:
    pc = D.agregar(scope, ["ciuo", "grupo"], incluir_desocupados=incluir_desoc)
    pc = pc.merge(cat[["ciuo", "ingreso_esi"]].drop_duplicates("ciuo"), on="ciuo", how="left")
    tot = pc[pc.ciuo != D.CIUO_DESOCUPADOS].ocupados.sum()
    pc["pct_ocupados"] = np.where(pc.ciuo != D.CIUO_DESOCUPADOS, pc.ocupados / tot * 100, np.nan)
    pcv = pc[pc.ciuo != D.CIUO_DESOCUPADOS].sort_values("ciuo")
    a, b = st.columns(2)
    with a:
        st.markdown("**Ocupados por grupo CIUO**")
        st.plotly_chart(px.bar(pcv, x="ciuo", y="ocupados", hover_name="grupo", color_discrete_sequence=["#2e75b6"],
                               labels={"ciuo": "CIUO", "ocupados": "Ocupados"}, height=380), use_container_width=True)
    with b:
        st.markdown("**Ingreso medio mensual del grupo (ESI)**")
        st.plotly_chart(px.bar(pcv, x="ciuo", y="ingreso_esi", hover_name="grupo", color_discrete_sequence=["#c0504d"],
                               labels={"ciuo": "CIUO", "ingreso_esi": "$ / mes"}, height=380), use_container_width=True)

    st.markdown("**Composición ocupacional por unidad**")
    comp = D.composicion(scope[scope[unidad].isin(rank[unidad])], unidad)
    grupo_foco = st.selectbox("Grupo CIUO a comparar entre unidades", list(lab), format_func=lambda k: lab[k])
    foco = (comp[grupo_foco].sort_values(ascending=False).head(20).rename("pct").reset_index()
            if grupo_foco in comp.columns else pd.DataFrame())
    if not foco.empty:
        st.plotly_chart(px.bar(foco.iloc[::-1], x="pct", y=unidad, orientation="h", color_discrete_sequence=["#2e75b6"],
                               labels={"pct": f"% de ocupados en CIUO {grupo_foco}", unidad: ""}, height=560,
                               title=f"20 unidades con mayor peso del grupo {lab[grupo_foco]}"), use_container_width=True)
    t = pc.rename(columns={"ciuo": "CIUO", "grupo": "Grupo ocupacional", "ocupados": "Ocupados",
                           "ingreso_total": "Ingreso total ($)", "ingreso_promedio": "Ingreso promedio ($)",
                           "pct_ocupados": "% ocupados", "ingreso_esi": "Ingreso medio ESI ($)"})
    st.dataframe(t[["CIUO", "Grupo ocupacional", "Ocupados", "% ocupados", "Ingreso medio ESI ($)", "Ingreso total ($)"]],
                 hide_index=True, use_container_width=True,
                 column_config={"Ocupados": st.column_config.NumberColumn(format="%d"),
                                "% ocupados": st.column_config.NumberColumn(format="%.1f"),
                                "Ingreso medio ESI ($)": st.column_config.NumberColumn(format="%d"),
                                "Ingreso total ($)": st.column_config.NumberColumn(format="%d")})

# ----------------------------------------------------------------------------------------
# Región / provincia
# ----------------------------------------------------------------------------------------
with tabs[3]:
    pr = D.agregar(scope, "region", ciuo=ciuo_efectivo, incluir_desocupados=incluir_desoc)
    pr["_o"] = pr.region.map(D.clave_region)
    pr = pr.sort_values("_o")
    st.markdown("**Ingreso promedio estimado por región**")
    st.plotly_chart(px.bar(pr, x="region", y="ingreso_promedio", color_discrete_sequence=["#2e75b6"],
                           labels={"region": "", "ingreso_promedio": "$ / mes"}, height=400), use_container_width=True)
    st.markdown("**Dispersión de las unidades dentro de cada región**")
    st.plotly_chart(px.box(rank, x="region", y="ingreso_promedio", points="all", hover_name=unidad,
                           category_orders={"region": D.ordenar_regiones(rank.region)},
                           labels={"region": "", "ingreso_promedio": "$ / mes"}, height=480), use_container_width=True)
    if fuente == "comunas":
        st.markdown("**Ingreso promedio estimado por provincia**")
        pv = D.agregar(scope, ["region", "provincia"], ciuo=ciuo_efectivo, incluir_desocupados=incluir_desoc)
        pv = pv.sort_values("ingreso_promedio", ascending=False)
        st.plotly_chart(px.bar(pv.head(40).iloc[::-1], x="ingreso_promedio", y="provincia", color="region", orientation="h",
                               labels={"ingreso_promedio": "$ / mes", "provincia": "", "region": "Región"},
                               height=max(360, 22 * min(len(pv), 40))), use_container_width=True)
        st.dataframe(pv.rename(columns={"region": "Región", "provincia": "Provincia", "ocupados": "Ocupados",
                                        "ingreso_total": "Ingreso total ($)", "ingreso_promedio": "Ingreso promedio ($)"})
                     [["Región", "Provincia", "Ocupados", "Ingreso total ($)", "Ingreso promedio ($)"]],
                     hide_index=True, use_container_width=True,
                     column_config={c: st.column_config.NumberColumn(format="%d") for c in
                                    ("Ocupados", "Ingreso total ($)", "Ingreso promedio ($)")})

# ----------------------------------------------------------------------------------------
# Datos
# ----------------------------------------------------------------------------------------
with tabs[4]:
    st.markdown("**Ranking completo de la selección** (Ingreso promedio = Ingreso total / Ocupados)")
    tabla = rank.copy()
    tabla.insert(0, "Posición", np.arange(1, len(tabla) + 1))
    tabla = tabla.rename(columns={"cod_comuna": "Código", "comuna": "Comuna", "provincia": "Provincia",
                                  "region": "Región", "ciudad": "Ciudad / conurbación", "ocupados": "Ocupados",
                                  "ingreso_total": "Ingreso total ($)", "ingreso_promedio": "Ingreso promedio ($)",
                                  "pct_ocupados": "% ocupados en selección"}).drop(columns=["ocupados_total"])
    st.dataframe(tabla, hide_index=True, use_container_width=True,
                 column_config={"Ocupados": st.column_config.NumberColumn(format="%d"),
                                "Ingreso total ($)": st.column_config.NumberColumn(format="%d"),
                                "Ingreso promedio ($)": st.column_config.NumberColumn(format="%d"),
                                "% ocupados en selección": st.column_config.NumberColumn(format="%.1f")})

# ----------------------------------------------------------------------------------------
# Metodología / conclusión
# ----------------------------------------------------------------------------------------
@st.cache_data(show_spinner="Calculando conclusiones…")
def informe_ligero(fuente, regiones, provincias, ciudades, ciuo, incluir, minimo, alcance, filtros):
    d, c = (datos_comunas() if fuente == "comunas" else datos_ciudades())
    sc = d[d.region.isin(regiones)]
    if provincias:
        sc = sc[sc.provincia.isin(provincias)]
    if ciudades:
        sc = sc[sc.ciudad.isin(ciudades)]
    return R.construir(fuente, sc, c, list(ciuo), incluir, minimo, "ingreso_promedio", alcance, list(filtros),
                       con_figuras=False)


inf_l = informe_ligero(fuente, tuple(sel_reg), tuple(provincias), tuple(ciudades_sel), tuple(ciuo_efectivo),
                       incluir_desoc, int(min_oc), alcance, tuple(filtros))

with tabs[5]:
    for t, x in inf_l.metodologia:
        st.markdown(f"**{t}.** {x}")

with tabs[6]:
    st.subheader("Conclusión")
    st.caption("Redactada automáticamente a partir de los datos del alcance seleccionado (todos los grupos CIUO).")
    for t, x in inf_l.conclusion:
        st.markdown(f"**{t}.** {x}")
    st.subheader("Referencias bibliográficas")
    for i, r in enumerate(inf_l.referencias, 1):
        st.markdown(f"{i}. {r}")

# ----------------------------------------------------------------------------------------
# Descargas
# ----------------------------------------------------------------------------------------
@st.cache_data(show_spinner="Generando PDF, Word y Excel (≈10 s)…")
def generar_archivos(fuente, regiones, provincias, ciudades, ciuo, incluir, minimo, metrica, alcance, filtros):
    d, c = (datos_comunas() if fuente == "comunas" else datos_ciudades())
    sc = d[d.region.isin(regiones)]
    if provincias:
        sc = sc[sc.provincia.isin(provincias)]
    if ciudades:
        sc = sc[sc.ciudad.isin(ciudades)]
    inf = R.construir(fuente, sc, c, list(ciuo), incluir, minimo, metrica, alcance, list(filtros),
                      geojson() if fuente == "comunas" else None)
    return {"pdf": R.a_pdf(inf), "docx": R.a_word(inf), "xlsx": R.a_excel(inf)}


with tabs[7]:
    st.subheader("Descargar el informe")
    st.write("El informe se genera con **los filtros actuales** (alcance, CIUO, denominador y mínimo de ocupados). "
             "Incluye KPIs, metodología, mapa y gráficos, tablas, conclusión y referencias. "
             "El Excel mantiene fórmulas vivas (Ingreso Promedio = Ingreso Total / Ocupados).")
    metrica_pdf = "ingreso_promedio"
    if fuente == "comunas":
        metrica_pdf = st.selectbox("Variable del mapa en el PDF/Word", ["ingreso_promedio", "ocupados", "pct_ocupados"],
                                   index=1 if len(ciuo_efectivo) == 1 else 0,
                                   format_func=lambda k: {"ingreso_promedio": "Ingreso promedio estimado",
                                                          "ocupados": "Ocupados",
                                                          "pct_ocupados": "% de ocupados en los grupos elegidos"}[k])
    clave_actual = (fuente, tuple(sel_reg), tuple(provincias), tuple(ciudades_sel), tuple(ciuo_efectivo),
                    incluir_desoc, int(min_oc), metrica_pdf)
    if st.button("Generar informe (PDF · Word · Excel)", type="primary"):
        st.session_state["archivos"] = generar_archivos(fuente, tuple(sel_reg), tuple(provincias), tuple(ciudades_sel),
                                                        tuple(ciuo_efectivo), incluir_desoc, int(min_oc), metrica_pdf,
                                                        alcance, tuple(filtros))
        st.session_state["archivos_fuente"] = clave_actual
    arch = st.session_state.get("archivos")
    if arch and st.session_state.get("archivos_fuente") == clave_actual:
        base = f"informe_ingreso_{fuente}"
        d1, d2, d3 = st.columns(3)
        d1.download_button("📄 PDF", arch["pdf"], f"{base}.pdf", "application/pdf", use_container_width=True)
        d2.download_button("📝 Word", arch["docx"], f"{base}.docx",
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document", use_container_width=True)
        d3.download_button("📊 Excel", arch["xlsx"], f"{base}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)
    elif arch:
        st.info("Cambiaron los filtros: vuelva a generar el informe para actualizar los archivos.")

st.divider()
st.caption("Fuentes: microdatos del Censo de Población y Vivienda 2024 (INE) y de la Encuesta Suplementaria de "
           "Ingresos, ESI (INE). Ingreso por grupo CIUO imputado a los ocupados comunales/urbanos: refleja la "
           "estructura ocupacional, no salarios locales.")
