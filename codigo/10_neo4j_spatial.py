"""Experimento E5 con el complemento Neo4j Spatial: qué resuelve de la integridad topológica,
de la precisión métrica y de los sistemas de referencia.

Complementa a 08_precision_topologia.py, que midió Neo4j sin el complemento. Se usa la misma
red vehicular del IGAC (TIPO_VIA 1 a 6) sin partir en los cruces, en EPSG:9377, y se repiten
en Neo4j Spatial las revisiones que hizo PostGIS:

1. Sistemas de referencia. Se intenta crear una capa en EPSG:9377, se importa el shapefile
   del IGAC tal como viene (con su archivo .prj) y se revisa qué hace el complemento con él.
2. Integridad topológica. Las 2.674 líneas se guardan como geometrías WKT en una capa con
   índice R-tree. Con spatial.intersects se buscan los extremos que caen sobre el interior de
   otra línea y se comparan, uno a uno, con los que encuentra PostGIS. Se registra si el
   complemento tiene funciones para validar las líneas o para partirlas como ST_Node.
3. Precisión métrica. Se calcula en Cypher la longitud de cada línea a partir de sus
   vértices y se compara con ST_Length en PostGIS; también se prueba spatial.withinDistance
   con las coordenadas planas de EPSG:9377.

Requiere el complemento en la carpeta de plugins de Neo4j (ver docker-compose.neo4j.yml).
La red se carga en un esquema aparte de PostGIS (topo) y en capas aparte de Neo4j, que se
eliminan al terminar.

Uso, desde la carpeta del tema:
    python codigo/10_neo4j_spatial.py
"""

import argparse
import json
import math
import os
import shutil
import time
from pathlib import Path

import geopandas as gpd
import psycopg2
import shapely
from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError

RAIZ = Path(__file__).resolve().parent.parent
VIAS = RAIZ / "caso_alto_suarez" / "datos" / "vias" / "Vias_clip_uh.shp"
IMPORTACION = RAIZ / "data_heavy" / "import"
SALIDA_JSON = RAIZ / "caso_alto_suarez" / "resultados" / "e5_neo4j_spatial.json"

TIPOS_VEHICULARES = (1, 2, 3, 4, 5, 6)
TOLERANCIA_M = 0.1  # la misma tolerancia de 08_precision_topologia.py
CAPA = "vias_e5"
CAPA_SHP = "Vias_clip_uh"
# Ruta del shapefile vista desde el servidor de Neo4j (en Docker, data_heavy/import es /import)
RUTA_SHP_SERVIDOR = os.getenv("NEO4J_IMPORT_DIR", "/import").rstrip("/") + "/Vias_clip_uh.shp"


def uno(cur, sql, parametros=None):
    cur.execute(sql, parametros)
    return cur.fetchone()[0]


def mensaje(error):
    texto = getattr(error, "message", None) or str(error)
    return texto.splitlines()[0][:200]


def intentar(ses, consulta, **parametros):
    """Ejecuta una consulta y devuelve (filas, None) o (None, mensaje de error)."""
    try:
        return ses.run(consulta, **parametros).data(), None
    except Neo4jError as error:
        return None, mensaje(error)


def cronometro(funcion):
    inicio = time.perf_counter()
    valor = funcion()
    return valor, round((time.perf_counter() - inicio) * 1000, 1)


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------

def leer_vias():
    """Las mismas 2.674 líneas vehiculares de 08_precision_topologia.py, en EPSG:9377."""
    vias = gpd.read_file(VIAS).to_crs(9377)
    vias = vias.loc[vias["TIPO_VIA"].isin(TIPOS_VEHICULARES)]
    vias = vias.explode(index_parts=False).reset_index(drop=True)
    vias["geometry"] = shapely.force_2d(vias.geometry)
    return [{"id": i + 1, "wkt": shapely.to_wkt(g, rounding_precision=-1)}
            for i, g in enumerate(vias.geometry)]


