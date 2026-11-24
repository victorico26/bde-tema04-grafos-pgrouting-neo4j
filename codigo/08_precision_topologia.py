"""Experimento E5: precisión métrica e integridad topológica frente a OGC.

Responde la segunda pregunta orientadora con la red del Alto Suárez. Tiene tres partes:

1. Integridad topológica. Se carga la red vehicular del IGAC (TIPO_VIA 1 a 6) tal como
   viene, sin partir los tramos en los cruces. PostGIS revisa la validez de las líneas,
   detecta los extremos que caen sobre el interior de otro tramo y los cruces sin nodo,
   y corrige la red con ST_Node. La misma red sin corregir se carga en Neo4j, que solo
   puede contar componentes y extremos colgantes.
2. Precisión métrica. Sobre la red ya cargada por 02_cargar_postgis.sql y
   03_cargar_neo4j.cypher, se compara la longitud de cada tramo medida por PostGIS sobre
   la línea (en el elipsoide y en EPSG:9377) con la que Neo4j puede calcular por su
   cuenta, que es la recta entre los dos nodos (point.distance). Se repite para las
   rutas entre sedes y, como contraste urbano, para la red de Chapinero.
3. Sistemas de referencia y funciones espaciales. Se intenta crear en Neo4j un punto en
   EPSG:9377 y se registra qué acepta cada motor.

La red del Alto Suárez debe estar cargada en los dos motores (01b, 02 y 03). La red sin
corregir se carga en un esquema aparte de PostGIS (topo) y con etiquetas aparte en Neo4j
(NodoCrudo, TRAMO_CRUDO), que se borran al terminar.

Uso, desde la carpeta del tema:
    python codigo/08_precision_topologia.py
"""

import argparse
import csv
import json
import os
import statistics
from pathlib import Path

import geopandas as gpd
import psycopg2
import shapely
from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError

RAIZ = Path(__file__).resolve().parent.parent
VIAS = RAIZ / "caso_alto_suarez" / "datos" / "vias" / "Vias_clip_uh.shp"
ATRIBUTOS = RAIZ / "data_heavy" / "import" / "aristas_atributos.csv"
SEDES = RAIZ / "data_heavy" / "import" / "sedes_nodos.csv"
CHAPINERO = RAIZ / "taller" / "datos" / "aristas.csv"
RESULTADOS = RAIZ / "resultados"
SALIDA_JSON = RAIZ / "caso_alto_suarez" / "resultados" / "e5_precision_topologia.json"
SALIDA_CSV = RESULTADOS / "e5_longitudes_alto_suarez.csv"

TIPOS_VEHICULARES = (1, 2, 3, 4, 5, 6)

# Definición de MAGNA-SIRGAS Origen Nacional, por si la instalación de PostGIS no la trae
PROJ4_9377 = ("+proj=tmerc +lat_0=4 +lon_0=-73 +k=0.9992 +x_0=5000000 +y_0=2000000 "
              "+ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs")
TOLERANCIA_M = 0.1  # dos extremos a menos de 0,1 m se toman como el mismo nodo


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def percentil(valores, p):
    orden = sorted(valores)
    k = (len(orden) - 1) * p / 100
    i = int(k)
    return orden[i] if i + 1 >= len(orden) else orden[i] + (orden[i + 1] - orden[i]) * (k - i)


def resumen(valores):
    return {
        "n": len(valores),
        "mediana": round(statistics.median(valores), 4),
        "p95": round(percentil(valores, 95), 4),
        "maximo": round(max(valores), 4),
    }


def uno(cur, sql, parametros=None):
    cur.execute(sql, parametros)
    return cur.fetchone()[0]


def asegurar_9377(cur):
    """Agrega EPSG:9377 a spatial_ref_sys solo si la instalación no lo trae."""
    if uno(cur, "SELECT count(*) FROM spatial_ref_sys WHERE srid = 9377"):
        return False
    cur.execute("INSERT INTO spatial_ref_sys (srid, auth_name, auth_srid, proj4text) VALUES (9377, 'EPSG', 9377, %s)",
                (PROJ4_9377,))
    return True


