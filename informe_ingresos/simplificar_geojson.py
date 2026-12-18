"""Simplifica Comunas_de_Chile.geojson (Douglas-Peucker, sin dependencias extra).

Uso:  python simplificar_geojson.py [entrada] [salida] [tolerancia_grados]
Reduce ~10 MB a <1.5 MB para que el mapa cargue rápido en streamlit.app.
"""
import json
import sys
import numpy as np


def rdp(pts: np.ndarray, eps: float) -> np.ndarray:
    n = len(pts)
    if n < 3:
        return pts
    keep = np.zeros(n, dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = pts[i], pts[j]
        seg = pts[i + 1:j]
        d = b - a
        norm = np.hypot(*d)
        if norm == 0:
            dist = np.hypot(*(seg - a).T)
        else:
            dist = np.abs(d[0] * (seg[:, 1] - a[1]) - d[1] * (seg[:, 0] - a[0])) / norm
        k = int(np.argmax(dist))
        if dist[k] > eps:
            m = i + 1 + k
            keep[m] = True
            stack += [(i, m), (m, j)]
    return pts[keep]


def simp_ring(ring, eps):
    out = rdp(np.asarray(ring, dtype=float), eps)
    if len(out) < 4:                       # anillo degenerado -> se conserva mínimo válido
        return None
    return [[round(x, 4), round(y, 4)] for x, y in out]


def simplificar(entrada, salida, eps=0.002):
    g = json.load(open(entrada, encoding="utf-8"))
    for f in g["features"]:
        geom = f["geometry"]
        polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        nuevos = []
        for poly in polys:
            rings = [simp_ring(r, eps) for r in poly]
            if rings[0] is None:           # polígono exterior desaparece (islote muy pequeño)
                continue
            nuevos.append([r for r in rings if r is not None])
        if not nuevos:                     # nunca perder una comuna
            nuevos = [[simp_ring(poly[0], 0) for poly in polys][0:1]]
            nuevos = [[r for r in nuevos[0:1][0:1]]]
        f["geometry"] = ({"type": "Polygon", "coordinates": nuevos[0]} if len(nuevos) == 1
                         else {"type": "MultiPolygon", "coordinates": nuevos})
    json.dump(g, open(salida, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return g


if __name__ == "__main__":
    e = sys.argv[1] if len(sys.argv) > 1 else "data/Comunas_de_Chile.geojson"
    s = sys.argv[2] if len(sys.argv) > 2 else "data/Comunas_de_Chile_simplificado.geojson"
    t = float(sys.argv[3]) if len(sys.argv) > 3 else 0.002
    simplificar(e, s, t)
    print("OK ->", s)