def cargar_postgis(cur, lineas):
    cur.execute("""
        CREATE SCHEMA IF NOT EXISTS topo;
        DROP TABLE IF EXISTS topo.vias_spatial;
        CREATE TABLE topo.vias_spatial (id integer PRIMARY KEY, geom geometry(LineString, 9377));""")
    cur.executemany("INSERT INTO topo.vias_spatial VALUES (%s, ST_GeomFromText(%s, 9377))",
                    [(l["id"], l["wkt"]) for l in lineas])
    cur.execute("CREATE INDEX ON topo.vias_spatial USING gist (geom); ANALYZE topo.vias_spatial;")


def limpiar_neo4j(ses):
    capas = [f["name"] for f in ses.run("CALL spatial.layers() YIELD name RETURN name").data()]
    for capa in (CAPA, CAPA_SHP, "prueba_9377"):
        if capa in capas:
            ses.run("CALL spatial.removeLayer($c)", c=capa).consume()


# ---------------------------------------------------------------------------
# Parte 1: sistemas de referencia
# ---------------------------------------------------------------------------

def sistemas_referencia(ses):
    r = {}
    r["procedimientos_del_complemento"] = ses.run(
        "SHOW PROCEDURES YIELD name WHERE name STARTS WITH 'spatial.' RETURN count(*) AS n").single()["n"]
    r["sistemas_de_las_capas"] = sorted({
        f["signature"].split("crs='")[1].split("'")[0]
        for f in ses.run("CALL spatial.layerTypes()").data()})

    _, error = intentar(ses, "CALL spatial.addPointLayer('prueba_9377', 'rtree', 'EPSG:9377') YIELD node RETURN node")
    r["capa_de_puntos_en_epsg_9377"] = f"rechazada: {error}" if error else "aceptada"

    # El shapefile del IGAC tal como viene, con su .prj (MAGNA-SIRGAS Colombia Bogotá).
    # Las coordenadas de prueba son las del primer vértice de la primera vía del archivo.
    IMPORTACION.mkdir(parents=True, exist_ok=True)
    for archivo in VIAS.parent.glob(VIAS.stem + ".*"):
        shutil.copy2(archivo, IMPORTACION / archivo.name)
    filas, error = intentar(ses, "CALL spatial.importShapefile($ruta) YIELD count RETURN count", ruta=RUTA_SHP_SERVIDOR)
    shp = {"importacion": f"rechazada: {error}" if error else f"{filas[0]['count']} geometrías"}
    if not error:
        crs = ses.run("MATCH (l {layer: $c}) RETURN l.layercrs AS crs", c=CAPA_SHP).single()["crs"] or ""
        shp["sistema_guardado_en_la_capa"] = crs.split('"')[1] if '"' in crs else crs[:80]
        _, error = intentar(ses, """
            MATCH (n) WHERE n.TIPO_VIA IS NOT NULL WITH n LIMIT 1
            RETURN spatial.decodeGeometry($c, n) AS g""", c=CAPA_SHP)
        shp["leer_la_geometria_en_cypher"] = f"rechazada: {error}" if error else "aceptada"
        filas, error = intentar(ses, """
            CALL spatial.intersects($c, 'POLYGON((1045734 1103527, 1045737 1103527, 1045737 1103530,
                                                  1045734 1103530, 1045734 1103527))')
            YIELD node RETURN count(node) AS n""", c=CAPA_SHP)
        shp["intersects_en_coordenadas_planas"] = f"rechazada: {error}" if error else f"{filas[0]['n']} líneas"
        filas, error = intentar(ses, """
            CALL spatial.withinDistance($c, point({x: 1045735.27, y: 1103538.40}), 0.05)
            YIELD node RETURN count(node) AS n""", c=CAPA_SHP)
        shp["withinDistance_50_m_de_un_punto_a_10_m_de_una_via"] = (
            f"rechazada: {error}" if error else f"{filas[0]['n']} líneas")
    r["shapefile_igac"] = shp
    r["funciones_de_transformacion"] = [
        f["name"] for f in ses.run("""SHOW PROCEDURES YIELD name WHERE name STARTS WITH 'spatial.'
                                      AND (name CONTAINS 'ransform' OR name CONTAINS 'eproject')
                                      RETURN name""").data()]
    return r


# ---------------------------------------------------------------------------
# Parte 2: integridad topológica
# ---------------------------------------------------------------------------