# ---------------------------------------------------------------------------
# Parte 1: integridad topológica
# ---------------------------------------------------------------------------

SQL_GRAFO_DESDE_LINEAS = """
    -- Grafo armado uniendo los tramos solo por sus extremos (tolerancia de 0,1 m)
    DROP TABLE IF EXISTS topo.{destino}_nodos, topo.{destino}_aristas;
    CREATE TABLE topo.{destino}_aristas AS
    SELECT id,
           round(ST_X(ST_StartPoint(geom))::numeric, 1) AS x1, round(ST_Y(ST_StartPoint(geom))::numeric, 1) AS y1,
           round(ST_X(ST_EndPoint(geom))::numeric, 1)   AS x2, round(ST_Y(ST_EndPoint(geom))::numeric, 1)   AS y2
    FROM topo.{origen};
    CREATE TABLE topo.{destino}_nodos AS
    SELECT row_number() OVER (ORDER BY x, y) AS id, x, y,
           ST_SetSRID(ST_MakePoint(x::float8, y::float8), 9377) AS geom
    FROM (SELECT x1 AS x, y1 AS y FROM topo.{destino}_aristas
          UNION SELECT x2, y2 FROM topo.{destino}_aristas) AS extremos;
    CREATE INDEX ON topo.{destino}_nodos (x, y);
    ALTER TABLE topo.{destino}_aristas ADD COLUMN source bigint, ADD COLUMN target bigint;
    UPDATE topo.{destino}_aristas a SET source = n.id FROM topo.{destino}_nodos n WHERE n.x = a.x1 AND n.y = a.y1;
    UPDATE topo.{destino}_aristas a SET target = n.id FROM topo.{destino}_nodos n WHERE n.x = a.x2 AND n.y = a.y2;
"""


def estado_grafo(cur, nombre):
    """Nodos, extremos colgantes y componentes de un grafo armado con SQL_GRAFO_DESDE_LINEAS."""
    nodos = uno(cur, f"SELECT count(*) FROM topo.{nombre}_nodos")
    colgantes = uno(cur, f"""
        SELECT count(*) FROM (
            SELECT n FROM (SELECT source AS n FROM topo.{nombre}_aristas
                           UNION ALL SELECT target FROM topo.{nombre}_aristas) AS g
            GROUP BY n HAVING count(*) = 1) AS c""")
    componentes = uno(cur, f"""
        SELECT count(DISTINCT component) FROM pgr_connectedComponents(
            'SELECT id, source, target, 1.0 AS cost, 1.0 AS reverse_cost FROM topo.{nombre}_aristas')""")
    principal = uno(cur, f"""
        SELECT max(n) FROM (
            SELECT count(*) AS n FROM pgr_connectedComponents(
                'SELECT id, source, target, 1.0 AS cost, 1.0 AS reverse_cost FROM topo.{nombre}_aristas')
            GROUP BY component) AS c""")
    tramos = uno(cur, f"SELECT count(*) FROM topo.{nombre}_aristas")
    return {"tramos": tramos, "nodos": nodos, "extremos_colgantes": colgantes,
            "componentes": componentes, "nodos_componente_principal": principal}


