"""Carga, limpieza y cálculo del Ingreso Promedio estimado (comunas y ciudades de Chile).

    Ingreso Promedio = Ingreso Total / Trabajadores (Ocupados)

Los dos libros Excel son INDEPENDIENTES: nunca se cruzan ni se mezclan sus tablas.
  * Comunas_CIUO.xlsx  -> unidad = comuna (345), con Provincia y Región. Se une SOLO con el geojson.
  * Ciudades_CIUO.xlsx -> unidad = ciudad/conurbación (70), con Región. No tiene geometría.
"""
from __future__ import annotations

import json
import warnings
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")

RUTA = Path(__file__).parent / "data"
XLSX_COMUNAS = RUTA / "Comunas_CIUO.xlsx"
XLSX_CIUDADES = RUTA / "Ciudades_CIUO.xlsx"
GEOJSON_SIMPLE = RUTA / "Comunas_de_Chile_simplificado.geojson"
GEOJSON_ORIGINAL = RUTA / "Comunas_de_Chile.geojson"

CIUO_DESOCUPADOS = 99  # "Población Desocupada": no es trabajador y su ingreso es 0

ORDEN_REGIONES = [
    "Arica y Parinacota", "Tarapacá", "Antofagasta", "Atacama", "Coquimbo", "Valparaíso",
    "Metropolitana", "O'Higgins", "Maule", "Ñuble", "Biobío", "La Araucanía", "Los Ríos",
    "Los Lagos", "Aysén", "Magallanes",
]


def _norm(txt: str) -> str:
    return str(txt).replace("’", "'").replace("´", "'").strip()


def clave_region(r: str) -> int:
    r = _norm(r)
    return ORDEN_REGIONES.index(r) if r in ORDEN_REGIONES else 99


def ordenar_regiones(regiones) -> list[str]:
    return sorted({_norm(r) for r in regiones}, key=lambda r: (clave_region(r), r))


# ----------------------------------------------------------------------------------------
# Carga
# ----------------------------------------------------------------------------------------
@lru_cache(maxsize=1)
def cargar_comunas() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Devuelve (tabla larga comuna×CIUO, catálogo CIUO con ingreso medio ESI)."""
    tabla = pd.read_excel(XLSX_COMUNAS, sheet_name="Tabla", header=2).iloc[:, 1:5]
    tabla.columns = ["cod_comuna", "ciuo", "ocupados", "ingreso_total"]
    tabla = tabla.dropna().astype(int)

    nombres = pd.read_excel(XLSX_COMUNAS, sheet_name="Nombres", header=1)
    cat = nombres.iloc[:, 1:4].dropna()
    cat.columns = ["ciuo", "grupo", "ingreso_esi"]
    cat = cat.astype({"ciuo": int, "ingreso_esi": float})

    com = nombres.iloc[:, 5:9].dropna()
    com.columns = ["cod_comuna", "comuna", "provincia", "region"]
    com["cod_comuna"] = com["cod_comuna"].astype(int)
    for c in ("comuna", "provincia", "region"):
        com[c] = com[c].map(_norm)

    df = (tabla.merge(com, on="cod_comuna", how="left", validate="m:1")
                .merge(cat[["ciuo", "grupo"]], on="ciuo", how="left", validate="m:1"))
    # catálogo: el grupo 99 no figura en la hoja Nombres
    df["grupo"] = df["grupo"].fillna("Población desocupada")
    if CIUO_DESOCUPADOS not in set(cat.ciuo):
        cat = pd.concat([cat, pd.DataFrame([{"ciuo": CIUO_DESOCUPADOS, "grupo": "Población desocupada",
                                             "ingreso_esi": 0.0}])], ignore_index=True)
    return df, cat


@lru_cache(maxsize=1)
def cargar_ciudades() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Devuelve (tabla larga ciudad×CIUO, catálogo CIUO)."""
    t = pd.read_excel(XLSX_CIUDADES, sheet_name="Tabla").iloc[:, :6]
    t.columns = ["ciudad", "region", "ciuo", "grupo", "ocupados", "ingreso_total"]
    t = t.dropna().copy()
    t["ciudad"] = t["ciudad"].map(_norm)
    t["region"] = t["region"].map(_norm)
    t = t.astype({"ciuo": int, "ocupados": int, "ingreso_total": int})
    cat = t.groupby(["ciuo", "grupo"], as_index=False).agg(o=("ocupados", "sum"), i=("ingreso_total", "sum"))
    cat["ingreso_esi"] = cat.i / cat.o.clip(lower=1)
    cat = cat[["ciuo", "grupo", "ingreso_esi"]].sort_values("ciuo").reset_index(drop=True)
    return t, cat


