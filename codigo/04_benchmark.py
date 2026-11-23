"""Experimento E1: latencia de camino mínimo en pgRouting y Neo4j GDS.

Qué mide, por cada par origen-destino y repetición:

- Latencia desde el cliente (incluye red, protocolo y conversión de resultados).
- Latencia dentro del servidor:
    pgRouting: clock_timestamp() - statement_timestamp() en la misma consulta
               (análisis, planificación, construcción del grafo y algoritmo).
    Neo4j:     result_available_after + result_consumed_after del resumen
               que devuelve el servidor (resolución de 1 ms).

Diseño del experimento:

- Algoritmos: dijkstra (ambos motores), astar (ambos) y bddijkstra (solo
  pgRouting, porque GDS no tiene Dijkstra bidireccional).
- Pares estratificados por distancia en línea recta (rangos en km), con
  semilla fija para que la muestra sea reproducible.
- Consultas de calentamiento que se descartan antes de medir.
- Orden de ejecución aleatorio (con semilla) en cada repetición, para que
  ningún motor quede siempre primero.
- Verificación de que todos los algoritmos y motores devuelven el mismo costo.

Heurísticas de A*:

- pgRouting: heurística 4 (euclidiana sobre lon/lat) multiplicada por un factor
  que convierte grados a metros y, si el peso es el tiempo, metros a segundos con
  la velocidad máxima de la red. El factor se elige para que la heurística nunca
  sobrestime el costo restante (admisible), de modo que A* sigue siendo óptimo.
- GDS: haversine en millas náuticas, fija e independiente de la unidad del peso.

Uso, desde la carpeta del tema:
    python codigo/04_benchmark.py --escala s
    python codigo/04_benchmark.py --escala s --peso longitud_m --pares-por-rango 20

La conexión se puede cambiar con variables de entorno (PGHOST, PGPORT, PGUSER,
PGPASSWORD, PGDATABASE, NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD).
"""

import argparse
import csv
import json
import math
import os
import random
import statistics
import sys
import time
from pathlib import Path

import psycopg2
from neo4j import GraphDatabase

RAIZ = Path(__file__).resolve().parent.parent
NODOS_CSV = RAIZ / "data_heavy" / "import" / "nodos.csv"
METADATOS = RAIZ / "data_heavy" / "import" / "metadatos.json"
RESULTADOS = RAIZ / "resultados"  # versionado: lo lee el informe

PESOS = ("tiempo_s", "longitud_m")
ALGORITMOS_PG = ("dijkstra", "bddijkstra", "astar")
ALGORITMOS_NEO = ("dijkstra", "astar")
TOLERANCIA_COSTO = 0.01

# Metros por grado de latitud (aproximación esférica conservadora)
M_POR_GRADO_LAT = 110_574.0
M_POR_GRADO_LON_ECUADOR = 111_320.0

# Fragmento que mide el tiempo transcurrido dentro del servidor PostgreSQL. En una
# consulta con agregado, clock_timestamp() se evalúa después de consumir todas las
# filas, y statement_timestamp() marca el momento en que llegó la sentencia.
SQL_TIEMPO_SERVIDOR = "extract(epoch FROM clock_timestamp() - statement_timestamp()) * 1000"

SQL_PG = {
    "dijkstra": f"""
        SELECT max(agg_cost), {SQL_TIEMPO_SERVIDOR}
        FROM pgr_dijkstra(
            'SELECT id, source, target, {{peso}} AS cost FROM red.aristas',
            %(origen)s::bigint, %(destino)s::bigint, directed := true
        )""",
    "bddijkstra": f"""
        SELECT max(agg_cost), {SQL_TIEMPO_SERVIDOR}
        FROM pgr_bdDijkstra(
            'SELECT id, source, target, {{peso}} AS cost FROM red.aristas',
            %(origen)s::bigint, %(destino)s::bigint, directed := true
        )""",
    "astar": f"""
        SELECT max(agg_cost), {SQL_TIEMPO_SERVIDOR}
        FROM pgr_aStar(
            'SELECT id, source, target, {{peso}} AS cost, x1, y1, x2, y2 FROM red.aristas',
            %(origen)s::bigint, %(destino)s::bigint, directed := true,
            heuristic := 4, factor := %(factor)s::float8
        )""",
}

