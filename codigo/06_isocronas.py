"""Experimento E2: isócronas (áreas alcanzables en 10, 20 y 30 minutos).

El entregable de una isócrona es un polígono. Por eso se compara lo que cada motor
necesita para producirlo:

- pgrouting:       pgr_drivingDistance detiene la búsqueda en el umbral de costo, y
                   PostGIS construye el polígono (ST_ConcaveHull) y su área en el
                   servidor, en la misma consulta.
- neo4j_dijkstra:  gds.allShortestPaths.dijkstra recorre todos los nodos alcanzables
                   (no tiene umbral), se filtran en Cypher los que están dentro del
                   tiempo y el polígono se construye en el cliente con shapely.
- neo4j_delta:     igual, con Delta-Stepping (versión paralela de GDS).

Neo4j no construye polígonos ni calcula áreas: ese paso se mide aparte
(poligono_ms) y se hace con la misma operación de GEOS que usa PostGIS
(concave hull con el mismo parámetro), para que los polígonos sean comparables.

Verificación: el conjunto de nodos alcanzados en Neo4j debe coincidir con el de
pgRouting, y el área de los polígonos debe ser la misma.

Uso, desde la carpeta del tema (con la red de la escala deseada ya cargada):
    python codigo/06_isocronas.py
    python codigo/06_isocronas.py --origenes 123,456 --umbrales-min 30,60,90
"""

import argparse
import csv
import json
import os
import random
import statistics
import time
from pathlib import Path

import psycopg2
import shapely
from neo4j import GraphDatabase
from pyproj import Geod

RAIZ = Path(__file__).resolve().parent.parent
NODOS_CSV = RAIZ / "data_heavy" / "import" / "nodos.csv"
METADATOS = RAIZ / "data_heavy" / "import" / "metadatos.json"
RESULTADOS = RAIZ / "resultados"  # versionado: lo lee el informe

GEOD = Geod(ellps="WGS84")
TOLERANCIA_S = 1e-6

SQL_TIEMPO_SERVIDOR = "extract(epoch FROM clock_timestamp() - statement_timestamp()) * 1000"

# Una sola consulta: búsqueda acotada, polígono y área geodésica (m²) en el servidor
SQL_ISOCRONA = f"""
    SELECT count(*),
           ST_Area(ST_ConcaveHull(ST_Collect(n.geom), %(ratio)s)::geography),
           ST_AsGeoJSON(ST_ConcaveHull(ST_Collect(n.geom), %(ratio)s)),
           {SQL_TIEMPO_SERVIDOR}
    FROM pgr_drivingDistance(
        'SELECT id, source, target, tiempo_s AS cost FROM red.aristas',
        %(origen)s::bigint, %(umbral)s::float8, directed := true
    ) AS d
    INNER JOIN red.nodos n
        ON n.id = d.node"""

SQL_NODOS_ALCANZADOS = """
    SELECT node
    FROM pgr_drivingDistance(
        'SELECT id, source, target, tiempo_s AS cost FROM red.aristas',
        %(origen)s::bigint, %(umbral)s::float8, directed := true
    )"""

CYPHER_ISOCRONA = {
    "dijkstra": """
        MATCH (o:Interseccion {id: $origen})
        CALL gds.allShortestPaths.dijkstra.stream('red_vial', {
            sourceNode: o, relationshipWeightProperty: 'tiempo_s'
        })
        YIELD targetNode, totalCost
        WITH targetNode, totalCost
        WHERE totalCost <= $umbral
        WITH gds.util.asNode(targetNode) AS n
        RETURN n.id AS id, n.lon AS lon, n.lat AS lat""",
    "delta": """
        MATCH (o:Interseccion {id: $origen})
        CALL gds.allShortestPaths.delta.stream('red_vial', {
            sourceNode: o, relationshipWeightProperty: 'tiempo_s'
        })
        YIELD targetNode, totalCost
        WITH targetNode, totalCost
        WHERE totalCost <= $umbral
        WITH gds.util.asNode(targetNode) AS n
        RETURN n.id AS id, n.lon AS lon, n.lat AS lat""",
}

