"""Descarga una red vial de OpenStreetMap y la exporta a dos CSV neutros.

Los mismos archivos (nodos.csv y aristas.csv) alimentan a PostgreSQL/PostGIS y a
Neo4j, de modo que ambos motores trabajan sobre un grafo idéntico.

Las tres escalas están anidadas (s dentro de m, m dentro de l) para que el
crecimiento del grafo sea la única variable que cambia entre ellas. Junto a los
CSV se escribe metadatos.json con la escala, el lugar, la fecha y el tamaño de la
red; el benchmark lo lee para etiquetar sus resultados.

Hay dos fuentes:

- Overpass (por defecto): descarga en línea; sirve para las escalas s y m, pero los
  servidores públicos no responden consultas del tamaño de la escala l.
- Archivo PBF de Geofabrik (--pbf): extracto diario de OSM de todo el país. La red se
  recorta del archivo local con el mismo filtro "drive" de osmnx, sin depender de
  Overpass. Usar el mismo archivo para las tres escalas da una misma fecha de corte.

Uso, desde la carpeta del tema:
    python codigo/01_descargar_red_osm.py --escala s
    python codigo/01_descargar_red_osm.py --escala l --pbf data_heavy/osm/colombia-latest.osm.pbf
    python codigo/01_descargar_red_osm.py --lugar "Manizales, Caldas, Colombia" --escala manizales
"""

import argparse
import json
import os
import re
import time
from xml.sax.saxutils import quoteattr
from datetime import datetime, timezone
from pathlib import Path

# Un solo hilo para OpenBLAS (numpy): en Windows, con Docker ocupando RAM, abrir
# un hilo por núcleo agota la memoria ("OpenBLAS error: Memory allocation still
# failed"). Debe fijarse antes de importar numpy, pandas u osmnx.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import osmnx as ox  # noqa: E402
import pandas as pd  # noqa: E402

# Tres escalas para observar cómo cambia el rendimiento con el tamaño del grafo
# Bogotá D. C. y Cundinamarca son divisiones distintas en OSM; la escala l une
# ambas para que contenga a la escala m.
ESCALAS = {
    "s": ["Chapinero, Bogotá, Colombia"],
    "m": ["Bogotá, Colombia"],
    "l": ["Bogotá, Colombia", "Cundinamarca, Colombia"],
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


# Filtro "drive" de osmnx (red vehicular), traducido de su consulta a Overpass.
# Como en Overpass, cada expresión regular se busca en cualquier parte del valor.
FILTRO_DRIVE_EXCLUIR = {
    "area": "yes",
    "access": "private",
    "highway": ("abandoned|bridleway|bus_guideway|construction|corridor|cycleway|"
                "elevator|escalator|footway|no|path|pedestrian|planned|platform|"
                "proposed|raceway|razed|rest_area|service|services|steps|track"),
    "motor_vehicle": "no",
    "motorcar": "no",
    "service": "alley|driveway|emergency_access|parking|parking_aisle|private",
}
FILTRO_DRIVE_RE = {clave: re.compile(patron) for clave, patron in FILTRO_DRIVE_EXCLUIR.items()}


def es_via_vehicular(etiquetas):
    if "highway" not in etiquetas:
        return False
    return not any(
        clave in etiquetas and patron.search(etiquetas[clave])
        for clave, patron in FILTRO_DRIVE_RE.items()
    )


def extraer_osm_xml(pbf, poligono, destino):
    """Recorre el PBF y escribe en OSM XML las vías vehiculares que tocan el polígono."""
    import osmium
    import shapely

    shapely.prepare(poligono)
    minx, miny, maxx, maxy = poligono.bounds
    nodos = {}
    vias = []
    revisadas = 0

    procesador = (
        osmium.FileProcessor(str(pbf), osmium.osm.NODE | osmium.osm.WAY)
        .with_locations()
        .with_filter(osmium.filter.KeyFilter("highway"))
    )
    for objeto in procesador:
        if not objeto.is_way():
            continue
        revisadas += 1
        if revisadas % 200_000 == 0:
            print(f"  {revisadas:,} vías revisadas, {len(vias):,} dentro de la región")
        etiquetas = {etiqueta.k: etiqueta.v for etiqueta in objeto.tags}
        if not es_via_vehicular(etiquetas):
            continue
        puntos = [(n.ref, n.lon, n.lat) for n in objeto.nodes if n.location.valid()]
        if len(puntos) < 2:
            continue
        xs = [p[1] for p in puntos]
        ys = [p[2] for p in puntos]
        if max(xs) < minx or min(xs) > maxx or max(ys) < miny or min(ys) > maxy:
            continue
        if not shapely.contains_xy(poligono, xs, ys).any():
            continue
        vias.append((objeto.id, [p[0] for p in puntos], etiquetas))
        for ref, lon, lat in puntos:
            nodos[ref] = (lon, lat)

    print(f"  {revisadas:,} vías revisadas; {len(vias):,} vías y {len(nodos):,} nodos en la región")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "w", encoding="utf-8") as archivo:
        archivo.write('<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6" generator="tema04">\n')
        for ref, (lon, lat) in nodos.items():
            archivo.write(f'<node id="{ref}" lat="{lat:.7f}" lon="{lon:.7f}"/>\n')
        for via_id, refs, etiquetas in vias:
            archivo.write(f'<way id="{via_id}">')
            archivo.writelines(f'<nd ref="{ref}"/>' for ref in refs)
            archivo.writelines(f"<tag k={quoteattr(k)} v={quoteattr(v)}/>" for k, v in etiquetas.items())
            archivo.write("</way>\n")
        archivo.write("</osm>\n")


