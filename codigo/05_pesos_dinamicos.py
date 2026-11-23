"""Experimento E3: pesos dinámicos (congestión y cierres de vías).

Pregunta: cuando cambia el costo de un conjunto de vías, ¿cuánto tarda cada motor
en devolver una ruta correcta con los costos nuevos?

En cada escenario se toma un par origen-destino, se calcula su ruta óptima y, sobre
el nodo central de esa ruta, se afectan todas las aristas que salen de nodos dentro
de un radio dado. Luego se mide, por estrategia:

- pgrouting:            UPDATE de los costos + pgr_dijkstra (lee la tabla en cada consulta).
- neo4j_apoc:           SET de los costos + apoc.algo.dijkstra (lee la base, sin proyección).
- neo4j_gds:            SET de los costos + eliminar y volver a proyectar el grafo en
                        memoria + gds.shortestPath.dijkstra.
- neo4j_gds_obsoleto:   consulta a la proyección vieja, sin volver a proyectar. Muestra
                        qué devuelve GDS si no se actualiza la proyección (resultado
                        obsoleto), y cuánto tardaría.

El costo de referencia es el de pgRouting. Al terminar cada escenario los costos se
restauran en ambos motores y el grafo de GDS se vuelve a proyectar (sin medir), de
modo que los escenarios son independientes y E1 sigue siendo válido al final.

Tipos de escenario:
- congestion: el tiempo de las aristas afectadas se multiplica por 3.
- cierre:     se multiplica por 10.000, lo que en la práctica las excluye de la ruta
              sin dejar nodos aislados ni usar costos negativos (GDS no los acepta).

Uso, desde la carpeta del tema (con la red de la escala deseada ya cargada):
    python codigo/05_pesos_dinamicos.py
    python codigo/05_pesos_dinamicos.py --radios-km 0.5,2,5 --pares 10
"""

import argparse
import csv
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import psycopg2
from neo4j import GraphDatabase

RAIZ = Path(__file__).resolve().parent.parent
NODOS_CSV = RAIZ / "data_heavy" / "import" / "nodos.csv"
METADATOS = RAIZ / "data_heavy" / "import" / "metadatos.json"
RESULTADOS = RAIZ / "resultados"  # versionado: lo lee el informe

TIPOS = {"congestion": 3.0, "cierre": 10_000.0}
TOLERANCIA_COSTO = 0.01

SQL_DIJKSTRA = """
    SELECT max(agg_cost)
    FROM pgr_dijkstra(
        'SELECT id, source, target, tiempo_s AS cost FROM red.aristas',
        %(origen)s::bigint, %(destino)s::bigint, directed := true
    )"""

SQL_RUTA = """
    SELECT node
    FROM pgr_dijkstra(
        'SELECT id, source, target, tiempo_s AS cost FROM red.aristas',
        %(origen)s::bigint, %(destino)s::bigint, directed := true
    )
    ORDER BY seq"""

SQL_ARISTAS_AFECTADAS = """
    SELECT a.id, a.tiempo_s
    FROM red.aristas a
    INNER JOIN red.nodos n
        ON n.id = a.source
    INNER JOIN red.nodos c
        ON c.id = %(centro)s
    WHERE ST_DWithin(n.geom::geography, c.geom::geography, %(radio_m)s)"""

SQL_ACTUALIZAR = "UPDATE red.aristas SET tiempo_s = tiempo_s * %(factor)s WHERE id = ANY(%(ids)s)"

SQL_RESTAURAR = """
    UPDATE red.aristas a
    SET tiempo_s = v.tiempo_s
    FROM unnest(%(ids)s::bigint[], %(tiempos)s::float8[]) AS v(id, tiempo_s)
    WHERE a.id = v.id"""

CYPHER_INDICE = "CREATE INDEX tramo_id IF NOT EXISTS FOR ()-[t:TRAMO]-() ON (t.id)"

CYPHER_ACTUALIZAR = """
    MATCH ()-[t:TRAMO]->()
    WHERE t.id IN $ids
    SET t.tiempo_s = t.tiempo_s * $factor
    RETURN count(t) AS actualizadas"""

CYPHER_RESTAURAR = """
    UNWIND $filas AS f
    MATCH ()-[t:TRAMO {id: f.id}]->()
    SET t.tiempo_s = f.tiempo_s"""

CYPHER_GDS = """
    MATCH (o:Interseccion {id: $origen}), (d:Interseccion {id: $destino})
    CALL gds.shortestPath.dijkstra.stream('red_vial', {
        sourceNode: o, targetNode: d, relationshipWeightProperty: 'tiempo_s'
    })
    YIELD totalCost
    RETURN totalCost AS costo"""

