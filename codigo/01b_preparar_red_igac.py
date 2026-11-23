"""Prepara la red vial 1:25.000 del IGAC (Alto Suárez) y la exporta a los dos CSV neutros.

Produce nodos.csv, aristas.csv y metadatos.json con el mismo formato que
01_descargar_red_osm.py, de modo que 02_cargar_postgis.sql, 03_cargar_neo4j.cypher y
04_benchmark.py se usan sin cambios.

La red del IGAC no viene lista para rutear, por lo que el guion hace lo siguiente:

1. Toma solo las vías vehiculares (TIPO_VIA 1 a 6). Los caminos y senderos (TIPO_VIA 7)
   quedan por fuera, porque el IGAC los clasifica como vías para peatones y animales.
2. Parte los tramos en todos los puntos donde se tocan, como lo hace ST_Node en PostGIS.
   En la capa original el extremo de un tramo suele caer sobre el interior de otro, sin
   que ese otro tenga un vértice en el cruce.
3. Conserva la componente conexa principal, para que toda pareja de nodos tenga ruta,
   y elimina los pedazos de centímetros que empiezan y terminan en el mismo nodo.
4. Asigna a cada tramo la velocidad de diseño según su tipo de vía (tabla VELOCIDAD_KMH)
   y calcula el tiempo de recorrido. La longitud se mide en MAGNA-SIRGAS Origen
   Nacional (EPSG:9377).
5. Exporta cada tramo como dos arcos, uno por sentido, porque la capa del IGAC no
   registra sentido de circulación.

Además de los tres archivos del flujo común, escribe dos archivos propios del caso:

- aristas_atributos.csv: tipo de vía, accesibilidad y velocidad de cada arco, para el
  escenario de cierre de vías (E3). Va aparte para no alterar el formato de aristas.csv.
- sedes_nodos.csv: nodo de la red más cercano a cada sede, como origen de rutas e
  isócronas (E2 y E3).

Uso, desde la carpeta del tema:
    python codigo/01b_preparar_red_igac.py
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import shapely
from shapely.ops import unary_union

RAIZ = Path(__file__).resolve().parent.parent
CASO = RAIZ / "caso_alto_suarez" / "datos"
VIAS = CASO / "vias" / "Vias_clip_uh.shp"
SEDES = CASO / "sedes" / "Puntos_Sede.shp"
SALIDA = RAIZ / "data_heavy" / "import"

SRID_METRICO = 9377  # MAGNA-SIRGAS Origen Nacional, para longitudes
SRID_GEOGRAFICO = 4326  # el mismo de la red de OSM, para que los guiones de carga no cambien
DECIMALES_NODO = 1  # dos extremos a menos de 0,1 m se toman como el mismo nodo

# Velocidad de diseño (km/h) por TIPO_VIA, según la Tabla 2.1 del Manual de Diseño
# Geométrico de Carreteras del INVIAS (2008). Se toman valores conservadores porque
# el área combina valles planos con terreno montañoso.
VELOCIDAD_KMH = {
    1: 60,  # pavimentada, dos o más carriles: mínimo de primaria de una calzada en terreno montañoso
    2: 40,  # sin pavimentar, dos o más carriles: mínimo de secundaria en terreno montañoso
    3: 40,  # pavimentada angosta: máximo de terciaria
    4: 30,  # sin pavimentar angosta (afirmado): mínimo de terciaria en terreno ondulado
    5: 20,  # placa huella, terciaria veredal de bajo tránsito: mínimo de terciaria
    6: 15,  # carreteable sin afirmado: el INVIAS no lo cubre, se supone por debajo de su mínimo
}


def nombre_legible(texto):
    """Corrige nombres con tildes guardados con doble codificación (p. ej. 'UbatÃ©')."""
    try:
        return texto.encode("latin-1").decode("utf-8") if "Ã" in texto else texto
    except (UnicodeEncodeError, UnicodeDecodeError):
        return texto


def partes(geom):
    return list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]


def clave_nodo(coord):
    return tuple(np.round(coord[:2], DECIMALES_NODO))


def partir_en_cruces(vias):
    """Parte los tramos donde se tocan y devuelve cada pedazo con los atributos de su vía."""
    originales = [p for g in vias.geometry for p in partes(g)]
    pedazos = list(unary_union(originales).geoms)

    # Cada pedazo hereda los atributos de la vía que lo contiene. Si dos vías se
    # superponen, se conserva la de mejor tipo (el número menor).
    arbol = shapely.STRtree(vias.geometry.to_numpy())
    medios = [p.interpolate(0.5, normalized=True) for p in pedazos]
    idx_medio, idx_via = arbol.query(medios, predicate="dwithin", distance=0.01)
    candidatos = pd.DataFrame({"pedazo": idx_medio, "tipo_via": vias["TIPO_VIA"].to_numpy()[idx_via],
                               "fila": idx_via})
    elegido = candidatos.sort_values(["pedazo", "tipo_via"]).drop_duplicates("pedazo")
    if len(elegido) != len(pedazos):
        raise RuntimeError("Hay pedazos de vía sin una vía original que los contenga.")

    tramos = gpd.GeoDataFrame(
        {
            "tipo_via": elegido["tipo_via"].to_numpy(),
            "accesibilidad": vias["ACCESIBILI"].to_numpy()[elegido["fila"].to_numpy()],
        },
        geometry=pedazos,
        crs=vias.crs,
    )
    return tramos


def componente_principal(tramos):
    """Deja solo los tramos de la componente conexa más grande."""
    grafo = nx.Graph()
    for i, linea in enumerate(tramos.geometry):
        grafo.add_edge(clave_nodo(linea.coords[0]), clave_nodo(linea.coords[-1]))
    componentes = sorted(nx.connected_components(grafo), key=len, reverse=True)
    principal = componentes[0]
    en_principal = [clave_nodo(l.coords[0]) in principal for l in tramos.geometry]
    resumen = {
        "componentes": len(componentes),
        "nodos_red_completa": grafo.number_of_nodes(),
        "tramos_red_completa": len(tramos),
        "km_red_completa": round(float(tramos.length.sum()) / 1000, 1),
    }
    return tramos.loc[en_principal].reset_index(drop=True), resumen


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--escala", default="alto_suarez", help="Etiqueta de la red en metadatos.json")
    args = parser.parse_args()

    vias = gpd.read_file(VIAS).to_crs(SRID_METRICO)
    vias["geometry"] = shapely.force_2d(vias.geometry)
    vias = vias.loc[vias["TIPO_VIA"].isin(VELOCIDAD_KMH)].reset_index(drop=True)

    tramos = partir_en_cruces(vias)
    tramos, resumen = componente_principal(tramos)

    # Al partir los tramos quedan unos pocos pedazos de centímetros que empiezan y
    # terminan en el mismo nodo. No aportan a la red y su geometría no es válida al
    # redondearla, por lo que se eliminan. Los bucles de más de 1 m se conservan.
    extremos_a = [clave_nodo(l.coords[0]) for l in tramos.geometry]
    extremos_b = [clave_nodo(l.coords[-1]) for l in tramos.geometry]
    microbucle = np.array([a == b for a, b in zip(extremos_a, extremos_b)]) & (tramos.length.to_numpy() < 1)
    resumen["microbucles_eliminados"] = int(microbucle.sum())
    tramos = tramos.loc[~microbucle].reset_index(drop=True)

    # Nodos: identificador consecutivo por coordenada de extremo
    extremos_a = [clave_nodo(l.coords[0]) for l in tramos.geometry]
    extremos_b = [clave_nodo(l.coords[-1]) for l in tramos.geometry]
    claves = sorted(set(extremos_a) | set(extremos_b))
    id_nodo = {c: i + 1 for i, c in enumerate(claves)}
    puntos = gpd.GeoSeries(gpd.points_from_xy([c[0] for c in claves], [c[1] for c in claves]),
                           crs=SRID_METRICO).to_crs(SRID_GEOGRAFICO)
    nodos = pd.DataFrame({"id": range(1, len(claves) + 1),
                          "lon": puntos.x.round(7).to_numpy(), "lat": puntos.y.round(7).to_numpy()})

    # Tramos con longitud, velocidad y tiempo
    tramos["source"] = [id_nodo[c] for c in extremos_a]
    tramos["target"] = [id_nodo[c] for c in extremos_b]
    tramos["longitud_m"] = tramos.length
    tramos["velocidad_kmh"] = tramos["tipo_via"].map(VELOCIDAD_KMH)
    tramos["tiempo_s"] = tramos["longitud_m"] / (tramos["velocidad_kmh"] / 3.6)
    tramos["tramo"] = range(1, len(tramos) + 1)
    geo = tramos.geometry.to_crs(SRID_GEOGRAFICO)

    # Dos arcos por tramo: ida con la geometría original, vuelta con la geometría invertida
    ida = pd.DataFrame({"source": tramos["source"], "target": tramos["target"],
                        "wkt": geo.to_wkt(rounding_precision=7)})
    vuelta = pd.DataFrame({"source": tramos["target"], "target": tramos["source"],
                           "wkt": geo.reverse().to_wkt(rounding_precision=7)})
    comunes = tramos[["tramo", "longitud_m", "tiempo_s", "tipo_via", "accesibilidad", "velocidad_kmh"]]
    arcos = pd.concat([pd.concat([ida, comunes], axis=1), pd.concat([vuelta, comunes], axis=1)],
                      ignore_index=True).sort_values(["tramo", "source"], kind="stable")
    arcos.insert(0, "id", range(1, len(arcos) + 1))
    arcos["longitud_m"] = arcos["longitud_m"].round(2)
    arcos["tiempo_s"] = arcos["tiempo_s"].round(2)

    aristas = arcos[["id", "source", "target", "longitud_m", "tiempo_s", "wkt"]]
    atributos = arcos[["id", "tramo", "tipo_via", "accesibilidad", "velocidad_kmh"]]

    # Nodo más cercano a cada sede
    sedes = gpd.read_file(SEDES).to_crs(SRID_METRICO)
    nodos_m = gpd.GeoDataFrame({"id": nodos["id"]},
                               geometry=gpd.points_from_xy([c[0] for c in claves], [c[1] for c in claves]),
                               crs=SRID_METRICO)
    cercanos = gpd.sjoin_nearest(sedes, nodos_m, distance_col="distancia_m")
    sedes_nodos = pd.DataFrame({"sede": [nombre_legible(s) for s in cercanos["Sede"]],
                                "nodo": cercanos["id"].to_numpy(),
                                "distancia_m": cercanos["distancia_m"].round(1).to_numpy()})

    SALIDA.mkdir(parents=True, exist_ok=True)
    nodos.to_csv(SALIDA / "nodos.csv", index=False)
    aristas.to_csv(SALIDA / "aristas.csv", index=False)
    atributos.to_csv(SALIDA / "aristas_atributos.csv", index=False)
    sedes_nodos.to_csv(SALIDA / "sedes_nodos.csv", index=False)

    metadatos = {
        "escala": args.escala,
        "lugares": ["Unidad hidrográfica Río Alto Suárez (2401-01)"],
        "fecha_descarga_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fuente": "IGAC, base vectorial 1:25.000 (Colombia en Mapas, CC BY 4.0), vías TIPO_VIA 1 a 6",
        "fecha_corte_osm": None,
        "velocidad_kmh_por_tipo_via": VELOCIDAD_KMH,
        "red_antes_de_filtrar": resumen,
        "nodos": len(nodos),
        "aristas": len(aristas),
        "tramos": len(tramos),
        "longitud_total_km": round(float(aristas["longitud_m"].sum()) / 1000, 1),
        "longitud_vial_km": round(float(tramos["longitud_m"].sum()) / 1000, 1),
    }
    (SALIDA / "metadatos.json").write_text(json.dumps(metadatos, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Nodos: {len(nodos):,}  Arcos: {len(aristas):,}  Tramos: {len(tramos):,}  "
          f"Longitud vial: {metadatos['longitud_vial_km']:,} km")
    print(sedes_nodos.to_string(index=False))
    print(f"Archivos escritos en: {SALIDA}")


if __name__ == "__main__":
    main()