@lru_cache(maxsize=1)
def cargar_geojson() -> dict:
    ruta = GEOJSON_SIMPLE if GEOJSON_SIMPLE.exists() else GEOJSON_ORIGINAL
    return json.loads(ruta.read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------------------
# Cálculo
# ----------------------------------------------------------------------------------------
def agregar(df: pd.DataFrame, por: list[str] | str, ciuo: list[int] | None = None,
            incluir_desocupados: bool = False) -> pd.DataFrame:
    """Ingreso promedio = Σ ingreso total / Σ ocupados, por la(s) columna(s) `por`.

    Además entrega `pct_ocupados`: peso de los grupos CIUO elegidos sobre el total de ocupados
    de cada unidad (siempre excluyendo desocupados), útil para mapear la composición.
    """
    por = [por] if isinstance(por, str) else list(por)
    base = df if incluir_desocupados else df[df.ciuo != CIUO_DESOCUPADOS]
    sel = base if ciuo is None else base[base.ciuo.isin(ciuo)]

    g = sel.groupby(por, as_index=False).agg(ocupados=("ocupados", "sum"),
                                              ingreso_total=("ingreso_total", "sum"))
    g["ingreso_promedio"] = np.where(g.ocupados > 0, g.ingreso_total / g.ocupados.replace(0, np.nan), np.nan)

    tot = (df[df.ciuo != CIUO_DESOCUPADOS].groupby(por, as_index=False)
             .agg(ocupados_total=("ocupados", "sum")))
    g = g.merge(tot, on=por, how="left")
    g["pct_ocupados"] = np.where(g.ocupados_total > 0, 100 * g.ocupados / g.ocupados_total.replace(0, np.nan), np.nan)
    return g


def promedio_nacional(df: pd.DataFrame, ciuo=None, incluir_desocupados=False) -> float:
    base = df if incluir_desocupados else df[df.ciuo != CIUO_DESOCUPADOS]
    base = base if ciuo is None else base[base.ciuo.isin(ciuo)]
    o = base.ocupados.sum()
    return float(base.ingreso_total.sum() / o) if o else float("nan")


def composicion(df: pd.DataFrame, por: str) -> pd.DataFrame:
    """% de ocupados por grupo CIUO dentro de cada unidad (sin desocupados)."""
    b = df[df.ciuo != CIUO_DESOCUPADOS]
    p = b.pivot_table(index=por, columns="ciuo", values="ocupados", aggfunc="sum", fill_value=0)
    return p.div(p.sum(axis=1).replace(0, np.nan), axis=0) * 100


def _rango(s: pd.Series) -> pd.Series:
    return s.rank(method="average")


def hallazgos(df: pd.DataFrame, unidad: str, etiqueta: str, min_ocupados: int = 0) -> dict:
    """Indicadores objetivos que alimentan la conclusión (todo se calcula desde los datos)."""
    a = agregar(df, unidad)
    a_con = agregar(df, unidad, incluir_desocupados=True)
    a = a[a.ocupados >= min_ocupados].sort_values("ingreso_promedio", ascending=False).reset_index(drop=True)
    nac = promedio_nacional(df)

    comp = composicion(df, unidad)
    alto = comp.reindex(columns=[c for c in (1, 2, 3) if c in comp.columns]).sum(axis=1).rename("pct_alto")
    basico = comp.reindex(columns=[c for c in (6, 9) if c in comp.columns]).sum(axis=1).rename("pct_basico")
    m = a.merge(alto, left_on=unidad, right_index=True).merge(basico, left_on=unidad, right_index=True)
    r_alto = float(np.corrcoef(m.ingreso_promedio, m.pct_alto)[0, 1]) if len(m) > 2 else float("nan")
    r_bas = float(np.corrcoef(m.ingreso_promedio, m.pct_basico)[0, 1]) if len(m) > 2 else float("nan")

    # sensibilidad de la definición del denominador (con vs. sin desocupados)
    j = a[[unidad, "ingreso_promedio"]].merge(a_con[[unidad, "ingreso_promedio"]], on=unidad,
                                              suffixes=("_ocup", "_total"))
    rho = float(np.corrcoef(_rango(j.ingreso_promedio_ocup), _rango(j.ingreso_promedio_total))[0, 1]) if len(j) > 2 else float("nan")
    sesgo = (1 - j.ingreso_promedio_total / j.ingreso_promedio_ocup) * 100

    k = min(10, max(len(a) // 4, 1))
    top, bot = a.head(k), a.tail(k)
    n_nac = a.ocupados.sum()
    desv = float(np.sqrt(np.average((a.ingreso_promedio - np.average(a.ingreso_promedio, weights=a.ocupados)) ** 2,
                                     weights=a.ocupados)))
    return dict(
        etiqueta=etiqueta, n_unidades=len(a), ocupados=int(n_nac), nacional=nac,
        mediana=float(a.ingreso_promedio.median()), maximo=a.iloc[0], minimo=a.iloc[-1],
        razon_max_min=float(a.iloc[0].ingreso_promedio / a.iloc[-1].ingreso_promedio),
        top=top, bottom=bot, k=k, cv=desv / nac if nac else float("nan"),
        r_alto=r_alto, r_basico=r_bas, rho_denominador=rho,
        sesgo_denominador_medio=float(sesgo.mean()), sesgo_denominador_max=float(sesgo.max()),
        ranking=a,
    )


def formato_clp(x: float) -> str:
    return "—" if pd.isna(x) else "$" + f"{x:,.0f}".replace(",", ".")


def formato_miles(x: float) -> str:
    return "—" if pd.isna(x) else f"{x:,.0f}".replace(",", ".")