CYPHER_NEO = {
    "dijkstra": """
        MATCH (o:Interseccion {id: $origen}), (d:Interseccion {id: $destino})
        CALL gds.shortestPath.dijkstra.stream('red_vial', {
            sourceNode: o, targetNode: d, relationshipWeightProperty: $peso
        })
        YIELD totalCost
        RETURN totalCost""",
    "astar": """
        MATCH (o:Interseccion {id: $origen}), (d:Interseccion {id: $destino})
        CALL gds.shortestPath.astar.stream('red_vial', {
            sourceNode: o, targetNode: d, relationshipWeightProperty: $peso,
            latitudeProperty: 'lat', longitudeProperty: 'lon'
        })
        YIELD totalCost
        RETURN totalCost""",
}

# Dijkstra de APOC: lee las relaciones directamente de la base, sin proyección en
# memoria. Es la "adyacencia libre de índices" del almacenamiento de Neo4j sin GDS.
CYPHER_APOC = """
    MATCH (o:Interseccion {id: $origen}), (d:Interseccion {id: $destino})
    CALL apoc.algo.dijkstra(o, d, 'TRAMO>', $peso)
    YIELD weight
    RETURN weight AS totalCost"""

COLUMNAS = [
    "motor", "algoritmo", "peso", "escala", "rango_km", "distancia_recta_km",
    "origen", "destino", "repeticion", "latencia_cliente_ms",
    "latencia_servidor_ms", "costo",
]


# ---------------------------------------------------------------------------
# Muestra de pares origen-destino
# ---------------------------------------------------------------------------

def haversine_km(lat1, lon1, lat2, lon2):
    radio = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radio * math.asin(math.sqrt(a))


def leer_nodos():
    with open(NODOS_CSV, newline="", encoding="utf-8") as archivo:
        return [(int(f["id"]), float(f["lat"]), float(f["lon"])) for f in csv.DictReader(archivo)]


def pares_estratificados(nodos, limites_km, por_rango, generador, max_intentos=200_000):
    """Toma pares al azar y los reparte en rangos de distancia en línea recta."""
    rangos = list(zip(limites_km[:-1], limites_km[1:]))
    cubetas = {r: [] for r in rangos}
    vistos = set()
    for _ in range(max_intentos):
        if all(len(c) >= por_rango for c in cubetas.values()):
            break
        (o, lat_o, lon_o), (d, lat_d, lon_d) = generador.sample(nodos, 2)
        if (o, d) in vistos:
            continue
        vistos.add((o, d))
        dist = haversine_km(lat_o, lon_o, lat_d, lon_d)
        for r in rangos:
            if r[0] <= dist < r[1] and len(cubetas[r]) < por_rango:
                cubetas[r].append((o, d, dist))
                break

    pares = []
    for (desde, hasta), lista in cubetas.items():
        etiqueta = f"{desde:g}-{hasta:g}"
        if lista:
            print(f"  Rango {etiqueta:>7} km: {len(lista)} pares")
        pares.extend((etiqueta, o, d, dist) for o, d, dist in lista)
    return pares


# ---------------------------------------------------------------------------
# Ejecución de consultas
# ---------------------------------------------------------------------------

def factor_astar_pgrouting(cursor, nodos, peso):
    """Factor que hace admisible la heurística euclidiana en grados de pgRouting."""
    lat_max = max(abs(lat) for _, lat, _ in nodos)
    m_por_grado = min(M_POR_GRADO_LAT, M_POR_GRADO_LON_ECUADOR * math.cos(math.radians(lat_max)))
    factor = 0.99 * m_por_grado  # margen del 1 % para no sobrestimar
    if peso == "tiempo_s":
        cursor.execute(
            "SELECT max(longitud_m / tiempo_s) FROM red.aristas WHERE tiempo_s > 0"
        )
        velocidad_max = cursor.fetchone()[0]  # m/s
        factor /= velocidad_max
        print(f"  Velocidad máxima de la red: {velocidad_max * 3.6:.1f} km/h")
    return factor


def ejecutar_pg(cursor, algoritmo, peso, origen, destino, factor):
    sql = SQL_PG[algoritmo].format(peso=peso)
    inicio = time.perf_counter()
    cursor.execute(sql, {"origen": origen, "destino": destino, "factor": factor})
    costo, servidor_ms = cursor.fetchone()
    cliente_ms = (time.perf_counter() - inicio) * 1000
    return cliente_ms, float(servidor_ms), costo


