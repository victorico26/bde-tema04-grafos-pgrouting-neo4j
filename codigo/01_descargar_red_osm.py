"""Descarga una red vial de OpenStreetMap y la exporta a dos CSV neutros.

Los mismos archivos (nodos.csv y aristas.csv) alimentan a PostgreSQL/PostGIS y a
Neo4j, de modo que ambos motores trabajan sobre un grafo idéntico.

Uso, desde la carpeta del tema:
    python codigo/01_descargar_red_osm.py --escala s
    python codigo/01_descargar_red_osm.py --lugar "Manizales, Caldas, Colombia"
"""

import argparse
import os
import time
from pathlib import Path

# Un solo hilo para OpenBLAS (numpy): en Windows, con Docker ocupando RAM, abrir
# un hilo por núcleo agota la memoria ("OpenBLAS error: Memory allocation still
# failed"). Debe fijarse antes de importar numpy, pandas u osmnx.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import osmnx as ox  # noqa: E402
import pandas as pd  # noqa: E402

# Tres escalas para observar cómo cambia el rendimiento con el tamaño del grafo
ESCALAS = {
    "s": "Chapinero, Bogotá, Colombia",
    "m": "Bogotá, Colombia",
    "l": "Cundinamarca, Colombia",
}

DATA_HEAVY = Path(__file__).resolve().parent.parent / "data_heavy"
SALIDA = DATA_HEAVY / "import"

# El servidor público de Overpass se satura con frecuencia (502/504). Se reintenta
# con espera creciente, alternando entre el servidor principal y espejos.
SERVIDORES_OVERPASS = [
    "https://overpass-api.de/api",
    "https://overpass.kumi.systems/api",
    "https://overpass.private.coffee/api",
]
INTENTOS = 6
ESPERA_INICIAL_S = 15


def grafo_a_tablas(grafo):
    """Convierte un grafo dirigido de OSMnx en las tablas de nodos y aristas."""
    nodos_gdf, aristas_gdf = ox.graph_to_gdfs(grafo)

    nodos = pd.DataFrame(
        {
            "id": nodos_gdf.index.to_numpy(),
            "lon": nodos_gdf["x"].round(7).to_numpy(),
            "lat": nodos_gdf["y"].round(7).to_numpy(),
        }
    )

    # Cada fila es un arco dirigido u -> v; las vías de doble sentido ya vienen
    # como dos arcos, por lo que no se necesita reverse_cost en pgRouting.
    arcos = aristas_gdf.reset_index()
    aristas = pd.DataFrame(
        {
            "id": range(1, len(arcos) + 1),
            "source": arcos["u"].to_numpy(),
            "target": arcos["v"].to_numpy(),
            "longitud_m": arcos["length"].round(2).to_numpy(),
            "tiempo_s": arcos["travel_time"].round(2).to_numpy(),
            "wkt": arcos.geometry.to_wkt(rounding_precision=7).to_numpy(),
        }
    )
    return nodos, aristas


def descargar_grafo(lugar):
    """Descarga la red vehicular reintentando ante saturación de Overpass."""
    # Caché de respuestas dentro de data_heavy/ (ignorada por Git): si la
    # descarga ya se hizo, la siguiente ejecución no vuelve a pedirla.
    ox.settings.cache_folder = str(DATA_HEAVY / "cache_osmnx")
    ox.settings.requests_timeout = 300

    espera = ESPERA_INICIAL_S
    for intento in range(1, INTENTOS + 1):
        servidor = SERVIDORES_OVERPASS[(intento - 1) % len(SERVIDORES_OVERPASS)]
        ox.settings.overpass_url = servidor
        print(f"Intento {intento} de {INTENTOS} con {servidor}")
        try:
            return ox.graph_from_place(lugar, network_type="drive")
        except Exception as error:  # osmnx y requests lanzan varios tipos
            primera_linea = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
            print(f"  Falló: {primera_linea}")
            if intento == INTENTOS:
                raise
            print(f"  Reintentando en {espera} s...")
            time.sleep(espera)
            espera *= 2


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--escala", choices=sorted(ESCALAS), default="s")
    parser.add_argument("--lugar", help="Nombre del lugar en OSM; reemplaza a --escala")
    args = parser.parse_args()

    lugar = args.lugar or ESCALAS[args.escala]
    print(f"Descargando red vial vehicular de: {lugar}")

    grafo = descargar_grafo(lugar)
    grafo = ox.add_edge_speeds(grafo, fallback=30)  # velocidad por tipo de vía (km/h)
    grafo = ox.add_edge_travel_times(grafo)  # tiempo de recorrido (s)

    nodos, aristas = grafo_a_tablas(grafo)

    SALIDA.mkdir(parents=True, exist_ok=True)
    nodos.to_csv(SALIDA / "nodos.csv", index=False)
    aristas.to_csv(SALIDA / "aristas.csv", index=False)

    print(f"Nodos: {len(nodos):,}  Aristas: {len(aristas):,}")
    print(f"Archivos escritos en: {SALIDA}")


if __name__ == "__main__":
    main()