def grafo_desde_pbf(pbf, lugares, escala):
    """Construye la red vehicular de los lugares a partir de un PBF local.

    Reproduce los pasos de osmnx.graph_from_place: recorte al polígono,
    simplificación y conservación del mayor componente débilmente conexo.
    """
    pbf = Path(pbf)
    if not pbf.exists():
        raise SystemExit(f"No se encuentra el archivo PBF: {pbf}")
    print("Obteniendo el polígono de la región (Nominatim)...")
    poligono = ox.geocode_to_gdf(lugares).union_all()

    xml = DATA_HEAVY / "osm" / f"red_{escala}.osm"
    print(f"Extrayendo vías vehiculares de {pbf.name} (puede tardar varios minutos)...")
    extraer_osm_xml(pbf, poligono, xml)

    print("Construyendo el grafo con osmnx...")
    grafo = ox.graph_from_xml(xml, bidirectional=False, simplify=False, retain_all=True)
    grafo = ox.truncate.truncate_graph_polygon(grafo, poligono, truncate_by_edge=False)
    grafo = ox.simplify_graph(grafo)
    return ox.truncate.largest_component(grafo, strongly=False)


def fecha_pbf(pbf):
    """Fecha de corte del extracto, si el encabezado del PBF la trae."""
    try:
        import osmium
        encabezado = osmium.io.Reader(str(pbf), osmium.osm.osm_entity_bits.NOTHING).header()
        return encabezado.get("osmosis_replication_timestamp") or None
    except Exception:
        return None


def descargar_grafo(lugares):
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
            return ox.graph_from_place(lugares, network_type="drive")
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
    parser.add_argument("--escala", default="s",
                        help="s, m o l; con --lugar, una etiqueta libre para la red")
    parser.add_argument("--lugar", help="Nombre del lugar en OSM; reemplaza la región de la escala")
    parser.add_argument("--pbf", help="Archivo .osm.pbf local (Geofabrik) en lugar de Overpass")
    args = parser.parse_args()

    if args.lugar:
        lugares = [args.lugar]
    elif args.escala in ESCALAS:
        lugares = ESCALAS[args.escala]
    else:
        parser.error(f"escala desconocida '{args.escala}': use s, m, l o indique --lugar")

    print(f"Escala {args.escala}. Red vial vehicular de: {' + '.join(lugares)}")
    inicio = time.perf_counter()

    if args.pbf:
        grafo = grafo_desde_pbf(args.pbf, lugares, args.escala)
        fuente = f"OpenStreetMap, extracto PBF de Geofabrik ({Path(args.pbf).name}), filtro drive de osmnx"
        corte = fecha_pbf(args.pbf)
    else:
        grafo = descargar_grafo(lugares)
        fuente = "OpenStreetMap vía Overpass (OSMnx), network_type=drive"
        corte = None
    grafo = ox.add_edge_speeds(grafo, fallback=30)  # velocidad por tipo de vía (km/h)
    grafo = ox.add_edge_travel_times(grafo)  # tiempo de recorrido (s)

    nodos, aristas = grafo_a_tablas(grafo)

    SALIDA.mkdir(parents=True, exist_ok=True)
    nodos.to_csv(SALIDA / "nodos.csv", index=False)
    aristas.to_csv(SALIDA / "aristas.csv", index=False)

    metadatos = {
        "escala": args.escala,
        "lugares": lugares,
        "fecha_descarga_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fuente": fuente,
        "fecha_corte_osm": corte,
        "version_osmnx": ox.__version__,
        "nodos": len(nodos),
        "aristas": len(aristas),
        "longitud_total_km": round(float(aristas["longitud_m"].sum()) / 1000, 1),
    }
    (SALIDA / "metadatos.json").write_text(json.dumps(metadatos, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Nodos: {len(nodos):,}  Aristas: {len(aristas):,}  "
          f"Longitud: {metadatos['longitud_total_km']:,} km")
    print(f"Tiempo total: {time.perf_counter() - inicio:,.0f} s")
    print(f"Archivos escritos en: {SALIDA}")


if __name__ == "__main__":
    main()
