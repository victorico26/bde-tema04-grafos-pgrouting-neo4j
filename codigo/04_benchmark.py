"""Experimento E1: latencia de camino mínimo (Dijkstra) en pgRouting y Neo4j GDS.

Toma pares origen-destino al azar (con semilla fija), ejecuta la misma consulta
en ambos motores y guarda una fila por medición. La latencia se mide desde el
cliente, por lo que incluye el viaje de red hasta cada contenedor.

Uso, desde la carpeta del tema:
    python codigo/04_benchmark.py --escala s --pares 50 --repeticiones 5

La conexión se puede cambiar con variables de entorno (PGHOST, PGPORT, PGUSER,
PGPASSWORD, PGDATABASE, NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD).
"""

import argparse
import csv
import os
import random
import time
from pathlib import Path

import psycopg2
from neo4j import GraphDatabase

RAIZ = Path(__file__).resolve().parent.parent
NODOS_CSV = RAIZ / "data_heavy" / "import" / "nodos.csv"
RESULTADOS = RAIZ / "data_heavy" / "resultados"

SQL_DIJKSTRA = """
SELECT max(agg_cost)
FROM pgr_dijkstra(
    'SELECT id, source, target, tiempo_s AS cost FROM red.aristas',
    %s::bigint, %s::bigint, directed := true
)
"""

CYPHER_DIJKSTRA = """
MATCH (o:Interseccion {id: $origen}), (d:Interseccion {id: $destino})
CALL gds.shortestPath.dijkstra.stream('red_vial', {
    sourceNode: o,
    targetNode: d,
    relationshipWeightProperty: 'tiempo_s'
})
YIELD totalCost
RETURN totalCost
"""


def pares_od(cantidad, semilla):
    """Devuelve pares origen-destino reproducibles a partir de nodos.csv."""
    with open(NODOS_CSV, newline="", encoding="utf-8") as archivo:
        ids = [int(fila["id"]) for fila in csv.DictReader(archivo)]
    generador = random.Random(semilla)
    return [tuple(generador.sample(ids, 2)) for _ in range(cantidad)]


def medir_pgrouting(cursor, origen, destino):
    inicio = time.perf_counter()
    cursor.execute(SQL_DIJKSTRA, (origen, destino))
    costo = cursor.fetchone()[0]
    return (time.perf_counter() - inicio) * 1000, costo


def medir_neo4j(sesion, origen, destino):
    inicio = time.perf_counter()
    registro = sesion.run(CYPHER_DIJKSTRA, origen=origen, destino=destino).single()
    costo = registro["totalCost"] if registro else None
    return (time.perf_counter() - inicio) * 1000, costo


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--escala", default="s", help="Etiqueta de la red cargada")
    parser.add_argument("--pares", type=int, default=50)
    parser.add_argument("--repeticiones", type=int, default=5)
    parser.add_argument("--semilla", type=int, default=2026)
    args = parser.parse_args()

    pares = pares_od(args.pares, args.semilla)

    conexion = psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=os.getenv("PGPORT", "5434"),
        user=os.getenv("PGUSER", "profe_unal"),
        password=os.getenv("PGPASSWORD", "geomatica2025"),
        dbname=os.getenv("PGDATABASE", "bde_tema04"),
    )
    conexion.autocommit = True
    controlador = GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", "geomatica2025")),
    )

    RESULTADOS.mkdir(parents=True, exist_ok=True)
    salida = RESULTADOS / f"e1_dijkstra_{args.escala}.csv"
    discrepancias = 0

    with conexion.cursor() as cursor, controlador.session() as sesion, open(
        salida, "w", newline="", encoding="utf-8"
    ) as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(
            ["motor", "algoritmo", "escala", "origen", "destino", "repeticion", "latencia_ms", "costo_s"]
        )
        for origen, destino in pares:
            for repeticion in range(1, args.repeticiones + 1):
                ms_pg, costo_pg = medir_pgrouting(cursor, origen, destino)
                ms_neo, costo_neo = medir_neo4j(sesion, origen, destino)
                escritor.writerow(["pgrouting", "dijkstra", args.escala, origen, destino, repeticion, round(ms_pg, 3), costo_pg])
                escritor.writerow(["neo4j_gds", "dijkstra", args.escala, origen, destino, repeticion, round(ms_neo, 3), costo_neo])

            # Auditoría: ambos motores deben encontrar el mismo costo óptimo
            if (costo_pg is None) != (costo_neo is None) or (
                costo_pg is not None and abs(costo_pg - costo_neo) > 0.01
            ):
                discrepancias += 1

    conexion.close()
    controlador.close()
    print(f"Mediciones guardadas en: {salida}")
    print(f"Pares con costo distinto entre motores: {discrepancias} de {len(pares)}")


if __name__ == "__main__":
    main()
