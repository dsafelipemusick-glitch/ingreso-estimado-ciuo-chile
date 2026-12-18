# Ingreso promedio estimado por comuna y ciudad · Chile

Aplicación **Streamlit** que genera un informe interactivo (mapas, rankings, segmentación por región,
provincia y CIUO) y lo exporta a **PDF, Word y Excel**.

> **Ingreso Promedio = Ingreso Total / Trabajadores (Ocupados)**

Fuentes: microdatos del **Censo 2024** (ocupados por grupo CIUO) y de la **ESI** (ingreso medio por grupo CIUO), ambos del INE.

## Estructura

| Archivo | Contenido |
|---|---|
| `app.py` | Interfaz Streamlit (filtros, mapa, pestañas, descargas) |
| `datos.py` | Carga y cálculo (las dos tablas Excel se tratan por separado) |
| `reportes.py` | Texto del informe, gráficos y exportadores PDF / Word / Excel |
| `simplificar_geojson.py` | Reduce el geojson (10 MB → ~2,5 MB) para que el mapa cargue rápido |
| `data/` | `Comunas_CIUO.xlsx`, `Ciudades_CIUO.xlsx`, `Comunas_de_Chile*.geojson` |

## Ejecutar en local

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Publicar (GitHub → streamlit.app)

1. Cree un repositorio en GitHub y suba **todo el contenido de esta carpeta** (incluida `data/`).
2. Entre a <https://share.streamlit.io>, inicie sesión con GitHub y elija **New app**.
3. Seleccione el repositorio, la rama `main` y el archivo principal `app.py`. Pulse **Deploy**.

## Actualizar los datos

Reemplace los Excel en `data/` manteniendo el formato (hojas `Tabla` y `Nombres` en comunas; hoja `Tabla` en ciudades).
Si cambia el geojson, regenere la versión liviana: `python simplificar_geojson.py`.

## Notas metodológicas

- El Censo no mide ingresos: el ingreso total de cada unidad es **ocupados × ingreso medio ESI del grupo CIUO**.
  Por eso las diferencias entre unidades reflejan **estructura ocupacional**, no salarios locales.
- Por defecto se divide **solo por ocupados** (CIUO 99, población desocupada, se excluye). La casilla de la barra lateral permite
  incluirla para replicar la hoja resumen original.
- Si desea indicar el año de la ESI en las referencias, edite `ESI_ANIO` al inicio de `reportes.py`.
- El mapa estático de PDF/Word omite Isla de Pascua, Juan Fernández y la comuna Antártica por escala (sí figuran en las tablas).