def integridad_postgis(cur):
    """Carga la red sin corregir, la diagnostica y la corrige con ST_Node."""
    vias = gpd.read_file(VIAS).to_crs(9377)
    vias = vias.loc[vias["TIPO_VIA"].isin(TIPOS_VEHICULARES)]
    vias = vias.explode(index_parts=False).reset_index(drop=True)  # partes simples
    vias["geometry"] = shapely.force_2d(vias.geometry)

    cur.execute("""
        CREATE SCHEMA IF NOT EXISTS topo;
        DROP TABLE IF EXISTS topo.vias_cruda;
        CREATE TABLE topo.vias_cruda (
            id       integer PRIMARY KEY,
            tipo_via integer,
            geom     geometry(LineString, 9377)
        );""")
    filas = [(i + 1, int(t), g.wkb_hex) for i, (t, g) in enumerate(zip(vias["TIPO_VIA"], vias.geometry))]
    cur.executemany("INSERT INTO topo.vias_cruda VALUES (%s, %s, ST_SetSRID(%s::geometry, 9377))", filas)
    cur.execute("CREATE INDEX ON topo.vias_cruda USING gist (geom); ANALYZE topo.vias_cruda;")

    r = {"tramos": len(filas)}
    r["geometrias_invalidas"] = uno(cur, "SELECT count(*) FROM topo.vias_cruda WHERE NOT ST_IsValid(geom)")
    r["lineas_que_se_cruzan_a_si_mismas"] = uno(cur, "SELECT count(*) FROM topo.vias_cruda WHERE NOT ST_IsSimple(geom)")

    # Extremo de un tramo que cae sobre el interior de otro, sin que ese otro tenga ahí un extremo
    r["extremos_sobre_interior_de_otro_tramo"] = uno(cur, f"""
        WITH extremos AS (
            SELECT id, ST_StartPoint(geom) AS p FROM topo.vias_cruda
            UNION ALL SELECT id, ST_EndPoint(geom) FROM topo.vias_cruda)
        SELECT count(*) FROM extremos e
        WHERE EXISTS (
            SELECT 1 FROM topo.vias_cruda l
            WHERE l.id <> e.id
              AND ST_DWithin(l.geom, e.p, {TOLERANCIA_M})
              AND NOT ST_DWithin(ST_StartPoint(l.geom), e.p, {TOLERANCIA_M})
              AND NOT ST_DWithin(ST_EndPoint(l.geom), e.p, {TOLERANCIA_M}))""")

    # Cruces en X: dos tramos se cortan en un punto que no es extremo de ninguno
    r["cruces_sin_nodo"] = uno(cur, f"""
        WITH cortes AS (
            SELECT a.id AS ia, b.id AS ib, (ST_Dump(ST_Intersection(a.geom, b.geom))).geom AS p
            FROM topo.vias_cruda a JOIN topo.vias_cruda b
              ON a.id < b.id AND ST_Intersects(a.geom, b.geom))
        SELECT count(*) FROM cortes c
        JOIN topo.vias_cruda a ON a.id = c.ia
        JOIN topo.vias_cruda b ON b.id = c.ib
        WHERE GeometryType(c.p) = 'POINT'
          AND NOT ST_DWithin(ST_StartPoint(a.geom), c.p, {TOLERANCIA_M})
          AND NOT ST_DWithin(ST_EndPoint(a.geom), c.p, {TOLERANCIA_M})
          AND NOT ST_DWithin(ST_StartPoint(b.geom), c.p, {TOLERANCIA_M})
          AND NOT ST_DWithin(ST_EndPoint(b.geom), c.p, {TOLERANCIA_M})""")

    # Grafo tal como viene
    cur.execute(SQL_GRAFO_DESDE_LINEAS.format(destino="cruda", origen="vias_cruda"))
    r["como_viene"] = estado_grafo(cur, "cruda")

    # Corrección con ST_Node: parte los tramos en todos los puntos donde se tocan
    cur.execute("""
        DROP TABLE IF EXISTS topo.vias_nodo;
        CREATE TABLE topo.vias_nodo AS
        SELECT row_number() OVER () AS id, d.geom::geometry(LineString, 9377) AS geom
        FROM (SELECT (ST_Dump(ST_Node(ST_Collect(geom)))).geom FROM topo.vias_cruda) AS d;""")
    cur.execute(SQL_GRAFO_DESDE_LINEAS.format(destino="nodo", origen="vias_nodo"))
    r["despues_de_st_node"] = estado_grafo(cur, "nodo")
    return r