CYPHER_EXTREMOS = """
    // Para cada extremo de cada línea, las otras líneas que pasan a menos de la tolerancia
    // sin tener ahí uno de sus propios extremos
    MATCH (l) WHERE l.id_via IS NOT NULL
    WITH l, spatial.decodeGeometry($capa, l).coordinates AS c
    UNWIND [[0, c[0]], [1, c[size(c) - 1]]] AS e
    WITH l, e[0] AS cual, e[1][0] AS x, e[1][1] AS y
    CALL spatial.intersects($capa,
        'POLYGON((' + (x - $t) + ' ' + (y - $t) + ', ' + (x + $t) + ' ' + (y - $t) + ', '
                    + (x + $t) + ' ' + (y + $t) + ', ' + (x - $t) + ' ' + (y + $t) + ', '
                    + (x - $t) + ' ' + (y - $t) + '))') YIELD node AS o
    WITH l, cual, x, y, o WHERE o <> l
    WITH l, cual, x, y, o, spatial.decodeGeometry($capa, o).coordinates AS oc
    WITH l, cual, x, y, o, oc, oc[0] AS a, oc[size(oc) - 1] AS b
    WHERE sqrt((a[0] - x)^2 + (a[1] - y)^2) > $t AND sqrt((b[0] - x)^2 + (b[1] - y)^2) > $t
    // Distancia exacta del extremo a la línea, segmento por segmento
    WITH l, cual, x, y, o, reduce(d = 1e18, i IN range(0, size(oc) - 2) |
        apoc.coll.min([d, sqrt(
            (x - (oc[i][0] + (oc[i+1][0] - oc[i][0]) * CASE
                WHEN (oc[i+1][0] - oc[i][0])^2 + (oc[i+1][1] - oc[i][1])^2 = 0 THEN 0.0
                ELSE apoc.coll.max([0.0, apoc.coll.min([1.0,
                    ((x - oc[i][0]) * (oc[i+1][0] - oc[i][0]) + (y - oc[i][1]) * (oc[i+1][1] - oc[i][1]))
                    / ((oc[i+1][0] - oc[i][0])^2 + (oc[i+1][1] - oc[i][1])^2)])]) END))^2 +
            (y - (oc[i][1] + (oc[i+1][1] - oc[i][1]) * CASE
                WHEN (oc[i+1][0] - oc[i][0])^2 + (oc[i+1][1] - oc[i][1])^2 = 0 THEN 0.0
                ELSE apoc.coll.max([0.0, apoc.coll.min([1.0,
                    ((x - oc[i][0]) * (oc[i+1][0] - oc[i][0]) + (y - oc[i][1]) * (oc[i+1][1] - oc[i][1]))
                    / ((oc[i+1][0] - oc[i][0])^2 + (oc[i+1][1] - oc[i][1])^2)])]) END))^2)])) AS dist
    WHERE dist <= $t
    RETURN DISTINCT l.id_via AS id, cual
"""

SQL_EXTREMOS = f"""
    WITH extremos AS (
        SELECT id, 0 AS cual, ST_StartPoint(geom) AS p FROM topo.vias_spatial
        UNION ALL SELECT id, 1, ST_EndPoint(geom) FROM topo.vias_spatial)
    SELECT e.id, e.cual FROM extremos e
    WHERE EXISTS (
        SELECT 1 FROM topo.vias_spatial l
        WHERE l.id <> e.id
          AND ST_DWithin(l.geom, e.p, {TOLERANCIA_M})
          AND NOT ST_DWithin(ST_StartPoint(l.geom), e.p, {TOLERANCIA_M})
          AND NOT ST_DWithin(ST_EndPoint(l.geom), e.p, {TOLERANCIA_M}))
"""


