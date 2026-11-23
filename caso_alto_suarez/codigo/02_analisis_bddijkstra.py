"""Análisis de por qué pgr_bdDijkstra devuelve rutas que no son óptimas.

En E1, Dijkstra bidireccional de pgRouting dio un costo mayor que Dijkstra en algunos
pares, en Chapinero y en el Alto Suárez, en los dos equipos y en las versiones 3.6.1 y
4.0.0. Este guion muestra que la causa está en el algoritmo y no en los datos:

1. Replica en Python la lógica de la clase Pgr_bidirectional de pgRouting
   (include/cpp_common/pgr_bidirectional.hpp, versión 3.6.1) y verifica que da el
   mismo costo que pgr_bdDijkstra en todos los pares medidos en E1.
2. Aplica las dos correcciones del algoritmo de libro y verifica que con ellas el
   costo es siempre igual al de Dijkstra.
3. Mide con qué frecuencia ocurre el error en 2.000 pares al azar por red y por peso.

El error de pgRouting:

- Solo considera como punto de encuentro un nodo que ya cerraron las dos búsquedas.
  Si la ruta óptima pasa por una arista cuyos extremos cerró cada búsqueda por su
  lado, esa ruta nunca se evalúa.
- Se detiene en el segundo nodo cerrado por las dos búsquedas que sea peor que el
  mejor encontrado, y no cuando la suma de los dos frentes supera el mejor costo.

Uso, desde la carpeta del tema, con la red del Alto Suárez en data_heavy/import:
    python caso_alto_suarez/codigo/02_analisis_bddijkstra.py
"""

import collections
import heapq
import json
import random
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
REDES = {
    "chapinero": (RAIZ / "taller" / "datos" / "aristas.csv", "s_sebastian"),
    "alto_suarez": (RAIZ / "data_heavy" / "import" / "aristas.csv", "alto_suarez"),
}
RESULTADOS_E1 = RAIZ / "resultados"
SALIDA = RAIZ / "caso_alto_suarez" / "resultados" / "analisis_bddijkstra.json"
PESOS = ("tiempo_s", "longitud_m")
PARES_AL_AZAR = 2000
INF = float("inf")


def grafo(aristas, peso):
    adelante, atras = collections.defaultdict(list), collections.defaultdict(list)
    for s, t, c in zip(aristas["source"], aristas["target"], aristas[peso]):
        adelante[s].append((t, c))
        atras[t].append((s, c))
    return adelante, atras


def dijkstra(adelante, origen, destino):
    dist, cola, cerrados = {origen: 0.0}, [(0.0, origen)], set()
    while cola:
        c, u = heapq.heappop(cola)
        if u in cerrados:
            continue
        cerrados.add(u)
        if u == destino:
            return c
        for v, w in adelante[u]:
            if c + w < dist.get(v, INF):
                dist[v] = c + w
                heapq.heappush(cola, (c + w, v))
    return INF


def bd_pgrouting(adelante, atras, origen, destino):
    """Réplica de Pgr_bidirectional::bidirectional() y found() de pgRouting."""
    costo = [collections.defaultdict(lambda: INF), collections.defaultdict(lambda: INF)]
    cerrado = [set(), set()]
    cola = [[(0.0, origen)], [(0.0, destino)]]
    costo[0][origen] = costo[1][destino] = 0.0
    vecinos = (adelante, atras)
    mejor = INF

    def encontrado(n):
        nonlocal mejor
        if n in cerrado[0] and n in cerrado[1]:
            if mejor >= costo[0][n] + costo[1][n]:
                mejor = costo[0][n] + costo[1][n]
                return False
            return True  # se detiene con el segundo nodo común que sea peor
        return False

    while cola[0] and cola[1]:
        lado = 1 if cola[1][0][0] < cola[0][0][0] else 0  # expande el frente más barato
        c, u = heapq.heappop(cola[lado])
        if u not in cerrado[lado]:
            for v, w in vecinos[lado][u]:
                if v in cerrado[lado]:
                    continue
                if c + w < costo[lado][v]:
                    costo[lado][v] = c + w
                    heapq.heappush(cola[lado], (c + w, v))
            cerrado[lado].add(u)
        if encontrado(u):
            break
    return mejor


