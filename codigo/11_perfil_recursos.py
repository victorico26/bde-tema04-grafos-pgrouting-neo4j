"""Experimento E6: perfil de recursos (CPU, memoria, disco) y planes de ejecución.

Mide qué consume cada motor mientras resuelve rutas, no solo cuánto tarda.

1. Carga de trabajo. Cada estrategia resuelve caminos mínimos (Dijkstra, peso de
   tiempo) de forma continua durante el mismo tiempo (--duracion), recorriendo una
   lista fija de pares al azar con semilla. Estrategias: pgRouting, Neo4j GDS y
   Neo4j APOC. Se registran las consultas resueltas y su latencia.

2. Recursos. Mientras corre la carga se leen de forma repetida las estadísticas del
   contenedor del motor con `docker stats --no-stream` (una lectura cada uno o dos
   segundos): CPU (100 % equivale a un núcleo completo), memoria en uso y bytes
   leídos y escritos en disco.

3. Huella en memoria y en disco. Tamaño de las tablas en PostgreSQL, tamaño del
   almacén de Neo4j y memoria que ocupa la proyección de GDS.

4. Planes de ejecución. En PostgreSQL, EXPLAIN (ANALYZE, BUFFERS) de la consulta de
   aristas que pgRouting lee en cada llamada y de la llamada a pgr_dijkstra. En
   Neo4j, PROFILE de las consultas de GDS y de APOC.

Con --frio, antes de cada estrategia se vacía la caché de disco de la máquina
virtual de Docker y se reinicia el contenedor, para medir las lecturas en frío. En
GDS, la proyección del grafo se hace antes de la carga y su tiempo y sus lecturas de
disco se registran aparte, como costo de preparación; APOC se mide sin proyectar.

Uso, desde la carpeta del tema (con la red de la escala deseada ya cargada):
    python codigo/11_perfil_recursos.py
    python codigo/11_perfil_recursos.py --frio
"""

import argparse
import csv
import json
import os
import random
import re
import statistics
import subprocess
import threading
import time
from pathlib import Path

import psycopg2
from neo4j import GraphDatabase

RAIZ = Path(__file__).resolve().parent.parent
NODOS_CSV = RAIZ / "data_heavy" / "import" / "nodos.csv"
METADATOS = RAIZ / "data_heavy" / "import" / "metadatos.json"
RESULTADOS = RAIZ / "resultados"

CONTENEDOR = {"pgrouting": "contenedor_postgis_unal",
              "neo4j_gds": "contenedor_neo4j_tema04",
              "neo4j_apoc": "contenedor_neo4j_tema04"}

SQL_ARISTAS = "SELECT id, source, target, tiempo_s AS cost FROM red.aristas"
SQL_DIJKSTRA = f"""
    SELECT max(agg_cost)
    FROM pgr_dijkstra('{SQL_ARISTAS}', %(origen)s::bigint, %(destino)s::bigint, directed := true)"""

CYPHER = {
    "neo4j_gds": """
        MATCH (o:Interseccion {id: $origen}), (d:Interseccion {id: $destino})
        CALL gds.shortestPath.dijkstra.stream('red_vial', {
            sourceNode: o, targetNode: d, relationshipWeightProperty: 'tiempo_s'
        })
        YIELD totalCost
        RETURN totalCost AS costo""",
    "neo4j_apoc": """
        MATCH (o:Interseccion {id: $origen}), (d:Interseccion {id: $destino})
        CALL apoc.algo.dijkstra(o, d, 'TRAMO>', 'tiempo_s')
        YIELD weight
        RETURN weight AS costo""",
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

UNIDADES = {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12,
            "kib": 2**10, "mib": 2**20, "gib": 2**30, "tib": 2**40}


# ---------------------------------------------------------------------------
# Lectura de docker stats
# ---------------------------------------------------------------------------

def a_bytes(texto):
    """Convierte '1.5GiB', '12.3MB' o '0B' en bytes."""
    m = re.match(r"\s*([\d.]+)\s*([A-Za-z]+)", texto)
    if not m:
        return 0.0
    return float(m.group(1)) * UNIDADES.get(m.group(2).lower(), 1)


def interpretar_muestra(registro):
    lectura, escritura = (registro.get("BlockIO", "0B / 0B").split("/") + ["0B"])[:2]
    return {
        "cpu_pct": float(registro.get("CPUPerc", "0%").strip().rstrip("%") or 0),
        "memoria_bytes": a_bytes(registro.get("MemUsage", "0B / 0B").split("/")[0]),
        "disco_lectura_bytes": a_bytes(lectura),
        "disco_escritura_bytes": a_bytes(escritura),
    }


class MuestreadorDocker:
    """Toma lecturas repetidas de `docker stats --no-stream` en segundo plano.

    El flujo continuo de `docker stats` no entrega líneas por una tubería en Windows,
    por lo que se usan lecturas únicas sucesivas, que sí funcionan en ambos sistemas.
    """

    def __init__(self, contenedor):
        self.contenedor = contenedor
        self.muestras = []
        self.detener = threading.Event()

    def __enter__(self):
        self.inicio = time.perf_counter()
        self.hilo = threading.Thread(target=self._leer, daemon=True)
        self.hilo.start()
        return self

    def _leer(self):
        while not self.detener.is_set():
            try:
                muestra = lectura_unica(self.contenedor)
            except Exception:
                continue
            self.muestras.append({"t_s": round(time.perf_counter() - self.inicio, 3), **muestra})

    def __exit__(self, *_):
        self.detener.set()
        self.hilo.join(timeout=10)


def lectura_unica(contenedor):
    salida = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{json .}}", contenedor],
                            capture_output=True, text=True, encoding="utf-8").stdout
    return interpretar_muestra(json.loads(salida[salida.find("{"):]))


