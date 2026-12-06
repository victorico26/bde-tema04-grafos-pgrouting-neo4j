"""Experimento E4: concurrencia (varios clientes consultando al mismo tiempo).

Pregunta: cuando varios usuarios piden rutas a la vez, ¿cuántas consultas por segundo
resuelve cada motor y cuánto se demoran las más lentas?

Para cada nivel de concurrencia (1, 4, 16 y 32 clientes) se lanzan tantos hilos como
clientes. Cada hilo tiene su propia conexión y pide, sin pausa, caminos mínimos (Dijkstra,
peso tiempo_s) entre pares de nodos tomados al azar de una lista fija. Primero se
calienta unos segundos sin medir y luego se mide durante un tiempo fijo. Se reporta:

- consultas por segundo (throughput) de todo el grupo de clientes;
- latencia p50 y p95 de cada consulta, medida desde el cliente;
- consultas con error.

Las consultas son las mismas de 04_benchmark.py: pgr_dijkstra en PostgreSQL y
gds.shortestPath.dijkstra sobre la proyección red_vial en Neo4j. Antes de medir se
verifica que los dos motores den el mismo costo en una muestra de pares.

Uso, desde la carpeta del tema (con la red ya cargada en los dos motores):
    python codigo/09_concurrencia.py
    python codigo/09_concurrencia.py --clientes 1,4,16,32 --segundos 20
    python codigo/09_concurrencia.py --equipo a --repeticiones 2

Con --equipo, el archivo de salida lleva el equipo en el nombre
(e4_concurrencia_<escala>_equipo_<x>.csv) y no reemplaza el de otro equipo.
"""

import argparse
import csv
import json
import os
import random
import statistics
import threading
import time
from pathlib import Path

import psycopg2
from neo4j import GraphDatabase

RAIZ = Path(__file__).resolve().parent.parent
NODOS_CSV = RAIZ / "data_heavy" / "import" / "nodos.csv"
METADATOS = RAIZ / "data_heavy" / "import" / "metadatos.json"
RESULTADOS = RAIZ / "resultados"

SQL_DIJKSTRA = """
    SELECT max(agg_cost) FROM pgr_dijkstra(
        'SELECT id, source, target, tiempo_s AS cost FROM red.aristas',
        %(origen)s::bigint, %(destino)s::bigint, directed := true)"""

CYPHER_DIJKSTRA = """
    MATCH (o:Interseccion {id: $origen}), (d:Interseccion {id: $destino})
    CALL gds.shortestPath.dijkstra.stream('red_vial', {
        sourceNode: o, targetNode: d, relationshipWeightProperty: 'tiempo_s'
    })
    YIELD totalCost
    RETURN totalCost"""


def conectar_pg():
    conexion = psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"), port=os.getenv("PGPORT", "5434"),
        user=os.getenv("PGUSER", "profe_unal"), password=os.getenv("PGPASSWORD", "geomatica2025"),
        dbname=os.getenv("PGDATABASE", "bde_tema04"),
    )
    conexion.autocommit = True
    return conexion


def percentil(valores, p):
    orden = sorted(valores)
    k = (len(orden) - 1) * p / 100
    i = int(k)
    return orden[i] if i + 1 >= len(orden) else orden[i] + (orden[i + 1] - orden[i]) * (k - i)


class ClientePg:
    """Un cliente de PostgreSQL: una conexión propia, como un usuario distinto."""

    def __init__(self):
        self.conexion = conectar_pg()
        self.cursor = self.conexion.cursor()

    def ruta(self, origen, destino):
        if self.conexion.closed:
            # Si el servidor cortó la conexión, se reconecta antes de seguir
            self.conexion = conectar_pg()
            self.cursor = self.conexion.cursor()
        self.cursor.execute(SQL_DIJKSTRA, {"origen": origen, "destino": destino})
        return self.cursor.fetchone()[0]

    def cerrar(self):
        self.conexion.close()


class ClienteNeo:
    """Un cliente de Neo4j: una sesión propia sobre el mismo controlador (pool de conexiones)."""

    def __init__(self, controlador):
        self.sesion = controlador.session()

    def ruta(self, origen, destino):
        registro = self.sesion.run(CYPHER_DIJKSTRA, origen=origen, destino=destino).single()
        return registro["totalCost"] if registro else None

    def cerrar(self):
        self.sesion.close()