def ejecutar_neo(sesion, algoritmo, peso, origen, destino, apoc=False):
    consulta = CYPHER_APOC if apoc else CYPHER_NEO[algoritmo]
    inicio = time.perf_counter()
    resultado = sesion.run(consulta, origen=origen, destino=destino, peso=peso)
    registro = resultado.single(strict=False)
    resumen = resultado.consume()
    cliente_ms = (time.perf_counter() - inicio) * 1000
    servidor_ms = (resumen.result_available_after or 0) + (resumen.result_consumed_after or 0)
    costo = registro["totalCost"] if registro else None
    return cliente_ms, float(servidor_ms), costo


def verificar_entorno(cursor, sesion):
    cursor.execute(
        "SELECT count(*) FROM information_schema.columns "
        "WHERE table_schema = 'red' AND table_name = 'aristas' AND column_name IN ('x1', 'y1', 'x2', 'y2')"
    )
    if cursor.fetchone()[0] != 4:
        sys.exit(
            "Faltan las columnas x1, y1, x2, y2 en red.aristas (las necesita pgr_aStar).\n"
            "Vuelva a ejecutar codigo/02_cargar_postgis.sql."
        )
    existe = sesion.run("CALL gds.graph.exists('red_vial') YIELD exists RETURN exists").single()["exists"]
    if not existe:
        sys.exit(
            "El grafo 'red_vial' no está proyectado en GDS (se pierde al reiniciar Neo4j).\n"
            "Vuelva a ejecutar codigo/03_cargar_neo4j.cypher."
        )


# ---------------------------------------------------------------------------
# Resumen
# ---------------------------------------------------------------------------

def percentil(valores, p):
    if len(valores) == 1:
        return valores[0]
    return statistics.quantiles(valores, n=100, method="inclusive")[p - 1]