def integridad_neo4j(cur, ses):
    """Carga en Neo4j la red sin corregir y mide lo que Neo4j puede ver de ella."""
    cur.execute("""
        SELECT n.id, ST_X(ST_Transform(n.geom, 4326)), ST_Y(ST_Transform(n.geom, 4326))
        FROM topo.cruda_nodos n""")
    nodos = [{"id": int(i), "lon": x, "lat": y} for i, x, y in cur.fetchall()]
    cur.execute("SELECT id, source, target FROM topo.cruda_aristas")
    aristas = [{"id": int(i), "s": int(s), "t": int(t)} for i, s, t in cur.fetchall()]

    ses.run("CALL gds.graph.drop('red_cruda', false) YIELD graphName RETURN graphName").consume()
    ses.run("MATCH (n:NodoCrudo) DETACH DELETE n").consume()
    for i in range(0, len(nodos), 5000):
        ses.run("""UNWIND $filas AS f
                   CREATE (:NodoCrudo {id: f.id,
                           ubicacion: point({longitude: f.lon, latitude: f.lat})})""",
                filas=nodos[i:i + 5000]).consume()
    ses.run("CREATE INDEX nodo_crudo_id IF NOT EXISTS FOR (n:NodoCrudo) ON (n.id)").consume()
    ses.run("CALL db.awaitIndexes()").consume()
    for i in range(0, len(aristas), 5000):
        ses.run("""UNWIND $filas AS f
                   MATCH (a:NodoCrudo {id: f.s}), (b:NodoCrudo {id: f.t})
                   CREATE (a)-[:TRAMO_CRUDO {id: f.id}]->(b)""",
                filas=aristas[i:i + 5000]).consume()

    r = {}
    r["nodos"] = ses.run("MATCH (n:NodoCrudo) RETURN count(n) AS c").single()["c"]
    r["relaciones"] = ses.run("MATCH ()-[t:TRAMO_CRUDO]->() RETURN count(t) AS c").single()["c"]
    r["extremos_colgantes"] = ses.run(
        "MATCH (n:NodoCrudo) WHERE COUNT { (n)-[:TRAMO_CRUDO]-() } = 1 RETURN count(n) AS c").single()["c"]
    ses.run("""CALL gds.graph.project('red_cruda', 'NodoCrudo',
               {TRAMO_CRUDO: {orientation: 'UNDIRECTED'}})""").consume()
    r["componentes_wcc"] = ses.run(
        "CALL gds.wcc.stats('red_cruda') YIELD componentCount RETURN componentCount").single()["componentCount"]

    # Lo que Neo4j no puede hacer: no hay geometría de línea ni función para partir tramos.
    procedimientos = ses.run("""SHOW PROCEDURES YIELD name
                                WHERE name STARTS WITH 'spatial.' RETURN count(name) AS c""").single()["c"]
    r["procedimientos_spatial_instalados"] = procedimientos

    ses.run("CALL gds.graph.drop('red_cruda', false) YIELD graphName RETURN graphName").consume()
    ses.run("MATCH (n:NodoCrudo) DETACH DELETE n").consume()
    ses.run("DROP INDEX nodo_crudo_id IF EXISTS").consume()
    return r


# ---------------------------------------------------------------------------
# Parte 2: precisión métrica
# ---------------------------------------------------------------------------

def longitudes_postgis(cur, tabla):
    """Una fila por tramo (un sentido): longitud sobre la línea y recta entre sus extremos."""
    cur.execute(f"""
        SELECT DISTINCT ON (least(source, target), greatest(source, target), round(longitud_m::numeric, 1))
               id, source, target,
               ST_Length(geom::geography)                                   AS linea_elipsoide_m,
               ST_Length(ST_Transform(geom, 9377))                          AS linea_9377_m,
               ST_Distance(ST_StartPoint(geom)::geography,
                           ST_EndPoint(geom)::geography)                    AS recta_elipsoide_m
        FROM {tabla}
        WHERE source <> target
        ORDER BY least(source, target), greatest(source, target), round(longitud_m::numeric, 1), id""")
    return {fila[0]: dict(zip(("id", "source", "target", "linea_elipsoide_m", "linea_9377_m",
                               "recta_elipsoide_m"), fila)) for fila in cur.fetchall()}