def integridad(cur, ses, lineas):
    r = {"lineas": len(lineas)}

    # Carga de las líneas como WKT, con su identificador
    ses.run("CALL spatial.addWKTLayer($c, 'wkt') YIELD node RETURN node", c=CAPA).consume()

    def cargar():
        aceptadas, rechazadas = 0, []
        for i in range(0, len(lineas), 500):
            lote = lineas[i:i + 500]
            try:
                ses.run("""UNWIND $filas AS f
                           CALL spatial.addWKT($c, f.wkt) YIELD node
                           SET node.id_via = f.id""", filas=lote, c=CAPA).consume()
                aceptadas += len(lote)
            except Neo4jError:
                for f in lote:  # se repite línea por línea para saber cuál falla
                    filas, error = intentar(ses, """CALL spatial.addWKT($c, $w) YIELD node
                                                    SET node.id_via = $id RETURN 1 AS ok""",
                                            c=CAPA, w=f["wkt"], id=f["id"])
                    if error:
                        rechazadas.append({"id": f["id"], "error": error})
                    else:
                        aceptadas += 1
        return aceptadas, rechazadas

    (aceptadas, rechazadas), r["carga_ms"] = cronometro(cargar)
    r["lineas_aceptadas"], r["lineas_rechazadas"] = aceptadas, rechazadas

    r["validacion_postgis"] = {
        "invalidas": uno(cur, "SELECT count(*) FROM topo.vias_spatial WHERE NOT ST_IsValid(geom)"),
        "se_cruzan_a_si_mismas": uno(cur, "SELECT count(*) FROM topo.vias_spatial WHERE NOT ST_IsSimple(geom)"),
    }
    procedimientos = [f["name"] for f in ses.run(
        "SHOW PROCEDURES YIELD name WHERE name STARTS WITH 'spatial.' RETURN name").data()]
    funciones = [f["name"] for f in ses.run(
        "SHOW FUNCTIONS YIELD name WHERE name STARTS WITH 'spatial.' RETURN name").data()]
    todo = procedimientos + funciones
    r["funciones_para_validar"] = [n for n in todo if any(k in n.lower() for k in ("valid", "simple"))]
    r["funciones_para_partir_o_nodar"] = [n for n in todo if any(
        k in n.lower() for k in ("node(", "split", "noding", "union", "intersection"))]

    # Extremos sobre el interior de otra línea: PostGIS frente a Neo4j Spatial
    cur.execute("SELECT 1")  # calienta la conexión
    filas_pg, r["extremos_postgis_ms"] = cronometro(lambda: (cur.execute(SQL_EXTREMOS), cur.fetchall())[1])
    filas_neo, r["extremos_neo4j_spatial_ms"] = cronometro(
        lambda: ses.run(CYPHER_EXTREMOS, capa=CAPA, t=TOLERANCIA_M).data())
    pg = {(int(i), int(c)) for i, c in filas_pg}
    neo = {(int(f["id"]), int(f["cual"])) for f in filas_neo}
    r["extremos_sobre_otra_linea"] = {
        "postgis": len(pg), "neo4j_spatial": len(neo),
        "en_los_dos": len(pg & neo), "solo_postgis": sorted(pg - neo)[:20], "solo_neo4j": sorted(neo - pg)[:20],
    }
    return r


# ---------------------------------------------------------------------------
# Parte 3: precisión métrica
# ---------------------------------------------------------------------------