def imprimir_resumen(filas):
    grupos = {}
    for f in filas:
        grupos.setdefault((f["motor"], f["algoritmo"]), []).append(f)
    print()
    print(f"{'motor':<10} {'algoritmo':<11} {'n':>4} "
          f"{'cliente p50':>12} {'cliente p95':>12} {'servidor p50':>13} {'servidor p95':>13}")
    for (motor, algoritmo), lista in sorted(grupos.items()):
        cli = [f["latencia_cliente_ms"] for f in lista]
        srv = [f["latencia_servidor_ms"] for f in lista]
        print(f"{motor:<10} {algoritmo:<11} {len(lista):>4} "
              f"{percentil(cli, 50):>12.2f} {percentil(cli, 95):>12.2f} "
              f"{percentil(srv, 50):>13.2f} {percentil(srv, 95):>13.2f}")
    print("(latencias en ms; servidor de Neo4j con resolución de 1 ms)")


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--escala", help="Etiqueta de la red; por defecto, la de metadatos.json")
    parser.add_argument("--peso", choices=PESOS, default="tiempo_s")
    parser.add_argument("--rangos-km", default="0,1,2,4,8,16,32,64,128,256",
                        help="Límites de los rangos de distancia en línea recta")
    parser.add_argument("--pares-por-rango", type=int, default=10)
    parser.add_argument("--repeticiones", type=int, default=5)
    parser.add_argument("--calentamiento", type=int, default=10,
                        help="Consultas descartadas por cada combinación motor-algoritmo")
    parser.add_argument("--semilla", type=int, default=2026)
    parser.add_argument("--apoc", action="store_true",
                        help="Agregar Dijkstra de APOC (Neo4j sin proyección en memoria)")
    args = parser.parse_args()

    # La escala se toma de los metadatos de la red descargada, para que los
    # resultados no queden con una etiqueta que no corresponde a los datos.
    escala_datos = None
    if METADATOS.exists():
        escala_datos = json.loads(METADATOS.read_text(encoding="utf-8")).get("escala")
    if args.escala is None:
        args.escala = escala_datos or "s"
    elif escala_datos and args.escala != escala_datos:
        sys.exit(f"--escala {args.escala} no coincide con la red descargada ({escala_datos}). "
                 "Omita --escala o descargue y cargue la red correcta.")

    generador = random.Random(args.semilla)
    limites = [float(x) for x in args.rangos_km.split(",")]

    print(f"Escala {args.escala}, peso {args.peso}, semilla {args.semilla}")
    nodos = leer_nodos()
    pares = pares_estratificados(nodos, limites, args.pares_por_rango, generador)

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

    combinaciones = [("pgrouting", a) for a in ALGORITMOS_PG] + [("neo4j_gds", a) for a in ALGORITMOS_NEO]
    if args.apoc:
        combinaciones.append(("neo4j_apoc", "dijkstra"))
    filas = []

    with conexion.cursor() as cursor, controlador.session() as sesion:
        verificar_entorno(cursor, sesion)
        factor = factor_astar_pgrouting(cursor, nodos, args.peso)
        print(f"  Factor de la heurística A* en pgRouting: {factor:.4g}")

        def ejecutar(motor, algoritmo, origen, destino):
            if motor == "pgrouting":
                return ejecutar_pg(cursor, algoritmo, args.peso, origen, destino, factor)
            return ejecutar_neo(sesion, algoritmo, args.peso, origen, destino,
                                apoc=(motor == "neo4j_apoc"))

        # Calentamiento: pares distintos a los medidos, resultados descartados
        print(f"Calentamiento: {args.calentamiento} consultas por combinación")
        ids = [n[0] for n in nodos]
        for _ in range(args.calentamiento):
            origen, destino = generador.sample(ids, 2)
            for motor, algoritmo in combinaciones:
                ejecutar(motor, algoritmo, origen, destino)

        total = len(pares) * args.repeticiones * len(combinaciones)
        print(f"Midiendo: {len(pares)} pares × {args.repeticiones} repeticiones × "
              f"{len(combinaciones)} combinaciones = {total} consultas")

        for rango, origen, destino, dist in pares:
            for repeticion in range(1, args.repeticiones + 1):
                orden = combinaciones[:]
                generador.shuffle(orden)
                for motor, algoritmo in orden:
                    cliente_ms, servidor_ms, costo = ejecutar(motor, algoritmo, origen, destino)
                    filas.append({
                        "motor": motor, "algoritmo": algoritmo, "peso": args.peso,
                        "escala": args.escala, "rango_km": rango,
                        "distancia_recta_km": round(dist, 3), "origen": origen,
                        "destino": destino, "repeticion": repeticion,
                        "latencia_cliente_ms": round(cliente_ms, 3),
                        "latencia_servidor_ms": round(servidor_ms, 3),
                        "costo": costo,
                    })

    conexion.close()
    controlador.close()

    # Verificación: cada combinación frente a la referencia (pgRouting Dijkstra)
    referencia = {}
    for f in filas:
        if (f["motor"], f["algoritmo"]) == ("pgrouting", "dijkstra"):
            referencia[(f["origen"], f["destino"])] = f["costo"]

    def difiere(costo, ref):
        if (costo is None) != (ref is None):
            return True  # un motor encontró ruta y el otro no
        return costo is not None and abs(costo - ref) > TOLERANCIA_COSTO

    discrepancias = {}
    for f in filas:
        clave = (f["motor"], f["algoritmo"])
        par = (f["origen"], f["destino"])
        if clave != ("pgrouting", "dijkstra") and difiere(f["costo"], referencia[par]):
            discrepancias.setdefault(clave, set()).add(par)
    sin_ruta = sum(1 for c in referencia.values() if c is None)

    RESULTADOS.mkdir(parents=True, exist_ok=True)
    sufijo = "_apoc" if args.apoc else ""
    salida = RESULTADOS / f"e1_caminos_{args.escala}_{args.peso}{sufijo}.csv"
    with open(salida, "w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS)
        escritor.writeheader()
        escritor.writerows(filas)

    imprimir_resumen(filas)
    print()
    print(f"Mediciones guardadas en: {salida}")
    print(f"Pares sin ruta: {sin_ruta} de {len(referencia)}")
    print("Pares con costo distinto al de pgRouting Dijkstra (referencia):")
    for motor, algoritmo in combinaciones[1:]:
        n = len(discrepancias.get((motor, algoritmo), ()))
        print(f"  {motor:<10} {algoritmo:<11} {n} de {len(referencia)}")


if __name__ == "__main__":
    main()