def tamano_en_contenedor(contenedor, ruta):
    salida = subprocess.run(["docker", "exec", contenedor, "du", "-sb", ruta],
                            capture_output=True, text=True, encoding="utf-8").stdout
    return int(salida.split()[0]) if salida.strip() else None


def vaciar_cache_y_reiniciar(contenedor):
    # Vacía la caché de páginas del núcleo de la máquina virtual de Docker
    subprocess.run(["docker", "run", "--rm", "--privileged", "alpine:3.20",
                    "sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches"],
                   capture_output=True, text=True)
    subprocess.run(["docker", "restart", contenedor], capture_output=True, text=True)


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def suma_perfil(nodo, clave):
    return (nodo.get(clave) or 0) + sum(suma_perfil(h, clave) for h in nodo.get("children", []))


def operadores(nodo):
    return [nodo.get("operatorType", "?")] + [o for h in nodo.get("children", []) for o in operadores(h)]


def conectar_pg():
    conexion = psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"), port=os.getenv("PGPORT", "5434"),
        user=os.getenv("PGUSER", "profe_unal"), password=os.getenv("PGPASSWORD", "geomatica2025"),
        dbname=os.getenv("PGDATABASE", "bde_tema04"),
    )
    conexion.autocommit = True
    return conexion


def conectar_neo():
    return GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", "geomatica2025")),
    )