CYPHER_APOC = """
    MATCH (o:Interseccion {id: $origen}), (d:Interseccion {id: $destino})
    CALL apoc.algo.dijkstra(o, d, 'TRAMO>', 'tiempo_s')
    YIELD weight
    RETURN weight AS costo"""

# Misma proyección que codigo/03_cargar_neo4j.cypher
CYPHER_ELIMINAR_PROYECCION = "CALL gds.graph.drop('red_vial', false) YIELD graphName RETURN graphName"
CYPHER_PROYECTAR = """
    CALL gds.graph.project(
        'red_vial', 'Interseccion', 'TRAMO',
        {nodeProperties: ['lat', 'lon'], relationshipProperties: ['longitud_m', 'tiempo_s']}
    )
    YIELD relationshipCount
    RETURN relationshipCount"""

COLUMNAS = [
    "escala", "escenario", "tipo", "factor", "radio_km", "aristas_afectadas",
    "origen", "destino", "distancia_recta_km", "costo_base", "estrategia",
    "actualizacion_ms", "preparacion_ms", "consulta_ms", "total_ms", "costo", "correcto",
]


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def cronometrar(funcion, *args):
    inicio = time.perf_counter()
    resultado = funcion(*args)
    return resultado, (time.perf_counter() - inicio) * 1000


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pares", type=int, default=10, help="Pares origen-destino por combinación")
    parser.add_argument("--radios-km", default="0.5,2,5")
    parser.add_argument("--distancia-km", default="4,32",
                        help="Rango de distancia en línea recta de los pares (mín,máx)")
    parser.add_argument("--semilla", type=int, default=2026)
    args = parser.parse_args()

    escala = "s"
    if METADATOS.exists():
        escala = json.loads(METADATOS.read_text(encoding="utf-8")).get("escala", escala)
    radios = [float(x) for x in args.radios_km.split(",")]
    dmin, dmax = (float(x) for x in args.distancia_km.split(","))
    generador = random.Random(args.semilla)

    with open(NODOS_CSV, newline="", encoding="utf-8") as archivo:
        nodos = [(int(f["id"]), float(f["lat"]), float(f["lon"])) for f in csv.DictReader(archivo)]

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

    filas = []
    print(f"E3, escala {escala}: radios {radios} km, {args.pares} pares de {dmin:g} a {dmax:g} km")

    with conexion.cursor() as cur, controlador.session() as ses:
        if not ses.run("SHOW PROCEDURES YIELD name WHERE name = 'apoc.algo.dijkstra' RETURN name").single():
            sys.exit("No está disponible apoc.algo.dijkstra: revise que el plugin APOC esté instalado.")
        ses.run(CYPHER_INDICE).consume()
        ses.run("CALL db.awaitIndexes(300)").consume()

        def costo_pg(origen, destino):
            cur.execute(SQL_DIJKSTRA, {"origen": origen, "destino": destino})
            return cur.fetchone()[0]

        def costo_neo(consulta, origen, destino):
            registro = ses.run(consulta, origen=origen, destino=destino).single(strict=False)
            return registro["costo"] if registro else None

        def reproyectar():
            ses.run(CYPHER_ELIMINAR_PROYECCION).consume()
            ses.run(CYPHER_PROYECTAR).consume()

        # La proyección de GDS se pierde al reiniciar Neo4j: se crea de nuevo al empezar
        reproyectar()

        # Selección de pares con ruta y distancia en el rango pedido (sin medir)
        pares = []
        intentos = 0
        while len(pares) < args.pares and intentos < 50_000:
            intentos += 1
            (o, lat_o, lon_o), (d, lat_d, lon_d) = generador.sample(nodos, 2)
            dist = haversine_km(lat_o, lon_o, lat_d, lon_d)
            if not dmin <= dist < dmax:
                continue
            base = costo_pg(o, d)
            if base is None:
                continue
            cur.execute(SQL_RUTA, {"origen": o, "destino": d})
            ruta = [r[0] for r in cur.fetchall()]
            pares.append((o, d, dist, base, ruta[len(ruta) // 2]))
        print(f"  {len(pares)} pares seleccionados")

        # Calentamiento de las consultas (sin medir)
        o, d = pares[0][0], pares[0][1]
        for _ in range(3):
            costo_pg(o, d)
            costo_neo(CYPHER_GDS, o, d)
            costo_neo(CYPHER_APOC, o, d)

        escenario = 0
        total = len(pares) * len(radios) * len(TIPOS)
        for origen, destino, dist, costo_base, centro in pares:
            for radio in radios:
                cur.execute(SQL_ARISTAS_AFECTADAS, {"centro": centro, "radio_m": radio * 1000})
                afectadas = cur.fetchall()
                ids = [a[0] for a in afectadas]
                originales = [a[1] for a in afectadas]
                for tipo, factor in TIPOS.items():
                    escenario += 1
                    progreso = f"  Escenario {escenario}/{total}: {tipo}, radio {radio:g} km, {len(ids)} aristas"
                    print(progreso.ljust(72), end="\r")
                    comun = {
                        "escala": escala, "escenario": escenario, "tipo": tipo, "factor": factor,
                        "radio_km": radio, "aristas_afectadas": len(ids), "origen": origen,
                        "destino": destino, "distancia_recta_km": round(dist, 3),
                        "costo_base": costo_base,
                    }
                    registros = []

                    # pgRouting: actualizar la tabla y consultar
                    _, t_act = cronometrar(cur.execute, SQL_ACTUALIZAR, {"factor": factor, "ids": ids})
                    ref, t_con = cronometrar(costo_pg, origen, destino)
                    registros.append(("pgrouting", t_act, 0.0, t_con, ref))

                    # Neo4j: actualizar las relaciones en la base
                    _, t_act_neo = cronometrar(
                        lambda: ses.run(CYPHER_ACTUALIZAR, ids=ids, factor=factor).consume())

                    # GDS sin volver a proyectar (resultado obsoleto)
                    c, t_con = cronometrar(costo_neo, CYPHER_GDS, origen, destino)
                    registros.append(("neo4j_gds_obsoleto", t_act_neo, 0.0, t_con, c))

                    # APOC: lee directamente la base actualizada
                    c, t_con = cronometrar(costo_neo, CYPHER_APOC, origen, destino)
                    registros.append(("neo4j_apoc", t_act_neo, 0.0, t_con, c))

                    # GDS volviendo a proyectar
                    _, t_proy = cronometrar(reproyectar)
                    c, t_con = cronometrar(costo_neo, CYPHER_GDS, origen, destino)
                    registros.append(("neo4j_gds", t_act_neo, t_proy, t_con, c))

                    for estrategia, t_a, t_p, t_c, costo in registros:
                        correcto = (costo is None and ref is None) or (
                            costo is not None and ref is not None and abs(costo - ref) <= TOLERANCIA_COSTO)
                        filas.append({**comun, "estrategia": estrategia,
                                      "actualizacion_ms": round(t_a, 3), "preparacion_ms": round(t_p, 3),
                                      "consulta_ms": round(t_c, 3), "total_ms": round(t_a + t_p + t_c, 3),
                                      "costo": costo, "correcto": correcto})

                    # Restaurar los costos originales y la proyección (sin medir)
                    cur.execute(SQL_RESTAURAR, {"ids": ids, "tiempos": originales})
                    ses.run(CYPHER_RESTAURAR,
                            filas=[{"id": i, "tiempo_s": t} for i, t in zip(ids, originales)]).consume()
                    reproyectar()

        print()

    conexion.close()
    controlador.close()

    RESULTADOS.mkdir(parents=True, exist_ok=True)
    salida = RESULTADOS / f"e3_pesos_dinamicos_{escala}.csv"
    with open(salida, "w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS)
        escritor.writeheader()
        escritor.writerows(filas)

    # Resumen: mediana del tiempo total por estrategia y radio, y aciertos
    print()
    print(f"{'estrategia':<20} {'radio km':>8} {'aristas':>8} {'actualiz.':>10} "
          f"{'prepar.':>9} {'consulta':>9} {'total':>9} {'correctas':>10}")
    grupos = {}
    for f in filas:
        grupos.setdefault((f["estrategia"], f["radio_km"]), []).append(f)

    def mediana(valores):
        v = sorted(valores)
        n = len(v)
        return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2

    orden = ["pgrouting", "neo4j_apoc", "neo4j_gds", "neo4j_gds_obsoleto"]
    for (estrategia, radio), lista in sorted(grupos.items(), key=lambda x: (orden.index(x[0][0]), x[0][1])):
        print(f"{estrategia:<20} {radio:>8g} {mediana([f['aristas_afectadas'] for f in lista]):>8.0f} "
              f"{mediana([f['actualizacion_ms'] for f in lista]):>10.1f} "
              f"{mediana([f['preparacion_ms'] for f in lista]):>9.1f} "
              f"{mediana([f['consulta_ms'] for f in lista]):>9.1f} "
              f"{mediana([f['total_ms'] for f in lista]):>9.1f} "
              f"{sum(f['correcto'] for f in lista):>5} de {len(lista)}")
    print("(medianas en ms, medidas desde el cliente)")
    print(f"\nMediciones guardadas en: {salida}")


if __name__ == "__main__":
    main()