def medir_nivel(crear_cliente, clientes, pares, calentamiento_s, medicion_s, semilla):
    """Lanza un hilo por cliente; cada uno consulta sin pausa durante el tiempo fijado."""
    latencias, errores, mensajes = [], [0], {}
    candado = threading.Lock()
    listos = threading.Barrier(clientes + 1)
    estado = {"medir": False, "parar": False}

    def trabajar(numero):
        generador = random.Random(semilla + numero)
        cliente = crear_cliente()
        propias, propios_errores = [], 0
        listos.wait()
        while not estado["parar"]:
            origen, destino = generador.choice(pares)
            inicio = time.perf_counter()
            try:
                cliente.ruta(origen, destino)
                ok = True
            except Exception as error:  # se cuenta y se sigue: interesa saber si el motor falla bajo carga
                ok = False
                texto = f"{type(error).__name__}: {str(error).strip().splitlines()[0][:200] if str(error).strip() else ''}"
                with candado:
                    mensajes[texto] = mensajes.get(texto, 0) + 1
                time.sleep(0.2)  # evita repetir el error miles de veces por segundo
            fin = time.perf_counter()
            if estado["medir"] and not estado["parar"]:
                if ok:
                    propias.append((fin - inicio) * 1000)
                else:
                    propios_errores += 1
        cliente.cerrar()
        with candado:
            latencias.extend(propias)
            errores[0] += propios_errores

    hilos = [threading.Thread(target=trabajar, args=(i,)) for i in range(clientes)]
    for h in hilos:
        h.start()
    listos.wait()  # todos conectados
    time.sleep(calentamiento_s)
    estado["medir"] = True
    inicio = time.perf_counter()
    time.sleep(medicion_s)
    estado["parar"] = True
    duracion = time.perf_counter() - inicio
    for h in hilos:
        h.join()
    return latencias, errores[0], duracion, mensajes


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--clientes", default="1,4,16,32", help="Niveles de concurrencia")
    parser.add_argument("--segundos", type=float, default=20, help="Tiempo de medición por nivel")
    parser.add_argument("--calentamiento", type=float, default=3, help="Segundos sin medir antes de cada nivel")
    parser.add_argument("--pares", type=int, default=500, help="Pares origen-destino de la lista fija")
    parser.add_argument("--semilla", type=int, default=2026)
    parser.add_argument("--equipo", default="", help="Etiqueta del equipo de medición (a, b)")
    parser.add_argument("--repeticiones", type=int, default=1, help="Corridas completas de todos los niveles")
    args = parser.parse_args()

    escala = json.loads(METADATOS.read_text(encoding="utf-8")).get("escala", "s")
    niveles = [int(x) for x in args.clientes.split(",")]
    with open(NODOS_CSV, newline="", encoding="utf-8") as archivo:
        ids = [int(f["id"]) for f in csv.DictReader(archivo)]
    generador = random.Random(args.semilla)
    pares = [tuple(generador.sample(ids, 2)) for _ in range(args.pares)]

    controlador = GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", "geomatica2025")),
        max_connection_pool_size=max(niveles) + 8,
    )

    # Verificación: los dos motores deben dar el mismo costo
    pg, neo = ClientePg(), ClienteNeo(controlador)
    distintos = sum(abs((pg.ruta(o, d) or 0) - (neo.ruta(o, d) or 0)) > 0.01 for o, d in pares[:30])
    pg.cerrar()
    neo.cerrar()
    print(f"E4, escala {escala}: niveles {niveles} clientes, {args.segundos:g} s por nivel, "
          f"{os.cpu_count()} núcleos lógicos en el equipo")
    print(f"  Verificación: {distintos} de 30 pares con costo distinto entre motores")

    motores = {
        "pgrouting": ClientePg,
        "neo4j_gds": lambda: ClienteNeo(controlador),
    }
    filas = []
    for repeticion in range(1, args.repeticiones + 1):
        for motor, crear in motores.items():
            for clientes in niveles:
                print(f"  Corrida {repeticion}: {motor} con {clientes} clientes...".ljust(55), end="\r")
                latencias, errores, duracion, mensajes = medir_nivel(
                    crear, clientes, pares, args.calentamiento, args.segundos, args.semilla)
                for texto, veces in mensajes.items():
                    print(f"\n    Error en {motor} con {clientes} clientes ({veces} veces): {texto}")
                filas.append({
                    "escala": escala, "equipo": args.equipo or None, "repeticion": repeticion,
                    "motor": motor, "clientes": clientes,
                    "consultas": len(latencias), "errores": errores,
                    "duracion_s": round(duracion, 2),
                    "consultas_por_segundo": round(len(latencias) / duracion, 1),
                    "latencia_p50_ms": round(statistics.median(latencias), 2) if latencias else None,
                    "latencia_p95_ms": round(percentil(latencias, 95), 2) if latencias else None,
                    "mensaje_error": " | ".join(mensajes)[:500],
                })
    controlador.close()
    print()

    RESULTADOS.mkdir(parents=True, exist_ok=True)
    sufijo = f"_equipo_{args.equipo}" if args.equipo else ""
    salida = RESULTADOS / f"e4_concurrencia_{escala}{sufijo}.csv"
    with open(salida, "w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)

    print(f"\n{'corrida':>7} {'motor':<11} {'clientes':>8} {'consultas':>10} {'por seg.':>9} {'p50 ms':>8} {'p95 ms':>8} {'errores':>8}")
    for f in filas:
        p50 = f"{f['latencia_p50_ms']:>8.2f}" if f["latencia_p50_ms"] is not None else f"{'':>8}"
        p95 = f"{f['latencia_p95_ms']:>8.2f}" if f["latencia_p95_ms"] is not None else f"{'':>8}"
        print(f"{f['repeticion']:>7} {f['motor']:<11} {f['clientes']:>8} {f['consultas']:>10,} {f['consultas_por_segundo']:>9.1f} "
              f"{p50} {p95} {f['errores']:>8}")
    print(f"\nMediciones guardadas en: {salida}")


if __name__ == "__main__":
    main()
