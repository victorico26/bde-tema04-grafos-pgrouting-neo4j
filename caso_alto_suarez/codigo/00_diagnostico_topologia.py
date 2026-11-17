"""Diagnóstico de la red vial 1:25.000 del Alto Suárez antes de cargarla a los motores.

Mide la conectividad de la red tal como viene (los tramos solo se unen si comparten
el vértice final) y después de partir los tramos en todos los puntos donde se tocan,
que es lo que hace ST_Node en PostGIS. Reporta componentes conexas y verifica que las
tres sedes queden en la componente principal.

Uso, desde la carpeta caso_alto_suarez:
    python codigo/00_diagnostico_topologia.py
"""

import collections
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from shapely.ops import unary_union

BASE = Path(__file__).resolve().parent.parent
VIAS = BASE / "datos" / "vias" / "Vias_clip_uh.shp"
SEDES = BASE / "datos" / "sedes" / "Puntos_Sede.shp"
LIMITE = BASE / "datos" / "limite" / "Limite_UH.shp"
SALIDA = BASE / "resultados" / "diagnostico_topologia.json"
SRID = 9377  # MAGNA-SIRGAS Origen Nacional
DECIMALES = 1  # precisión de 0,1 m para identificar nodos por coordenada


def nombre_legible(texto):
    """Corrige nombres con tildes guardados con doble codificación (p. ej. 'UbatÃ©')."""
    try:
        return texto.encode("latin-1").decode("utf-8") if "Ã" in texto else texto
    except (UnicodeEncodeError, UnicodeDecodeError):
        return texto


def partes(geom):
    return list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]


def extremo(coord):
    return tuple(np.round(coord[:2], DECIMALES))


def conectividad(lineas):
    """Grado de cada nodo y componentes conexas por unión de extremos."""
    padre = {}

    def raiz(x):
        padre.setdefault(x, x)
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    grado = collections.Counter()
    for linea in lineas:
        c = linea.coords
        a, b = extremo(c[0]), extremo(c[-1])
        grado[a] += 1
        grado[b] += 1
        padre[raiz(a)] = raiz(b)
    componentes = collections.Counter(raiz(n) for n in grado)
    return grado, componentes, raiz


def main():
    vias = gpd.read_file(VIAS).to_crs(SRID)
    vias["geometry"] = shapely.force_2d(vias.geometry)
    sedes = gpd.read_file(SEDES).to_crs(SRID)
    limite = gpd.read_file(LIMITE).to_crs(SRID)

    km_tipo = (vias.length.groupby(vias["TIPO_VIA"]).sum() / 1000).round(0).astype(int)

    # 1. Red tal como viene
    originales = [p for g in vias.geometry for p in partes(g)]
    grado, comp, _ = conectividad(originales)

    # 2. Red partida en todos los cruces (equivalente a ST_Node)
    noded = list(unary_union(originales).geoms)
    grado_n, comp_n, raiz_n = conectividad(noded)
    principal = comp_n.most_common(1)[0][0]
    tramos = gpd.GeoDataFrame(geometry=noded, crs=SRID)
    tramos["comp"] = [raiz_n(extremo(t.coords[0])) for t in noded]
    km_principal = tramos.loc[tramos["comp"] == principal].length.sum() / 1000

    sedes_res = {}
    for _, s in sedes.iterrows():
        i = tramos.distance(s.geometry).idxmin()
        sedes_res[nombre_legible(s["Sede"])] = {
            "distancia_a_via_m": round(float(tramos.distance(s.geometry).min()), 1),
            "en_componente_principal": bool(tramos.at[i, "comp"] == principal),
        }

    reporte = {
        "srid": SRID,
        "area_uh_km2": round(float(limite.union_all().area) / 1e6, 1),
        "tramos_originales": int(len(vias)),
        "longitud_total_km": round(float(vias.length.sum()) / 1000, 1),
        "km_por_tipo_via": {int(k): int(v) for k, v in km_tipo.items()},
        "como_viene": {
            "nodos": len(grado),
            "extremos_colgantes": sum(1 for v in grado.values() if v == 1),
            "componentes": len(comp),
        },
        "partida_en_cruces": {
            "tramos": len(noded),
            "nodos": len(grado_n),
            "extremos_colgantes": sum(1 for v in grado_n.values() if v == 1),
            "componentes": len(comp_n),
            "componente_principal_nodos": comp_n[principal],
            "componente_principal_tramos": int((tramos["comp"] == principal).sum()),
            "componente_principal_km": round(float(km_principal), 1),
        },
        "sedes": sedes_res,
    }
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(reporte, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
