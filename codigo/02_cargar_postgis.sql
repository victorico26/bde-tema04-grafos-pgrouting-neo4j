-- Carga de la red vial en PostgreSQL/PostGIS para pgRouting.
--
-- Ejecutar desde la carpeta del tema (las rutas de \copy son relativas a ella):
--   psql -h localhost -p 5434 -U profe_unal -d bde_tema04 -f codigo/02_cargar_postgis.sql

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgrouting;

CREATE SCHEMA IF NOT EXISTS red;

DROP TABLE IF EXISTS red.aristas;
DROP TABLE IF EXISTS red.nodos;

-- 1. Estructura: el grafo llega con source y target ya asignados desde OSM
CREATE TABLE red.nodos (
    id  bigint PRIMARY KEY,
    lon double precision NOT NULL,
    lat double precision NOT NULL
);

CREATE TABLE red.aristas (
    id         bigint PRIMARY KEY,
    source     bigint NOT NULL REFERENCES red.nodos (id),
    target     bigint NOT NULL REFERENCES red.nodos (id),
    longitud_m double precision NOT NULL,
    tiempo_s   double precision NOT NULL,
    wkt        text
);

-- 2. Ingesta masiva desde los CSV compartidos con Neo4j
\copy red.nodos (id, lon, lat) FROM 'data_heavy/import/nodos.csv' WITH (FORMAT csv, HEADER true)
\copy red.aristas (id, source, target, longitud_m, tiempo_s, wkt) FROM 'data_heavy/import/aristas.csv' WITH (FORMAT csv, HEADER true)

-- 3. Geometrías en EPSG:4326 (el CRS de origen de OSM)
ALTER TABLE red.nodos ADD COLUMN geom geometry(Point, 4326);
UPDATE red.nodos SET geom = ST_SetSRID(ST_MakePoint(lon, lat), 4326);

ALTER TABLE red.aristas ADD COLUMN geom geometry(LineString, 4326);
UPDATE red.aristas SET geom = ST_GeomFromText(wkt, 4326);
ALTER TABLE red.aristas DROP COLUMN wkt;

-- Coordenadas de los extremos de cada arista: las exige pgr_aStar para su heurística
ALTER TABLE red.aristas
    ADD COLUMN x1 double precision,
    ADD COLUMN y1 double precision,
    ADD COLUMN x2 double precision,
    ADD COLUMN y2 double precision;

UPDATE red.aristas a
SET x1 = ns.lon, y1 = ns.lat, x2 = nt.lon, y2 = nt.lat
FROM red.nodos ns, red.nodos nt
WHERE ns.id = a.source
  AND nt.id = a.target;

-- 4. Índices: GiST para filtros espaciales, B-tree para la adyacencia
CREATE INDEX idx_nodos_geom ON red.nodos USING gist (geom);
CREATE INDEX idx_aristas_geom ON red.aristas USING gist (geom);
CREATE INDEX idx_aristas_source ON red.aristas (source);
CREATE INDEX idx_aristas_target ON red.aristas (target);

ANALYZE red.nodos;
ANALYZE red.aristas;

-- 5. Auditoría: estos conteos deben coincidir con los de Neo4j
SELECT
    (SELECT count(*) FROM red.nodos) AS total_nodos,
    (SELECT count(*) FROM red.aristas) AS total_aristas,
    (SELECT round(sum(longitud_m)::numeric / 1000, 1) FROM red.aristas) AS longitud_total_km,
    (SELECT count(*) FROM red.aristas WHERE NOT ST_IsValid(geom)) AS geometrias_invalidas;