def bd_corregido(adelante, atras, origen, destino):
    """Algoritmo de libro: mu se actualiza en cada arista que toca la otra búsqueda,
    y se detiene cuando la suma de los dos frentes alcanza mu."""
    costo = [collections.defaultdict(lambda: INF), collections.defaultdict(lambda: INF)]
    cerrado = [set(), set()]
    cola = [[(0.0, origen)], [(0.0, destino)]]
    costo[0][origen] = costo[1][destino] = 0.0
    vecinos = (adelante, atras)
    mu = 0.0 if origen == destino else INF
    while cola[0] and cola[1]:
        if cola[0][0][0] + cola[1][0][0] >= mu:
            break
        lado = 1 if cola[1][0][0] < cola[0][0][0] else 0
        c, u = heapq.heappop(cola[lado])
        if u in cerrado[lado]:
            continue
        for v, w in vecinos[lado][u]:
            if c + w < costo[lado][v]:
                costo[lado][v] = c + w
                heapq.heappush(cola[lado], (c + w, v))
            if costo[1 - lado][v] < INF:
                mu = min(mu, c + w + costo[1 - lado][v])
        cerrado[lado].add(u)
    return mu


def main():
    reporte = {}
    for red, (archivo, escala) in REDES.items():
        aristas = pd.read_csv(archivo)
        for peso in PESOS:
            adelante, atras = grafo(aristas, peso)
            clave = f"{red}_{peso}"

            # 1 y 2. Pares medidos en E1
            e1 = pd.read_csv(RESULTADOS_E1 / f"e1_caminos_{escala}_{peso}.csv")
            bd = (e1[(e1["motor"] == "pgrouting") & (e1["algoritmo"] == "bddijkstra")]
                  .groupby(["origen", "destino"])["costo"].first())
            replica_igual = sum(abs(bd_pgrouting(adelante, atras, o, d) - c) < 0.01 for (o, d), c in bd.items())
            corregido_igual = sum(abs(bd_corregido(adelante, atras, o, d) - dijkstra(adelante, o, d)) < 1e-6
                                  for o, d in bd.index)

            # 3. Frecuencia del error en pares al azar
            nodos = sorted(set(adelante) | set(atras))
            generador = random.Random(2026)
            excesos, fallas_corregido, n = [], 0, 0
            while n < PARES_AL_AZAR:
                o, d = generador.sample(nodos, 2)
                referencia = dijkstra(adelante, o, d)
                if referencia == INF:
                    continue
                n += 1
                c = bd_pgrouting(adelante, atras, o, d)
                if c - referencia > 1e-6:
                    excesos.append((c / referencia - 1) * 100)
                if abs(bd_corregido(adelante, atras, o, d) - referencia) > 1e-6:
                    fallas_corregido += 1
            excesos.sort()
            reporte[clave] = {
                "pares_e1": len(bd),
                "replica_igual_a_pgrouting": replica_igual,
                "corregido_igual_a_dijkstra": corregido_igual,
                "pares_al_azar": PARES_AL_AZAR,
                "pares_no_optimos": len(excesos),
                "porcentaje_no_optimos": round(len(excesos) / PARES_AL_AZAR * 100, 1),
                "exceso_mediano_pct": round(excesos[len(excesos) // 2], 2) if excesos else 0,
                "exceso_maximo_pct": round(excesos[-1], 2) if excesos else 0,
                "fallas_del_corregido": fallas_corregido,
            }
            print(clave, reporte[clave])
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Resultado escrito en: {SALIDA}")


if __name__ == "__main__":
    main()