def sinuosidad(tramos):
    """Cuánto más larga es la vía que la recta entre sus nodos."""
    razones = [t["linea_elipsoide_m"] / t["recta_elipsoide_m"] for t in tramos if t["recta_elipsoide_m"] > 1]
    total_linea = sum(t["linea_elipsoide_m"] for t in tramos)
    total_recta = sum(t["recta_elipsoide_m"] for t in tramos)
    return {
        "razon_linea_sobre_recta": resumen(razones),
        "longitud_linea_km": round(total_linea / 1000, 1),
        "longitud_recta_km": round(total_recta / 1000, 1),
        "longitud_perdida_pct": round((1 - total_recta / total_linea) * 100, 2),
    }


def precision_metrica(cur, ses):
    tramos = longitudes_postgis(cur, "red.aristas")

    # Recta entre nodos calculada por Neo4j (point.distance sobre puntos WGS-84)
    rectas_neo4j = {r["id"]: r["m"] for r in ses.run("""
        MATCH (a:Interseccion)-[r:TRAMO]->(b:Interseccion)
        RETURN r.id AS id, point.distance(a.ubicacion, b.ubicacion) AS m""")}
    for t in tramos.values():
        if t["id"] in rectas_neo4j:
            t["recta_neo4j_m"] = rectas_neo4j[t["id"]]

    with open(ATRIBUTOS, newline="", encoding="utf-8") as archivo:
        tipo = {int(f["id"]): int(f["tipo_via"]) for f in csv.DictReader(archivo)}
    for t in tramos.values():
        t["tipo_via"] = tipo.get(t["id"])

    lista = [t for t in tramos.values() if "recta_neo4j_m" in t]
    r = {"tramos": len(lista)}
    r["alto_suarez"] = sinuosidad(lista)
    r["alto_suarez_por_tipo_via"] = {
        str(k): sinuosidad([t for t in lista if t["tipo_via"] == k]) for k in TIPOS_VEHICULARES}

    # Esfera de Neo4j frente al elipsoide de PostGIS, sobre la misma recta
    dif_esfera = [(t["recta_neo4j_m"] / t["recta_elipsoide_m"] - 1) * 100 for t in lista if t["recta_elipsoide_m"] > 1]
    r["esfera_neo4j_frente_a_elipsoide_pct"] = resumen(dif_esfera)
    # Plano EPSG:9377 frente al elipsoide, sobre la misma línea
    dif_plano = [(t["linea_9377_m"] / t["linea_elipsoide_m"] - 1) * 100 for t in lista]
    r["plano_9377_frente_a_elipsoide_pct"] = resumen(dif_plano)

    # Rutas entre sedes: longitud real frente a la suma de rectas que vería Neo4j
    with open(SEDES, newline="", encoding="utf-8") as archivo:
        sedes = [(f["sede"], int(f["nodo"])) for f in csv.DictReader(archivo)]
    rutas = []
    for i, (nombre_o, o) in enumerate(sedes):
        for nombre_d, d in sedes[i + 1:]:
            cur.execute("""
                SELECT p.node, p.edge FROM pgr_dijkstra(
                    'SELECT id, source, target, longitud_m AS cost FROM red.aristas',
                    %s::bigint, %s::bigint, directed := true) p
                ORDER BY p.seq""", (o, d))
            camino = cur.fetchall()
            arcos = [e for _, e in camino if e != -1]
            nodos = [n for n, _ in camino]
            real = uno(cur, "SELECT sum(ST_Length(geom::geography)) FROM red.aristas WHERE id = ANY(%s)", (arcos,))
            rectas = ses.run("""
                UNWIND range(0, size($nodos) - 2) AS k
                MATCH (a:Interseccion {id: $nodos[k]}), (b:Interseccion {id: $nodos[k + 1]})
                RETURN sum(point.distance(a.ubicacion, b.ubicacion)) AS m""", nodos=nodos).single()["m"]
            directa = ses.run("""
                MATCH (a:Interseccion {id: $o}), (b:Interseccion {id: $d})
                RETURN point.distance(a.ubicacion, b.ubicacion) AS m""", o=o, d=d).single()["m"]
            rutas.append({
                "ruta": f"{nombre_o} a {nombre_d}",
                "tramos": len(arcos),
                "longitud_real_km": round(real / 1000, 2),
                "suma_de_rectas_neo4j_km": round(rectas / 1000, 2),
                "recta_entre_sedes_km": round(directa / 1000, 2),
                "subestimacion_pct": round((1 - rectas / real) * 100, 2),
            })
    r["rutas_entre_sedes"] = rutas

    # Contraste urbano: Chapinero, con las mismas medidas en PostGIS
    cur.execute("""
        DROP TABLE IF EXISTS topo.chapinero;
        CREATE TABLE topo.chapinero (id bigint, source bigint, target bigint,
                                     longitud_m float8, tiempo_s float8, wkt text);""")
    with open(CHAPINERO, encoding="utf-8") as archivo:
        cur.copy_expert("COPY topo.chapinero FROM STDIN WITH (FORMAT csv, HEADER true)", archivo)
    cur.execute("""ALTER TABLE topo.chapinero ADD COLUMN geom geometry(LineString, 4326);
                   UPDATE topo.chapinero SET geom = ST_GeomFromText(wkt, 4326);""")
    r["chapinero"] = sinuosidad(list(longitudes_postgis(cur, "topo.chapinero").values()))

    RESULTADOS.mkdir(parents=True, exist_ok=True)
    campos = ["id", "source", "target", "tipo_via", "linea_elipsoide_m", "linea_9377_m",
              "recta_elipsoide_m", "recta_neo4j_m"]
    with open(SALIDA_CSV, "w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=campos, extrasaction="ignore")
        escritor.writeheader()
        for t in sorted(lista, key=lambda x: x["id"]):
            escritor.writerow({k: (round(v, 3) if isinstance(v, float) else v) for k, v in t.items()})
    return r


# ---------------------------------------------------------------------------
# Parte 3: sistemas de referencia y funciones espaciales
# ---------------------------------------------------------------------------

def sistemas_referencia(cur, ses, agregado_9377):
    r = {"postgis": {}, "neo4j": {}}
    r["postgis"]["epsg_9377_en_spatial_ref_sys"] = uno(
        cur, "SELECT count(*) = 1 FROM spatial_ref_sys WHERE srid = 9377")
    r["postgis"]["epsg_9377_venia_instalado"] = not agregado_9377
    r["postgis"]["transformacion_4326_a_9377"] = uno(
        cur, "SELECT ST_AsText(ST_SnapToGrid(ST_Transform(ST_SetSRID(ST_MakePoint(-73.8, 5.5), 4326), 9377), 0.01))")

    pruebas = {
        "punto_con_crs_epsg_9377": "RETURN point({x: 4900000, y: 2150000, crs: 'EPSG:9377'}) AS p",
        "punto_con_srid_9377": "RETURN point({x: 4900000, y: 2150000, srid: 9377}) AS p",
        "punto_cartesiano_sin_sistema": "RETURN point({x: 4900000, y: 2150000, crs: 'cartesian'}) AS p",
        "punto_wgs84": "RETURN point({longitude: -73.8, latitude: 5.5}) AS p",
    }
    for nombre, consulta in pruebas.items():
        try:
            p = ses.run(consulta).single()["p"]
            r["neo4j"][nombre] = f"aceptado: srid {p.srid}"
        except Neo4jError as error:
            mensaje = getattr(error, "message", None) or str(error)
            r["neo4j"][nombre] = f"rechazado: {mensaje.splitlines()[0][:160]}"
    r["neo4j"]["funciones_espaciales_cypher"] = [
        f["name"] for f in ses.run(
            "SHOW FUNCTIONS YIELD name WHERE name STARTS WITH 'point' RETURN name ORDER BY name").data()]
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
        reporte["epsg_9377_agregado_a_spatial_ref_sys"] = asegurar_9377(cur)
        print("1. Integridad topológica en PostGIS...")
        reporte["integridad_postgis"] = integridad_postgis(cur)
        print("   Integridad topológica en Neo4j...")
        reporte["integridad_neo4j"] = integridad_neo4j(cur, ses)
        print("2. Precisión métrica...")
        reporte["precision_metrica"] = precision_metrica(cur, ses)
        print("3. Sistemas de referencia...")
        reporte["sistemas_referencia"] = sistemas_referencia(cur, ses, reporte["epsg_9377_agregado_a_spatial_ref_sys"])
    conexion.close()
    controlador.close()

    SALIDA_JSON.parent.mkdir(parents=True, exist_ok=True)
    SALIDA_JSON.write_text(json.dumps(reporte, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    ip, ineo, pm = reporte["integridad_postgis"], reporte["integridad_neo4j"], reporte["precision_metrica"]
    print()
    print("Integridad topológica (red vehicular, TIPO_VIA 1 a 6)")
    print(f"  Tramos: {ip['tramos']:,}  inválidos: {ip['geometrias_invalidas']}  "
          f"se cruzan a sí mismos: {ip['lineas_que_se_cruzan_a_si_mismas']}")
    print(f"  Extremos sobre el interior de otro tramo: {ip['extremos_sobre_interior_de_otro_tramo']:,}  "
          f"cruces sin nodo: {ip['cruces_sin_nodo']:,}")
    for etiqueta, e in (("Tal como viene", ip["como_viene"]), ("Después de ST_Node", ip["despues_de_st_node"])):
        print(f"  {etiqueta:<20} tramos {e['tramos']:>6,}  nodos {e['nodos']:>6,}  "
              f"colgantes {e['extremos_colgantes']:>6,}  componentes {e['componentes']:>6,}")
    print(f"  Neo4j, red tal como viene: nodos {ineo['nodos']:,}  relaciones {ineo['relaciones']:,}  "
          f"colgantes {ineo['extremos_colgantes']:,}  componentes (WCC) {ineo['componentes_wcc']:,}")
    print()
    print("Precisión métrica (longitud sobre la línea frente a la recta entre nodos)")
    for nombre in ("alto_suarez", "chapinero"):
        s = pm[nombre]
        print(f"  {nombre:<12} razón mediana {s['razon_linea_sobre_recta']['mediana']:.3f}  "
              f"p95 {s['razon_linea_sobre_recta']['p95']:.3f}  longitud que se pierde con rectas "
              f"{s['longitud_perdida_pct']:.1f}%")
    print(f"  Esfera de Neo4j frente al elipsoide: mediana "
          f"{pm['esfera_neo4j_frente_a_elipsoide_pct']['mediana']:+.3f}%")
    print(f"  Plano EPSG:9377 frente al elipsoide: mediana "
          f"{pm['plano_9377_frente_a_elipsoide_pct']['mediana']:+.3f}%")
    for ruta in pm["rutas_entre_sedes"]:
        print(f"  {ruta['ruta']:<26} real {ruta['longitud_real_km']:>6.2f} km  suma de rectas "
              f"{ruta['suma_de_rectas_neo4j_km']:>6.2f} km  ({ruta['subestimacion_pct']:.1f}% menos)")
    print()
    print("Sistemas de referencia en Neo4j")
    for k, v in reporte["sistemas_referencia"]["neo4j"].items():
        print(f"  {k}: {v}")
    print(f"\nResultados en: {SALIDA_JSON}\n               {SALIDA_CSV}")


if __name__ == "__main__":
    main()
