-- Arma un grafo uniendo las líneas solo por sus extremos y cuenta sus componentes conexas.
-- Se usa en la sección de integridad topológica del taller.

CREATE OR REPLACE FUNCTION topo.componentes(lineas regclass)
RETURNS TABLE (tramos bigint, nodos bigint, componentes bigint, nodos_componente_principal bigint)
LANGUAGE plpgsql AS $$
BEGIN
    -- Extremos de cada línea, redondeados a 0,1 m
    DROP TABLE IF EXISTS extremos, nodos_grafo, arcos_grafo;
    EXECUTE format('
        CREATE TEMP TABLE extremos AS
        SELECT row_number() OVER () AS id,
               round(ST_X(ST_StartPoint(geom))::numeric, 1) AS x1, round(ST_Y(ST_StartPoint(geom))::numeric, 1) AS y1,
               round(ST_X(ST_EndPoint(geom))::numeric, 1)   AS x2, round(ST_Y(ST_EndPoint(geom))::numeric, 1)   AS y2
        FROM %s', lineas);
    -- Un nodo por cada coordenada distinta de extremo
    CREATE TEMP TABLE nodos_grafo AS
    SELECT row_number() OVER () AS id, x, y
    FROM (SELECT x1 AS x, y1 AS y FROM extremos UNION SELECT x2, y2 FROM extremos) AS u;
    -- Cada línea une el nodo de su inicio con el de su final
    CREATE TEMP TABLE arcos_grafo AS
    SELECT e.id, a.id AS source, b.id AS target
    FROM extremos e
    JOIN nodos_grafo a ON a.x = e.x1 AND a.y = e.y1
    JOIN nodos_grafo b ON b.x = e.x2 AND b.y = e.y2;
    RETURN QUERY
    WITH c AS (
        SELECT * FROM pgr_connectedComponents(
            'SELECT id, source, target, 1 AS cost, 1 AS reverse_cost FROM arcos_grafo'))
    SELECT (SELECT count(*) FROM arcos_grafo),
           (SELECT count(*) FROM nodos_grafo),
           (SELECT count(DISTINCT component) FROM c),
           (SELECT max(k) FROM (SELECT count(*) AS k FROM c GROUP BY component) AS s);
END $$;
