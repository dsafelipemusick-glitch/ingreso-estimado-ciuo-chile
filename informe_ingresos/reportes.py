"""Construcción del informe y exportación a PDF, Word y Excel.

Todo el texto analítico (conclusión incluida) se calcula desde los datos filtrados: si cambian los
archivos Excel o los filtros, el informe cambia con ellos.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from io import BytesIO
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402,F401
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.collections import PatchCollection  # noqa: E402
from matplotlib.patches import Polygon as MplPolygon  # noqa: E402

import datos as D  # noqa: E402

# Año de la ESI usada para los ingresos medios por grupo CIUO. Complételo si desea que aparezca
# en las referencias (p. ej. "2023"). Se deja vacío porque los archivos no lo indican.
ESI_ANIO = ""
AUTOR = "Elaboración propia"
FECHA_CONSULTA = dt.date.today().strftime("%d-%m-%Y")


# ----------------------------------------------------------------------------------------
# Textos
# ----------------------------------------------------------------------------------------
def referencias() -> list[str]:
    esi = f" ({ESI_ANIO})" if ESI_ANIO else ""
    return [
        "Instituto Nacional de Estadísticas (INE). Censo de Población y Vivienda 2024: microdatos "
        "[base de datos]. Santiago de Chile: INE. Disponible en el portal del Censo 2024 del INE "
        "(censo2024.ine.cl; www.ine.gob.cl).",
        f"Instituto Nacional de Estadísticas (INE). Encuesta Suplementaria de Ingresos (ESI){esi}: "
        "microdatos [base de datos]. Santiago de Chile: INE. Disponible en www.ine.gob.cl.",
        "Organización Internacional del Trabajo (OIT). (2012). Clasificación Internacional Uniforme de "
        "Ocupaciones, CIUO-08. Ginebra: OIT. (Adaptación nacional: CIUO-08.CL, INE.)",
        "Límites comunales de Chile: archivo Comunas_de_Chile.geojson, con código de comuna "
        "(cod_comuna), proporcionado por el autor del informe.",
        f"{AUTOR} (2026). Tablas Comunas_CIUO.xlsx y Ciudades_CIUO.xlsx: ocupados por comuna o "
        "ciudad y grupo CIUO (Censo 2024) e ingreso total estimado con los ingresos medios por grupo "
        f"de la ESI. Consulta y procesamiento: {FECHA_CONSULTA}.",
    ]


def metodologia(fuente: str, incluir_desocupados: bool) -> list[tuple[str, str]]:
    unidad = "comunas" if fuente == "comunas" else "ciudades y conurbaciones"
    den = ("incluye a la población desocupada (CIUO 99) en el denominador, replicando la hoja resumen "
           "original" if incluir_desocupados else
           "excluye a la población desocupada (CIUO 99), porque no es trabajadora ni percibe ingreso por "
           "trabajo; solo se divide por ocupados")
    return [
        ("Definición del indicador",
         "Ingreso Promedio = Ingreso Total / Trabajadores u Ocupados. Ambos términos se suman sobre los "
         f"grupos CIUO seleccionados dentro de cada unidad geográfica ({unidad}); no se promedian "
         "promedios. En esta versión el cálculo " + den + "."),
        ("Fuentes",
         "Ocupados por unidad geográfica y grupo ocupacional (CIUO-08.CL): microdatos del Censo 2024 de "
         "Chile. Ingreso medio mensual por grupo ocupacional: microdatos de la Encuesta Suplementaria de "
         "Ingresos (ESI). El Censo no mide ingresos; por eso el Ingreso Total de cada unidad es una "
         "estimación: ocupados del grupo × ingreso medio ESI del grupo (se verificó que en todas las "
         "filas del archivo el cociente Ingreso Total / Ocupados es constante por grupo CIUO)."),
        ("Independencia de las tablas",
         "Comunas_CIUO.xlsx y Ciudades_CIUO.xlsx se procesan por separado y no se cruzan: tienen distinta "
         "unidad territorial (345 comunas frente a 70 ciudades o conurbaciones) y se solapan "
         "territorialmente. Sumarlas o compararlas fila a fila duplicaría población."),
        ("Segmentación",
         "Comunas: por región, provincia y grupo CIUO, con mapa coroplético sobre el geojson (unión por "
         "código de comuna). Ciudades: por región y grupo CIUO; no existe geometría de ciudades en los "
         "insumos, por lo que se presentan gráficos y tablas en lugar de mapa."),
        ("Cómo leer el indicador",
         "Como el ingreso por grupo es único para todo el país, las diferencias entre unidades reflejan "
         "su estructura ocupacional (cuántos directivos, profesionales u ocupaciones elementales "
         "concentran), no diferencias de salario dentro de un mismo grupo. Al filtrar un único grupo "
         "CIUO el ingreso promedio es idéntico en todas las unidades; en ese caso se recomienda mapear "
         "ocupados o su porcentaje."),
    ]


def _f(x, n=0):
    return "s/d" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:,.{n}f}".replace(",", ".")


def _d(x: float, n: int = 2) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "s/d"
    return f"{x:.{n}f}".replace(".", ",")


def _interna(h: dict, u: str) -> str:
    r = h.get("ranking_region")
    if r is None or r.region.nunique() < 2:
        return ""
    g = r.groupby("region").ingreso_promedio.agg(["max", "min", "count"])
    g = g[g["count"] >= 2]
    if g.empty:
        return ""
    g["razon"] = g["max"] / g["min"]
    top = g.razon.idxmax()
    ent = r.ingreso_promedio.max() / r.ingreso_promedio.min()
    return (f"La región con mayor brecha interna es {top}: su {u} más rica tiene {_d(g.razon[top])} veces el "
            f"ingreso estimado de la más baja, frente a {_d(g.razon.median())} veces en la región mediana; "
            f"a escala del alcance analizado la razón entre extremos es {_d(ent)}.")


def conclusion(h: dict, fuente: str, por_region: pd.DataFrame, alcance: str,
               incluir_desocupados: bool) -> list[tuple[str, str]]:
    u = "comuna" if fuente == "comunas" else "ciudad"
    up = "comunas" if fuente == "comunas" else "ciudades o conurbaciones"
    mx, mn = h["maximo"], h["minimo"]
    out: list[tuple[str, str]] = []

    out.append(("1. Nivel y dispersión",
                f"En {alcance} se estima un ingreso promedio de {D.formato_clp(h['nacional'])} mensuales "
                f"por ocupado (n = {D.formato_miles(h['ocupados'])} ocupados en {h['n_unidades']} {up}); "
                f"la mediana de las unidades es {D.formato_clp(h['mediana'])}. La {u} con mayor ingreso "
                f"estimado es {mx[u]} ({D.formato_clp(mx.ingreso_promedio)}) y la menor {mn[u]} "
                f"({D.formato_clp(mn.ingreso_promedio)}): una razón de {_d(h['razon_max_min'])} veces. "
                f"El coeficiente de variación ponderado es {_d(h['cv']*100, 1)}%, lo que indica una "
                "dispersión " + ("moderada" if h["cv"] < 0.25 else "alta") + " entre unidades."))

    if len(por_region) > 1:
        r = por_region.sort_values("ingreso_promedio", ascending=False)
        a, b = r.iloc[0], r.iloc[-1]
        out.append(("2. Brecha territorial",
                    f"Por región, el mayor ingreso estimado corresponde a {a.region} "
                    f"({D.formato_clp(a.ingreso_promedio)}) y el menor a {b.region} "
                    f"({D.formato_clp(b.ingreso_promedio)}), una diferencia de "
                    f"{_d((a.ingreso_promedio / b.ingreso_promedio - 1) * 100, 1)}%. " + _interna(h, u)))

    out.append(("3. Mecanismo: la estructura ocupacional",
                f"El ingreso estimado de una {u} se explica casi por completo por su composición "
                f"ocupacional: la correlación con el porcentaje de ocupados en grupos CIUO 1 a 3 "
                f"(directivos, profesionales y técnicos) es r = {_d(h['r_alto'])}, y con el porcentaje en "
                f"agricultura y ocupaciones elementales (CIUO 6 y 9) es r = {_d(h['r_basico'])}. Esto es "
                "consistente con la construcción del indicador (ocupados del Censo 2024 × ingreso medio de "
                "la ESI por grupo) y debe leerse como un indicador de calidad de la estructura de empleo, "
                "no como una medición directa de salarios locales."))

    sentido = ("la hoja original, que incluye desocupados en el denominador, subestima el ingreso por "
               "trabajador" if not incluir_desocupados else
               "esta versión incluye desocupados en el denominador y, por tanto, subestima el ingreso por "
               "trabajador")
    out.append(("4. Robustez de la definición",
                f"Dividir por ocupados y no por toda la población activa cambia el nivel y apenas el "
                f"orden: incluir desocupados reduce el promedio en {_d(h['sesgo_denominador_medio'], 1)}% en "
                f"promedio (hasta {_d(h['sesgo_denominador_max'], 1)}%) y la correlación de rangos entre ambas "
                f"definiciones es ρ = {_d(h['rho_denominador'])}. En consecuencia, {sentido}, "
                "pero las conclusiones de ranking son estables."))

    out.append(("5. Conclusión",
                f"Las diferencias de ingreso promedio estimado entre {up} de Chile responden "
                "principalmente a cuánto empleo directivo, profesional y técnico concentra cada unidad: "
                f"las unidades de mayor ingreso ({', '.join(h['top'][u].head(3))}) y de menor ingreso "
                f"({', '.join(h['bottom'][u].tail(3))}) se separan por su mezcla ocupacional. Es un "
                "resultado sólido en orden y signo, pero conservador en magnitud: al asignar el mismo "
                "ingreso a todos los ocupados de un grupo se omite la desigualdad dentro de cada grupo "
                "(p. ej. un directivo en el sector oriente de Santiago frente a uno en una comuna "
                "rural), por lo que las brechas reales son probablemente mayores."))

    out.append(("6. Limitaciones y próximos pasos",
                "(i) El Censo 2024 no pregunta ingresos y la ESI no es representativa a nivel comunal, "
                "por eso el ingreso se imputa por grupo CIUO; (ii) comunas con pocos ocupados tienen "
                "estructuras inestables; (iii) los grupos agregados a un dígito ocultan heterogeneidad. "
                "Para una medición directa se recomienda estimación de áreas pequeñas (modelos "
                "Fay-Herriot) con los microdatos de la ESI como variable de respuesta y los del Censo 2024 "
                "como covariables, y desagregar por sexo, nivel educativo y rama de actividad."))
    return out


# ----------------------------------------------------------------------------------------
# Figuras (matplotlib: funcionan en streamlit.app sin Chrome/kaleido)
# ----------------------------------------------------------------------------------------
def _png(fig) -> bytes:
    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buf.getvalue()


def _centroide(geom):
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    pts = np.array([p for poly in polys for p in poly[0]])
    return pts[:, 0].mean(), pts[:, 1].mean()


def fig_mapa(geojson: dict, valores: pd.DataFrame, columna: str, titulo: str, etiqueta: str) -> bytes | None:
    """Mapa coroplético estático. `valores` debe traer cod_comuna y `columna`."""
    v = valores.set_index("cod_comuna")[columna]
    patches, vals, lons, lats = [], [], [], []
    for f in geojson["features"]:
        cod = f["properties"]["cod_comuna"]
        if cod not in v.index or pd.isna(v[cod]):
            continue
        lon, lat = _centroide(f["geometry"])
        if lon < -76.5 or lat < -57:        # Rapa Nui, Juan Fernández y Antártica se omiten del dibujo
            continue
        polys = [f["geometry"]["coordinates"]] if f["geometry"]["type"] == "Polygon" else f["geometry"]["coordinates"]
        for poly in polys:
            arr = np.asarray(poly[0])
            patches.append(MplPolygon(arr, closed=True))
            vals.append(v[cod])
            lons += list(arr[:, 0])
            lats += list(arr[:, 1])
    if not patches:
        return None
    lat_mid = (min(lats) + max(lats)) / 2
    ancho = (max(lons) - min(lons)) * np.cos(np.radians(lat_mid))
    alto = max(lats) - min(lats)
    if alto > ancho:
        figsize = (min(max(4.2, 10 * ancho / alto + 2.2), 9), 10)
    else:
        figsize = (9, max(4.5, 9 * alto / ancho + 1.2))
    fig, ax = plt.subplots(figsize=figsize)
    pc = PatchCollection(patches, cmap="viridis", edgecolor="white", linewidth=0.15)
    pc.set_array(np.array(vals))
    ax.add_collection(pc)
    ax.set_xlim(min(lons), max(lons))
    ax.set_ylim(min(lats), max(lats))
    ax.set_aspect(1 / np.cos(np.radians(lat_mid)))
    ax.axis("off")
    ax.set_title(titulo, fontsize=11, fontweight="bold")
    cb = fig.colorbar(pc, ax=ax, shrink=0.6, pad=0.02)
    sufijo = "%" if columna == "pct_ocupados" else ""
    cb.formatter = matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:,.0f}".replace(",", ".") + sufijo)
    cb.update_ticks()
    cb.set_label(etiqueta, fontsize=9)
    return _png(fig)


def fig_top_bottom(rank: pd.DataFrame, unidad: str, k: int, titulo: str) -> bytes:
    r = rank.sort_values("ingreso_promedio", ascending=False)
    sel = pd.concat([r.head(k), r.tail(k)]).drop_duplicates(unidad)
    sel = sel.sort_values("ingreso_promedio")
    col = ["#c0504d" if i < len(sel) // 2 else "#2e75b6" for i in range(len(sel))]
    fig, ax = plt.subplots(figsize=(7.5, max(3, 0.28 * len(sel) + 1)))
    ax.barh(sel[unidad].astype(str).str.slice(0, 40), sel.ingreso_promedio / 1000, color=col)
    ax.set_xlabel("Ingreso promedio estimado (miles de $ / mes)")
    ax.set_title(titulo, fontsize=11, fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(axis="y", labelsize=8)
    return _png(fig)


def fig_ciuo(por_ciuo: pd.DataFrame) -> bytes:
    p = por_ciuo[por_ciuo.ciuo != D.CIUO_DESOCUPADOS].sort_values("ciuo")
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.bar(p.ciuo.astype(str), p.pct_ocupados, color="#2e75b6")
    ax.set_xlabel("Grupo CIUO")
    ax.set_ylabel("% de ocupados", color="#2e75b6")
    ax2 = ax.twinx()
    ax2.plot(p.ciuo.astype(str), p.ingreso_promedio / 1000, color="#c0504d", marker="o")
    ax2.set_ylabel("Ingreso medio ESI (miles de $)", color="#c0504d")
    ax.set_title("Estructura ocupacional e ingreso medio por grupo CIUO", fontsize=11, fontweight="bold")
    ax.spines[["top"]].set_visible(False)
    ax2.spines[["top"]].set_visible(False)
    return _png(fig)


def fig_region(df_unidades: pd.DataFrame) -> bytes:
    regs = [r for r in D.ordenar_regiones(df_unidades.region) if r in set(df_unidades.region)]
    data = [df_unidades.loc[df_unidades.region == r, "ingreso_promedio"] / 1000 for r in regs]
    fig, ax = plt.subplots(figsize=(8, 4.4))
    ax.boxplot(data, tick_labels=regs, vert=True, patch_artist=True,
               boxprops=dict(facecolor="#cfe2f3"), medianprops=dict(color="#c0504d"))
    ax.set_ylabel("Ingreso promedio estimado (miles de $)")
    ax.set_title("Dispersión del ingreso promedio por región", fontsize=11, fontweight="bold")
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right", fontsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    return _png(fig)


def fig_dispersion(h: dict, unidad: str) -> bytes | None:
    comp = h.get("_comp")
    if comp is None or len(comp) < 3:
        return None
    fig, ax = plt.subplots(figsize=(6.5, 4.2))
    ax.scatter(comp.pct_alto, comp.ingreso_promedio / 1000, s=12, alpha=0.7, color="#2e75b6")
    ax.set_xlabel("% de ocupados en CIUO 1 a 3")
    ax.set_ylabel("Ingreso promedio estimado (miles de $)")
    ax.set_title(f"Estructura ocupacional vs. ingreso (r = {_d(h['r_alto'])})", fontsize=11, fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    return _png(fig)


# ----------------------------------------------------------------------------------------
# Contenedor del informe
# ----------------------------------------------------------------------------------------
@dataclass
class Informe:
    fuente: str                       # "comunas" | "ciudades"
    titulo: str
    alcance: str                      # texto: "Región de Valparaíso, provincia Los Andes"
    filtros: list[tuple[str, str]]
    incluir_desocupados: bool
    df_long: pd.DataFrame             # datos del alcance geográfico (todas las CIUO)
    ciuo_sel: list[int]
    ranking: pd.DataFrame
    por_ciuo: pd.DataFrame
    por_region: pd.DataFrame
    h: dict
    conclusion: list[tuple[str, str]]
    metodologia: list[tuple[str, str]]
    referencias: list[str]
    figuras: dict[str, bytes] = field(default_factory=dict)
    unidad: str = "comuna"

    @property
    def etiqueta_unidad(self) -> str:
        return self.unidad.capitalize()


def construir(fuente: str, df_scope: pd.DataFrame, cat: pd.DataFrame, ciuo_sel: list[int],
              incluir_desocupados: bool, min_ocupados: int, metrica: str, alcance: str,
              filtros: list[tuple[str, str]], geojson: dict | None = None,
              con_figuras: bool = True) -> Informe:
    unidad = "comuna" if fuente == "comunas" else "ciudad"
    meta_cols = ["cod_comuna", "comuna", "provincia", "region"] if fuente == "comunas" else ["ciudad", "region"]

    rank = D.agregar(df_scope, meta_cols, ciuo=ciuo_sel, incluir_desocupados=incluir_desocupados)
    rank = rank[rank.ocupados >= max(min_ocupados, 1)].copy()
    rank["region"] = rank["region"].map(D._norm)
    rank = rank.sort_values("ingreso_promedio", ascending=False).reset_index(drop=True)
    rank.insert(0, "posicion", rank.index + 1)

    pc = D.agregar(df_scope, ["ciuo", "grupo"], incluir_desocupados=incluir_desocupados)
    pc = pc.merge(cat[["ciuo", "ingreso_esi"]].drop_duplicates("ciuo"), on="ciuo", how="left")
    tot = pc[pc.ciuo != D.CIUO_DESOCUPADOS].ocupados.sum()
    pc["pct_ocupados"] = pc.ocupados / tot * 100
    pc = pc.sort_values("ciuo").reset_index(drop=True)

    pr = D.agregar(df_scope, "region", ciuo=ciuo_sel, incluir_desocupados=incluir_desocupados)
    n_u = df_scope.drop_duplicates(unidad).groupby("region").size().rename("n_unidades")
    pr = pr.merge(n_u, left_on="region", right_index=True, how="left")
    pr["_o"] = pr.region.map(D.clave_region)
    pr = pr.sort_values("_o").drop(columns="_o").reset_index(drop=True)

    h = D.hallazgos(df_scope, unidad, "Comunas" if fuente == "comunas" else "Ciudades", min_ocupados)
    # datos para el gráfico de dispersión
    comp = D.composicion(df_scope, unidad)
    alto = comp.reindex(columns=[c for c in (1, 2, 3) if c in comp.columns]).sum(axis=1).rename("pct_alto")
    base = h["ranking"][[unidad, "ingreso_promedio"]].merge(alto, left_on=unidad, right_index=True)
    h["_comp"] = base
    reg_map = df_scope.drop_duplicates(unidad)[[unidad, "region"]].assign(region=lambda x: x.region.map(D._norm))
    h["ranking_region"] = h["ranking"].merge(reg_map, on=unidad, how="left")

    concl = conclusion(h, fuente, D.agregar(df_scope, "region"), alcance, incluir_desocupados)
    inf = Informe(fuente=fuente, titulo=f"Ingreso promedio estimado por {'comuna' if fuente == 'comunas' else 'ciudad o conurbación'} · Chile",
                  alcance=alcance, filtros=filtros, incluir_desocupados=incluir_desocupados,
                  df_long=df_scope, ciuo_sel=ciuo_sel, ranking=rank, por_ciuo=pc, por_region=pr, h=h,
                  conclusion=concl, metodologia=metodologia(fuente, incluir_desocupados),
                  referencias=referencias(), unidad=unidad)

    if not con_figuras:
        return inf
    k = min(10, max(len(rank) // 2, 1))
    inf.figuras["top_bottom"] = fig_top_bottom(rank, unidad, k, f"Mayores y menores ingresos estimados ({alcance})") if len(rank) else b""
    inf.figuras["ciuo"] = fig_ciuo(pc)
    if rank.region.nunique() > 1:
        inf.figuras["region"] = fig_region(rank)
    d = fig_dispersion(h, unidad)
    if d:
        inf.figuras["dispersion"] = d
    if fuente == "comunas" and geojson is not None and len(rank):
        etiquetas = {"ingreso_promedio": "Ingreso promedio estimado ($/mes)", "ocupados": "Ocupados",
                     "pct_ocupados": "% de ocupados en los grupos CIUO elegidos"}
        m = fig_mapa(geojson, rank, metrica, f"{etiquetas[metrica]} · {alcance}", etiquetas[metrica])
        if m:
            inf.figuras["mapa"] = m
    inf.figuras = {k_: v for k_, v in inf.figuras.items() if v}
    return inf


# ----------------------------------------------------------------------------------------
# Tablas de presentación
# ----------------------------------------------------------------------------------------
def tabla_ranking(inf: Informe, n: int | None = None) -> tuple[list[str], list[list[str]]]:
    r = inf.ranking if n is None else inf.ranking.head(n)
    if inf.fuente == "comunas":
        cab = ["#", "Comuna", "Provincia", "Región", "Ocupados", "Ingreso prom. ($)"]
        filas = [[str(x.posicion), x.comuna, x.provincia, x.region, D.formato_miles(x.ocupados),
                  D.formato_miles(x.ingreso_promedio)] for x in r.itertuples()]
    else:
        cab = ["#", "Ciudad / conurbación", "Región", "Ocupados", "Ingreso prom. ($)"]
        filas = [[str(x.posicion), x.ciudad, x.region, D.formato_miles(x.ocupados),
                  D.formato_miles(x.ingreso_promedio)] for x in r.itertuples()]
    return cab, filas


def tabla_ciuo(inf: Informe):
    cab = ["CIUO", "Grupo ocupacional", "Ocupados", "% ocupados", "Ingreso medio ($)"]
    filas = [[str(x.ciuo), x.grupo, D.formato_miles(x.ocupados), f"{x.pct_ocupados:.1f}%" if x.ciuo != D.CIUO_DESOCUPADOS else "—",
              D.formato_miles(x.ingreso_esi)] for x in inf.por_ciuo.itertuples()]
    return cab, filas


def tabla_region(inf: Informe):
    cab = ["Región", "N.º unidades", "Ocupados", "Ingreso prom. ($)"]
    filas = [[x.region, str(int(x.n_unidades)) if pd.notna(x.n_unidades) else "", D.formato_miles(x.ocupados),
              D.formato_miles(x.ingreso_promedio)] for x in inf.por_region.itertuples()]
    return cab, filas


def kpis(inf: Informe) -> list[tuple[str, str]]:
    h = inf.h
    u = inf.unidad
    return [("Ingreso promedio estimado", D.formato_clp(h["nacional"])),
            ("Ocupados (n)", D.formato_miles(h["ocupados"])),
            (f"{inf.etiqueta_unidad}s analizadas" if u == "comuna" else "Ciudades analizadas", str(h["n_unidades"])),
            (f"Mayor ingreso: {h['maximo'][u]}", D.formato_clp(h["maximo"].ingreso_promedio)),
            (f"Menor ingreso: {h['minimo'][u]}", D.formato_clp(h["minimo"].ingreso_promedio)),
            ("Razón máx / mín", f"{h['razon_max_min']:.2f}×")]


# ----------------------------------------------------------------------------------------
# PDF
# ----------------------------------------------------------------------------------------
def a_pdf(inf: Informe) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontSize=15, textColor=colors.HexColor("#1f3864"), spaceBefore=10)
    H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=11.5, textColor=colors.HexColor("#2e75b6"), spaceBefore=8)
    P = ParagraphStyle("P", parent=ss["BodyText"], fontSize=9.5, leading=13.5, alignment=4)
    SM = ParagraphStyle("SM", parent=P, fontSize=8.5, leading=11, alignment=0)
    TIT = ParagraphStyle("T", parent=ss["Title"], fontSize=20, textColor=colors.HexColor("#1f3864"))

    def tabla(cab, filas, anchos, size=7.5):
        cel = ParagraphStyle("c", parent=ss["BodyText"], fontSize=size, leading=size + 2)
        cabs = ParagraphStyle("h", parent=cel, textColor=colors.white, fontName="Helvetica-Bold")
        data = [[Paragraph(escape(c), cabs) for c in cab]] + [[Paragraph(escape(str(c)), cel) for c in f] for f in filas]
        t = Table(data, colWidths=[a * cm for a in anchos], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3864")),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef3fa")]),
                               ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#b7c4d6")),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        return t

    def img(b, ancho_cm, max_alto_cm=15.5):
        from reportlab.lib.utils import ImageReader
        w, h_ = ImageReader(BytesIO(b)).getSize()
        alto = ancho_cm * h_ / w
        if alto > max_alto_cm:
            ancho_cm, alto = ancho_cm * max_alto_cm / alto, max_alto_cm
        return Image(BytesIO(b), width=ancho_cm * cm, height=alto * cm)

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.grey)
        canvas.drawString(2 * cm, 1.2 * cm, "Fuente: microdatos Censo 2024 (INE) y ESI (INE). " + AUTOR + ".")
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Página {doc.page}")
        canvas.restoreState()

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm,
                            bottomMargin=2 * cm, title=inf.titulo, author=AUTOR)
    S = []
    S += [Paragraph(escape(inf.titulo), TIT), Paragraph(escape(f"Alcance: {inf.alcance}"), ss["Heading3"]),
          Paragraph(escape(f"Generado el {FECHA_CONSULTA} · Fuentes: microdatos del Censo 2024 y de la ESI (INE)"), SM),
          Spacer(1, 8)]

    k = kpis(inf)
    kt = Table([[Paragraph(f"<b>{escape(v)}</b><br/><font size=7>{escape(t)}</font>", ParagraphStyle("k", parent=P, alignment=1, fontSize=11, leading=13)) for t, v in k[:3]],
                [Paragraph(f"<b>{escape(v)}</b><br/><font size=7>{escape(t)}</font>", ParagraphStyle("k", parent=P, alignment=1, fontSize=11, leading=13)) for t, v in k[3:]]],
               colWidths=[5.6 * cm] * 3)
    kt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#b7c4d6")), ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#b7c4d6")),
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef3fa")), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    S += [kt, Spacer(1, 6)]
    if inf.filtros:
        S.append(Paragraph("<b>Filtros aplicados:</b> " + escape("; ".join(f"{a}: {b}" for a, b in inf.filtros)), SM))

    S.append(Paragraph("1. Resumen ejecutivo", H1))
    for t, x in inf.conclusion[:2]:
        S.append(Paragraph(escape(x), P))
        S.append(Spacer(1, 4))

    S.append(Paragraph("2. Metodología y fuentes", H1))
    for t, x in inf.metodologia:
        S.append(Paragraph(f"<b>{escape(t)}.</b> {escape(x)}", P))
        S.append(Spacer(1, 3))

    S.append(PageBreak())
    S.append(Paragraph("3. Resultados", H1))
    if "mapa" in inf.figuras:
        S.append(KeepTogether([Paragraph("3.1 Mapa", H2), img(inf.figuras["mapa"], 15),
              Paragraph("Nota: el dibujo omite Isla de Pascua, Juan Fernández y la comuna Antártica por escala; sus datos sí figuran en las tablas.", SM)]))
    S.append(KeepTogether([Paragraph("3.2 Mayores y menores ingresos", H2), img(inf.figuras["top_bottom"], 15)]))
    if "region" in inf.figuras:
        S.append(KeepTogether([Paragraph("3.3 Dispersión por región", H2), img(inf.figuras["region"], 15)]))
    S.append(KeepTogether([Paragraph("3.4 Estructura ocupacional (CIUO)", H2), img(inf.figuras["ciuo"], 15)]))
    if "dispersion" in inf.figuras:
        S.append(KeepTogether([Paragraph("3.5 Estructura ocupacional e ingreso", H2), img(inf.figuras["dispersion"], 12)]))

    cab, filas = tabla_ciuo(inf)
    S += [Paragraph("Tabla 1. Ocupados e ingreso medio por grupo CIUO", H2), tabla(cab, filas, [1.3, 7.2, 2.6, 2.3, 3.0], 8)]
    cab, filas = tabla_region(inf)
    S += [Spacer(1, 8), Paragraph("Tabla 2. Ingreso promedio estimado por región", H2), tabla(cab, filas, [6.5, 2.5, 3.2, 3.2], 8)]
    n = 40
    cab, filas = tabla_ranking(inf, n)
    anchos = [0.9, 4.0, 2.9, 3.4, 2.0, 2.6] if inf.fuente == "comunas" else [0.9, 6.5, 3.5, 2.5, 3.0]
    S += [PageBreak(), Paragraph(f"Tabla 3. Ranking (primeros {min(n, len(inf.ranking))} de {len(inf.ranking)}; completo en Excel)", H2), tabla(cab, filas, anchos)]

    S += [PageBreak(), Paragraph("4. Conclusión", H1)]
    for t, x in inf.conclusion:
        S.append(Paragraph(f"<b>{escape(t)}.</b> {escape(x)}", P))
        S.append(Spacer(1, 4))
    S.append(Paragraph("5. Referencias bibliográficas", H1))
    for r in inf.referencias:
        S.append(Paragraph(escape(r), ParagraphStyle("ref", parent=P, leftIndent=14, firstLineIndent=-14, alignment=0)))
        S.append(Spacer(1, 3))
    doc.build(S, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue()


# ----------------------------------------------------------------------------------------
# Word
# ----------------------------------------------------------------------------------------
def a_word(inf: Informe) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    d = Document()
    sec = d.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    for m in ("left_margin", "right_margin"):
        setattr(sec, m, Cm(2.2))
    sec.top_margin = sec.bottom_margin = Cm(2.0)

    for nombre, tam, color in (("Normal", 10.5, None), ("Heading 1", 16, "1F3864"), ("Heading 2", 12.5, "2E75B6"), ("Title", 22, "1F3864")):
        st = d.styles[nombre]
        st.font.name = "Arial"
        st.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
        st.font.size = Pt(tam)
        if color:
            st.font.color.rgb = RGBColor.from_string(color)

    def parrafo(texto, negrita_ini=None, just=True, size=None):
        p = d.add_paragraph()
        if negrita_ini:
            r = p.add_run(negrita_ini + " ")
            r.bold = True
        r = p.add_run(texto)
        if size:
            r.font.size = Pt(size)
        if just:
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.space_after = Pt(6)
        return p

    def tabla(cab, filas, anchos_cm, size=8):
        t = d.add_table(rows=1, cols=len(cab))
        t.style = "Table Grid"
        t.autofit = False
        for i, c in enumerate(cab):
            cel = t.rows[0].cells[i]
            cel.text = ""
            run = cel.paragraphs[0].add_run(c)
            run.bold = True
            run.font.size = Pt(size)
            run.font.color.rgb = RGBColor(255, 255, 255)
            sh = OxmlElement("w:shd")
            sh.set(qn("w:val"), "clear")
            sh.set(qn("w:fill"), "1F3864")
            cel._tc.get_or_add_tcPr().append(sh)
        for f in filas:
            fila = t.add_row().cells
            for i, v in enumerate(f):
                fila[i].text = ""
                rr = fila[i].paragraphs[0].add_run(str(v))
                rr.font.size = Pt(size)
        for i, w in enumerate(anchos_cm):
            t.columns[i].width = Cm(w)
        for row in t.rows:
            for i, w in enumerate(anchos_cm):
                row.cells[i].width = Cm(w)
        # fila de encabezado repetible
        trPr = t.rows[0]._tr.get_or_add_trPr()
        th = OxmlElement("w:tblHeader")
        th.set(qn("w:val"), "true")
        trPr.append(th)
        d.add_paragraph()

    d.add_paragraph(inf.titulo, style="Title")
    parrafo(f"Alcance: {inf.alcance}", size=11, just=False).runs[0].bold = True
    parrafo(f"Generado el {FECHA_CONSULTA}. Fuentes: microdatos del Censo 2024 y de la ESI (INE).", just=False, size=9)
    if inf.filtros:
        parrafo("; ".join(f"{a}: {b}" for a, b in inf.filtros), "Filtros aplicados:", just=False, size=9)

    d.add_heading("1. Resumen ejecutivo", 1)
    tabla(["Indicador", "Valor"], [[a, b] for a, b in kpis(inf)], [10.0, 5.5], 9)
    for t, x in inf.conclusion[:2]:
        parrafo(x)

    d.add_heading("2. Metodología y fuentes", 1)
    for t, x in inf.metodologia:
        parrafo(x, t + ".")

    d.add_heading("3. Resultados", 1)
    figs = [("mapa", "3.1 Mapa", 12), ("top_bottom", "3.2 Mayores y menores ingresos", 15),
            ("region", "3.3 Dispersión por región", 15), ("ciuo", "3.4 Estructura ocupacional (CIUO)", 15),
            ("dispersion", "3.5 Estructura ocupacional e ingreso", 12)]
    for clave, tit, w in figs:
        if clave in inf.figuras:
            d.add_heading(tit, 2)
            from PIL import Image as _Im
            iw, ih = _Im.open(BytesIO(inf.figuras[clave])).size
            w = min(w, 15.0 * iw / ih)          # alto máximo 15 cm
            d.add_picture(BytesIO(inf.figuras[clave]), width=Cm(w))
            d.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    if "mapa" in inf.figuras:
        parrafo("Nota: el dibujo omite Isla de Pascua, Juan Fernández y la comuna Antártica por escala; sus datos figuran en las tablas.", size=8.5, just=False)

    d.add_heading("Tabla 1. Ocupados e ingreso medio por grupo CIUO", 2)
    cab, filas = tabla_ciuo(inf)
    tabla(cab, filas, [1.3, 7.4, 2.5, 2.3, 2.9])
    d.add_heading("Tabla 2. Ingreso promedio estimado por región", 2)
    cab, filas = tabla_region(inf)
    tabla(cab, filas, [6.5, 2.5, 3.2, 3.4])
    d.add_heading("Tabla 3. Ranking (primeros 40; completo en Excel)", 2)
    cab, filas = tabla_ranking(inf, 40)
    tabla(cab, filas, [0.9, 3.8, 3.0, 3.3, 2.1, 2.7] if inf.fuente == "comunas" else [0.9, 6.5, 3.6, 2.4, 3.0])

    d.add_heading("4. Conclusión", 1)
    for t, x in inf.conclusion:
        parrafo(x, t + ".")
    d.add_heading("5. Referencias bibliográficas", 1)
    for r in inf.referencias:
        p = parrafo(r, just=False)
        p.paragraph_format.left_indent = Cm(0.8)
        p.paragraph_format.first_line_indent = Cm(-0.8)

    buf = BytesIO()
    d.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------------------------------
# Excel (con fórmulas vivas: Ingreso Promedio = Ingreso Total / Ocupados)
# ----------------------------------------------------------------------------------------
def a_excel(inf: Informe) -> bytes:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as L

    F = "Arial"
    hdr_f = Font(name=F, bold=True, color="FFFFFF")
    hdr_fill = PatternFill("solid", fgColor="1F3864")
    inp = Font(name=F, color="0000FF")          # entradas (datos fuente) en azul
    nor = Font(name=F)
    bold = Font(name=F, bold=True)
    CLP, NUM = '$#,##0;($#,##0);-', '#,##0;(#,##0);-'

    wb = Workbook()
    u = inf.unidad
    com = inf.fuente == "comunas"

    # ---------------- Datos (tabla larga, fuente) ----------------
    wd = wb.active
    wd.title = "Datos"
    base = inf.df_long.copy()
    if not inf.incluir_desocupados:
        base = base[base.ciuo != D.CIUO_DESOCUPADOS]
    base["region"] = base["region"].map(D._norm)
    sel = set(inf.ciuo_sel)
    base["incl"] = base.ciuo.isin(sel).astype(int)
    cols = (["cod_comuna", "comuna", "provincia", "region"] if com else ["ciudad", "region"]) + ["ciuo", "grupo", "ocupados", "ingreso_total", "incl"]
    base = base[cols].sort_values(["cod_comuna", "ciuo"] if com else ["ciudad", "ciuo"]).reset_index(drop=True)
    cab = {"cod_comuna": "Código comuna", "comuna": "Comuna", "provincia": "Provincia", "region": "Región", "ciudad": "Ciudad/Conurbación",
           "ciuo": "CIUO", "grupo": "Grupo ocupacional", "ocupados": "Ocupados", "ingreso_total": "Ingreso total ($)",
           "incl": "En selección (1/0)"}
    for j, c in enumerate(cols, 1):
        x = wd.cell(1, j, cab[c]); x.font = hdr_f; x.fill = hdr_fill; x.alignment = Alignment(wrap_text=True, vertical="center")
    for i, row in enumerate(base.itertuples(index=False), 2):
        for j, v in enumerate(row, 1):
            c = wd.cell(i, j, v.item() if hasattr(v, "item") else v)
            c.font = inp if cols[j - 1] in ("ocupados", "ingreso_total", "incl") else nor
            if cols[j - 1] == "ocupados":
                c.number_format = NUM
            if cols[j - 1] == "ingreso_total":
                c.number_format = CLP
    nD = len(base) + 1
    ix = {c: L(i) for i, c in enumerate(cols, 1)}
    rng = lambda c: f"Datos!${ix[c]}$2:${ix[c]}${nD}"
    for j, w in enumerate([13, 22, 18, 20, 9, 46, 13, 18, 12][:len(cols)] if com else [38, 20, 9, 52, 13, 18, 12], 1):
        wd.column_dimensions[L(j)].width = w
    wd.freeze_panes = "A2"
    wd.auto_filter.ref = f"A1:{L(len(cols))}{nD}"

    # ---------------- Ranking ----------------
    wr = wb.create_sheet("Ranking")
    keycols = ["comuna", "provincia", "region"] if com else ["ciudad", "region"]
    r_hdr = ["Pos."] + [cab[c] for c in keycols] + ["Ocupados (selección)", "Ingreso total ($)", "Ingreso promedio ($)", "Ocupados totales", "% ocupados en selección"]
    for j, t in enumerate(r_hdr, 1):
        x = wr.cell(1, j, t); x.font = hdr_f; x.fill = hdr_fill; x.alignment = Alignment(wrap_text=True, vertical="center")
    wr.row_dimensions[1].height = 32
    unit_col_data = ix["comuna"] if com else ix["ciudad"]
    nk = len(keycols)
    cO, cI, cP, cT, cS = (L(nk + 2 + i) for i in range(5))
    for i, row in enumerate(inf.ranking.itertuples(), 2):
        wr.cell(i, 1, i - 1).font = nor
        for j, c in enumerate(keycols, 2):
            wr.cell(i, j, getattr(row, c)).font = nor
        a = f"$B{i}"
        wr[f"{cO}{i}"] = f'=SUMIFS({rng("ocupados")},{rng(u)},{a},{rng("incl")},1)'
        wr[f"{cI}{i}"] = f'=SUMIFS({rng("ingreso_total")},{rng(u)},{a},{rng("incl")},1)'
        wr[f"{cP}{i}"] = f'=IFERROR({cI}{i}/{cO}{i},0)'
        wr[f"{cT}{i}"] = f'=SUMIFS({rng("ocupados")},{rng(u)},{a},{rng("ciuo")},"<>{D.CIUO_DESOCUPADOS}")'
        wr[f"{cS}{i}"] = f'=IFERROR({cO}{i}/{cT}{i},0)'
        for c, fm in ((cO, NUM), (cI, CLP), (cP, CLP), (cT, NUM), (cS, "0.0%")):
            wr[f"{c}{i}"].number_format = fm
            wr[f"{c}{i}"].font = nor
    nR = len(inf.ranking) + 1
    for j, w in enumerate([6, 30, 20, 22, 16, 20, 18, 16, 16][:len(r_hdr)] if com else [6, 44, 22, 16, 20, 18, 16, 16], 1):
        wr.column_dimensions[L(j)].width = w
    wr.freeze_panes = "A2"
    wr.auto_filter.ref = f"A1:{L(len(r_hdr))}{nR}"
    nota = nR + 2
    wr.cell(nota, 1, "Ingreso promedio = Ingreso total / Ocupados (fórmulas sobre la hoja Datos). El orden corresponde al cálculo al momento de generar el informe.").font = Font(name=F, italic=True, size=9)
    if nR > 2:
        ch = BarChart()
        ch.type = "bar"
        ch.title = "Ingreso promedio estimado: 15 mayores"
        ch.style = 10
        k = min(15, nR - 1)
        ch.add_data(Reference(wr, min_col=nk + 4, min_row=1, max_row=k + 1), titles_from_data=True)
        ch.set_categories(Reference(wr, min_col=2, min_row=2, max_row=k + 1))
        ch.y_axis.title = "$ / mes"
        ch.roundedCorners = False
        ch.legend = None
        ch.x_axis.delete = False
        ch.y_axis.delete = False
        ch.x_axis.scaling.orientation = "maxMin"
        ch.height, ch.width = 9, 18
        wr.add_chart(ch, f"{L(len(r_hdr) + 2)}2")

    # ---------------- Por CIUO ----------------
    wc = wb.create_sheet("Por CIUO")
    for j, t in enumerate(["CIUO", "Grupo ocupacional", "Ocupados", "Ingreso total ($)", "Ingreso promedio ($)", "% ocupados"], 1):
        x = wc.cell(1, j, t); x.font = hdr_f; x.fill = hdr_fill
    pc = inf.por_ciuo
    for i, row in enumerate(pc.itertuples(), 2):
        wc.cell(i, 1, int(row.ciuo)).font = nor
        wc.cell(i, 2, row.grupo).font = nor
        wc[f"C{i}"] = f'=SUMIFS({rng("ocupados")},{rng("ciuo")},$A{i})'
        wc[f"D{i}"] = f'=SUMIFS({rng("ingreso_total")},{rng("ciuo")},$A{i})'
        wc[f"E{i}"] = f'=IFERROR(D{i}/C{i},0)'
        wc[f"F{i}"] = f'=IF($A{i}={D.CIUO_DESOCUPADOS},0,IFERROR(C{i}/SUMIFS($C$2:$C${len(pc) + 1},$A$2:$A${len(pc) + 1},"<>{D.CIUO_DESOCUPADOS}"),0))'
        for c, fm in (("C", NUM), ("D", CLP), ("E", CLP), ("F", "0.0%")):
            wc[f"{c}{i}"].number_format = fm
            wc[f"{c}{i}"].font = nor
    tr = len(pc) + 2
    wc.cell(tr, 2, "Total (sin desocupados)").font = bold
    wc[f"C{tr}"] = f'=SUMIFS(C2:C{tr - 1},A2:A{tr - 1},"<>{D.CIUO_DESOCUPADOS}")'
    wc[f"D{tr}"] = f'=SUM(D2:D{tr - 1})'
    wc[f"E{tr}"] = f'=IFERROR(D{tr}/C{tr},0)'
    for c, fm in (("C", NUM), ("D", CLP), ("E", CLP)):
        wc[f"{c}{tr}"].number_format = fm
        wc[f"{c}{tr}"].font = bold
    for j, w in enumerate([8, 60, 14, 20, 20, 12], 1):
        wc.column_dimensions[L(j)].width = w

    # ---------------- Por región ----------------
    wg = wb.create_sheet("Por región")
    for j, t in enumerate(["Región", "Ocupados (selección)", "Ingreso total ($)", "Ingreso promedio ($)"], 1):
        x = wg.cell(1, j, t); x.font = hdr_f; x.fill = hdr_fill
    for i, row in enumerate(inf.por_region.itertuples(), 2):
        wg.cell(i, 1, row.region).font = nor
        wg[f"B{i}"] = f'=SUMIFS({rng("ocupados")},{rng("region")},$A{i},{rng("incl")},1)'
        wg[f"C{i}"] = f'=SUMIFS({rng("ingreso_total")},{rng("region")},$A{i},{rng("incl")},1)'
        wg[f"D{i}"] = f'=IFERROR(C{i}/B{i},0)'
        for c, fm in (("B", NUM), ("C", CLP), ("D", CLP)):
            wg[f"{c}{i}"].number_format = fm
            wg[f"{c}{i}"].font = nor
    for j, w in enumerate([26, 22, 22, 22], 1):
        wg.column_dimensions[L(j)].width = w

    # ---------------- Informe (texto) ----------------
    wi = wb.create_sheet("Informe", 0)
    wi.column_dimensions["A"].width = 34
    wi.column_dimensions["B"].width = 120
    wi["A1"] = inf.titulo
    wi["A1"].font = Font(name=F, bold=True, size=14, color="1F3864")
    wi["A2"] = f"Alcance: {inf.alcance} · Generado el {FECHA_CONSULTA}"
    wi["A2"].font = nor
    r = 4
    wi.cell(r, 1, "Indicador").font = hdr_f; wi.cell(r, 1).fill = hdr_fill
    wi.cell(r, 2, "Valor").font = hdr_f; wi.cell(r, 2).fill = hdr_fill
    r += 1
    # indicadores vivos (fórmulas)
    wi.cell(r, 1, "Ocupados (selección)").font = nor
    wi.cell(r, 2, f"=SUMIFS({rng('ocupados')},{rng('incl')},1)").number_format = NUM
    wi.cell(r + 1, 1, "Ingreso total ($)").font = nor
    wi.cell(r + 1, 2, f"=SUMIFS({rng('ingreso_total')},{rng('incl')},1)").number_format = CLP
    wi.cell(r + 2, 1, "Ingreso promedio ($) = total / ocupados").font = bold
    wi.cell(r + 2, 2, f"=IFERROR(B{r + 1}/B{r},0)").number_format = CLP
    for k_ in range(3):
        wi.cell(r + k_, 2).alignment = Alignment(horizontal="left")
        wi.cell(r + k_, 2).font = bold if k_ == 2 else nor
    r += 4
    if inf.filtros:
        wi.cell(r, 1, "Filtros aplicados").font = bold
        wi.cell(r, 2, "; ".join(f"{a}: {b}" for a, b in inf.filtros)).font = nor
        r += 2

    def bloque(titulo, items):
        nonlocal r
        wi.cell(r, 1, titulo).font = Font(name=F, bold=True, size=12, color="1F3864")
        r += 1
        for t, x in items:
            wi.cell(r, 1, t).font = bold
            c = wi.cell(r, 2, x); c.font = nor; c.alignment = Alignment(wrap_text=True, vertical="top")
            wi.cell(r, 1).alignment = Alignment(wrap_text=True, vertical="top")
            wi.row_dimensions[r].height = max(30, 15 * (len(x) // 115 + 1))
            r += 1
        r += 1

    bloque("Metodología y fuentes", inf.metodologia)
    bloque("Conclusión", inf.conclusion)
    bloque("Referencias bibliográficas", [(f"[{i}]", t) for i, t in enumerate(inf.referencias, 1)])

    wb.calculation.fullCalcOnLoad = True
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