def esperar(funcion, intentos=90):
    for _ in range(intentos):
        try:
            return funcion()
        except Exception:
            time.sleep(2)
    raise SystemExit("El motor no respondió después de reiniciarlo.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--duracion", type=float, default=20, help="Segundos de carga por estrategia")
    parser.add_argument("--pares", type=int, default=200)
    parser.add_argument("--semilla", type=int, default=2026)
    parser.add_argument("--frio", action="store_true",
                        help="Vaciar la caché de disco y reiniciar el contenedor antes de cada estrategia")
    args = parser.parse_args()

    escala = "s"
    if METADATOS.exists():
        escala = json.loads(METADATOS.read_text(encoding="utf-8")).get("escala", escala)
    modo = "frio" if args.frio else "caliente"
    with open(NODOS_CSV, newline="", encoding="utf-8") as archivo:
        ids = [int(f["id"]) for f in csv.DictReader(archivo)]
    generador = random.Random(args.semilla)
    pares = [tuple(generador.sample(ids, 2)) for _ in range(args.pares)]

    print(f"E6, escala {escala}, modo {modo}: {args.duracion:g} s de carga por estrategia")
    resumen, muestras_csv, planes = [], [], {"escala": escala, "modo": modo}

    for estrategia in ["pgrouting", "neo4j_gds", "neo4j_apoc"]:
        contenedor = CONTENEDOR[estrategia]
        if args.frio:
            print(f"  {estrategia}: vaciando caché y reiniciando {contenedor}...")
            vaciar_cache_y_reiniciar(contenedor)

        preparacion = {"proyeccion_s": None, "proyeccion_disco_leido_mb": None}
        if estrategia == "pgrouting":
            conexion = esperar(conectar_pg)
            cursor = conexion.cursor()

            def consulta(o, d):
                cursor.execute(SQL_DIJKSTRA, {"origen": o, "destino": d})
                return cursor.fetchone()[0]
        else:
            controlador = conectar_neo()
            sesion = controlador.session()
            esperar(lambda: sesion.run("RETURN 1").consume())
            if estrategia == "neo4j_gds":
                # Preparación: la proyección se pierde al reiniciar Neo4j y se mide aparte
                antes = lectura_unica(contenedor)
                inicio_proyeccion = time.perf_counter()
                sesion.run(CYPHER_PROYECTAR).consume()
                preparacion_s = time.perf_counter() - inicio_proyeccion
                despues = lectura_unica(contenedor)
                preparacion = {
                    "proyeccion_s": round(preparacion_s, 2),
                    "proyeccion_disco_leido_mb": round(
                        (despues["disco_lectura_bytes"] - antes["disco_lectura_bytes"]) / 1e6, 2),
                }

            def consulta(o, d, texto=CYPHER[estrategia]):
                registro = sesion.run(texto, origen=o, destino=d).single(strict=False)
                return registro["costo"] if registro else None

        if not args.frio:  # calentamiento; en frío se mide desde la primera consulta
            for o, d in pares[:5]:
                consulta(o, d)

        inicial = lectura_unica(contenedor)
        latencias = []
        with MuestreadorDocker(contenedor) as muestreador:
            fin = time.perf_counter() + args.duracion
            i = 0
            while time.perf_counter() < fin:
                o, d = pares[i % len(pares)]
                inicio = time.perf_counter()
                consulta(o, d)
                latencias.append((time.perf_counter() - inicio) * 1000)
                i += 1
            time.sleep(1.5)  # una lectura más después de terminar
        final = lectura_unica(contenedor)

        validas = muestreador.muestras
        if not validas:
            print(f"  Aviso: no se obtuvieron lecturas de docker stats para {contenedor}.")
        cpu = [m["cpu_pct"] for m in validas]
        memoria = [m["memoria_bytes"] for m in validas]
        fila = {
            "escala": escala, "modo": modo, "estrategia": estrategia, "contenedor": contenedor,
            "duracion_s": args.duracion, "consultas": len(latencias),
            "consultas_por_segundo": round(len(latencias) / args.duracion, 2),
            "latencia_p50_ms": round(statistics.median(latencias), 2),
            "cpu_media_pct": round(statistics.mean(cpu), 1) if cpu else None,
            "cpu_maxima_pct": round(max(cpu), 1) if cpu else None,
            "memoria_media_mib": round(statistics.mean(memoria) / 2**20, 1) if memoria else None,
            "memoria_maxima_mib": round(max(memoria) / 2**20, 1) if memoria else None,
            "disco_leido_mb": round((final["disco_lectura_bytes"] - inicial["disco_lectura_bytes"]) / 1e6, 2),
            "disco_escrito_mb": round((final["disco_escritura_bytes"] - inicial["disco_escritura_bytes"]) / 1e6, 2),
            "muestras": len(validas),
            **preparacion,
        }
        fila["cpu_ms_por_consulta"] = (round(fila["cpu_media_pct"] / 100 * 1000 / fila["consultas_por_segundo"], 2)
                                       if fila["cpu_media_pct"] is not None and fila["consultas_por_segundo"] else None)
        resumen.append(fila)
        muestras_csv += [{"estrategia": estrategia, **{k: round(v, 3) for k, v in m.items()}} for m in validas]
        print(f"  {estrategia}: {fila['consultas']} consultas, CPU media {fila['cpu_media_pct']} %, "
              f"memoria {fila['memoria_media_mib']} MiB, disco leído {fila['disco_leido_mb']} MB")

        # Planes de ejecución y huella (una sola vez por estrategia, fuera de la medición)
        o, d = pares[0]
        if estrategia == "pgrouting":
            cursor.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {SQL_ARISTAS}")
            plan_aristas = cursor.fetchone()[0][0]
            cursor.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {SQL_DIJKSTRA}", {"origen": o, "destino": d})
            plan_dijkstra = cursor.fetchone()[0][0]
            cursor.execute("""SELECT pg_total_relation_size('red.aristas'), pg_total_relation_size('red.nodos'),
                                     current_setting('shared_buffers'), current_setting('work_mem')""")
            aristas_b, nodos_b, shared_buffers, work_mem = cursor.fetchone()
            planes["pgrouting"] = {
                "consulta_de_aristas": {
                    "nodo": plan_aristas["Plan"]["Node Type"], "filas": plan_aristas["Plan"]["Actual Rows"],
                    "bloques_en_cache": plan_aristas["Plan"].get("Shared Hit Blocks"),
                    "bloques_leidos_de_disco": plan_aristas["Plan"].get("Shared Read Blocks"),
                    "tiempo_ms": plan_aristas["Execution Time"],
                },
                "pgr_dijkstra": {
                    "nodo": plan_dijkstra["Plan"]["Node Type"],
                    "bloques_en_cache": plan_dijkstra["Plan"].get("Shared Hit Blocks"),
                    "bloques_leidos_de_disco": plan_dijkstra["Plan"].get("Shared Read Blocks"),
                    "tiempo_ms": plan_dijkstra["Execution Time"],
                },
                "tamano_tablas_mb": {"red.aristas": round(aristas_b / 1e6, 1), "red.nodos": round(nodos_b / 1e6, 1)},
                "shared_buffers": shared_buffers, "work_mem": work_mem,
                "plan_completo_aristas": plan_aristas, "plan_completo_dijkstra": plan_dijkstra,
            }
            conexion.close()
        else:
            resultado = sesion.run("PROFILE " + CYPHER[estrategia], origen=o, destino=d)
            list(resultado)
            perfil = resultado.consume().profile or {}
            planes[estrategia] = {
                "operadores": operadores(perfil),
                "db_hits": suma_perfil(perfil, "dbHits"),
                "filas": perfil.get("rows"),
                "aciertos_cache_paginas": suma_perfil(perfil, "pageCacheHits"),
                "fallos_cache_paginas": suma_perfil(perfil, "pageCacheMisses"),
                "perfil_completo": perfil,
            }
            if estrategia == "neo4j_gds":
                registro = sesion.run("CALL gds.graph.list('red_vial') YIELD memoryUsage, sizeInBytes "
                                      "RETURN memoryUsage, sizeInBytes").single()
                planes["neo4j_gds"]["memoria_proyeccion"] = registro["memoryUsage"]
                planes["neo4j_gds"]["memoria_proyeccion_mb"] = round(registro["sizeInBytes"] / 1e6, 1)
                almacen = tamano_en_contenedor(contenedor, "/data/databases/neo4j")
                planes["neo4j_almacen_mb"] = round(almacen / 1e6, 1) if almacen else None
            sesion.close()
            controlador.close()

    RESULTADOS.mkdir(parents=True, exist_ok=True)
    sufijo = f"{escala}_{modo}"
    with open(RESULTADOS / f"e6_recursos_{sufijo}.csv", "w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(resumen[0]))
        escritor.writeheader()
        escritor.writerows(resumen)
    if muestras_csv:
        with open(RESULTADOS / f"e6_muestras_{sufijo}.csv", "w", newline="", encoding="utf-8") as archivo:
            escritor = csv.DictWriter(archivo, fieldnames=list(muestras_csv[0]))
            escritor.writeheader()
            escritor.writerows(muestras_csv)
    (RESULTADOS / f"e6_planes_{sufijo}.json").write_text(
        json.dumps(planes, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    print()
    print(f"{'estrategia':<12} {'consultas/s':>11} {'p50 ms':>8} {'CPU media':>10} {'CPU ms/cons.':>12} "
          f"{'RAM MiB':>8} {'disco leído MB':>15}")
    for f in resumen:
        print(f"{f['estrategia']:<12} {f['consultas_por_segundo']:>11} {f['latencia_p50_ms']:>8} "
              f"{str(f['cpu_media_pct']) + ' %':>10} {f['cpu_ms_por_consulta']!s:>12} "
              f"{f['memoria_media_mib']!s:>8} {f['disco_leido_mb']:>15}")
    gds = next(f for f in resumen if f["estrategia"] == "neo4j_gds")
    if gds["proyeccion_s"] is not None:
        print(f"\nPreparación de GDS: proyección en {gds['proyeccion_s']} s, "
              f"{gds['proyeccion_disco_leido_mb']} MB leídos de disco")
    pg = planes["pgrouting"]
    print(f"\nPostgreSQL: la consulta de aristas lee {pg['consulta_de_aristas']['filas']:,} filas "
          f"({pg['consulta_de_aristas']['bloques_en_cache']} bloques en caché, "
          f"{pg['consulta_de_aristas']['bloques_leidos_de_disco']} de disco) en "
          f"{pg['consulta_de_aristas']['tiempo_ms']:.1f} ms; tablas: {pg['tamano_tablas_mb']}")
    if "neo4j_gds" in planes:
        print(f"Neo4j: proyección de GDS {planes['neo4j_gds'].get('memoria_proyeccion')}; "
              f"almacén {planes.get('neo4j_almacen_mb')} MB; db hits GDS {planes['neo4j_gds']['db_hits']}, "
              f"APOC {planes.get('neo4j_apoc', {}).get('db_hits')}")
    print(f"\nResultados en: resultados/e6_recursos_{sufijo}.csv, e6_muestras_{sufijo}.csv y e6_planes_{sufijo}.json")


if __name__ == "__main__":
    main()