def precision(cur, ses):
    r = {}
    neo = {f["id"]: f["m"] for f in ses.run("""
        MATCH (l) WHERE l.id_via IS NOT NULL
        WITH l, spatial.decodeGeometry($c, l).coordinates AS c
        RETURN l.id_via AS id, reduce(s = 0.0, i IN range(0, size(c) - 2) |
               s + sqrt((c[i+1][0] - c[i][0])^2 + (c[i+1][1] - c[i][1])^2)) AS m""", c=CAPA).data()}
    cur.execute("SELECT id, ST_Length(geom) FROM topo.vias_spatial")
    pg = dict(cur.fetchall())
    diferencias = [abs(neo[i] - pg[i]) for i in pg if i in neo]
    r["longitud_total_km"] = {"postgis_st_length": round(sum(pg.values()) / 1000, 3),
                              "neo4j_spatial_cypher": round(sum(neo.values()) / 1000, 3)}
    r["maxima_diferencia_por_linea_m"] = round(max(diferencias), 6)
    r["funciones_de_longitud_o_distancia"] = [f["name"] for f in ses.run("""
        SHOW FUNCTIONS YIELD name WHERE name STARTS WITH 'spatial.'
        AND (name CONTAINS 'ength' OR name CONTAINS 'istance') RETURN name""").data()]

    # spatial.withinDistance supone grados de WGS 84: se busca alrededor de un vértice de una línea
    v = ses.run("""MATCH (l) WHERE l.id_via = 1
                   RETURN spatial.decodeGeometry($c, l).coordinates[0] AS p""", c=CAPA).single()["p"]
    filas = ses.run("""CALL spatial.withinDistance($c, point({x: $x, y: $y + 10}), 1.0)
                       YIELD node RETURN count(node) AS n""", c=CAPA, x=v[0], y=v[1]).single()["n"]
    distancia = ses.run("""CALL spatial.withinDistance($c, point({x: $x, y: $y + 10}), 1.0e6)
                           YIELD node, distance WHERE node.id_via = 1 RETURN distance""",
                        c=CAPA, x=v[0], y=v[1]).single()
    r["withinDistance_punto_a_10_m_de_la_linea_1"] = {
        "lineas_a_menos_de_1_km": filas,
        "distancia_que_reporta_km": round(distancia["distance"], 3) if distancia else None,
    }
    return r


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main():
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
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

    reporte = {}
    with conexion.cursor() as cur, controlador.session() as ses:
        if not ses.run("SHOW PROCEDURES YIELD name WHERE name STARTS WITH 'spatial.' RETURN count(*) AS n").single()["n"]:
            raise SystemExit("Neo4j no tiene el complemento Neo4j Spatial (ver docker-compose.neo4j.yml).")
        if not uno(cur, "SELECT count(*) FROM spatial_ref_sys WHERE srid = 9377"):
            raise SystemExit("PostGIS no tiene EPSG:9377; ejecutar antes 08_precision_topologia.py.")
        limpiar_neo4j(ses)
        lineas = leer_vias()
        cargar_postgis(cur, lineas)

        print("1. Sistemas de referencia...")
        reporte["sistemas_referencia"] = sistemas_referencia(ses)
        print("2. Integridad topológica...")
        reporte["integridad"] = integridad(cur, ses, lineas)
        print("3. Precisión métrica...")
        reporte["precision"] = precision(cur, ses)

        limpiar_neo4j(ses)
        cur.execute("DROP TABLE IF EXISTS topo.vias_spatial")
    conexion.close()
    controlador.close()

    SALIDA_JSON.parent.mkdir(parents=True, exist_ok=True)
    SALIDA_JSON.write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")

    sr, ig, pr = reporte["sistemas_referencia"], reporte["integridad"], reporte["precision"]
    ex = ig["extremos_sobre_otra_linea"]
    print()
    print(f"Capa en EPSG:9377: {sr['capa_de_puntos_en_epsg_9377']}")
    for k, v in sr["shapefile_igac"].items():
        print(f"Shapefile del IGAC, {k}: {v}")
    print(f"Líneas cargadas: {ig['lineas_aceptadas']:,} de {ig['lineas']:,} en {ig['carga_ms']:,.0f} ms")
    print(f"Funciones para validar: {ig['funciones_para_validar'] or 'ninguna'}; "
          f"para partir: {ig['funciones_para_partir_o_nodar'] or 'ninguna'}")
    print(f"Extremos sobre otra línea: PostGIS {ex['postgis']:,} ({ig['extremos_postgis_ms']:,.0f} ms), "
          f"Neo4j Spatial {ex['neo4j_spatial']:,} ({ig['extremos_neo4j_spatial_ms']:,.0f} ms), "
          f"en los dos {ex['en_los_dos']:,}")
    print(f"Longitud total: PostGIS {pr['longitud_total_km']['postgis_st_length']:,} km, "
          f"Neo4j Spatial (Cypher) {pr['longitud_total_km']['neo4j_spatial_cypher']:,} km")
    w = pr["withinDistance_punto_a_10_m_de_la_linea_1"]
    print(f"withinDistance a 10 m de una línea: {w['lineas_a_menos_de_1_km']} líneas a menos de 1 km; "
          f"distancia reportada {w['distancia_que_reporta_km']} km")
    print(f"\nResultados en: {SALIDA_JSON}")


if __name__ == "__main__":
    main()