CYPHER_PROYECTAR = """
    CALL gds.graph.drop('red_vial', false) YIELD graphName
    WITH count(*) AS eliminados
    CALL gds.graph.project(
        'red_vial', 'Interseccion', 'TRAMO',
        {nodeProperties: ['lat', 'lon'], relationshipProperties: ['longitud_m', 'tiempo_s']}
    )
    YIELD relationshipCount
    RETURN relationshipCount"""

COLUMNAS = [
    "escala", "origen", "umbral_min", "motor", "repeticion", "latencia_cliente_ms",
    "latencia_servidor_ms", "poligono_ms", "total_ms", "nodos_alcanzados", "area_km2",
    "nodos_coinciden", "diferencia_area_pct",
]


def area_geodesica_km2(geometria):
    if geometria.is_empty or geometria.geom_type not in ("Polygon", "MultiPolygon"):
        return 0.0
    area, _ = GEOD.geometry_area_perimeter(geometria)
    return abs(area) / 1e6


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--origenes", help="Ids de nodos separados por coma; por defecto, al azar")
    parser.add_argument("--n-origenes", type=int, default=10)
    parser.add_argument("--umbrales-min", default="10,20,30")
    parser.add_argument("--repeticiones", type=int, default=3)
    parser.add_argument("--ratio", type=float, default=0.3,
                        help="Parámetro del concave hull (0 = más ceñido, 1 = envolvente convexa)")
    parser.add_argument("--semilla", type=int, default=2026)
    args = parser.parse_args()

    escala = "s"
    if METADATOS.exists():
        escala = json.loads(METADATOS.read_text(encoding="utf-8")).get("escala", escala)
    umbrales = [float(x) for x in args.umbrales_min.split(",")]

    if args.origenes:
        origenes = [int(x) for x in args.origenes.split(",")]
    else:
        with open(NODOS_CSV, newline="", encoding="utf-8") as archivo:
            ids = [int(f["id"]) for f in csv.DictReader(archivo)]
        origenes = random.Random(args.semilla).sample(ids, args.n_origenes)

    conexion = psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"), port=os.getenv("PGPORT", "5434"),
        user=os.getenv("PGUSER", "profe_unal"), password=os.getenv("PGPASSWORD", "geomatica2025"),
        dbname=os.getenv("PGDATABASE", "bde_tema04"),
    )
    conexion.autocommit = True
    controlador = GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", "geomatica2025")),
    )

    print(f"E2, escala {escala}: {len(origenes)} orígenes, umbrales {umbrales} min, "
          f"{args.repeticiones} repeticiones, concave hull {args.ratio}")
    filas = []

    with conexion.cursor() as cur, controlador.session() as ses:
        ses.run(CYPHER_PROYECTAR).consume()  # la proyección se pierde al reiniciar Neo4j

        def isocrona_pg(origen, umbral_s):
            inicio = time.perf_counter()
            cur.execute(SQL_ISOCRONA, {"origen": origen, "umbral": umbral_s, "ratio": args.ratio})
            nodos, area_m2, _geojson, servidor_ms = cur.fetchone()
            cliente_ms = (time.perf_counter() - inicio) * 1000
            return cliente_ms, float(servidor_ms), 0.0, nodos, (area_m2 or 0.0) / 1e6, None

        def isocrona_neo(algoritmo, origen, umbral_s):
            inicio = time.perf_counter()
            resultado = ses.run(CYPHER_ISOCRONA[algoritmo], origen=origen, umbral=umbral_s + TOLERANCIA_S)
            registros = list(resultado)
            resumen = resultado.consume()
            cliente_ms = (time.perf_counter() - inicio) * 1000
            servidor_ms = (resumen.result_available_after or 0) + (resumen.result_consumed_after or 0)
            # Polígono en el cliente: la misma operación de GEOS que ST_ConcaveHull
            inicio = time.perf_counter()
            puntos = shapely.multipoints([(r["lon"], r["lat"]) for r in registros])
            poligono = shapely.concave_hull(puntos, ratio=args.ratio)
            area = area_geodesica_km2(poligono)
            poligono_ms = (time.perf_counter() - inicio) * 1000
            return cliente_ms, float(servidor_ms), poligono_ms, len(registros), area, {r["id"] for r in registros}

        # Calentamiento (sin medir)
        for _ in range(2):
            isocrona_pg(origenes[0], umbrales[0] * 60)
            isocrona_neo("dijkstra", origenes[0], umbrales[0] * 60)
            isocrona_neo("delta", origenes[0], umbrales[0] * 60)

        total = len(origenes) * len(umbrales)
        paso = 0
        for origen in origenes:
            for umbral_min in umbrales:
                paso += 1
                print(f"  Isócrona {paso}/{total}: origen {origen}, {umbral_min:g} min".ljust(60), end="\r")
                umbral_s = umbral_min * 60
                cur.execute(SQL_NODOS_ALCANZADOS, {"origen": origen, "umbral": umbral_s})
                nodos_ref = {r[0] for r in cur.fetchall()}
                area_ref = None

                for repeticion in range(1, args.repeticiones + 1):
                    mediciones = [("pgrouting", isocrona_pg(origen, umbral_s))]
                    mediciones.append(("neo4j_dijkstra", isocrona_neo("dijkstra", origen, umbral_s)))
                    mediciones.append(("neo4j_delta", isocrona_neo("delta", origen, umbral_s)))
                    for motor, (cli, srv, pol, n, area, ids) in mediciones:
                        if motor == "pgrouting":
                            area_ref = area
                            coinciden = True
                            dif_area = 0.0
                        else:
                            coinciden = ids == nodos_ref
                            dif_area = 0.0 if not area_ref else (area - area_ref) / area_ref * 100
                        filas.append({
                            "escala": escala, "origen": origen, "umbral_min": umbral_min,
                            "motor": motor, "repeticion": repeticion,
                            "latencia_cliente_ms": round(cli, 3), "latencia_servidor_ms": round(srv, 3),
                            "poligono_ms": round(pol, 3), "total_ms": round(cli + pol, 3),
                            "nodos_alcanzados": n, "area_km2": round(area, 4),
                            "nodos_coinciden": coinciden, "diferencia_area_pct": round(dif_area, 4),
                        })
        print()

    conexion.close()
    controlador.close()

    RESULTADOS.mkdir(parents=True, exist_ok=True)
    salida = RESULTADOS / f"e2_isocronas_{escala}.csv"
    with open(salida, "w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS)
        escritor.writeheader()
        escritor.writerows(filas)

    print()
    print(f"{'motor':<16} {'umbral':>6} {'nodos':>7} {'área km²':>9} {'consulta':>9} "
          f"{'polígono':>9} {'total':>8} {'coinciden':>10} {'dif. área':>9}")
    grupos = {}
    for f in filas:
        grupos.setdefault((f["motor"], f["umbral_min"]), []).append(f)
    orden = ["pgrouting", "neo4j_dijkstra", "neo4j_delta"]
    for (motor, umbral), lista in sorted(grupos.items(), key=lambda x: (orden.index(x[0][0]), x[0][1])):
        med = lambda c: statistics.median(f[c] for f in lista)
        dif = max(abs(f["diferencia_area_pct"]) for f in lista)
        print(f"{motor:<16} {umbral:>6g} {med('nodos_alcanzados'):>7.0f} {med('area_km2'):>9.2f} "
              f"{med('latencia_cliente_ms'):>9.1f} {med('poligono_ms'):>9.1f} {med('total_ms'):>8.1f} "
              f"{sum(f['nodos_coinciden'] for f in lista):>4} de {len(lista):<3} {dif:>8.3f}%")
    print("(medianas en ms desde el cliente; 'dif. área' es la mayor diferencia frente a pgRouting)")
    print(f"\nMediciones guardadas en: {salida}")


if __name__ == "__main__":
    main()
